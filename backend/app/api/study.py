import hashlib
import secrets
import smtplib
import time
from heapq import nlargest
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel, Field

from ..services import study_mail
from ..services.knowledge import today
from .auth import CurrentUser, ensure_current_account, read_database

router = APIRouter(tags=["study"])

FIELDS = {
    "Công nghệ thông tin": ["lập trình", "python", "cơ sở dữ liệu", "mạng máy tính"],
    "Logistics": ["logistics", "chuỗi cung ứng", "kho vận"],
    "Kinh tế vận tải": ["kinh tế vận tải", "quản trị", "vận tải đa phương thức"],
    "Kỹ thuật ô tô": ["ô tô", "động cơ", "cơ khí"],
    "Xây dựng": ["xây dựng", "bê tông", "cầu đường"],
    "Hàng hải": ["hàng hải", "vận tải biển", "tàu thủy"],
}


@router.get("/study-recommendations")
def recommendations(request: Request, user: CurrentUser, field: str):
    from ..services.catalog import normalize_catalog

    if field not in FIELDS:
        raise HTTPException(422, "Hãy chọn ngành trong danh sách.")
    with read_database(request) as db:
        db.execute("BEGIN")
        ensure_current_account(db, user, lock=False)
        interests = [
            r[0]
            for r in db.execute(
                "SELECT topic FROM followed_topics WHERE user_id=?", (user["id"],)
            )
        ]
        terms = [(normalize_catalog(t), t) for t in FIELDS[field]]
        interests = set(map(normalize_catalog, interests)) - {""}
        # Only server-defined phrases enter MATCH. FTS treats underscores as
        # token characters, while normalize_catalog treats them as spaces.
        match = (
            "{title subjects} : (" + " OR ".join(f'"{word}"' for word, _ in terms) + ")"
        )
        ranked = []
        if getattr(db, "postgres", False):
            ts_phrases = [
                " <-> ".join(f"'{token}':AC" for token in phrase.split())
                for phrase, _ in terms
                if phrase.split()
            ]
            from_clause = "FROM books b JOIN book_search bs ON bs.book_id=b.id"
            predicate = "bs.published=TRUE AND bs.search_vector @@ to_tsquery('simple', ?)"
            match = " | ".join(f"({expr})" for expr in ts_phrases)
        else:
            from_clause = "FROM books b"
            predicate = """b.id IN (
                SELECT rowid FROM books_fts WHERE books_fts MATCH ?
                UNION ALL SELECT id FROM books WHERE instr(title,'_') OR instr(subjects,'_')
            )"""
        for row in db.execute(
            f"""SELECT b.id,b.title,b.author,b.year,b.kind,b.subjects {from_clause}
            WHERE {predicate} AND b.published=TRUE AND NOT EXISTS (
                SELECT 1 FROM study_shelf s WHERE s.user_id=? AND s.book_id=b.id
            )""",
            (match, user["id"]),
        ):
            title = " " + normalize_catalog(row["title"]) + " "
            content = title + " " + normalize_catalog(row["subjects"]) + " "
            matches = [label for word, label in terms if " " + word + " " in content]
            if matches:
                topic = any(" " + term + " " in content for term in interests)
                score = (
                    4 * topic
                    + 2 * any(" " + word + " " in title for word, _ in terms)
                    + len(matches)
                )
                ranked.append(
                    (
                        score,
                        row["year"],
                        row["id"],
                        {**dict(row), "reason": matches[0], "topic": topic},
                    )
                )
        return [r[-1] for r in nlargest(6, ranked)]


class TopicChoice(BaseModel):
    topic: str = Field(min_length=2, max_length=80)
    follow: bool


