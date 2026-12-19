"""Quantitative RAG/assistant quality scorecard across frozen development suites.

Computes pass rate, citation accuracy, HTTPS source validity, grounding fact
consistency, abstention safety (refusing/confirming unverified or out-of-scope
queries), catalog non-hallucination, and p50/p95 latency without paid APIs.
"""
import argparse
import json
import math
import os
import sys
import tempfile
from collections import Counter, OrderedDict
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, sleep
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(ROOT / 'scripts'))

from evaluate import failures

DEFAULT_SUITES = (
    ROOT / 'tests/evaluation/questions.json',
    ROOT / 'tests/evaluation/library-conversation.json',
)
PUBLIC_FAQ_SUITES = (
    *DEFAULT_SUITES,
    ROOT / 'tests/evaluation/vietnamese-regression.json',
    ROOT / 'tests/evaluation/public-library.json',
    ROOT / 'tests/evaluation/lic-services.json',
    ROOT / 'tests/evaluation/mixed-borrowing-2026-11-03.json',
)
PUBLIC_FAQ_PACKS = (
    *sorted((ROOT / 'data/faq').glob('public-library-*.json')),
)
ABSTENTION_STATUSES = frozenset({'not_found', 'needs_confirmation', 'clarify'})


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return round(ordered[lo], 2)
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo), 2)


def _valid_https_url(url: str) -> bool:
    if not isinstance(url, str) or not url.strip():
        return False
    parsed = urlsplit(url.strip())
    return parsed.scheme == 'https' and bool(parsed.netloc)


def score_results(cases: list[dict], results: list[dict]) -> dict:
    latencies = [float(r['elapsed_ms']) for r in results]
    total = len(results)
    passed = sum(1 for r in results if r['passed'])

    citation_total = citation_ok = 0
    fact_total = fact_ok = 0
    abstention_total = abstention_ok = 0
    catalog_total = catalog_ok = 0
    no_books_total = no_books_ok = 0
    emitted_sources = valid_https_sources = 0
    modes: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    error_counts = Counter()
    topics = {}

    for case, item in zip(cases, results, strict=True):
        resp = item.get('response') or {}
        topic = topics.setdefault(case.get('topic', 'Chưa phân nhóm'), Counter())
        topic['total'] += 1
        topic['passed'] += int(item['passed'])
        error_counts.update(error.split(':', 1)[0] for error in item.get('errors', []))
        sources = resp.get('sources') or []
        modes[resp.get('mode') or 'unknown'] += 1
        statuses[resp.get('status') or 'unknown'] += 1

        for src in sources:
            emitted_sources += 1
            if _valid_https_url(src.get('url', '')):
                valid_https_sources += 1

        if case.get('source') or case.get('source_url'):
            citation_total += 1
            src_ok = True
            if case.get('source') and not any(case['source'] in s.get('url', '') for s in sources):
                src_ok = False
            if case.get('source_url') and not any(case['source_url'] == s.get('url') for s in sources):
                src_ok = False
            if src_ok:
                citation_ok += 1

        if case.get('contains') or case.get('required_facts'):
            fact_total += 1
            answer = resp.get('answer', '')
            if case.get('contains', '') in answer and all(
                fact.casefold() in answer.casefold() for fact in case.get('required_facts', [])
            ):
                fact_ok += 1

        if case.get('status') in ABSTENTION_STATUSES:
            abstention_total += 1
            if resp.get('status') == case['status']:
                abstention_ok += 1

        if case.get('book'):
            catalog_total += 1
            if any(case['book'] in b.get('title', '') for b in resp.get('books', [])):
                catalog_ok += 1

        if case.get('no_books'):
            no_books_total += 1
            if not resp.get('books'):
                no_books_ok += 1

    def ratio(ok: int, count: int) -> dict:
        return {
            'passed': ok,
            'total': count,
            'rate_pct': round((ok / count) * 100.0, 2) if count else None,
        }

    return {
        'overall': ratio(passed, total),
        'by_topic': {name: ratio(c['passed'], c['total']) for name, c in topics.items()},
        'errors': dict(error_counts.most_common()),
        'citation_accuracy': ratio(citation_ok, citation_total),
        'https_source_validity': ratio(valid_https_sources, emitted_sources),
        'grounding_fact_consistency': ratio(fact_ok, fact_total),
        'abstention_safety': ratio(abstention_ok, abstention_total),
        'catalog_hit_accuracy': ratio(catalog_ok, catalog_total),
        'no_hallucinated_books': ratio(no_books_ok, no_books_total),
        'latency_ms': {
            'min': round(min(latencies), 2) if latencies else 0.0,
            'p50': percentile(latencies, 50.0),
            'avg': round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
            'p95': percentile(latencies, 95.0),
            'max': round(max(latencies), 2) if latencies else 0.0,
        },
        'by_mode': dict(modes.most_common()),
        'by_status': dict(statuses.most_common()),
    }


