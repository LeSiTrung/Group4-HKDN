"""Compare independent ratings against the original blinded FAQ pool, offline."""

import argparse
import csv
from pathlib import Path

DEFAULT = (
    Path(__file__).resolve().parents[1]
    / "docs/validation/faq-2026-12-15/review-template.csv"
)
if not DEFAULT.exists():
    DEFAULT = Path(__file__).with_name("review-template.csv")


def load(path, reference=None):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, [])
        if len(header) != 7 or (reference and header != reference[0]):
            raise ValueError("Sai tiêu đề phiếu chấm")
        rows = {}
        for index, row in enumerate(reader, 2):
            if len(row) != 7 or not row[0] or row[0] in rows:
                raise ValueError(f"Dòng {index} sai cấu trúc hoặc trùng mã")
            if reference:
                original = reference[1].get(row[0])
                if not original or row[:5] != original[:5]:
                    raise ValueError(f"Dòng {index} khác nội dung phiếu gốc")
                if row[5].strip() not in ("0", "1", "2"):
                    raise ValueError(f"Dòng {index} cần điểm 0, 1 hoặc 2")
            rows[row[0]] = row
        if not rows or (reference and rows.keys() != reference[1].keys()):
            raise ValueError("Thiếu cặp cần chấm")
        return header, rows


def compare(first, second, template=DEFAULT):
    if first.samefile(second):
        raise ValueError("Cần hai tệp chấm riêng")
    ref = load(template)
    a, b = (load(path, ref)[1] for path in (first, second))
    matrix = [[0] * 3 for _ in range(3)]
    conflicts = []
    for key in ref[1]:
        i, j = int(a[key][5]), int(b[key][5])
        matrix[i][j] += 1
        if i != j:
            conflicts.append(f"{key} ({i}/{j})")
    n = len(a)
    same = n - len(conflicts)
    expected = sum(sum(row) * sum(col) for row, col in zip(matrix, zip(*matrix)))
    kappa = (
        f"{(same * n - expected) / (n * n - expected):.3f}"
        if expected != n * n
        else "không xác định"
    )
    return "\n".join(
        [
            f"Đồng thuận trước thảo luận {same}/{n} ({same / n:.1%})",
            f"Kappa Cohen không trọng số {kappa}",
            "Hàng A, cột B theo thứ tự 0, 1, 2",
            *(" ".join(map(str, row)) for row in matrix),
            f"Cần đối chiếu {len(conflicts)} cặp (A/B)",
            *conflicts,
        ]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    parser.add_argument("--template", type=Path, default=DEFAULT)
    args = parser.parse_args()
    try:
        print(compare(args.first, args.second, args.template))
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))
