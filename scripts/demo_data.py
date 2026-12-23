"""Fill the website with sample readers, loans and conversations for a demonstration.

Every row belongs to an account in ACCOUNTS. They look like any other reader on screen, so this list is what
tells them apart: leave them out of any count of real use. Running it again puts those accounts back to the
first state and leaves everything else in the database alone. Replies in the sample
conversations come from the real assistant; only their dates are moved back.

On the presenter's computer, scripts/defense.py calls seed_local(). On the public site, run this file inside
the app container with the password on standard input. Only readers stay there: the librarian who hands the
books over exists for the length of the run, and no copy count of the library is changed.

    python scripts/demo_data.py --public < password.txt
    python scripts/demo_data.py --public --remove
"""

import argparse
import logging
import os
import secrets
import sys
import time
import warnings
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
HOST = "http://127.0.0.1:8000"

# The address sits on the project's own domain, so a reset code can never reach a stranger.
ACCOUNTS = {
    "an": ("minhan@junndung.tech", "Nguyễn Minh An", "reader"),
    "binh": ("quocbinh@junndung.tech", "Trần Quốc Bình", "reader"),
    "chi": ("thaochi@junndung.tech", "Lê Thảo Chi", "reader"),
    "librarian": ("thuha@junndung.tech", "Phạm Thu Hà", "librarian"),
    "admin": ("hoangnam@junndung.tech", "Võ Hoàng Nam", "admin"),
}
TASKS = (
    ("Hỏi LIC mức phí trễ hạn đang áp dụng", 2),
    ("Cập nhật giờ phục vụ dịp Tết", 5),
)
# Copies confirmed at the desk, so the site shows a count instead of "Có thể mượn".
STOCK = {
    "Giáo trình lập trình python": 3,
    "Quản lý dự án xây dựng bằng MS PROJECT": 2,
    "Giáo trình sức bền vật liệu": 1,
}
# (reader, days before today, hour, questions). A question can carry the reader's rating of the reply.
# Replies that name today's date stay out of the earlier days.
CONVERSATIONS = (
    ("chi", 6, 9, ("Mượn sách trên web này như thế nào?", "Mượn được tối đa mấy cuốn?")),
    ("binh", 6, 15, ("Tìm giáo trình sức bền vật liệu", "Cuốn số 1 còn không?")),
    ("an", 5, 10, (("Gợi ý giáo trình logistics", 1), "Tóm tắt cuốn số 1", "Trích dẫn cuốn số 1")),
    ("binh", 4, 8, ("Có được mang laptop vào phòng đọc không?", "Trả sách trễ thì sao?")),
    ("chi", 4, 14, (("Thư viện có máy in không?", -1, "Mình cần biết giá in để chuẩn bị tiền."), "Có phòng học nhóm không?")),
    ("an", 3, 11, ("Luận văn về logistics", ("Mượn luận văn về nhà được không?", 1))),
    ("binh", 3, 16, ("Quá hạn 12 ngày thì đóng bao nhiêu tiền?", "Đóng phạt ở đâu?")),
    ("chi", 2, 9, ("Mật khẩu wifi thư viện là gì?", "Tìm sách ôn TOEIC")),
    ("an", 2, 13, (("Sách kinh tế vi mô còn không?", 1), "Gia hạn được mấy lần?")),
    ("binh", 1, 10, ("Làm mất sách thì đền thế nào?", "Địa chỉ thư viện cơ sở 3 ở đâu?")),
    ("an", 1, 15, (("Trả sách ở cơ sở khác được không?", 1), "Tìm sách quản lý dự án xây dựng")),
    ("an", 0, 8, ("Hôm nay thư viện mở đến mấy giờ?",)),
)
SHELF = (
    ("Giáo trình lập trình python", "Học kỳ 1", "Làm bài tập chương 3 trước thứ Sáu"),
    ("Giáo trình phân tích họat động kinh doanh cho doanh nghiệp vận tải và Logistics", "Đồ án logistics", "Dùng cho chương 2"),
    ("Quản lý dự án xây dựng bằng MS PROJECT", "Đồ án logistics", ""),
)
HEADERS = {"X-Requested-With": "LibraryAssistant"}


