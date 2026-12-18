"""Collect public UTH DSpace item metadata; never downloads document files."""
import argparse
import hashlib
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree as ET

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.config import Settings
from app.services import integrations as network

HOST = 'thuvienso.ut.edu.vn'
BASE = 'https://' + HOST
INTERVAL = 0.25
TERMINAL_UNAVAILABLE = ('restricted_401', 'missing_404', 'missing_410')


def _open_worker_client():
    """Return a dedicated per-worker httpx.Client, compatible with both live contextmanager and test mocks."""
    candidate = network._client()
    if hasattr(candidate, 'event_hooks'):
        return candidate
    # Real integrations._client() is a @contextmanager around a shared client; give each collector worker its own Client.
    return httpx.Client(
        timeout=httpx.Timeout(15, connect=5),
        follow_redirects=False,
        trust_env=False,
    )


@contextmanager
def collection_lock(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'collector.lock').open('a+b') as handle:
        if not handle.tell():
            handle.write(b'0')
            handle.flush()
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError('DSpace collector already running for this output directory') from None
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == 'nt':
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def item_id(url):
    parsed = urlsplit(url)
    match = re.fullmatch(r'/items/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})', parsed.path)
    if parsed.scheme != 'https' or parsed.netloc != HOST or parsed.query or parsed.fragment or not match:
        raise ValueError('noncanonical_item_url')
    return match[1]