@router.put("/topics")
def follow_topic(body: TopicChoice, request: Request, user: CurrentUser):
    from ..services.catalog import normalize_catalog

    title = " ".join(body.topic.split())
    if len(title) < 2:
        raise HTTPException(422, "Hãy nhập chủ đề dài ít nhất hai ký tự.")
    with request.app.state.db() as db:
        db.execute("BEGIN IMMEDIATE")
        ensure_current_account(db, user)
        uid = user["id"]
        if body.follow:
            normalized = normalize_catalog(title)
            if not normalized:
                raise HTTPException(422, "Chủ đề cần có từ khóa tìm kiếm.")
            if any(
                normalize_catalog(r[0]) == normalized
                for r in db.execute(
                    "SELECT topic FROM followed_topics WHERE user_id=?", (uid,)
                )
            ):
                return {"ok": True}
            if (
                db.execute(
                    "SELECT count(*) FROM followed_topics WHERE user_id=?", (uid,)
                ).fetchone()[0]
                >= 10
            ):
                raise HTTPException(422, "Bạn đã theo dõi 10 chủ đề.")
            db.execute(
                "INSERT INTO followed_topics SELECT ?,?,coalesce(max(id),0),? FROM books WHERE TRUE ON CONFLICT(user_id,topic) DO NOTHING",
                (uid, title, today().isoformat()),
            )
        else:
            db.execute(
                "DELETE FROM followed_topics WHERE user_id=? AND topic=?", (uid, title)
            )
    return {"ok": True}


def _topic_news(db, topics, day, normalize):
    """Read two bounded feeds per group; never share a reader's news across requests."""
    if not getattr(db, "postgres", False):
        # SQLite is in-process: executing small indexed reads is cheaper than preparing
        # the compound query in this backend. Keep its original per-topic recipe.
        db.create_function("study_text", 1, normalize, deterministic=True)
        news = []
        for row in topics:
            term = normalize(row["topic"])
            if not term:
                continue
            for item in db.execute(
                """SELECT title FROM books WHERE id>? AND published=TRUE
                     AND instr(study_text(title),?)>0 ORDER BY id DESC LIMIT 3""",
                (row["last_book"], term),
            ):
                news.append({"topic": row["topic"], "title": item["title"]})
            for item in db.execute(
                """SELECT title FROM knowledge WHERE published=TRUE AND checked_at>=?
                    AND (valid_from IS NULL OR valid_from<=?) AND (valid_until IS NULL OR valid_until>=?)
                    AND instr(study_text(title),?)>0 ORDER BY checked_at DESC LIMIT 3""",
                (row["followed_on"], day, day, term),
            ):
                news.append({"topic": row["topic"], "title": item["title"], "knowledge": True})
        return news

    contains = "strpos(fold_catalog(title),?)>0"
    terms = [(topic, normalized) for topic in topics if (normalized := normalize(topic["topic"]))]
    news = []
    # The normal account limit is ten. Bound the SQL shape even for legacy imports.
    for start in range(0, len(terms), 10):
        group = terms[start:start + 10]
        books, guides, book_params, guide_params = [], [], [], []
        for index, (row, term) in enumerate(group):
            # Only internally enumerated integers enter SQL. All reader input is bound.
            books.append(f"""SELECT {index} AS topic_ix, title, row_number() OVER () AS feed_position FROM (
                SELECT title FROM books WHERE id>? AND published=TRUE
                AND {contains} ORDER BY id DESC LIMIT 3) AS hits""")
            book_params.extend((row["last_book"], term))
            guides.append(f"""SELECT {index} AS topic_ix, title, row_number() OVER () AS feed_position FROM (
                SELECT title FROM knowledge WHERE published=TRUE AND checked_at>=?
                AND (valid_from IS NULL OR valid_from<=?) AND (valid_until IS NULL OR valid_until>=?)
                AND {contains} ORDER BY checked_at DESC LIMIT 3) AS hits""")
            guide_params.extend((row["followed_on"], day, day, term))
        # Preserve each underlying SELECT's order, including equal checked_at values.
        order = " ORDER BY topic_ix, feed_position"
        book_rows = db.execute(" UNION ALL ".join(books) + order, tuple(book_params))
        guide_rows = db.execute(" UNION ALL ".join(guides) + order, tuple(guide_params))
        by_topic = [[] for _ in group]
        for cursor, guide in ((book_rows, False), (guide_rows, True)):
            for item in cursor:
                index = item["topic_ix"]
                entry = {"topic": group[index][0]["topic"], "title": item["title"]}
                if guide:
                    entry["knowledge"] = True
                by_topic[index].append(entry)
        for entries in by_topic:
            news.extend(entries)
    return news