def password(path):
    """Keep one password per computer, outside Git, so the presenter can read it before the talk."""
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("Mật khẩu: "):
                return line.removeprefix("Mật khẩu: ").strip()
    return f"uth-demo-{secrets.randbelow(900000) + 100000}"


PURPOSE = {
    "an": "bạn đọc, có phiếu chờ nhận, sách sắp đến hạn và lịch sử mượn",
    "binh": "bạn đọc, nợ 12.000 đồng và có một cuốn quá hạn",
    "chi": "bạn đọc, vừa để lỡ hạn đến lấy sách",
    "librarian": "thủ thư, giao và nhận sách",
    "admin": "quản trị viên",
}


def write_accounts(path, secret, url, created):
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = "\n".join(f"- {name} ({PURPOSE[key]}): {email}" for key, (email, name, _) in ACCOUNTS.items())
    slips = f"Phiếu chờ nhận: #{created['pickup']}\nPhiếu quá hạn: #{created['overdue']}"
    path.write_text(f"Tài khoản mẫu tại {url}\n\n{rows}\n\nMật khẩu: {secret}\n{slips}\n", encoding="utf-8")


def _uncounted(db):
    """Copy counts that exist only because a sample reader borrowed the book. Staff counts leave an audit row."""
    emails = [email for email, _, _ in ACCOUNTS.values()]
    owned = f"SELECT id FROM users WHERE email IN ({','.join('?' * len(emails))})"
    return [row[0] for row in db.execute(
        f"SELECT s.book_id FROM catalog_stock s WHERE s.book_id IN (SELECT book_id FROM catalog_loans WHERE user_id IN ({owned})) "
        f"AND NOT EXISTS (SELECT 1 FROM catalog_loans l WHERE l.book_id=s.book_id AND l.user_id NOT IN ({owned})) "
        "AND NOT EXISTS (SELECT 1 FROM audit a WHERE a.action='circulation.stock.update' AND a.target LIKE 'book:' || s.book_id || ':copies:%')",
        (*emails, *emails))]


def clear(db):
    """Remove only the sample accounts. Their loans, conversations and shelves go with them."""
    leftover = _uncounted(db)
    for email, name, _ in ACCOUNTS.values():
        row = db.execute("SELECT id,name FROM users WHERE email=?", (email,)).fetchone()
        if row is None:
            continue
        if row[1] != name:
            raise SystemExit(f"{email} thuộc về người khác. Chưa xóa gì, hãy đổi địa chỉ trong ACCOUNTS.")
        if email == ACCOUNTS["librarian"][0]:
            for title, _ in TASKS:
                db.execute("DELETE FROM staff_tasks WHERE title=? AND owner=?", (title, row[0]))
        db.execute("DELETE FROM audit WHERE actor_id=?", (row[0],))
        db.execute("DELETE FROM users WHERE id=?", (row[0],))
    for book in leftover:
        db.execute("DELETE FROM catalog_stock WHERE book_id=?", (book,))


def seed_local(dsn, secret, folder=None):
    """Reset the demo accounts of the demonstration kept in this database."""
    from app.main import create_app

    # The starter prints the accounts next, so the request log stays out of the way.
    logging.disable(logging.INFO)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            from fastapi.testclient import TestClient

            app = create_app(folder, testing=True, postgres_url=dsn)
            with TestClient(app, headers=HEADERS):
                return seed_demo(app.state.db, lambda: TestClient(app, headers=HEADERS), app.state.settings, secret)
    finally:
        logging.disable(logging.NOTSET)


