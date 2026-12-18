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
