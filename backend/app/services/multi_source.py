"""Rank current FAQ rows and check each part before presenting joint answers."""

import re
from collections import Counter

from .faq_bm25 import bm25
from .rag_service import normalize, tokens


# Each rule needs both a service and an action. Resolve the matching published
# question at request time: IDs and row order vary across catalog imports.
_SERVICE_GUIDES = (
    ('library_rules', 'doc sach tai cho', 'doc xong|xem sach|doc sach', 'len gia|len ke|de sach|cat sach|tra lai ke'),
    ('digital_library', 'toan van', 'dspace|thu vien so|tai lieu so', 'chi (?:thay|hien|xem duoc) (?:phan )?(?:mo ta|tom tat)|khong (?:xem|doc) duoc noi dung'),
    ('digital_library', 'bo suu tap', 'dspace|thu vien so', 'theo (?:tung )?(?:khoa|don vi|chu de)|nhom chu de'),
    ('opac', 'ban roi', 'xep gia|day ke|ma ke|vi tri sach', 'con (?:ban|quyen|cuon)|chua ai muon|kiem tra truoc'),
    ('publishing', 'xuat ban', 'giao trinh|bai giang|ky yeu', 'xin phep in|xin giay phep|nghiem thu'),
    ('opac', 'khong co ket qua', 'opac|opca', '0 ket qua|khong ra ket qua|khong tim thay ket qua'),
    ('support', 'lien he thu vien', 'thu vien|lic', 'cong ho tro|dia chi (?:e ?mail|thu dien tu)'),
    ('policy', 'muon sach trong bao lau', 'muon sach|muon ve nha', 'giu(?: toi da)? (?:bn|bnhieu|bao nhieu|may) ngay'),
)

# Compound requests that often have no punctuation separating the two tasks.
_SERVICE_PAIRS = (
    ('phong doc', 'dem ve|mang sach ve|muon ve nha|muon tai quay',
     ('reading_room', 'su dung phong doc'), ('borrowing_guide', 'muon tai lieu tai quay')),
    ('buoi huong dan|lop huong dan|tap huan', 'stinet|proquest|giant ebook|huong dan tung co so du lieu',
     ('orientation', 'lop huong dan'), ('resources', 'su dung tung co so du lieu')),
    ('proquest', 've nha|o nha|ngoai truong|tu xa',
     ('resources', 'mang cua truong'), ('resources', 'su dung tung co so du lieu')),
    ('mang do an|banh|tra sua|thuc an', 'sut gay|thieu trang|mat trang|viet bay|sach bi rach',
     ('library_rules', 'mang do an'), ('library_rules', 'rach truoc khi muon')),
    ('dang cam|dang giu|dang muon', 'gia han|keo dai han',
     ('opac', 'dang muon'), ('renewal', 'toi muon gia han')),
    # A format question about a particular book belongs to the catalog.
    (r'(?:loc|chon)(?: \w+){0,3} (?:sach in|ban giay|sach giay)', 'ban mem|tai lieu so|ebook|pdf online',
     ('opac', 'sach truyen thong'), ('resources', 'tai lieu so va tai ebook')),
    ('phong may|may tinh', 'liet phim|hu chuot|hong chuot|rut day|may bi hong',
     ('computers', 'may tinh'), ('library_rules', 'may tinh thu vien')),
    ('phong (?:rieng |hoc )?(?:cho )?nhom|phong thao luan', 'dong phuc|trang phuc',
     ('support', 'phong hoc nhom'), ('policy', 'dong phuc')),
    ('khoa luan|luan van', 'voer|hoc lieu mo|tai nguyen mo',
     ('resources', 'thu vien so uth'), ('resources', 'hoc lieu mo')),
    ('trinh giay to|trinh the|the gi', 'tap huan|lop huong dan',
     ('library_rules', 'vao thu vien'), ('orientation', 'lop huong dan')),
)


def service_guides(q, get_rows, *, catalog_query=False):
    """Resolve explicit service paraphrases, declining ambiguous or missing sources."""
    def mentions(pattern):
        return re.search(r'\b(?:' + pattern + r')\b', q)

    # A question about combining search fields can parse as an author lookup.
    if (mentions('opac') and mentions('tac gia|nhan de') and mentions('and') and mentions('or')
            and mentions('cach tim|tim the nao|tim nang cao|tim kiem nang cao|ket qua thay doi')):
        return _resolve_guides([('opac', 'theo tac gia'), ('opac', 'tim kiem nang cao')], get_rows())
    if catalog_query:
        return []
    targets = [(category, topic) for category, topic, service, action in _SERVICE_GUIDES
               if mentions(service) and mentions(action)]
    for first, second, left, right in _SERVICE_PAIRS:
        if mentions(first) and mentions(second):
            targets.extend((left, right))
    if not targets or len(targets) > 2:
        return []
    return _resolve_guides(targets, get_rows())