def seed_demo(connect, open_client, settings, secret, *, public=False):
    """Reset the demo accounts and return what was created."""
    from app.api.auth import password_hash
    from app.services.knowledge import today

    day, term = today(), settings.circulation_loan_days
    kept = {key: account for key, account in ACCOUNTS.items() if account[2] == "reader" or not public}
    desk_secret = secrets.token_urlsafe(24) if public else secret
    hashed, desk_hashed = password_hash.hash(secret), password_hash.hash(desk_secret)
    with connect() as db:
        clear(db)
        for key, (email, name, role) in ({**kept, "librarian": ACCOUNTS["librarian"]}).items():
            db.execute("INSERT INTO users(email,name,password_hash,role) VALUES (?,?,?,?)",
                       (email, name, desk_hashed if key == "librarian" else hashed, role))
    clients = {}
    try:
        for key in {**kept, "librarian": None}:
            clients[key] = open_client()
            _send(clients[key], "post", "/api/auth/login",
                  {"email": ACCOUNTS[key][0], "password": desk_secret if key == "librarian" else secret})
        desk = clients["librarian"]

        def book(title):
            with connect() as db:
                row = db.execute(
                    "SELECT id FROM books WHERE title=? AND kind='books' AND published=TRUE ORDER BY year DESC, id LIMIT 1", (title,)).fetchone()
                row = row or db.execute(
                    "SELECT id FROM books WHERE kind='books' AND published=TRUE AND description LIKE '%Sách truyền thống%' "
                    "AND id NOT IN (SELECT book_id FROM catalog_loans) ORDER BY id LIMIT 1").fetchone()
            if row is None:
                raise SystemExit("Danh mục trống. Hãy chạy với tệp catalog-demo.jsonl.gz.")
            return row[0]

        def update(loan, **values):
            with connect() as db:
                db.execute(f"UPDATE catalog_loans SET {','.join(f'{name}=?' for name in values)} WHERE id=?", (*values.values(), loan))

        def reserve(reader, title):
            return _send(clients[reader], "post", f"/api/circulation/books/{book(title)}/reserve")["loan"]["id"]

        def step(loan, action):
            return _send(desk, "post", f"/api/admin/circulation/loans/{loan}/{action}")

        def settle(loan, outcome, note):
            _send(desk, "post", f"/api/admin/circulation/loans/{loan}/fee", {"outcome": outcome, "note": note})

        def lend(reader, title, days_ago):
            """Reserve and hand over a book as if it happened some days ago."""
            loan = reserve(reader, title)
            step(loan, "checkout")
            taken = day - timedelta(days=days_ago)
            update(loan, reserved_at=_stamp(taken - timedelta(days=1), 9), checked_out_at=_stamp(taken, 10),
                   due_date=(taken + timedelta(days=term)).isoformat())
            return loan

        def give_back(loan, days_ago=0):
            """Return a book. The late fee comes from the same code as at the desk; then both dates move back together."""
            step(loan, "return")
            if days_ago:
                with connect() as db:
                    row = db.execute("SELECT due_date,checked_out_at,reserved_at FROM catalog_loans WHERE id=?", (loan,)).fetchone()
                back = timedelta(days=days_ago)
                update(loan, returned_at=_stamp(day - back, 15), due_date=(datetime.fromisoformat(row[0]).date() - back).isoformat(),
                       checked_out_at=_stamp(_day(row[1]) - back, 10), reserved_at=_stamp(_day(row[2]) - back, 9))

        for title, copies in {} if public else STOCK.items():
            _send(desk, "put", f"/api/admin/circulation/books/{book(title)}/stock", {"total_copies": copies})

        # An borrows normally: one to collect, one due soon, one renewed, and a clean history.
        history = [lend("an", "Kế toán quản trị", 10), lend("an", "An toàn hàng hải", term + 3)]
        give_back(history[0], 20)
        give_back(history[1], 6)
        settle(history[1], "paid", "Thu tiền mặt tại quầy")
        cancelled = reserve("an", "Kinh tế vi mô")
        _send(clients["an"], "post", f"/api/circulation/loans/{cancelled}/cancel")
        lend("an", "Giáo trình phân tích họat động kinh doanh cho doanh nghiệp vận tải và Logistics", term - 2)
        renewed = lend("an", "Cơ học kết cấu . Tập 2", 9)
        _send(clients["an"], "post", f"/api/circulation/loans/{renewed}/renew")
        pickup = reserve("an", "Quản lý dự án xây dựng bằng MS PROJECT")
        # Bình is late: 12.000 đồng waits to be paid and one book is still out.
        late = [lend("binh", title, term) for title in
                ("Sổ tay đảm bảo an toàn hàng hải khu vực ven biển Việt Nam", "Kiến thức cơ bản và câu hỏi trắc nghiệm trong quản lý dự án đầu tư xây dựng",
                 "Giáo trình sức bền vật liệu")]
        for loan, days in zip(late, (4, 12, 5), strict=True):
            taken = day - timedelta(days=days + term)
            update(loan, due_date=(day - timedelta(days=days)).isoformat(), checked_out_at=_stamp(taken, 10),
                   reserved_at=_stamp(taken - timedelta(days=1), 9))
        give_back(late[0], 9)
        settle(late[0], "waived", "Bạn đọc nằm viện, có giấy xác nhận")
        give_back(late[1])
        # Chi did not come within the hold, so the site cancels the slip by itself.
        missed = reserve("chi", "Hướng dẫn thực hành và giải bài tập cơ học kết cấu")
        update(missed, reserved_at=_stamp(day - timedelta(days=5), 9), hold_until=(day - timedelta(days=2)).isoformat())

        for title, collection, note in SHELF:
            _send(clients["an"], "put", f"/api/shelf/{book(title)}", {"collection": collection, "note": note})
        _send(clients["an"], "put", "/api/topics", {"topic": "logistics", "follow": True})
        with connect() as db:
            newest = db.execute("SELECT id FROM books WHERE published=TRUE AND title LIKE '%ogistics%' ORDER BY id DESC LIMIT 1 OFFSET 3").fetchone()
            if newest:
                db.execute("UPDATE followed_topics SET last_book=?,followed_on=? WHERE topic='logistics' AND user_id=(SELECT id FROM users WHERE email=?)",
                           (newest[0], (day - timedelta(days=7)).isoformat(), ACCOUNTS["an"][0]))
        messages = _talk(connect, clients, day)
        with connect() as db:
            librarian = db.execute("SELECT id FROM users WHERE email=?", (ACCOUNTS["librarian"][0],)).fetchone()[0]
        for title, days in () if public else TASKS:
            _send(desk, "post", "/api/admin/tasks", {"title": title, "owner": librarian, "deadline": (day + timedelta(days=days)).isoformat()})
        for client in clients.values():
            _send(client, "post", "/api/auth/logout")
    finally:
        if public:
            with connect() as db:
                # A first loan writes down the default copy count. Nobody counted these shelves, so take it back.
                for book in _uncounted(db):
                    db.execute("DELETE FROM catalog_stock WHERE book_id=?", (book,))
                db.execute("DELETE FROM users WHERE email=?", (ACCOUNTS["librarian"][0],))
    return {"pickup": pickup, "overdue": late[2], "unpaid": late[1], "messages": messages}


