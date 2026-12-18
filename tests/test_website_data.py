from datetime import timedelta

from app.api.admin import faq_review, resource_snapshot
from app.services.advanced_search import unique_topic_match
from app.services.dialog_memory import Profile, Summary, resolve
from app.services.knowledge import today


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


def test_review_counts_only_published_and_preserves_accents():
    rows = [
        {'id': idx, 'question': q, 'source_url': url, 'checked_at': str(today()-timedelta(days=366)), 'valid_until': end}
        for idx, q, url, end in [(1, ' Hỏi   đáp ', 'url', None), (2, 'hỏi đáp', '', '2020-01-01'),
                                 (3, 'Hoi dap', 'url', None)]
    ]

    class Store:
        def execute(self, sql):
            assert 'published=1' in sql
            return rows

    review = faq_review(Store())
    assert review['duplicate'] == review['missing_source'] == review['expired'] == 1
    assert review['stale'] == 2
    assert review['examples'][1]['duplicate_of'] == 1


def test_server_memory_and_cpu_counters(tmp_path):
    sample = resource_snapshot(tmp_path)
    assert 0 <= sample['cpu_percent'] <= 100
    assert 0 <= sample['ram_available'] <= sample['ram_total']
