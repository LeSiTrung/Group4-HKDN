"""Unit and integration tests for AI/LLM runtime, RAG startup, metadata, abstention, and memory upgrades."""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
import pytest
from app.config import Settings, auto_fastembed_threads, auto_llm_num_thread
from app.main import create_app
from app.services import assistant, embedding_model, llm_service, rag_service
from app.services.catalog import BookInput, save_book
from app.services.knowledge import KnowledgeInput, insert_knowledge, today
from database import Store
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient


class _FakeEmbedding:
    def __init__(self):
        self.documents = []

    def embed(self, documents):
        self.documents.extend(documents)
        return iter(np.array([1.0, 0.0]) for _ in documents)

    def query_embed(self, text):
        return iter([np.array([1.0, 0.0])])


def test_settings_load_ai_tuning_defaults_and_clamping(tmp_path, monkeypatch):
    for key in ('LLM_KEEP_ALIVE', 'LLM_NUM_CTX', 'LLM_NUM_THREAD', 'RAG_FASTEMBED_THREADS', 'LLM_CACHE_TTL'):
        monkeypatch.delenv(key, raising=False)
    defaults = Settings.load(tmp_path, testing=True)
    assert defaults.llm_keep_alive == '30m'
    assert defaults.llm_num_ctx == 3072
    assert defaults.llm_num_thread == 0
    assert defaults.rag_fastembed_threads == 0
    assert defaults.llm_cache_ttl == 120
    assert 2 <= defaults.resolved_llm_num_thread <= 8
    assert 2 <= defaults.resolved_fastembed_threads <= 4

    monkeypatch.setenv('LLM_KEEP_ALIVE', '15m')
    monkeypatch.setenv('LLM_NUM_CTX', '999999')
    monkeypatch.setenv('LLM_NUM_THREAD', '4')
    monkeypatch.setenv('RAG_FASTEMBED_THREADS', '3')
    monkeypatch.setenv('LLM_CACHE_TTL', '0')
    clamped = Settings.load(tmp_path, testing=True)
    assert clamped.llm_keep_alive == '15m'
    assert clamped.llm_num_ctx == 16384
    assert clamped.resolved_llm_num_thread == 4
    assert clamped.resolved_fastembed_threads == 3
    assert clamped.llm_cache_ttl == 0
    assert auto_llm_num_thread(0) >= 2
    assert auto_fastembed_threads(0) >= 2


def test_llm_pooled_client_and_ollama_runtime_options(monkeypatch):
    llm_service.clear_cache()
    llm_service.close_client()
    with llm_service._http_client() as first, llm_service._http_client() as second:
        assert first is second
    llm_service.close_client()

    requests = []
    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={'message': {'content': json.dumps({'answer': '1'})}})

    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('LLM_KEEP_ALIVE', '45m')
    monkeypatch.setenv('LLM_NUM_CTX', '3072')
    monkeypatch.setenv('LLM_NUM_THREAD', '6')
    monkeypatch.setattr(llm_service, 'client', lambda: httpx.Client(transport=httpx.MockTransport(handle)))

    rows = [{'id': 1, 'answer': 'Mở OPAC để tra cứu tài liệu.'}]
    with llm_service.runtime_options(num_predict=128):
        out = llm_service.generate_answer('Tra cứu sách ở đâu?', rows)
    assert out == {'answer': 'Mở OPAC để tra cứu tài liệu.', 'source_ids': [1]}
    body = requests[0]
    assert body['keep_alive'] == '45m'
    assert body['options']['num_ctx'] == 3072
    assert body['options']['num_predict'] == 128
    assert body['options']['num_thread'] == 6
    assert '<verified_library_evidence>' in body['messages'][-1]['content']
    assert '<untrusted_user_query>' in body['messages'][0]['content']