def _talk(connect, clients, day):
    """Ask the sample questions for real, then spread them over the past week."""
    asked = 0
    for reader, days_ago, hour, questions in CONVERSATIONS:
        conversation, moment = None, datetime.fromisoformat(_stamp(day - timedelta(days=days_ago), hour))
        # Before 08:00 on the day of the talk, "today" still has to lie in the past.
        moment = min(moment, datetime.now(UTC) - timedelta(minutes=10))
        for item in questions:
            text, rating, comment = (*item, "", "")[:3] if isinstance(item, tuple) else (item, 0, "")
            reply = _send(clients[reader], "post", "/api/chat", {"message": text, "conversation_id": conversation})
            conversation = reply["conversation_id"]
            if rating:
                _send(clients[reader], "post", "/api/feedback", {"message_id": reply["message_id"], "rating": rating, "comment": comment})
            asked += 1
        with connect() as db:
            rows = [row[0] for row in db.execute("SELECT id FROM messages WHERE conversation_id=? ORDER BY id", (conversation,))]
            for number, row_id in enumerate(rows):
                db.execute("UPDATE messages SET created_at=? WHERE id=?", (_iso(moment + timedelta(seconds=45 * number)), row_id))
            db.execute("UPDATE conversations SET created_at=?,updated_at=? WHERE id=?",
                       (_iso(moment), _iso(moment + timedelta(seconds=45 * len(rows))), conversation))
    return asked


