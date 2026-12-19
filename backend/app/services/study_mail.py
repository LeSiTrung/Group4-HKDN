"""Opt-in SMTP notifications for newly catalogued books."""

import hashlib
import os
import re
import smtplib
import sqlite3
import ssl
import time
from email.message import EmailMessage

from ..database.shared import Conflict
from .catalog import normalize_catalog
from .knowledge import today


def configured():
    return all(
        os.getenv(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")
    )


def send(address, subject, text):
    if not re.fullmatch(r"[\w.+%-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", address, re.ASCII):
        raise ValueError("Unsupported address")
    letter = EmailMessage()
    letter["Subject"] = subject
    letter["From"] = os.environ["SMTP_FROM"]
    letter["To"] = address
    letter.set_content(text)
    with smtplib.SMTP_SSL(
        os.environ["SMTP_HOST"],
        int(os.getenv("SMTP_PORT", "465")),
        timeout=10,
        context=ssl.create_default_context(),
    ) as smtp:
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(letter, to_addrs=[address])


def digest(code, salt=""):
    payload = f"{salt}:{code}" if salt else code
    return hashlib.sha256(payload.encode()).hexdigest()


def deliver(connect):
    if not configured():
        return
    now = int(time.time())
    day = today().isoformat()
    with connect() as db:
        ids = [
            row[0]
            for row in db.execute(
                """SELECT m.user_id FROM study_mail m
            JOIN users u ON u.id=m.user_id AND u.active=TRUE WHERE enabled=TRUE AND sent_day<>?
            AND next_check<=? ORDER BY next_check LIMIT 100""",
                (day, now),
            )
        ]
    for uid in ids:
        try:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                lock = " FOR UPDATE OF m SKIP LOCKED" if getattr(db, "postgres", False) else ""
                row = db.execute(
                    """SELECT u.email,m.cursor FROM study_mail m JOIN users u ON u.id=m.user_id
                    WHERE user_id=? AND enabled=TRUE AND sent_day<>? AND next_check<=? AND u.active=TRUE""" + lock,
                    (uid, day, now),
                ).fetchone()
                if not row:
                    continue
                ceiling = db.execute(
                    "SELECT coalesce(max(id),0) FROM books WHERE published=TRUE"
                ).fetchone()[0]
                titles = {}
                if getattr(db, "postgres", False):
                    contains = "strpos(fold_catalog(title),?)>0"
                else:
                    db.create_function("fold_title", 1, normalize_catalog)
                    contains = "instr(fold_title(title),?)>0"
                for topic, start in db.execute(
                    "SELECT topic,last_book FROM followed_topics WHERE user_id=?", (uid,)
                ):
                    term = normalize_catalog(topic)
                    if term:
                        for bid, title in db.execute(
                            f"""SELECT id,title FROM books WHERE published=TRUE AND id>?
                            AND {contains} ORDER BY id DESC LIMIT 3""",
                            (max(start, row["cursor"]), term),
                        ):
                            titles[bid] = title[:200]
                db.execute(
                    "UPDATE study_mail SET next_check=? WHERE user_id=?", (now + 3600, uid)
                )
                if not titles:
                    db.execute(
                        "UPDATE study_mail SET cursor=? WHERE user_id=?", (ceiling, uid)
                    )
                    continue
            try:
                send(
                    row["email"],
                    "Tài liệu mới theo chủ đề bạn theo dõi",
                    "\n".join("- " + t for t in titles.values())
                    + "\n\nXem và tắt bản tin tại https://junndung.tech/#study",
                )
            except (OSError, ValueError, smtplib.SMTPException):
                continue
            with connect() as db:
                db.execute(
                    "UPDATE study_mail SET sent_day=?,cursor=? WHERE user_id=? AND enabled=TRUE AND next_check=?",
                    (day, ceiling, uid, now + 3600),
                )
        except (sqlite3.Error, Conflict, OSError):
            continue