def test_llm_bounded_queue_wait_admits_brief_burst(monkeypatch):
    llm_service.clear_cache()
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('LLM_CACHE_TTL', '0')
    entered = threading.Event()
    release = threading.Event()
    lock = threading.Lock()
    active = 0

    def handle(request):
        nonlocal active
        with lock:
            active += 1
            if active == 2:
                entered.set()
        if active <= 2:
            release.wait(1.0)
        return httpx.Response(200, json={'message': {'content': json.dumps({'answer': '1'})}})

    monkeypatch.setattr(llm_service, 'client', lambda: httpx.Client(transport=httpx.MockTransport(handle)))
    rows = [{'id': 1, 'answer': 'Mở OPAC để tra cứu.'}]

    def release_soon():
        entered.wait(2.0)
        time.sleep(0.1)
        release.set()

    releaser = threading.Thread(target=release_soon)
    releaser.start()
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(llm_service.generate_answer, f'Tra cứu {i}', rows) for i in range(3)]
            results = [f.result(timeout=5) for f in futures]
    finally:
        release.set()
        releaser.join(timeout=2)
    assert all(res and res['source_ids'] == [1] for res in results)


def test_llm_grounded_cache_reuses_identical_prompt_and_respects_ttl_zero(monkeypatch):
    llm_service.clear_cache()
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('LLM_CACHE_TTL', '60')
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(200, json={'message': {'content': json.dumps({'answer': '1'})}})

    monkeypatch.setattr(llm_service, 'client', lambda: httpx.Client(transport=httpx.MockTransport(handle)))
    rows = [{'id': 1, 'answer': 'Mở OPAC để tra cứu.'}]
    first = llm_service.generate_answer('Cách tra cứu OPAC?', rows)
    second = llm_service.generate_answer('Cách tra cứu OPAC?', rows)
    assert first == second == {'answer': 'Mở OPAC để tra cứu.', 'source_ids': [1]}
    assert len(calls) == 1

    monkeypatch.setenv('LLM_CACHE_TTL', '0')
    third = llm_service.generate_answer('Cách tra cứu OPAC?', rows)
    assert third == first and len(calls) == 2


def test_format_borrowing_guide_is_deterministic_without_llm_call(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setattr(llm_service, 'client', lambda: pytest.fail('Deterministic formatter must not call Ollama'))
    guide = 'Xuất trình thẻ bạn đọc. Mang sách đến quầy thủ thư để ghi mượn. Kiểm tra hạn trả trước khi rời quầy.'
    formatted = llm_service.format_borrowing_guide(guide)
    assert 'Xuất trình thẻ bạn đọc.\n\nMang sách đến quầy thủ thư để ghi mượn.' in formatted
    assert ' '.join(guide.split()) == ' '.join(formatted.split())


def test_llm_distinguishes_explicit_abstention_from_transport_failure(tmp_path, monkeypatch):
    llm_service.clear_cache()
    monkeypatch.setenv('LLM_PROVIDER', 'ollama')
    monkeypatch.setenv('LLM_CACHE_TTL', '0')
    rows = [{'id': 1, 'answer': 'Thư viện tổ chức lớp hướng dẫn đầu khóa.'}]

    monkeypatch.setattr(
        llm_service, 'client',
        lambda: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={'message': {'content': '{"answer":""}'}}))),
    )
    abstained = llm_service.generate_answer_with_status('Thư viện có bán cà phê không?', rows)
    assert abstained == {'outcome': 'abstained', 'result': None}

    def fail(request):
        raise httpx.ConnectError('offline', request=request)
    monkeypatch.setattr(llm_service, 'client', lambda: httpx.Client(transport=httpx.MockTransport(fail)))
    failed = llm_service.generate_answer_with_status('Thư viện có bán cà phê không?', rows)
    assert failed == {'outcome': 'unavailable', 'result': None}

    # End-to-end assistant abstains cleanly instead of dumping an unrelated FAQ on weak semantic match.
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        with client.app.state.db() as db:
            db.execute('DELETE FROM knowledge')
            row = insert_knowledge(db, KnowledgeInput(
                title='Lớp định hướng', question='Lớp định hướng đầu khóa',
                answer='Thư viện tổ chức lớp hướng dẫn sử dụng cơ sở dữ liệu cho sinh viên đầu khóa.',
                keywords=['lớp định hướng'], category='orientation',
                source_title='LIC', source_url='https://lic.ut.edu.vn/orientation/',
                checked_at=today(), status='reviewed_public', published=True,
            ))
        client.app.state.settings.testing = False
        monkeypatch.setattr(
            assistant, 'retrieve_knowledge',
            lambda *args, **kwargs: {
                'ranked': [(row, 0.55)],
                'evidence': [{'source_id': row['id'], 'text': row['answer'], 'chunk_id': 'c1'}],
                'method': 'semantic',
                'degraded': False,
            },
        )
        monkeypatch.setattr(
            llm_service, 'client',
            lambda: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={'message': {'content': '{"answer":""}'}}))),
        )
        reply = client.post('/api/chat', json={'message': 'Thư viện có phòng tập gym cho sinh viên không?'}).json()
        assert reply['status'] == 'clarify' and reply['mode'] == 'rag'
        assert reply['sources'] == []
        assert 'sinh viên đầu khóa' not in reply['answer']


