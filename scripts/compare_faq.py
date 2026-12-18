"""Paired, offline FAQ retrieval experiment. No model or production database required."""

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))
from app.services.faq_bm25 import bm25
from app.services.multi_source import combine
from app.services.rag_service import keyword_search
from app.services.retrieval import retrieve_knowledge

from scripts.evaluate_independent import load_dataset
from scripts.evaluate_retrieval import CASES


def corpus():
    directory = ROOT / "data/faq"
    rows = []
    for path in [
        directory / "library.json",
        *sorted(directory.glob("public-library-*.json")),
    ]:
        for entry in json.loads(path.read_text(encoding="utf8")):
            rows.append({"aliases": [], "keywords": [], **entry, "id": len(rows) + 1})
    return rows


def labels(dataset, rows):
    def match(test):
        ids = [r["id"] for r in rows if test(r)]
        if len(ids) != 1:
            raise ValueError(f"Expected exactly one FAQ match, got {ids}")
        return ids[0]

    dev = [
        (f"dev-{i:02}", query, [match(lambda r, prefix=prefix: r["question"].startswith(prefix))])
        for i, (query, prefix) in enumerate(CASES, 1)
    ]
    frozen, excluded = [], []
    for case in dataset["cases"]:
        refs = case["source_refs"]
        if (
            case["expected_status"] not in ("answerable", "needs_confirmation")
            or not refs
            or any(not ref.startswith("knowledge:") for ref in refs)
        ):
            excluded.append(case["id"])
            continue
        ids = []
        for ref in refs:
            source = dataset["source_evidence"][ref]
            ids.append(
                match(
                    lambda r, source=source: (
                        r["question"] == source["question"]
                        and r["source_url"] == source["source_url"]
                        and r["answer"] == source["answer"]
                    )
                )
            )
        frozen.append((case["id"], case["question"], ids))
    return {"dev": dev, "frozen": frozen}, excluded


def metrics(expected, ranking):
    relevant = set(expected)
    if not relevant:
        raise ValueError("A positive retrieval case needs a source")
    top = list(dict.fromkeys(ranking))[:3]
    ranks = [i for i, item in enumerate(top, 1) if item in relevant]
    return {
        "hit1": int(1 in ranks),
        "mrr3": 1 / ranks[0] if ranks else 0,
        "recall3": len(ranks) / len(relevant),
        "all3": int(len(ranks) == len(relevant)),
        "top3": top,
        "missing": sorted(relevant - set(top)),
    }


def experiment():
    dataset, digest = load_dataset()
    rows = corpus()
    sets, excluded = labels(dataset, rows)
    systems = {
        "keyword": lambda q: [r["id"] for r, _ in keyword_search(q, rows)],
        "bm25": bm25(rows),
        "fusion": lambda q: combine(q,rows,retrieve_knowledge(q,rows)["ranked"],use_parts=False)["ids"],
        "multi": lambda q: combine(q,rows,retrieve_knowledge(q,rows)["ranked"])["ids"],
        "pipeline": lambda q: [
            r["id"] for r, _ in retrieve_knowledge(q, rows)["ranked"]
        ],
    }
    report = {
        "dataset_sha256": digest,
        "excluded": excluded,
        "corpus_sha256": hashlib.sha256(
            json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
        "inventory": {str(r["id"]): r["question"] for r in rows},
        "pending": sum(r["status"] == "needs_confirmation" for r in rows),
        "groups": {},
    }
    for group, cases in sets.items():
        details = [
            {
                "id": cid,
                "query": q,
                "expected": ids,
                "scores": {name: metrics(ids, fn(q)) for name, fn in systems.items()},
            }
            for cid, q, ids in cases
        ]
        summary = {}
        for name in systems:
            summary[name] = {
                key: round(
                    sum(d["scores"][name][key] for d in details) / len(details), 6
                )
                for key in ("hit1", "mrr3", "recall3", "all3")
            }
        report["groups"][group] = {"summary": summary, "cases": details}
    return report


def review_sheet(report, rows, path):
    """Pool top results and expected sources without exposing ranks or the gold label."""
    by_id = {row["id"]: row for row in rows}
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "Mã cặp",
                "Câu hỏi",
                "FAQ",
                "Nội dung",
                "URL",
                "Liên quan (0/1/2)",
                "Ghi chú",
            ]
        )
        for case in report["groups"]["frozen"]["cases"]:
            ids = set(case["expected"])
            for score in case["scores"].values():
                ids.update(score["top3"])
            for i in sorted(ids):
                row = by_id[i]
                fields = [
                    case["id"] + "-" + str(i),
                    case["query"],
                    row["question"],
                    row["answer"],
                    row["source_url"],
                    "",
                    "",
                ]
                writer.writerow(
                    [
                        "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s
                        for s in fields
                    ]
                )


def markdown(report):
    lines = [
        "## So sánh truy xuất FAQ ngoại tuyến",
        "",
        f"{len(report['inventory'])} FAQ. Không dùng vector hoặc LLM. Mỗi dòng dùng cùng tập câu hỏi trong nhóm.",
        f"Trong đó {report['pending']} FAQ còn cần xác nhận. Tìm thấy một mục không có nghĩa là được phép dùng mục đó để khẳng định chính sách.",
        "",
        "| Nhóm | Số câu | Phương pháp | Hit@1 | MRR@3 | Recall@3 | Đủ nguồn @3 |",
        "|---|---:|---|---:|---:|---:|---:|",
    ]
    for group, data in report["groups"].items():
        for name, m in data["summary"].items():
            lines.append(
                f"| {group} | {len(data['cases'])} | {name} | {m['hit1']:.1%} | {m['mrr3']:.3f} | {m['recall3']:.1%} | {m['all3']:.1%} |"
            )
    lines += ["", "### Các ca thiếu nguồn ở ba vị trí đầu của pipeline", ""]
    for data in report["groups"].values():
        for case in data["cases"]:
            missing = case["scores"]["pipeline"]["missing"]
            if missing:
                lines.append(
                    f"- **{case['id']}** — "
                    + " / ".join(report["inventory"][str(i)] for i in missing)
                )
    lines += [
        "",
        (
            "Chỉ đo thứ hạng của FAQ. Bộ frozen do tác nhân AI soạn, chưa được thủ thư thẩm định. "
            "Những ca sách, hỗn hợp, ngoài phạm vi và riêng tư được loại khỏi phép đo này."
        ),
        (
            "Biến thể multi có thêm quy tắc chọn hướng dẫn bổ trợ sau khi đã xem các ca thiếu nguồn. "
            "Kết quả trên tập này chỉ dùng để kiểm tra hồi quy, chưa đo khả năng khái quát."
        ),
        "",
        "SHA-256 bộ câu hỏi đóng băng `" + report["dataset_sha256"] + "`",
        "",
        "SHA-256 ngữ liệu FAQ `" + report["corpus_sha256"] + "`",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "tmp/faq-comparison")
    args = parser.parse_args()
    report = experiment()
    args.output.mkdir(parents=True, exist_ok=True)
    review_sheet(report, corpus(), args.output / "review-template.csv")
    (args.output / "results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    body = markdown(report)
    (args.output / "summary.md").write_text(body, encoding="utf8")
    sys.stdout.buffer.write(body.encode("utf8"))
