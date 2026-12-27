from app.services import advanced_search as search


def test_filters_follow_catalog_edits_and_preserve_order():
    first = {"id": 1, "title": "C++", "subjects": "Tiếng Anh", "author": "Nguyễn An"}
    second = dict(first, id=2)
    rows = [second, first]
    filters = {"language": "en", "author": "nguyen an", "material": "C++"}
    assert search.filter_records(None, rows, filters) == rows
    first["description"] = "Ngôn ngữ: Tiếng Việt"
    second["subjects"] = "Tiếng Việt"
    assert search.filter_records(None, rows, filters) == []
    second["subjects"] = "Tiếng Anh"
    assert search.filter_records(None, rows, filters) == [second]
    second["author"] = "Nguyễn Anh"
    assert search.filter_records(None, rows, filters) == []


def test_subject_search_skips_description_and_tracks_marc(monkeypatch):
    def unexpected(*args):
        raise AssertionError("Subject search must not scan descriptions")

    monkeypatch.setattr(search, "field", unexpected)
    book = {"title": "Book", "marc": {"subjects": "Vận tải biển"}}
    assert search.filter_records(None, [book], {"subject": "van tai"}) == [book]
    book["marc"]["subjects"] = "Kế toán"
    assert search.filter_records(None, [book], {"subject": "van tai"}) == []
    assert search.filter_records(None, iter([book]), {}) == [book]


def test_exact_phrase_skips_normalizing_the_description(monkeypatch):
    from app.services import catalog

    row = {"id": 1, "title": 'Kinh tế', "subjects": '', "author": '', "year": '', "description": 'unused',
               "marc_subjects": '', "marc_summary": '', "source_url": '', "published": True}
    original = catalog._normalized_metadata

    def normalize(text):
        assert 'unused' not in text
        return original(text)

    monkeypatch.setattr(catalog, '_normalized_metadata', normalize)
    monkeypatch.setattr(catalog, '_fts_fetch', lambda *args: [row])
    result = catalog._search_phrase_cached.__wrapped__(None, 1, 'kinh te', 'all', frozenset())
    assert [book['id'] for book in result] == [1]


def test_topic_score_skips_summary_only_for_full_matches(monkeypatch):
    from app.services import topic_request as topic

    seen = []
    held = topic._held

    def capture(record, loose):
        seen.append(record)
        return held(record, loose)

    monkeypatch.setattr(topic, '_held', capture)
    book = {'title': 'Kinh tế', 'description': 'Logistics'}
    assert topic.topic_share('kinh tế', book) == 1
    assert seen == ['Kinh tế']
    assert topic.topic_share('logistics', book) == 1
    assert seen[-1] == 'Kinh tế\nLogistics'


def test_speller_counts_accent_variants_together_at_phrase_threshold():
    from app.services.spelling import Speller

    known = Speller({'trí tuệ nhân': 8, 'tri tue nhan': 7, 'học máy tính': 14})
    assert known.after == {('tri', 'tue'): 'nhan'}
    assert known.before == {('tue', 'nhan'): 'tri'}