def test_vector_persisted_fingerprint_skips_restart_scroll_and_invalidates_cleanly(tmp_path, monkeypatch):
    store = Store(tmp_path)
    rows = [{'id': i, 'question': f'Câu hỏi {i}', 'aliases': [], 'answer': f'Nội dung tài liệu số {i}.'} for i in range(1, 6)]
    settings = Settings.load(tmp_path, testing=True)

    first = rag_service.VectorIndex(settings)
    first.store = store
    first.client = QdrantClient(path=str(tmp_path / 'vectors'))
    first.model = _FakeEmbedding()
    try:
        assert first.rebuild(rows, 'knowledge') == 5
    finally:
        first.close()

    restarted = rag_service.VectorIndex(settings)
    restarted.store = store
    restarted.client = QdrantClient(path=str(tmp_path / 'vectors'))
    restarted.model = _FakeEmbedding()
    try:
        monkeypatch.setattr(restarted.client, 'scroll', lambda *a, **k: pytest.fail('Restart fast path must not scroll'))
        assert restarted.rebuild(rows, 'knowledge') == 5
        assert restarted.status()['namespaces']['knowledge']['ready'] is True
        assert restarted.status()['namespaces']['knowledge']['chunks'] == 10
    finally:
        restarted.close()

    # Invalidation clears persisted sync and triggers normal scroll reconciliation.
    third = rag_service.VectorIndex(settings)
    third.store = store
    third.client = QdrantClient(path=str(tmp_path / 'vectors'))
    third.model = _FakeEmbedding()
    scrolled = []
    real_scroll = third.client.scroll
    def track_scroll(*a, **k):
        scrolled.append(True)
        return real_scroll(*a, **k)
    try:
        third.invalidate()
        monkeypatch.setattr(third.client, 'scroll', track_scroll)
        assert third.rebuild(rows, 'knowledge') == 5
        assert scrolled
    finally:
        third.close()


def test_sentence_aware_chunks_and_compact_book_chunks_and_legacy_pruning(tmp_path):
    sentences = [f'Đây là câu hướng dẫn số {i} về tra cứu tài liệu thư viện UTH.' for i in range(1, 25)]
    long_text = ' '.join(sentences)
    assert len(long_text.encode('utf-8')) > 1400
    chunks = rag_service.sentence_aware_chunks(long_text, max_bytes=384)
    assert all(0 < len(c.encode('utf-8')) <= 384 and c in long_text for c in chunks)
    # Every original sentence remains completely contained inside at least one chunk.
    for sent in sentences:
        assert any(sent in c for c in chunks), f'Lost sentence across boundary: {sent}'

    # Compact book chunks omit standalone author vectors and stay compact.
    doc = {
        'id': 1,
        'question': 'Giáo trình lập trình Python',
        'aliases': ['Trần Đăng Hưng (chủ biên)', 'Python; Lập trình', 'Ngôn ngữ lập trình Python'],
        'answer': 'Sách giới thiệu lập trình Python cơ bản và thực hành.',
    }
    compact = rag_service.compact_book_chunks(doc)
    assert 1 <= len(compact) <= 2
    assert all('Trần Đăng Hưng' not in c for c in compact)
    assert any('Giáo trình lập trình Python' in c and 'Python' in c for c in compact)

    # Legacy pre-v1 collection pruning removes legacy names without touching active v1 collections.
    from qdrant_client.models import Distance, VectorParams
    idx = rag_service.VectorIndex(Settings.load(tmp_path, testing=True))
    idx.client = QdrantClient(path=str(tmp_path / 'vectors'))
    idx.model = _FakeEmbedding()
    try:
        idx.client.create_collection('books_legacy123', vectors_config=VectorParams(size=2, distance=Distance.COSINE))
        idx.rebuild([{'id': 1, 'question': 'Q', 'aliases': [], 'answer': 'A'}], 'knowledge')
        removed = idx.prune_legacy_collections()
        assert removed == ['books_legacy123']
        assert idx.client.collection_exists(idx._collection('knowledge'))
    finally:
        idx.close()


