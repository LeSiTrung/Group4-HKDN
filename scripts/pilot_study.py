"""Anonymous paired pilot. No network access and no direct identifiers."""

import argparse
import csv
import math
import re
from pathlib import Path
from statistics import mean, median

TASKS = ("danh_muc", "tro_ly")
LEGACY = (
    ["ma", "dong_y", "thu_tu"]
    + [
        f"{key}_{task}"
        for task in TASKS
        for key in ("giay", "dat", "dung_nguon", "sai_quy_dinh")
    ]
    + [f"SUS{i}" for i in range(1, 11)]
)
COLUMNS = LEGACY + ["de_danh_muc", "thu_lai"]


def sus_score(values):
    if len(values) != 10 or any(v not in range(1, 6) for v in values):
        raise ValueError("Cần đủ 10 giá trị từ 1 đến 5")
    return 2.5 * sum(v - 1 if i % 2 == 0 else 5 - v for i, v in enumerate(values))


def evaluate(rows):
    people = set()
    scores = []
    results = {task: [] for task in TASKS}
    order = {"AB": 0, "BA": 0}
    assignments = {"AX–BY": 0, "AY–BX": 0, "BX–AY": 0, "BY–AX": 0}
    retries = unknown = excluded = 0
    for line, row in enumerate(rows, 2):
        if not any(row.values()):
            continue
        if row.get("dong_y") != "1":
            excluded += 1
            continue
        try:
            code = row["ma"]
            if (
                not re.fullmatch("P[0-9]{3}", code)
                or code in people
                or row["thu_tu"] not in order
            ):
                raise ValueError
            people.add(code)
            order[row["thu_tu"]] += 1
            if None in row:
                raise ValueError
            if "de_danh_muc" in row or "thu_lai" in row:
                task_a = row["de_danh_muc"]
                task_b = {"X": "Y", "Y": "X"}[task_a]
                if not re.fullmatch(r"[0-9]+", row["thu_lai"]):
                    raise ValueError
                retries += int(row["thu_lai"])
                pair = [f"A{task_a}", f"B{task_b}"]
                if row["thu_tu"] == "BA":
                    pair.reverse()
                assignments["–".join(pair)] += 1
            else:
                unknown += 1
            for task in TASKS:
                sec = float(row["giay_" + task])
                flags = [
                    int(row[k + "_" + task])
                    for k in ("dat", "dung_nguon", "sai_quy_dinh")
                ]
                if (
                    not math.isfinite(sec)
                    or not 0 < sec <= 180
                    or any(n not in (0, 1) for n in flags)
                ):
                    raise ValueError
                results[task].append([sec, *flags])
            scores.append(sus_score([int(row[f"SUS{i}"]) for i in range(1, 11)]))
        except (ValueError, KeyError, TypeError):
            raise ValueError(
                f"Dòng {line} thiếu, sai định dạng hoặc trùng mã"
            ) from None
    if not people:
        return "Chưa có phiếu hợp lệ đã đồng ý."
    out = [
        f"Số cặp {len(people)} (AB {order['AB']}, BA {order['BA']})",
        f"Loại do thiếu đồng ý {excluded}",
        "Phân đề " + ", ".join(f"{k} {v}" for k, v in assignments.items()),
        f"Lượt thử lại đã ghi {retries} · phiếu cũ thiếu phân đề và lượt thử lại {unknown}",
        f"SUS trung bình {mean(scores):.2f}/100",
    ]
    for task, records in results.items():
        time, success, source, error = zip(*records)
        out.append(
            f"{task} · trung vị {median(time):.1f} s · hoàn thành {mean(success):.1%} · đúng nguồn {mean(source):.1%} · sai quy định {mean(error):.1%}"
        )
    out.append(
        f"Trung vị thời gian tiết kiệm theo cặp {median(a[0] - b[0] for a, b in zip(*results.values(), strict=True)):.1f} s"
    )
    return "\n".join(out)


def read_forms(paths):
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames not in (COLUMNS, LEGACY):
                raise ValueError("Sai cột. Dùng mẫu trống do --template tạo.")
            yield from reader


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--template", action="store_true")
    args = parser.parse_args()
    if args.template:
        if len(args.paths) != 1:
            parser.error("Chỉ chọn một tệp mẫu.")
        with args.paths[0].open("x", encoding="utf-8-sig", newline="") as f:
            csv.writer(f).writerow(COLUMNS)
    else:
        try:
            print(evaluate(read_forms(args.paths)))
        except (ValueError, OSError, csv.Error) as exc:
            parser.error(str(exc))