def digest(record):
    return hashlib.sha256(json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def snapshot(identifier, record, *, sitemap_lastmod=None):
    if not isinstance(record, dict) or record.get('uuid') != identifier or record.get('type') != 'item' or not isinstance(record.get('metadata'), dict):
        raise ValueError('invalid_item_identity_or_metadata')
    payload = {
        'source_url': BASE + '/items/' + identifier,
        'fetched_at': datetime.now(UTC).isoformat(),
        'sha256': digest(record),
        'record': record,
    }
    if sitemap_lastmod:
        payload['sitemap_lastmod'] = sitemap_lastmod
    return payload


def _read_valid_snapshot(path, identifier):
    try:
        if path.stat().st_size > 2_000_000:
            return None
        row = json.loads(path.read_text(encoding='utf-8'))
        if item_id(row['source_url']) == identifier and row['sha256'] == digest(row['record']) and row['record']['uuid'] == identifier:
            return row
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None
    return None


def cached(path, identifier):
    return _read_valid_snapshot(path, identifier) is not None


def _parse_iso_utc(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def snapshot_is_fresh(path, identifier, sitemap_lastmod=None, *, refresh='resume', refresh_window_hours=24):
    row = _read_valid_snapshot(path, identifier)
    if row is None:
        return False
    if refresh == 'resume':
        return True
    if refresh == 'all':
        return False
    if refresh == 'lastmod':
        if sitemap_lastmod and row.get('sitemap_lastmod') == sitemap_lastmod:
            return True
        lastmod_dt = _parse_iso_utc(sitemap_lastmod)
        fetched_dt = _parse_iso_utc(row.get('fetched_at'))
        if lastmod_dt is not None and fetched_dt is not None:
            return lastmod_dt < fetched_dt - timedelta(hours=refresh_window_hours)
        return False
    raise ValueError('unsupported_refresh_mode')


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for attempt in range(8):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.05 * 2 ** attempt)


def retry_seconds(value):
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        try:
            seconds = max(0, (parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            seconds = 2
    if not 0 <= seconds <= 60:
        raise ValueError('retry_after_requires_later_resume')
    return seconds


def _parse_sitemap_items(raw_xml):
    tree = ET.fromstring(raw_xml)
    found = {}
    for node in tree:
        if not node.tag.endswith('}url') and node.tag != 'url':
            continue
        loc = None
        lastmod = None
        for child in node:
            if child.tag.endswith('}loc') or child.tag == 'loc':
                loc = child.text.strip() if child.text else None
            elif child.tag.endswith('}lastmod') or child.tag == 'lastmod':
                lastmod = child.text.strip() if child.text else None
        if loc and urlsplit(loc).path.startswith('/items/'):
            item_id(loc)
            found[loc] = lastmod
    if not found:
        for node in tree.iter():
            if node.tag.endswith('}loc') and node.text and urlsplit(node.text.strip()).path.startswith('/items/'):
                loc = node.text.strip()
                item_id(loc)
                found.setdefault(loc, None)
    return found


def collect(directory, limit=None, *, refresh='resume', verify_missing_urls=(), refresh_window_hours=24):
    if refresh not in ('resume', 'lastmod', 'all'):
        raise ValueError('unsupported_refresh_mode')
    directory = Path(directory)
    records = directory / 'records'
    unavailable = directory / 'unavailable'
    with collection_lock(directory):
        records.mkdir(parents=True, exist_ok=True)
        unavailable.mkdir(exist_ok=True)
        stop = threading.Event()
        pace = threading.Lock()
        clients_lock = threading.Lock()
        local = threading.local()
        clients = []
        next_request = [0.0]
        gap = [INTERVAL]
        robots = None

        def request(url):
            if not hasattr(local, 'client'):
                local.client = _open_worker_client()
                local.client.event_hooks['response'].append(lambda response: setattr(local, 'retry_after', response.headers.get('retry-after')))
                with clients_lock:
                    clients.append(local.client)
            for attempt in range(3):
                if stop.is_set():
                    raise ValueError('collection_stopped')
                with pace:
                    wait = next_request[0] - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                    next_request[0] = time.monotonic() + gap[0]
                local.retry_after = None
                try:
                    fetched = network._fetch(
                        local.client,
                        url,
                        {HOST},
                        (lambda target: robots.can_fetch(network.USER_AGENT, target)) if robots else None,
                    )
                except network.IntegrationError as error:
                    if error.status_code in (400, 403):
                        stop.set()
                        raise ValueError('source_or_robots_denied') from None
                    if attempt == 2:
                        raise ValueError('source_unreachable_or_oversized') from None
                    time.sleep(2 ** attempt)
                    continue
                status = fetched[1]
                if status == 403:
                    stop.set()
                    raise ValueError('source_denied_' + str(status))
                if status in (429, 500, 502, 503, 504):
                    if attempt == 2:
                        stop.set()
                        raise ValueError('source_busy_' + str(status))
                    try:
                        delay = retry_seconds(local.retry_after) if local.retry_after else 2 ** (attempt + 1)
                    except ValueError:
                        stop.set()
                        raise
                    # Shared pause prevents another worker ignoring Retry-After.
                    with pace:
                        next_request[0] = max(next_request[0], time.monotonic() + delay)
                    continue
                if status != 200:
                    raise ValueError('source_http_' + str(status))
                return fetched[2]

        try:
            robots = RobotFileParser()
            # robots must be fetched before enabling the per-path permission check.
            parsed = robots
            robots = None
            parsed.parse(request(BASE + '/robots.txt').decode('utf-8').splitlines())
            robots = parsed
            delay = robots.crawl_delay(network.USER_AGENT) or robots.crawl_delay('*') or 0
            rate = robots.request_rate(network.USER_AGENT) or robots.request_rate('*')
            if delay > 60 or (rate and (rate.requests <= 0 or rate.seconds / rate.requests > 60)):
                raise ValueError('robots_requires_later_resume')
            interval = max(INTERVAL, delay, rate.seconds / rate.requests if rate else 0)
            gap[0] = interval
            # A single lock enforces the advertised gap across both workers.
            next_request[0] = time.monotonic() + interval
            index = ET.fromstring(request(BASE + '/sitemap_index.xml'))
            maps = [n.text.strip() for n in index.iter() if n.tag.endswith('}loc') and n.text]
            if not maps or len(maps) > 20:
                raise ValueError('unexpected_sitemap_count')
            item_lastmods = {}
            for url in maps:
                parsed_url = urlsplit(url)
                if parsed_url.scheme != 'https' or parsed_url.netloc != HOST or not re.fullmatch(r'/sitemap\d+\.xml', parsed_url.path) or parsed_url.query:
                    raise ValueError('untrusted_sitemap_location')
                item_lastmods.update(_parse_sitemap_items(request(url)))
            if not item_lastmods:
                raise ValueError('empty_public_item_inventory')
            urls = sorted(item_lastmods)
            lastmod_map = {url: item_lastmods[url] for url in urls if item_lastmods[url]}
            inventory_payload = {
                'source': BASE + '/sitemap_index.xml',
                'checked_at': datetime.now(UTC).isoformat(),
                'items': urls,
            }
            if lastmod_map:
                inventory_payload['lastmod'] = lastmod_map
            write_json(directory / 'inventory.json', inventory_payload)
            selected = urls[:limit] if limit else urls
            statuses = {}

            def fetch_item(url):
                identifier = item_id(url)
                sitemap_lastmod = item_lastmods.get(url)
                path = records / (identifier + '.json')
                terminal = unavailable / (identifier + '.json')
                if snapshot_is_fresh(path, identifier, sitemap_lastmod, refresh=refresh, refresh_window_hours=refresh_window_hours):
                    return identifier, 'reused'
                if terminal.is_file():
                    try:
                        prior = json.loads(terminal.read_text(encoding='utf-8'))
                        if (
                            prior.get('source_url') == url
                            and prior.get('status') in TERMINAL_UNAVAILABLE
                            and (
                                refresh == 'resume'
                                or (refresh == 'lastmod' and sitemap_lastmod and prior.get('sitemap_lastmod') == sitemap_lastmod)
                            )
                        ):
                            return identifier, prior['status']
                    except (ValueError, OSError, AttributeError):
                        pass
                try:
                    if not robots.can_fetch(network.USER_AGENT, url):
                        stop.set()
                        raise ValueError('public_item_path_disallowed')
                    data = json.loads(request(BASE + '/server/api/core/items/' + identifier))
                    write_json(path, snapshot(identifier, data, sitemap_lastmod=sitemap_lastmod))
                    if terminal.is_file():
                        with suppress(OSError):
                            terminal.unlink()
                    return identifier, 'fetched'
                except (ValueError, OSError, RecursionError) as error:
                    status = {'source_http_401': 'restricted_401', 'source_http_404': 'missing_404', 'source_http_410': 'missing_410'}.get(str(error))
                    if status:
                        payload = {'source_url': url, 'status': status, 'checked_at': datetime.now(UTC).isoformat()}
                        if sitemap_lastmod:
                            payload['sitemap_lastmod'] = sitemap_lastmod
                        write_json(terminal, payload)
                        if path.is_file():
                            with suppress(OSError):
                                path.unlink()
                        return identifier, status
                    return identifier, str(error) if isinstance(error, ValueError) else 'snapshot_write_failed'

            missing_statuses = {}
            missing_targets = []
            if limit is None and verify_missing_urls:
                url_set = set(urls)
                for candidate in sorted(set(verify_missing_urls)):
                    try:
                        item_id(candidate)
                    except ValueError:
                        continue
                    if candidate not in url_set:
                        missing_targets.append(candidate)

            def verify_missing_item(url):
                identifier = item_id(url)
                path = records / (identifier + '.json')
                terminal = unavailable / (identifier + '.json')
                try:
                    if not robots.can_fetch(network.USER_AGENT, url):
                        stop.set()
                        raise ValueError('public_item_path_disallowed')
                    data = json.loads(request(BASE + '/server/api/core/items/' + identifier))
                    if (
                        isinstance(data, dict)
                        and data.get('uuid') == identifier
                        and data.get('type') == 'item'
                        and data.get('inArchive') is True
                        and data.get('withdrawn') is False
                        and data.get('discoverable') is True
                    ):
                        status = 'removed_from_sitemap'
                    else:
                        status = 'not_public_archived'
                    write_json(terminal, {'source_url': url, 'status': status, 'in_sitemap': False, 'checked_at': datetime.now(UTC).isoformat()})
                    if path.is_file():
                        with suppress(OSError):
                            path.unlink()
                    return identifier, status
                except (ValueError, OSError, RecursionError) as error:
                    status = {'source_http_401': 'restricted_401', 'source_http_404': 'missing_404', 'source_http_410': 'missing_410'}.get(str(error))
                    if status:
                        write_json(terminal, {'source_url': url, 'status': status, 'in_sitemap': False, 'checked_at': datetime.now(UTC).isoformat()})
                        if path.is_file():
                            with suppress(OSError):
                                path.unlink()
                        return identifier, status
                    return identifier, str(error) if isinstance(error, ValueError) else 'snapshot_write_failed'

            def report():
                success = sum(value in ('fetched', 'reused') for value in statuses.values())
                inaccessible = {key: value for key, value in statuses.items() if value in TERMINAL_UNAVAILABLE}
                pending = sum(value == 'collection_stopped' for value in statuses.values())
                failures = {
                    key: value
                    for key, value in statuses.items()
                    if value not in ('fetched', 'reused', *TERMINAL_UNAVAILABLE, 'collection_stopped')
                }
                missing_ok_states = (*TERMINAL_UNAVAILABLE, 'not_public_archived', 'removed_from_sitemap')
                missing_failures = {
                    key: value
                    for key, value in missing_statuses.items()
                    if value not in (*missing_ok_states, 'collection_stopped')
                }
                missing_pending = sum(value == 'collection_stopped' for value in missing_statuses.values())
                total_failures = {**failures, **missing_failures}
                missing_complete = (len(missing_statuses) - missing_pending - len(missing_failures)) == len(missing_targets)
                return {
                    'recorded_at': datetime.now(UTC).isoformat(),
                    'source': BASE,
                    'refresh_mode': refresh,
                    'inventory_total': len(urls),
                    'target': len(selected),
                    'processed': len(statuses) - pending,
                    'collected': success,
                    'fetched': sum(value == 'fetched' for value in statuses.values()),
                    'reused': sum(value == 'reused' for value in statuses.values()),
                    'failed': len(total_failures),
                    'restricted': sum(value == 'restricted_401' for value in inaccessible.values()),
                    'inaccessible': inaccessible,
                    'missing_verified': {key: value for key, value in missing_statuses.items() if value in missing_ok_states},
                    'remaining': len(urls) - success - len(inaccessible),
                    'complete': (success + len(inaccessible) == len(urls)) and missing_complete and not total_failures,
                    'stopped': stop.is_set(),
                    'failures': total_failures,
                    'max_workers': 2,
                    'minimum_request_gap_seconds': interval,
                    'scope': 'public metadata only; no full text or reader data',
                }

            print(f'Inventory: {len(urls)} public item URLs; target {len(selected)}; refresh={refresh}; workers=2', flush=True)
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [executor.submit(fetch_item, url) for url in selected]
                active_since_checkpoint = 0
                reused_since_checkpoint = 0
                for future in as_completed(futures):
                    identifier, status = future.result()
                    statuses[identifier] = status
                    if status == 'reused':
                        reused_since_checkpoint += 1
                    else:
                        active_since_checkpoint += 1
                    if active_since_checkpoint >= 25 or reused_since_checkpoint >= 500:
                        current = report()
                        write_json(directory / 'manifest.json', current)
                        print(f"Collected {current['collected']}/{len(urls)}; fetched {current['fetched']}; failed {current['failed']}; reused {current['reused']}", flush=True)
                        active_since_checkpoint = 0
                        reused_since_checkpoint = 0
                if missing_targets and not stop.is_set():
                    print(f'Verifying {len(missing_targets)} catalog URLs absent from fresh sitemap...', flush=True)
                    missing_futures = [executor.submit(verify_missing_item, url) for url in missing_targets]
                    for future in as_completed(missing_futures):
                        identifier, status = future.result()
                        missing_statuses[identifier] = status
            final = report()
            write_json(directory / 'manifest.json', final)
            print(json.dumps({k: v for k, v in final.items() if k not in ('failures', 'inaccessible', 'missing_verified')}), flush=True)
            return final
        finally:
            for client in clients:
                client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Settings.load().data_dir / 'uth-dspace')
    parser.add_argument('--limit', type=int, help='Explicit partial smoke collection; omit for complete exposed inventory')
    parser.add_argument('--refresh', choices=('resume', 'lastmod', 'all'), default='resume',
                        help='resume: reuse valid local snapshots; lastmod: re-fetch new/modified items using sitemap lastmod; all: re-fetch every item')
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error('limit must be positive')
    try:
        result = collect(args.output, args.limit, refresh=args.refresh)
    except (ValueError, RuntimeError, ET.ParseError, network.IntegrationError) as error:
        parser.exit(1, 'Collection stopped: ' + (error.detail if isinstance(error, network.IntegrationError) else str(error)) + '\n')
    return 0 if result['failed'] == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