def test_faq_keyword_search_strips_fillers_and_handles_typos():
    rows = [
        {'id': 1, 'question': 'Hướng dẫn tra cứu OPAC', 'aliases': ['Tra cứu sách trên OPAC'], 'keywords': ['opac', 'tra cứu'], 'answer': 'Mở OPAC.'},
        {'id': 2, 'question': 'Quên mật khẩu OPAC thì làm sao?', 'aliases': [], 'keywords': ['quên mật khẩu', 'mật khẩu'], 'answer': 'Liên hệ thư viện.'},
    ]
    polite = rag_service.keyword_search('Dạ cho hỏi em muốn tra cứu OPAC nha ạ', rows)
    assert polite and polite[0][0]['id'] == 1
    typo_opac = rag_service.keyword_search('huong dan tar cuu oapc', rows)
    assert typo_opac and typo_opac[0][0]['id'] == 1
    typo_pwd = rag_service.keyword_search('em quen mat khua opac', rows)
    assert typo_pwd and typo_pwd[0][0]['id'] == 2
    assert rag_service.keyword_search('zzzzunknown qqqqxxx', rows) == []


def test_extracts_verbatim_publisher_and_ddc_from_opac_description(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        with client.app.state.db() as db:
            book = save_book(db, BookInput(
                title='Cẩm nang quản trị kho hàng',
                author='Nguyễn Văn Mẫu',
                year='2022',
                subjects='Quản lý kho; Logistics',
                description=(
                    'Thông tin xuất bản: TP. Hồ Chí Minh : Tổng hợp TP. Hồ Chí Minh , 2022\n'
                    'Dạng tài liệu: Sách truyền thống\n'
                    'Chỉ số Phân loại thập phân Dewey: 658.7  N573M/22'
                ),
                source_url='https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId=5555',
                checked_at=today(),
                published=True,
            ))
        history = [{'role': 'assistant', 'content': 'Kết quả.', 'book_ids': [book['id']]}]
        pub_reply = client.post('/api/chat', json={'message': 'Nhà xuất bản của cuốn đó là gì?', 'history': history}).json()
        assert pub_reply['status'] == 'answered'
        assert 'Tổng hợp TP. Hồ Chí Minh' in pub_reply['answer']

        shelf_reply = client.post('/api/chat', json={'message': 'Cuốn đó ở kệ nào?', 'history': history}).json()
        assert shelf_reply['status'] == 'answered'
        assert '658.7 N573M/22' in shelf_reply['answer']
        assert 'chưa xác nhận vị trí kệ cụ thể' in shelf_reply['answer']

        ddc_reply = client.post('/api/chat', json={'message': 'Chỉ số phân loại DDC của cuốn đó?', 'history': history}).json()
        assert ddc_reply['status'] == 'answered'
        assert '658.7 N573M/22' in ddc_reply['answer']


def test_extended_conversation_memory_survives_beyond_six_messages(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.post('/api/auth/register', json={'name': 'LongMem', 'email': 'longmem@example.test', 'password': 'long-memory-password-123'}).status_code == 201
        with client.app.state.db() as db:
            for idx, title in enumerate(['Python thực hành 1', 'Python thực hành 2'], 1):
                url = f'https://opacthuvien.ut.edu.vn/opac/ODetail.aspx?intItemId={700 + idx}'
                row = save_book(db, BookInput(title=title, author=f'Tác giả {idx}', year=str(2020 + idx), subjects='Python',
                                              source_url=url, checked_at=today(), published=True))
                db.execute('INSERT INTO book_marc VALUES (?,?,?,?,?,?,?)',
                           (row['id'], url, today(), 'c' * 64, 'Python', f'Tóm tắt {idx}.', f'Sinh viên {idx}.'))
        first = client.post('/api/chat', json={'message': 'Tìm sách Python'}).json()
        cid = first['conversation_id']
        for q in ['Cuốn thứ hai do ai viết?', 'Cảm ơn bạn', 'ISBN là gì?', 'Cảm ơn', 'Cảm ơn bạn']:
            r = client.post('/api/chat', json={'message': q, 'conversation_id': cid}).json()
            assert r['status'] == 'answered'
        # After 6+ intervening messages (12 messages total in DB), still remembers book 2!
        later = client.post('/api/chat', json={'message': 'Xuất bản năm nào?', 'conversation_id': cid}).json()
        assert later['status'] == 'answered' and '2022' in later['answer']
        assert [b['title'] for b in later['books']] == ['Python thực hành 2']


def test_recheck_selected_faq_observes_edits_expiry_and_removal(tmp_path):
    from app.services.knowledge import published_rows

    with TestClient(create_app(tmp_path, testing=True)) as client:
        factory = client.app.state.db
        rows = published_rows(factory)
        first, second, third = [row['id'] for row in rows[:3]]
        assert published_rows(factory, ids=[]) == []
        assert published_rows(factory, ids=[second, first, first]) == rows[:2]
        with factory() as db:
            db.execute("UPDATE knowledge SET answer='New answer' WHERE id=?", (first,))
            db.execute("UPDATE knowledge SET published=FALSE WHERE id=?", (second,))
            db.execute("UPDATE knowledge SET valid_until='2000-01-01' WHERE id=?", (third,))
        current = published_rows(factory, ids=[first, second, third])
        assert [(row['id'], row['answer']) for row in current] == [(first, 'New answer')]


def test_single_turn_deduplicates_published_rows_reads(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        with client.app.state.db() as db:
            insert_knowledge(db, KnowledgeInput(
                title='Địa chỉ cơ sở', question='Địa chỉ thư viện các cơ sở',
                answer='• Cơ sở 1: Số 2 Võ Oanh, Bình Thạnh.', category='branch_directory',
                source_title='LIC', source_url='https://lic.ut.edu.vn/branch-directory/',
                checked_at=today(), status='reviewed_public', published=True,
            ))
            insert_knowledge(db, KnowledgeInput(
                title='Phòng học nhóm', question='Phòng học nhóm thư viện',
                answer='Chưa có lịch đặt phòng học nhóm.', category='support',
                source_title='LIC', source_url='https://lic.ut.edu.vn/group-room/',
                checked_at=today(), status='reviewed_public', published=True,
            ))
        reads = []
        original = assistant.published_rows
        def counted(db_factory):
            reads.append(True)
            return original(db_factory)
        monkeypatch.setattr(assistant, 'published_rows', counted)
        reply = client.post('/api/chat', json={'message': 'Cho em địa chỉ thư viện cơ sở 1, giờ mở cửa thứ Bảy và có phòng học nhóm không?'}).json()
        assert reply['status'] == 'needs_confirmation' and 'Võ Oanh' in reply['answer'] and 'phòng học nhóm' in reply['answer']
        assert len(reads) == 1


def test_load_local_model_passes_configured_threads(tmp_path, monkeypatch):
    import fastembed
    directory = tmp_path / 'model'
    directory.mkdir()
    (directory / 'model.onnx').write_bytes(b'w')
    import hashlib
    hashes = {'model.onnx': hashlib.sha256(b'w').hexdigest()}
    captured = {}

    class FakeTextEmbedding:
        @classmethod
        def list_supported_models(cls):
            return [{'model': 'local/test'}]
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(fastembed, 'TextEmbedding', FakeTextEmbedding)
    monkeypatch.setenv('RAG_FASTEMBED_THREADS', '4')
    embedding_model.load_local_model({'name': 'local/test', 'directory': directory, 'hashes': hashes})
    assert captured['threads'] == 4