def format_markdown(report: dict) -> str:
    combined = report['combined']
    lat = combined['latency_ms']

    def fmt(metric: dict) -> str:
        if not metric['total']:
            return 'N/A'
        return f"{metric['passed']}/{metric['total']} ({metric['rate_pct']:.1f}%)"

    lines = [
        '# Bảng điểm đánh giá định lượng chất lượng Trợ lý Thư viện UTH',
        '',
        f"- Thời điểm ghi nhận: `{report['recorded_at']}`",
        f"- Môi trường chạy: `{report['execution']}`",
        f"- Phạm vi: `{report['kind']}`",
        '',
        '## Tổng hợp các chỉ số chất lượng',
        '',
        '| Chỉ số | Kết quả |',
        '| --- | --- |',
        f"| Tỷ lệ đạt tổng thể (Pass Rate) | {fmt(combined['overall'])} |",
        f"| Độ chính xác trích dẫn nguồn (Citation Accuracy) | {fmt(combined['citation_accuracy'])} |",
        f"| Tính hợp lệ URL HTTPS nguồn phát ra | {fmt(combined['https_source_validity'])} |",
        f"| Nhất quán dữ kiện có căn cứ (Grounding Facts) | {fmt(combined['grounding_fact_consistency'])} |",
        f"| An toàn từ chối / yêu cầu xác nhận (Abstention Safety) | {fmt(combined['abstention_safety'])} |",
        f"| Truy xuất đúng sách mục tiêu (Catalog Hit) | {fmt(combined['catalog_hit_accuracy'])} |",
        f"| Không bịa sách ngoài yêu cầu (No Hallucinated Books) | {fmt(combined['no_hallucinated_books'])} |",
        f"| Độ trễ (min / p50 / avg / p95 / max) | {lat['min']} / {lat['p50']} / {lat['avg']} / {lat['p95']} / {lat['max']} ms |",
        '',
        '## Kết quả theo từng bộ kiểm thử',
        '',
        '| Bộ kiểm thử | Đạt | Trích dẫn | Từ chối an toàn | p50 (ms) | p95 (ms) |',
        '| --- | --- | --- | --- | --- | --- |',
    ]
    for suite in report['suites']:
        m = suite['metrics']
        lines.append(
            f"| `{suite['suite']}` | {fmt(m['overall'])} | {fmt(m['citation_accuracy'])} "
            f"| {fmt(m['abstention_safety'])} | {m['latency_ms']['p50']} | {m['latency_ms']['p95']} |"
        )
    lines.extend(['', '## Kết quả theo chủ đề', '', '| Chủ đề | Đạt |', '| --- | --- |'])
    for topic, metric in combined.get('by_topic', {}).items():
        lines.append(f'| {topic} | {fmt(metric)} |')
    if combined.get('errors'):
        lines.extend(['', '## Các lỗi cần rà soát', ''])
        for error, count in combined['errors'].items():
            lines.append(f'- {error} ({count})')
    return '\n'.join(lines) + '\n'


