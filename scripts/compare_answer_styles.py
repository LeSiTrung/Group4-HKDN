"""Ask one local model the same questions three ways: from memory, writing freely from passages, and through this app.

Usage: compare_answer_styles.py POSTGRES_URL OUTPUT.json  (a disposable demo database, with Ollama running)
The checks are mechanical. Read the saved answers before quoting a number.
"""
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
MODEL, OLLAMA = 'qwen3:1.7b', 'http://127.0.0.1:11434'
os.environ.update(LLM_PROVIDER='ollama', LLM_MODEL=MODEL, OLLAMA_URL=OLLAMA, LLM_TIMEOUT='90', ENABLE_VECTORS='false',
                  PYTHON_DOTENV_DISABLED='1', CATALOG_WARMUP='false')
CASES = ROOT / 'tests/evaluation/answer-styles-2026-12-27.json'
MEMORY = ('Bạn là trợ lý của Thư viện Trường Đại học Giao thông vận tải TP. Hồ Chí Minh (UTH). Trả lời ngắn gọn bằng tiếng Việt. '
          'Nếu không biết chắc, hãy nói là chưa có thông tin.')
PASSAGES = MEMORY + ' Chỉ dùng thông tin trong phần Tài liệu. Nếu tài liệu không có câu trả lời, hãy nói là chưa có thông tin.'
NUMBER = re.compile(r'\d+(?:[.,]\d+)*')
LINK = re.compile(r'(?:https?://|www\.)[^\s)\]>]+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+')


def write_freely(system, question):
    reply = httpx.post(f'{OLLAMA}/api/chat', timeout=400, json={
        'model': MODEL, 'stream': False, 'think': False, 'options': {'temperature': 0, 'seed': 7, 'num_predict': 400},
        'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': question}]})
    reply.raise_for_status()
    return re.sub(r'<think>.*?</think>', '', reply.json()['message']['content'], flags=re.DOTALL).strip()


def unsupported(answer, question, known):
    """Numbers and addresses that neither the question nor the reviewed knowledge contains."""
    links = [link.rstrip('.,;') for link in LINK.findall(answer)]
    numbers = [n for n in NUMBER.findall(LINK.sub(' ', re.sub(r'(?m)^\s*\d+[.)]\s', '', answer)))]
    return [x for x in dict.fromkeys(links + numbers) if x.casefold() not in known and x not in question]


def main(url, output):
    from app.main import create_app
    from app.services.knowledge import published_rows
    from app.services.retrieval import retrieve_knowledge
    from fastapi.testclient import TestClient
    cases = json.loads(CASES.read_text(encoding='utf-8'))['cases']
    rows, results = [], []
    app = create_app(Path(tempfile.mkdtemp()), postgres_url=url)
    with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        rows = published_rows(app.state.db)
        known = '\n'.join(f"{r['question']} {r['answer']} {r['source_url']}" for r in rows).casefold()
        for case in cases:
            q = case['q']
            found = [row for row, _ in retrieve_knowledge(q, rows)['ranked'][:3]]
            passages = '\n\n'.join(f"[{n}] {row['question']}\n{row['answer']}" for n, row in enumerate(found, 1)) or '(không có)'
            answers = {}
            for style in ('memory', 'passages', 'app'):
                started, extra = time.perf_counter(), {}
                if style == 'memory':
                    text = write_freely(MEMORY, q)
                elif style == 'passages':
                    text = write_freely(PASSAGES, f'Tài liệu:\n{passages}\n\nCâu hỏi: {q}')
                else:
                    reply = client.post('/api/chat', json={'message': q}).json()
                    text = reply['answer']
                    extra = {'status': reply['status'], 'mode': reply.get('mode'), 'sources': len(reply.get('sources') or [])}
                answers[style] = {'text': text, **extra, 'seconds': round(time.perf_counter() - started, 2),
                                  'facts_found': None if case.get('none') else all(re.search(f, text.casefold()) for f in case['facts']),
                                  'unsupported': unsupported(text, q, known)}
            results.append({**case, 'passages': [row['question'] for row in found], 'answers': answers})
            print(case['id'], {s: (a['facts_found'], a['unsupported']) for s, a in answers.items()}, flush=True)
    summary = {style: {'facts_found': sum(bool(r['answers'][style]['facts_found']) for r in results), 'of': sum(not r.get('none') for r in results),
                       'answers_with_unsupported_details': sum(bool(r['answers'][style]['unsupported']) for r in results), 'asked': len(results)}
               for style in ('memory', 'passages', 'app')}
    Path(output).write_text(json.dumps({'model': MODEL, 'summary': summary, 'results': results}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main(*sys.argv[1:3])