@router.get("/study-updates")
def study_updates(request: Request, user: CurrentUser):
    from datetime import timedelta

    from ..services.catalog import normalize_catalog

    day = today()
    with read_database(request) as db:
        db.execute("BEGIN")
        ensure_current_account(db, user, lock=False)
        topics = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM followed_topics WHERE user_id=?", (user["id"],)
            )
        ]
        news = _topic_news(db, topics, day.isoformat(), normalize_catalog)
        schedules = [
            dict(r)
            for r in db.execute(
                """SELECT branch,weekday,valid_from,valid_until,note FROM schedules
                    WHERE closed=TRUE AND valid_until>=? AND valid_from<=? ORDER BY valid_from LIMIT 10""",
                (day.isoformat(), (day + timedelta(days=7)).isoformat()),
            )
        ]
        available = []
        if request.app.state.settings.circulation:
            from ..services.circulation import attach_circulation

            tracked = [
                dict(r)
                for r in db.execute(
                    """SELECT b.id,b.title,b.kind,b.source_url FROM study_shelf s JOIN books b ON s.book_id=b.id
                   JOIN catalog_stock c ON c.book_id=b.id WHERE s.user_id=? AND b.published=TRUE AND b.kind='books'""",
                    (user["id"],),
                )
            ]
            available = [
                book["title"]
                for book in attach_circulation(db, tracked, request.app.state.settings)
                if book["circulation"]["available"] > 0
            ]
        return {
            "mail_ready": study_mail.configured(),
            "fields": list(FIELDS),
            "mail_enabled": bool(
                db.execute(
                    "SELECT 1 FROM study_mail WHERE user_id=? AND enabled=TRUE",
                    (user["id"],),
                ).fetchone()
            ),
            "topics": [t["topic"] for t in topics],
            "news": news,
            "schedules": schedules,
            "available": available,
        }


class MailChoice(BaseModel):
    action: Literal["request", "confirm", "disable"]
    code: str = Field(default="", max_length=6)


@router.put("/study-mail")
def mail_choice(body: MailChoice, request: Request, user: CurrentUser):
    uid = user["id"]
    now = int(time.time())
    email_key = "study_mail_cooldown:" + hashlib.sha256(user["email"].strip().lower().encode("utf-8")).hexdigest()[:32]
    with request.app.state.db() as db:
        db.execute("BEGIN IMMEDIATE")
        ensure_current_account(db, user)
        if body.action == "disable":
            db.execute(
                "UPDATE study_mail SET enabled=FALSE,challenge=NULL WHERE user_id=?", (uid,)
            )
            return {"enabled": False}
        if not study_mail.configured():
            raise HTTPException(503, "Chưa cấu hình email.")
        row = db.execute("SELECT * FROM study_mail WHERE user_id=?", (uid,)).fetchone()
        if body.action == "confirm":
            if (
                not row
                or not row["challenge"]
                or now - row["issued"] >= 600
                or row["attempts"] >= 5
            ):
                raise HTTPException(422, "Hãy yêu cầu mã mới.")
            salt = f"{uid}:{row['issued']}"
            if secrets.compare_digest(row["challenge"], study_mail.digest(body.code, salt)):
                db.execute(
                    """UPDATE study_mail SET enabled=TRUE,challenge=NULL,cursor=(SELECT coalesce(max(id),0) FROM books)
                    WHERE user_id=?""",
                    (uid,),
                )
                return {"enabled": True}
            db.execute(
                "UPDATE study_mail SET attempts=attempts+1 WHERE user_id=?", (uid,)
            )
        else:
            cooldown_row = db.execute("SELECT value FROM meta WHERE key=?", (email_key,)).fetchone()
            last_sent = int(cooldown_row[0]) if cooldown_row and str(cooldown_row[0]).isdigit() else 0
            if (row and (row["enabled"] or now - row["issued"] < 120)) or (now - last_sent < 120):
                raise HTTPException(
                    429, "Đã bật bản tin hoặc vừa gửi mã. Hãy chờ hai phút."
                )
            code = f"{secrets.randbelow(1000000):06d}"
            salt = f"{uid}:{now}"
            db.execute(
                """INSERT INTO study_mail(user_id,challenge,issued) VALUES(?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET challenge=excluded.challenge,issued=excluded.issued,attempts=0""",
                (uid, study_mail.digest(code, salt), now),
            )
            db.execute(
                "INSERT INTO meta(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (email_key, str(now)),
            )
            # Prune stale cooldown keys older than 1 hour so meta stays bounded.
            db.execute(
                "DELETE FROM meta WHERE key LIKE 'study_mail_cooldown:%' AND CAST(value AS INTEGER) < ?",
                (now - 3600,),
            )
    if body.action == "confirm":
        raise HTTPException(422, "Mã chưa đúng.")
    try:
        study_mail.send(
            user["email"],
            "Xác nhận bản tin thư viện",
            f"Mã xác nhận của bạn là {code}. Mã có hiệu lực 10 phút. Bỏ qua nếu bạn không yêu cầu.",
        )
    except (OSError, ValueError, smtplib.SMTPException):
        raise HTTPException(503, "Không gửi được mã. Hãy thử lại sau hai phút.")
    return {"enabled": False}