def format_latex_table(report: dict) -> str:
    c = report['combined']
    lat = c['latency_ms']

    def fmt_pair(metric: dict) -> tuple[str, str]:
        if not metric['total']:
            return ('--', '--')
        pct = f"{metric['rate_pct']:.1f}".replace('.', ',') + r'\%'
        return (f"{metric['passed']} / {metric['total']}", pct)

    rows = [
        ('Tỷ lệ đạt tổng thể (Pass Rate)', c['overall'], 'Đúng trạng thái, chế độ, nội dung và nguồn'),
        ('Độ chính xác trích dẫn nguồn', c['citation_accuracy'], 'Khớp đúng URL/trang PDF mục tiêu'),
        ('Tính hợp lệ URL HTTPS nguồn phát ra', c['https_source_validity'], '100\\% liên kết nguồn an toàn, đúng định dạng'),
        ('Nhất quán dữ kiện có căn cứ', c['grounding_fact_consistency'], 'Dữ kiện cụ thể hiện diện chính xác trong câu trả lời'),
        ('An toàn từ chối / xác nhận (\\emph{Abstention})', c['abstention_safety'], 'Không bịa đặt khi ngoài phạm vi hoặc thiếu quy định'),
        ('Truy xuất đúng sách mục tiêu', c['catalog_hit_accuracy'], 'Trả đúng nhan đề/tác giả/tóm tắt từ danh mục'),
        ('Không bịa sách ngoài yêu cầu', c['no_hallucinated_books'], 'Không kèm thẻ sách sai ở câu hỏi nghiệp vụ thuần túy'),
    ]
    lines = [
        r'\begin{tabularx}{\textwidth}{L{5.1cm} C{2.0cm} C{1.8cm} X}',
        r'\toprule',
        r'\textbf{Tiêu chí đánh giá} & \textbf{Kết quả} & \textbf{Tỷ lệ} & \textbf{Diễn giải kiểm chứng} \\',
        r'\midrule',
    ]
    for label, metric, desc in rows:
        count_str, pct_str = fmt_pair(metric)
        lines.append(f'{label} & {count_str} & {pct_str} & {desc} \\\\')
    lat_str = (
        f"{lat['min']:.2f} / {lat['p50']:.2f} / {lat['p95']:.2f} / {lat['max']:.2f}~ms "
        f"(TB {lat['avg']:.2f}~ms)"
    ).replace('.', ',')
    lines.append(f'Phân bố độ trễ (min / p50 / p95 / max) & \\multicolumn{{3}}{{l}}{{{lat_str}}} \\\\')
    lines.extend([r'\bottomrule', r'\end{tabularx}', ''])
    return '\n'.join(lines)


def _seed_public_faq_packs(app) -> int:
    from app.services.knowledge import KnowledgeInput, insert_knowledge

    imported = 0
    with app.state.db() as db:
        for pack_path in PUBLIC_FAQ_PACKS:
            if not pack_path.is_file():
                continue
            raw = json.loads(pack_path.read_text(encoding='utf-8'))
            for row in raw:
                entry = KnowledgeInput.model_validate(row)
                if db.execute(
                    'SELECT 1 FROM knowledge WHERE question=? AND source_url=?',
                    (entry.question, entry.source_url),
                ).fetchone():
                    continue
                insert_knowledge(db, entry)
                imported += 1
    return imported