def _send(client, method, path, body=None):
    for _ in range(4):
        response = getattr(client, method)(path, json=body)
        if response.status_code != 429:
            break
        time.sleep(min(int(response.headers.get("Retry-After") or 20), 60))
    if response.status_code >= 400:
        raise SystemExit(f"Không tạo được dữ liệu mẫu: {path} trả về {response.status_code} {response.text[:300]}")
    return response.json() if response.content else {}


def _iso(moment):
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp(day, hour):
    """UTC text for an hour of the day in Ho Chi Minh City, which is seven hours ahead."""
    return _iso(datetime(day.year, day.month, day.day, hour, 12, tzinfo=UTC) - timedelta(hours=7))


def _day(stamp):
    moment = stamp if isinstance(stamp, datetime) else datetime.fromisoformat(stamp)
    return (moment.astimezone(UTC) + timedelta(hours=7)).date()


def _others(db):
    """What belongs to everybody else. The run must leave these numbers as they were."""
    emails = [email for email, _, _ in ACCOUNTS.values()]
    owned = f"SELECT id FROM users WHERE email IN ({','.join('?' * len(emails))})"
    return {
        "users": db.execute(f"SELECT count(*) FROM users WHERE id NOT IN ({owned})", emails).fetchone()[0],
        "loans": db.execute(f"SELECT count(*) FROM catalog_loans WHERE user_id NOT IN ({owned})", emails).fetchone()[0],
        "conversations": db.execute(f"SELECT count(*) FROM conversations WHERE user_id NOT IN ({owned})", emails).fetchone()[0],
        "stock": db.execute("SELECT count(*) FROM catalog_stock").fetchone()[0] - len(_uncounted(db)),
        "books": db.execute("SELECT count(*) FROM books").fetchone()[0],
    }


def site_client(origin, **options):
    """Talk to the site inside this container."""
    import httpx

    def keep_session(response):
        # The cookie is marked Secure, so httpx would not send it over plain HTTP. It never leaves the container.
        for cookie in response.cookies.jar:
            client.headers["Cookie"] = f"{cookie.name}={cookie.value}"

    client = httpx.Client(base_url=HOST, headers={**HEADERS, "Origin": origin}, timeout=120,
                          event_hooks={"response": [keep_session]}, **options)
    return client


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--public", action="store_true", required=True, help="Work on the site this container serves")
    parser.add_argument("--remove", action="store_true", help="Remove the demo readers and everything they own")
    parser.add_argument("--origin", default=(os.getenv("ALLOWED_ORIGINS") or HOST).split(",")[0].strip())
    args = parser.parse_args()
    from app.config import Settings
    from app.database.postgres import PostgresStore

    secret = "" if args.remove else sys.stdin.readline().strip()
    if not args.remove and len(secret) < 12:
        parser.error("The password on standard input needs at least 12 characters")
    store = PostgresStore(os.environ["UTH_POSTGRES_URL"], min_size=1, max_size=2)

    try:
        with store.connect() as db:
            before = _others(db)
            if args.remove:
                clear(db)
        if args.remove:
            print("Đã gỡ dữ liệu mẫu.")
        else:
            print(seed_demo(store.connect, lambda: site_client(args.origin), Settings.load(), secret, public=True))
        with store.connect() as db:
            after = _others(db)
        print("Dữ liệu khác:", after)
        if after != before:
            raise SystemExit(f"Số liệu ngoài tài khoản mẫu đã đổi trong lúc chạy: trước {before}")
    finally:
        store.pool.close()


if __name__ == "__main__":
    main()
