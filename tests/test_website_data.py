from datetime import timedelta

from app.api.admin import faq_review, resource_snapshot
from app.services.advanced_search import unique_topic_match
from app.services.dialog_memory import Profile, Summary, resolve
from app.services.knowledge import KnowledgeInput, insert_knowledge, today
from database import Store


def test_ambiguous_research_topics_do_not_guess_an_edition():
    text = 'Em cần tài liệu về phát triển hạ tầng và dịch vụ logistics bền vững ở Đắk Lắk. Tóm tắt giúp em.'
    target = {'title': 'Nghiên cứu phát triển cơ sở hạ tầng và dịch vụ logistics tỉnh Đắk Lắk theo hướng bền vững'}
    other = {'title': target['title'].replace('Đắk Lắk', 'Đà Nẵng')}
    assert unique_topic_match(text, [other, target]) == target
    assert unique_topic_match(text, [target, dict(target)]) is None
    assert unique_topic_match(text, [other]) is None


def test_campus_survives_short_followups_but_not_a_topic_change():
    summary = Summary(active='hours', campus='2')
    history = [{'role': 'user', 'content': 'Thứ bảy thì sao?'}]
    question = 'Thư viện ở đó mở cửa lúc mấy giờ?'
    reply, rewritten = resolve(None, question, history, summary, Profile())
    assert reply is None and 'cơ sở 2' in rewritten
    summary.active = 'books'
    reply, _ = resolve(None, question, history, summary, Profile())
    assert reply['status'] == 'clarify'


def test_review_counts_only_published_and_preserves_accents(tmp_path):
    entry = {'title': 'T', 'answer': 'Câu trả lời.', 'category': 'general', 'source_title': 'S', 'checked_at': '2026-01-01', 'status': 'reviewed_public'}
    rows = [(1, ' Hỏi   đáp ', 'url', None, True), (2, 'hỏi đáp', '', '2020-01-01', True), (3, 'Hoi dap', 'url', None, True),
            (4, 'Hỏi đáp', '', None, False)]
    store = Store(tmp_path)
    with store.connect() as db:
        for idx, question, url, end, published in rows:
            row = insert_knowledge(db, KnowledgeInput(**entry, question='Câu hỏi', source_url=f'https://example.org/{idx}'))
            db.execute('UPDATE knowledge SET question=?,source_url=?,checked_at=?,valid_until=?,published=? WHERE id=?',
                       (question, url, str(today()-timedelta(days=366)), end, published, row['id']))
        review = faq_review(db)
    assert review['duplicate'] == review['missing_source'] == review['expired'] == 1
    assert review['stale'] == 2
    assert review['examples'][1]['duplicate_of'] == 1


def test_server_memory_and_cpu_counters(tmp_path):
    sample = resource_snapshot(tmp_path)
    assert 0 <= sample['cpu_percent'] <= 100
    assert 0 <= sample['ram_available'] <= sample['ram_total']
