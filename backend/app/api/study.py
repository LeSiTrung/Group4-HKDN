from typing import Annotated
from fastapi import APIRouter, HTTPException, Path, Request
from pydantic import BaseModel, Field
from ..services.knowledge import today
from .auth import CurrentUser, ensure_current_account

router = APIRouter(tags=["study"])


class TopicChoice(BaseModel):
    topic: str = Field(min_length=2, max_length=80)
    follow: bool


@router.put("/topics")
def follow_topic(body: TopicChoice, request: Request, user: CurrentUser):
    title = " ".join(body.topic.split())
    if len(title) < 2:
        raise HTTPException(422, "Hãy nhập chủ đề dài ít nhất hai ký tự.")
    with request.app.state.db() as db:
        db.execute("BEGIN IMMEDIATE")
        ensure_current_account(db, user)
        uid = user["id"]
        if body.follow:
            if (
                db.execute(
                    "SELECT count(*) FROM followed_topics WHERE user_id=?", (uid,)
                ).fetchone()[0]
                >= 10
            ):
                raise HTTPException(422, "Bạn đã theo dõi 10 chủ đề.")
            db.execute(
                "INSERT OR IGNORE INTO followed_topics SELECT ?,?,coalesce(max(id),0),? FROM books",
                (uid, title, today().isoformat()),
            )
        else:
            db.execute(
                "DELETE FROM followed_topics WHERE user_id=? AND topic=?", (uid, title)
            )
    return {"ok": True}


@router.get("/study-updates")
def study_updates(request: Request, user: CurrentUser):
    from ..services.catalog import normalize_catalog
    from datetime import timedelta

    day = today()
    with request.app.state.db() as db:
        ensure_current_account(db, user)
        topics = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM followed_topics WHERE user_id=?", (user["id"],)
            )
        ]
        news = []
        db.create_function("study_text", 1, normalize_catalog, deterministic=True)
        for row in topics:
            term = normalize_catalog(row["topic"])
            if not term:
                continue
            for item in db.execute(
                """SELECT title FROM books WHERE id>? AND published=1
                     AND instr(study_text(title),?) ORDER BY id DESC LIMIT 3""",
                (row["last_book"], term),
            ):
                news.append({"topic": row["topic"], "title": item["title"]})
            for item in db.execute(
                """SELECT title FROM knowledge WHERE published=1 AND checked_at>=?
                    AND (valid_from IS NULL OR valid_from<=?) AND (valid_until IS NULL OR valid_until>=?)
                    AND instr(study_text(title),?) ORDER BY checked_at DESC LIMIT 3""",
                (row["followed_on"], day.isoformat(), day.isoformat(), term),
            ):
                news.append(
                    {"topic": row["topic"], "title": item["title"], "knowledge": True}
                )
        schedules = [
            dict(r)
            for r in db.execute(
                """SELECT branch,weekday,valid_from,valid_until,note FROM schedules
                    WHERE closed=1 AND valid_until>=? AND valid_from<=? ORDER BY valid_from LIMIT 10""",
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
                   JOIN catalog_stock c ON c.book_id=b.id WHERE s.user_id=? AND b.published=1 AND b.kind='books'""",
                    (user["id"],),
                )
            ]
            available = [
                book["title"]
                for book in attach_circulation(db, tracked, request.app.state.settings)
                if book["circulation"]["available"] > 0
            ]
        return {
            "topics": [t["topic"] for t in topics],
            "news": news,
            "schedules": schedules,
            "available": available,
        }


class ShelfEntry(BaseModel):
    collection: str = Field(min_length=1, max_length=60)
    note: str = Field(default="", max_length=1000)


def shelf_rows(db, uid):
    return [
        dict(r)
        for r in db.execute(
            """SELECT b.id,b.title,b.author,b.year,b.kind,b.source_url,s.collection,s.note
           FROM study_shelf s JOIN books b ON b.id=s.book_id
           WHERE s.user_id=? AND b.published=1 ORDER BY s.rowid DESC""",
            (uid,),
        )
    ]


@router.get("/shelf")
def shelf(request: Request, user: CurrentUser):
    with request.app.state.db() as db:
        ensure_current_account(db, user)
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
            "SELECT 1 FROM books WHERE id=? AND published=1", (book_id,)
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
            """INSERT INTO study_shelf VALUES(?,?,?,?) ON CONFLICT(user_id,book_id)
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