def _resolve_guides(targets, rows):
    selected = []
    for category, topic in targets:
        candidates = [row for row in rows if row['category'] == category]
        matches = [row for row in candidates if topic in normalize(row['question'])]
        if not matches:
            matches = [row for row in candidates
                       if any(topic in normalize(alias) for alias in row.get('aliases', []))]
        if len(matches) != 1:
            return []
        row = matches[0]
        if row['status'] not in ('verified', 'reviewed_public', 'needs_confirmation') or not row.get('source_url'):
            return []
        if any(other['id'] != row['id'] and normalize(other['question']) == normalize(row['question'])
               for other in rows):
            return []
        selected.append(row)
    return selected


def parts(query):
    split = re.split(
        r"[?;!\n]+|\s+(?:và nếu|đồng thời cho (?:em|tôi) hỏi|ngoài ra)\s+",
        query,
        flags=re.IGNORECASE,
    )
    return [s.strip() for s in split if tokens(s)] or [query]


def related_guide(query, rows, anchors):
    """Find a unique reviewed next step for a matching troubleshooting FAQ."""
    text = normalize(query)
    rules = (
        (
            "opac",
            "khong co ket qua",
            r"khong (?:co|ra|tim thay)|(?:ra|ket qua) (?:so )?0|0 ket qua",
            "tac gia hoac nhan de",
        ),
        (
            "support",
            "quen mat khau",
            r"lien he|ben nao|ho tro|email|nho ai|hoi ai",
            "lien he thu vien",
        ),
        (
            "resources",
            "truy cap",
            r"huong dan|cach (?:xu ly|su dung)|lam sao",
            "huong dan su dung tung co so du lieu",
        ),
    )
    for anchor in anchors:
        for category, issue, intent, detail in rules:
            if (
                anchor["category"] != category
                or issue not in normalize(anchor["question"])
                or not re.search(r"\b(?:" + intent + r")\b", text)
            ):
                continue
            choices = [
                r
                for r in rows
                if r["category"] == category
                and r["id"] != anchor["id"]
                and detail in normalize(r["question"])
            ]
            if len(choices) == 1 and choices[0]["status"] in (
                "reviewed_public",
                "verified",
            ):
                return choices[0]
    return None


def combine(query, rows, ranked, *, use_parts=True, search=None):
    """Weighted reciprocal ranks. Never interpret BM25 scores as confidence."""
    base = [row["id"] for row, _ in ranked]
    units = parts(query) if use_parts else [query]
    votes = Counter()

    def vote(ids, weight):
        for position, key in enumerate(ids[:10], 1):
            votes[key] += weight / (position + 2)

    vote(base, 1)
    if len(normalize(query).split()) >= 8 or len(units) > 1:
        if search is None:
            search = bm25(rows)
        vote(search(query), 2)
        if len(units) > 1:
            for part in units[:4]:
                vote(search(part), 1 / len(units))
    by_id = {row["id"]: row for row in rows}
    ordered = [key for key in sorted(votes, key=lambda key: (-votes[key], key)) if key in by_id]
    if use_parts:
        guide = related_guide(query, rows, [by_id[key] for key in ordered[:2]])
        if guide and guide["id"] not in ordered[:3] and guide["id"] in by_id:
            ordered.insert(2, guide["id"])
    candidates = [by_id[key] for key in ordered[:3]]
    coverage = []
    for unit in units[:4]:
        words = tokens(unit)
        matches = []
        for row in candidates:
            meta = tokens(
                " ".join([row["question"], *row["aliases"], *row["keywords"]])
            )
            overlap = words & (meta | tokens(row["answer"]))
            if (
                len(overlap) >= 2
                and len(overlap) / len(words) >= 0.45
                and len(words & meta) >= 2
            ):
                matches.append((len(overlap) + len(words & meta), row["id"]))
        matches.sort(key=lambda x: -x[0])
        ambiguous = len(matches) > 1 and matches[0][0] == matches[1][0]
        coverage.append(
            {
                "part": unit,
                "id": matches[0][1] if matches and not ambiguous else None,
                "ambiguous": ambiguous,
            }
        )
    return {"ids": ordered[:3], "coverage": coverage, "overflow": len(units) > 4}


def joint_answer(query, rows, ranked):
    units = parts(query)
    if len(units) < 2:
        return None
    if len(units) > 4:
        return []
    check = combine(query, rows, ranked)
    ids = list(dict.fromkeys(item["id"] for item in check["coverage"]))
    if None in ids:
        return []
    chosen = {r["id"]: r for r in rows if r["id"] in ids}
    safe_categories = {
        "search",
        "catalog",
        "opac",
        "resources",
        "digital",
        "reading_room",
        "training",
        "search_guide",
        "catalog_guide",
    }
    for row in chosen.values():
        if (
            row["status"] not in ("reviewed_public", "verified")
            or row["category"] not in safe_categories
        ):
            return []
        if any(
            normalize(r["question"]) == normalize(row["question"])
            and r["answer"].strip() != row["answer"].strip()
            for r in rows
        ):
            return []
    return [chosen[i] for i in ids]
