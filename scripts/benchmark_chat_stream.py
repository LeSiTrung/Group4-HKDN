"""Explicit guest probes. Measure actual SSE events separately from HTTP headers."""
import argparse
import json
from time import perf_counter

import httpx


def probe(client, base, message):
    start = perf_counter()
    times = {}
    event = None
    with client.stream('POST', base.rstrip('/') + '/api/chat/stream',
                       headers={'X-Requested-With': 'LibraryAssistant', 'Accept': 'text/event-stream'},
                       json={'message': message}) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith('event:'):
                event = line[6:].strip()
            elif line.startswith('data:'):
                data = json.loads(line[5:])
                elapsed = round((perf_counter() - start) * 1000, 1)
                if event == 'error':
                    raise ValueError('chat stream returned an error')
                if event == 'status':
                    times.setdefault(data['stage'] + '_ms', elapsed)
                if event == 'delta' and data.get('text'):
                    times.setdefault('answer_ms', elapsed)
                if event == 'done' and data.get('answer'):
                    times.setdefault('answer_ms', elapsed)
                    return dict(times, done_ms=elapsed, mode=data['mode'], status=data['status'],
                                sources=len(data.get('sources', [])))
    raise ValueError('missing final answer')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', nargs='+')
    parser.add_argument('--message', default='Hướng dẫn tra cứu OPAC')
    parser.add_argument('--repeat', type=int, choices=range(1, 6), default=1)
    args = parser.parse_args()
    failed = False
    with httpx.Client(timeout=35) as client:
        for base in args.base:
            try:
                ready = client.get(base.rstrip('/') + '/ready')
                ready.raise_for_status()
                print(base, ready.json().get('node'), flush=True)
                for _ in range(args.repeat):
                    print(json.dumps(probe(client, base, args.message)), flush=True)
            except (httpx.HTTPError, ValueError) as exc:
                print(base, type(exc).__name__, getattr(getattr(exc, 'response', None), 'status_code', ''))
                failed = True
    raise SystemExit(int(failed))
