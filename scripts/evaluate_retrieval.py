"""Measure FAQ ranking on a fixed development set, independently of answer generation."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.services.retrieval import retrieve_knowledge

# Each label is a unique prefix of the expected canonical FAQ in the public packs.
CASES = [
    ('quen mk opac phai lam sao', 'Quên mật khẩu'),
    ('TV co nhung CSDL dien tu nao', 'Thư viện có những cơ sở dữ liệu'),
    ('sv co can mac dong phuc khi vao tv', 'Sinh viên đến thư viện'),
    ('xin huong dan tra cuu opac', 'Hướng dẫn tra cứu'),
    ('tra cuu theo tac gia hoac nhan de', 'Tìm theo tác giả'),
    ('tìm kiếm nâng cao với AND OR', 'Dùng tìm kiếm nâng cao'),
    ('sach truyen thong tren opac', 'Tìm sách truyền thống'),
    ('xem ky hieu xep gia va ban roi', 'Xem sách còn bản rỗi'),
    ('cach tai ebook va tim tai lieu so', 'Tìm tài liệu số'),
    ('tv co phong hoc nhom khong', 'Có thể đặt phòng học nhóm'),
    ('lop huong dan khai thac csdl cho sv moi', 'Thư viện có lớp hướng dẫn'),
    ('quy dinh su dung phong doc', 'Cần làm gì khi sử dụng'),
    ('sử dụng máy tính và internet tại tv', 'Tôi có thể sử dụng máy tính'),
    ('thu tuc muon tai lieu tai quay', 'Làm thủ tục mượn'),
    ('tìm tài liệu trên thư viên số UTH', 'Tra cứu thư viện số'),
    ('tìm nguồn học liệu mở tiếng Việt', 'Thư viện giới thiệu những nguồn'),
    ('hỗ trợ xuất bản giáo trình', 'Thư viện hỗ trợ xuất bản'),
    ('cách gia han sach', 'Tôi muốn gia hạn'),
    ('quên mât khâu OPAC', 'Quên mật khẩu'),
    ('thư viện UTH ở đâu', 'Thư viện UTH ở đâu'),
]


def check_chat(expected_urls):
    os.environ.update(LLM_PROVIDER='none', ENABLE_VECTORS='false', CRAWL_INTERVAL_HOURS='0',
                      ENABLE_CIRCULATION_OPAC_SYNC='false')
    from _postgres_test import postgres_fixture
    from app.main import create_app
    from evaluate_rag_quality import _seed_public_faq_packs
    from fastapi.testclient import TestClient

    hits = 0
    with tempfile.TemporaryDirectory() as directory, postgres_fixture() as dsn:
        app = create_app(Path(directory), testing=True, postgres_url=dsn)
        with TestClient(app, headers={'X-Requested-With': 'LibraryAssistant'}) as client:
            _seed_public_faq_packs(app)
            for query, url in expected_urls:
                response = client.post('/api/chat', json={'message': query})
                response.raise_for_status()
                reply = response.json()
                if any(source['url'] == url for source in reply['sources']):
                    hits += 1
                else:
                    print('Missing citation:', query, reply.get('status'), url)
    print(f'Chat citations={hits}/{len(expected_urls)}')
    return hits == len(expected_urls)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chat', action='store_true', help='Also check source URLs returned by the local chat API.')
    args = parser.parse_args()
    rows = []
    for path in sorted((ROOT / 'data/faq').glob('*.json')):
        if path.name == 'library.json' or path.name.startswith('public-library-'):
            for row in json.loads(path.read_text(encoding='utf8')):
                rows.append({'id': len(rows), 'aliases': [], 'keywords': [], **row})
    ranks = []
    expected_urls = []
    for query, prefix in CASES:
        match, = [row for row in rows if row['question'].startswith(prefix)]
        expected = match['id']
        expected_urls.append((query, match['source_url']))
        ranked = retrieve_knowledge(query, rows)['ranked']
        rank = next((n for n, (row, _) in enumerate(ranked, 1) if row['id'] == expected), 0)
        ranks.append(rank)
        if rank != 1:
            print(query, rank, ranked[0][0]['question'] if ranked else '-')
    print(f"Top1={ranks.count(1)}/{len(ranks)} Recall@5={sum(0 < r <= 5 for r in ranks)}/{len(ranks)} "
          f"MRR={sum(1 / r for r in ranks if r) / len(ranks):.3f}")
    chat_ok = not args.chat or check_chat(expected_urls)
    if not chat_ok or ranks.count(1) != len(CASES):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
