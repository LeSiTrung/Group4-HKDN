import csv

import pytest

from scripts.review_faq import DEFAULT, compare


def write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        csv.writer(stream).writerows(rows)


def test_blind_ratings(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    with DEFAULT.open(encoding="utf-8-sig", newline="") as stream:
        header, *rows = csv.reader(stream)
    assert len(rows) == 43
    for row in rows:
        row[5] = "1"
        row[6] = "Private note"
    write(a, [header, *rows])
    write(b, [header, *reversed(rows)])
    assert "không xác định" in compare(a, b)
    rows[0][5] = "2"
    write(b, [header, *reversed(rows)])
    report = compare(a, b)
    assert "42/43" in report and rows[0][0] in report and "Private note" not in report
    assert "0.000" in report
    write(a, [header, *rows])
    assert "1.000" in compare(a, b)
    for invalid in (rows[:-1], rows + [rows[0]], rows + [[]]):
        write(b, [header, *invalid])
        with pytest.raises(ValueError):
            compare(a, b)
    for field, value in [(5, ""), (5, "3"), (1, "changed")]:
        invalid = [r.copy() for r in rows]
        invalid[0][field] = value
        write(b, [header, *invalid])
        with pytest.raises(ValueError):
            compare(a, b)
    with pytest.raises(ValueError):
        compare(a, a)