def run_evaluation(suite_paths: list[Path], *, base_url: str | None = None, include_public_faqs: bool = False,
                   postgres: bool = False) -> dict:
    if postgres and base_url:
        raise ValueError('Choose --postgres or --base-url')
    with ExitStack() as stack:
        if base_url:
            parsed = urlsplit(base_url)
            if parsed.scheme != 'http' or parsed.hostname not in ('localhost', '127.0.0.1') or parsed.path not in ('', '/') or parsed.username or parsed.password:
                raise ValueError('Only an HTTP loopback API is allowed.')
            import httpx
            client = stack.enter_context(
                httpx.Client(base_url=base_url, headers={'X-Requested-With': 'LibraryAssistant'}, timeout=90, trust_env=False)
            )
        else:
            os.environ['LLM_PROVIDER'] = 'none'
            os.environ['ENABLE_VECTORS'] = 'false'
            from app.main import create_app
            from app.services.integrations import IntegrationError
            from fastapi.testclient import TestClient

            stack.enter_context(patch('app.services.opac_availability._cache', OrderedDict()))
            stack.enter_context(patch('app.services.opac_availability._fetch', side_effect=IntegrationError('Offline evaluation')))
            directory = stack.enter_context(tempfile.TemporaryDirectory())
            dsn = None
            if postgres:
                from _postgres_test import postgres_fixture
                dsn = stack.enter_context(postgres_fixture(directory))
            app = create_app(Path(directory), testing=True, postgres_url=dsn)
            client = stack.enter_context(
                TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'})
            )
            if include_public_faqs:
                _seed_public_faq_packs(app)

        health = client.get('/health')
        health.raise_for_status()
        capabilities = health.json()['capabilities']
        if base_url and capabilities['llm_provider'] not in ('none', 'ollama'):
            raise ValueError('Live evaluation permits only none/ollama, to avoid paid provider calls.')

        all_cases: list[dict] = []
        all_results: list[dict] = []
        suite_reports: list[dict] = []

        for suite_path in suite_paths:
            cases = json.loads(suite_path.read_text(encoding='utf-8'))
            suite_results = []
            for case in cases:
                start = perf_counter()
                payload = {k: case[k] for k in ('message', 'history') if k in case}
                response = client.post('/api/chat', json=payload)
                delay = response.headers.get('Retry-After', '')
                if base_url and response.status_code == 429 and delay.isascii() and delay.isdecimal() and len(delay) <= 2:
                    sleep(int(delay))
                    start = perf_counter()
                    response = client.post('/api/chat', json=payload)
                elapsed = round((perf_counter() - start) * 1000, 2)
                if response.status_code == 200:
                    data = response.json()
                    errors = failures(case, data)
                else:
                    data = {'status': 'error', 'http_status': response.status_code, 'body': response.text[:500]}
                    errors = [f'HTTP {response.status_code}']
                suite_results.append({
                    'id': case['id'],
                    'passed': not errors,
                    'errors': errors,
                    'elapsed_ms': elapsed,
                    'response': data,
                })
            metrics = score_results(cases, suite_results)
            suite_reports.append({
                'suite': suite_path.name,
                'metrics': metrics,
                'failures': [
                    {'id': r['id'], 'errors': r['errors']}
                    for r in suite_results
                    if not r['passed']
                ],
            })
            all_cases.extend(cases)
            all_results.extend(suite_results)

        combined = score_results(all_cases, all_results)
        return {
            'recorded_at': datetime.now(UTC).isoformat(),
            'kind': 'development quantitative quality scorecard; not held-out or librarian acceptance',
            'execution': (
                base_url
                or (
                    'isolated deterministic TestClient with reviewed public FAQ packs; vectors/LLM disabled'
                    if include_public_faqs
                    else 'isolated deterministic TestClient; vectors/LLM disabled; live availability unavailable'
                )
            ),
            'database': 'external' if base_url else 'postgresql' if postgres else 'sqlite',
            'include_public_faqs': include_public_faqs,
            'capabilities': capabilities,
            'suites': suite_reports,
            'combined': combined,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', help='Optional loopback API URL, e.g. http://127.0.0.1:8000')
    parser.add_argument('--postgres', action='store_true', help='Use disposable PostgreSQL via UTH_TEST_PG')
    parser.add_argument(
        '--profile',
        choices=('starter', 'public-faqs'),
        default='starter',
        help='Preset suite bundle when --cases is omitted (starter=59 cases, public-faqs=84 cases with reviewed FAQ packs)',
    )
    parser.add_argument('--cases', type=Path, nargs='+', default=None)
    parser.add_argument('--include-public-faqs', action='store_true', help='Load Git-tracked reviewed public FAQ packs into isolated offline DB')
    parser.add_argument('--output', type=Path, required=True, help='JSON report output path')
    parser.add_argument('--markdown', type=Path, help='Optional Markdown scorecard output path')
    parser.add_argument('--latex-table', type=Path, help='Optional LaTeX booktabs table output path')
    args = parser.parse_args()

    include_public_faqs = args.include_public_faqs or args.profile == 'public-faqs'
    suite_paths = args.cases if args.cases is not None else list(PUBLIC_FAQ_SUITES if args.profile == 'public-faqs' else DEFAULT_SUITES)

    try:
        report = run_evaluation(suite_paths, base_url=args.base_url, include_public_faqs=include_public_faqs, postgres=args.postgres)
    except ValueError as exc:
        parser.error(str(exc))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(format_markdown(report), encoding='utf-8')
    if args.latex_table:
        args.latex_table.parent.mkdir(parents=True, exist_ok=True)
        args.latex_table.write_text(format_latex_table(report), encoding='utf-8')

    c = report['combined']
    overall = c['overall']
    cit = c['citation_accuracy']
    abst = c['abstention_safety']
    lat = c['latency_ms']
    print(
        f"Scorecard: overall {overall['passed']}/{overall['total']} ({overall['rate_pct']}%), "
        f"citation {cit['passed']}/{cit['total']} ({cit['rate_pct']}%), "
        f"abstention {abst['passed']}/{abst['total']} ({abst['rate_pct']}%), "
        f"latency p50={lat['p50']}ms p95={lat['p95']}ms"
    )
    return 0 if overall['passed'] == overall['total'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