class ShelfEntry(BaseModel):
    collection: str = Field(min_length=1, max_length=60)
    note: str = Field(default="", max_length=1000)


def shelf_rows(db, uid):
    order = "issued_order" if getattr(db, "postgres", False) else "rowid"
    return [
        dict(r)
        for r in db.execute(
            f"""SELECT b.id,b.title,b.author,b.year,b.kind,b.source_url,s.collection,s.note
           FROM study_shelf s JOIN books b ON b.id=s.book_id
           WHERE s.user_id=? AND b.published=TRUE ORDER BY s.{order} DESC""",
            (uid,),
        )
    ]


@router.get("/shelf")
def shelf(request: Request, user: CurrentUser):
    with read_database(request) as db:
        db.execute("BEGIN")
        ensure_current_account(db, user, lock=False)
        return shelf_rows(db, user["id"])


@router.put("/shelf/{book_id}")
def save_entry(
    book_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    body: ShelfEntry,
    request: Request,
    user: CurrentUser,
):
    with request.app.state.db() as db:
        db.execute("BEGIN IMMEDIATE")
        ensure_current_account(db, user)
        uid = user["id"]
        if not body.collection.strip():
            raise HTTPException(422, "Hãy nhập tên bộ sưu tập.")
        if not db.execute(
            "SELECT 1 FROM books WHERE id=? AND published=TRUE", (book_id,)
        ).fetchone():
            raise HTTPException(404, "Tài liệu không còn công khai.")
        if (
            db.execute(
                "SELECT count(*) FROM study_shelf WHERE user_id=? AND book_id<>?",
                (uid, book_id),
            ).fetchone()[0]
            >= 200
        ):
            raise HTTPException(422, "Tủ sách đã đủ 200 mục.")
        db.execute(
            """INSERT INTO study_shelf(user_id,book_id,collection,note) VALUES(?,?,?,?) ON CONFLICT(user_id,book_id)
                      DO UPDATE SET collection=excluded.collection,note=excluded.note""",
            (uid, book_id, body.collection.strip(), body.note.strip()),
        )
        return shelf_rows(db, uid)


@router.delete("/shelf/{book_id}")
def remove_entry(
    book_id: Annotated[int, Path(gt=0, le=9223372036854775807)],
    request: Request,
    user: CurrentUser,
):
    with request.app.state.db() as db:
        db.execute("BEGIN IMMEDIATE")
        ensure_current_account(db, user)
        db.execute(
            "DELETE FROM study_shelf WHERE user_id=? AND book_id=?",
            (user["id"], book_id),
        )
        return shelf_rows(db, user["id"])
