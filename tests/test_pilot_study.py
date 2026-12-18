import pytest

from scripts.pilot_study import COLUMNS, evaluate, sus_score


def test_scores_and_consent():
    assert sus_score([5, 1] * 5) == 100
    assert sus_score([1, 5] * 5) == 0
    assert sus_score([3] * 10) == 50
    with pytest.raises(ValueError):
        sus_score([6] * 10)
    assert "Chưa có" in evaluate([{"dong_y": "0"}])
    participant = dict.fromkeys(COLUMNS, "1")
    participant.update(
        ma="P001", thu_tu="BA", giay_danh_muc="100", giay_tro_ly="45", de_danh_muc="X"
    )
    assert "55.0 s" in evaluate([participant])
    with pytest.raises(ValueError):
        evaluate([participant, participant])
    with pytest.raises(ValueError):
        evaluate([dict(participant, giay_tro_ly="nan")])


@pytest.mark.parametrize(
    "field,value", [("giay_tro_ly", "181"), ("thu_lai", "-1"), ("de_danh_muc", "Z")]
)
def test_protocol(field, value):
    row = dict.fromkeys(COLUMNS, "1")
    row.update(ma="P002", thu_tu="AB", de_danh_muc="Y")
    with pytest.raises(ValueError):
        evaluate([dict(row, **{field: value})])


def test_legacy_and_new_forms(tmp_path):
    import csv

    from scripts.pilot_study import LEGACY, read_forms

    paths = []
    for n, fields in enumerate((LEGACY, COLUMNS)):
        paths.append(tmp_path / f"{n}.csv")
        with paths[-1].open("w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            row = dict.fromkeys(fields, "1")
            row.update(ma=f"P00{n}", thu_tu="AB")
            if n:
                row.update(de_danh_muc="Y", thu_lai="2")
            writer.writerow(row)
    report = evaluate(read_forms(paths))
    assert (
        "AY–BX 1" in report and "lại đã ghi 2" in report and "lượt thử lại 1" in report
    )
    with pytest.raises(ValueError):
        evaluate(read_forms(paths * 2))
