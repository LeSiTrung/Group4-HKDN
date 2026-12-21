import csv
import io
import re
import sqlite3
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Path,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field, model_validator

from ..services.catalog import (
    BookInput,
    find_related_books,
    item,
    normalize_catalog,
    public_book,
    save_book,
)
from ..services.catalog_indexing import indexing_preview
from ..services.circulation import attach_circulation_from_factory
from ..services.document_import import (
    DocumentImportError,
    build_books_template_xlsx,
    export_books_xlsx,
    parse_uploaded_files,
)
from ..services.editorial import book_preview, remember_batch
from ..services.import_queue import preview_owner
from ..services.knowledge import today
from ..services.rag_service import row_fingerprint
from .admin import _csv_safe, audit
from .auth import StaffUser, require_staff, staff_database

router=APIRouter(tags=['curated catalog'])
_ADMIN_FTS_SAFE = re.compile(r'^[\w\s+#.-]+$')


def indexing_row(db,row_id):
    row=db.execute('SELECT * FROM books_discovery WHERE id=?',(row_id,)).fetchone()
    if row is None:
        raise HTTPException(404,'Không tìm thấy biểu ghi.')
    return row


class IndexingApproval(BaseModel):
    revision:str=Field(pattern=r'^[a-f0-9]{64}$')
    fields:list[Literal['subjects','summary']]=Field(min_length=1,max_length=2)

    @model_validator(mode='after')
    def unique_fields(self):
        if len(set(self.fields))!=len(self.fields):
            raise ValueError('Mỗi mục chỉ được chọn một lần.')
        return self


@router.get('/admin/books/{row_id}/indexing')
def preview_indexing(row_id:Annotated[int,Path(gt=0,le=9223372036854775807)],request:Request,user:StaffUser):
    with staff_database(request,user) as db:
        return indexing_preview(indexing_row(db,row_id))


@router.post('/admin/books/{row_id}/indexing')
def approve_indexing(row_id:Annotated[int,Path(gt=0,le=9223372036854775807)],body:IndexingApproval,
                     request:Request,user:StaffUser):
    with staff_database(request,user,write=True) as db:
        row=indexing_row(db,row_id)
        preview=indexing_preview(row)
        if body.revision!=preview['revision']:
            raise HTTPException(409,'Biểu ghi hoặc nguồn đã thay đổi. Hãy mở lại gợi ý để đối chiếu.')
        selected={suggestion['field']:suggestion for suggestion in preview['suggestions']}
        if not set(body.fields)<=selected.keys():
            raise HTTPException(422,'Mục đã chọn không có gợi ý mới. Hãy kiểm tra lại nguồn.')
        values=dict(row)
        if 'subjects' in body.fields:
            values['subjects']='; '.join(filter(None,(values['subjects'].strip(),selected['subjects']['value'])))
        if 'summary' in body.fields:
            summary=selected['summary']
            values['description']='\n\n'.join(filter(None,(values['description'],
                f"Tóm tắt nguồn (đối chiếu {summary['checked_at']}): {summary['value']}")))
        if len(values['subjects'])>1000 or len(values['description'])>8000:
            raise HTTPException(422,'Nội dung sau ghép vượt giới hạn. Hãy biên tập thủ công trước khi lưu.')
        db.execute('UPDATE books SET subjects=?,description=? WHERE id=?',
                   (values['subjects'],values['description'],row_id))
        audit(db,user['id'],'book.indexing.approve',row_id)
        saved=item(db.execute('SELECT * FROM books WHERE id=?',(row_id,)).fetchone())
    request.app.state.vectors.invalidate_books()
    return saved


def _admin_fts_expr(query):
    """Build an FTS5 contiguous phrase-prefix expression for clean admin queries."""
    stripped = query.strip()
    if not stripped or not _ADMIN_FTS_SAFE.fullmatch(stripped) or '_' in stripped:
        return None
    tokens = normalize_catalog(stripped).split()
    if not tokens:
        return None
    parts = [f'"{tok}"' for tok in tokens[:-1]]
    parts.append(f'"{tokens[-1]}"*')
    return '{title author subjects} : ' + ' + '.join(parts)


def _admin_books_filter_sql(db, *, q: str = '', kind: str = 'all', published: str = 'all'):
    q = q.strip()
    clauses = []
    params = []
    if kind != 'all':
        clauses.append('b.kind=?')
        params.append(kind)
    if published != 'all':
        clauses.append('b.published=?')
        params.append(published == 'published')
    from_clause = 'FROM books b'
    if q:
        fts_expr = _admin_fts_expr(q)
        if getattr(db, 'postgres', False):
            folded = normalize_catalog(q)
            if folded:
                from_clause = 'FROM books b JOIN book_search bs ON bs.book_id=b.id'
                escaped = folded.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
                clauses.append("bs.admin_text LIKE ? ESCAPE '\\'")
                params.append(f'%{escaped}%')
            else:
                clauses.append("strpos(lower(b.title || ' ' || b.author || ' ' || b.subjects), ?) > 0")
                params.append(q.lower())
        elif fts_expr:
            from_clause = 'FROM books b JOIN books_fts f ON f.rowid=b.id'
            clauses.append('books_fts MATCH ?')
            params.append(fts_expr)
        else:
            db.create_function('casefold', 1, str.casefold, deterministic=True)
            clauses.append("instr(casefold(b.title||' '||b.author||' '||b.subjects),?)>0")
            params.append(q.casefold())
    where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
    return from_clause, where, params


@router.get('/admin/books')
def list_books(
    request: Request,
    user: StaffUser,
    q: Annotated[str, Query(max_length=500)] = '',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
    kind: Literal['all', 'books', 'digital'] = 'all',
    published: Literal['all', 'published', 'draft'] = 'all',
):
    with staff_database(request, user) as db:
        from_clause, where, params = _admin_books_filter_sql(db, q=q, kind=kind, published=published)

        def _fetch_admin_page(target_page: int):
            offset = (target_page - 1) * page_size
            sql = (
                f"WITH page_rows AS ("
                f"SELECT b.*, COUNT(*) OVER() AS _total_count "
                f"{from_clause}{where} "
                f"ORDER BY b.id DESC LIMIT ? OFFSET ?"
                f") "
                f"SELECT p.*, "
                f"cs.total_copies AS _stock_total_copies, "
                f"COALESCE(("
                f"SELECT COUNT(*) FROM catalog_loans cl "
                f"WHERE cl.book_id = p.id AND cl.status IN ('reserved','checked_out')"
                f"), 0) AS _active_loans "
                f"FROM page_rows p "
                f"LEFT JOIN catalog_stock cs ON cs.book_id = p.id "
                f"ORDER BY p.id DESC"
            )
            return db.execute(sql, (*params, page_size, offset)).fetchall()

        # Guard against huge pages (e.g. page=10**30) overflowing 64-bit OFFSET before clamping.
        if page <= 1_000_000:
            rows = _fetch_admin_page(page)
        else:
            rows = []

        if rows:
            total = int(rows[0]['_total_count'])
        else:
            total = int(db.execute(f'SELECT COUNT(*) {from_clause}{where}', tuple(params)).fetchone()[0])
            page = min(page, max(1, (total + page_size - 1) // page_size))
            if total > 0:
                rows = _fetch_admin_page(page)

        items = []
        for r in rows:
            raw_row = dict(r)
            stock_copies = raw_row.pop('_stock_total_copies', None)
            active_loans = int(raw_row.pop('_active_loans', 0) or 0)
            raw_row.pop('_total_count', None)
            items.append({
                **item(raw_row),
                'revision': row_fingerprint(raw_row),
                **({'stock_total_copies': int(stock_copies)} if stock_copies is not None else {}),
                'active_loans': active_loans,
            })
        return {
            'items': items,
            'total': total,
            'page': page,
            'page_size': page_size,
        }


@router.get('/admin/books/export')
def export_books(
    request: Request,
    user: StaffUser,
    q: Annotated[str, Query(max_length=500)] = '',
    kind: Literal['all', 'books', 'digital'] = 'all',
    published: Literal['all', 'published', 'draft'] = 'all',
    format: Literal['xlsx', 'csv'] = 'xlsx',
):
    with staff_database(request, user) as db:
        from_clause, where, params = _admin_books_filter_sql(db, q=q, kind=kind, published=published)
        rows = db.execute(
            f'SELECT b.* {from_clause}{where} ORDER BY b.id DESC LIMIT 10000',
            tuple(params),
        ).fetchall()
        stock_map = {}
        if rows:
            ids = [r['id'] for r in rows]
            for start in range(0, len(ids), 500):
                chunk = ids[start:start + 500]
                placeholders = ','.join('?' for _ in chunk)
                for s in db.execute(f'SELECT book_id, total_copies FROM catalog_stock WHERE book_id IN ({placeholders})', tuple(chunk)):
                    stock_map[s['book_id']] = int(s['total_copies'])
        payload_rows = [
            {
                **item(r),
                'source_url': r['source_url'],
                **({'stock_total_copies': stock_map[r['id']]} if r['id'] in stock_map else {}),
            }
            for r in rows
        ]
    stamp = today().isoformat()
    if format == 'csv':
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(['ID', 'NhanDe', 'TacGia', 'Nam', 'Loai', 'ChuDe', 'MoTa', 'UrlNguon', 'NgayDoiChieu', 'XuatBan', 'SoBanKho'])
        for r in payload_rows:
            writer.writerow([
                r['id'],
                _csv_safe(r.get('title', '')),
                _csv_safe(r.get('author', '')),
                _csv_safe(r.get('year', '')),
                'digital' if r.get('kind') == 'digital' else 'books',
                _csv_safe(r.get('subjects', '')),
                _csv_safe(r.get('description', '')),
                _csv_safe(r.get('source_url') or r.get('url') or ''),
                _csv_safe(r.get('checked_at', '')),
                'Có' if r.get('published') else 'Không',
                r.get('stock_total_copies', ''),
            ])
        return Response(
            content=('\ufeff' + buf.getvalue()).encode('utf-8'),
            media_type='text/csv; charset=utf-8',
            headers={'Content-Disposition': f'attachment; filename="uth-danh-muc-{stamp}.csv"'},
        )
    content = export_books_xlsx(payload_rows)
    return Response(
        content=content,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename="uth-danh-muc-{stamp}.xlsx"'},
    )


@router.post('/admin/books',status_code=201)
def create_book(body:BookInput,request:Request,user:StaffUser):
    try:
        with staff_database(request,user,write=True) as db:
            row=save_book(db,body)
            audit(db,user['id'],'book.create',row['id'])
    except (sqlite3.IntegrityError, UniqueViolation):
        raise HTTPException(409,'Nguồn biểu ghi đã tồn tại; hãy sửa bản ghi hiện có.')
    request.app.state.vectors.invalidate_books()
    return row


class BookEdit(BookInput):
    revision:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$',exclude=True)


@router.put('/admin/books/{row_id}')
def update_book(row_id:Annotated[int,Path(gt=0,le=9223372036854775807)],body:BookEdit,request:Request,user:StaffUser):
    try:
        with staff_database(request,user,write=True) as db:
            lock = ' FOR UPDATE' if getattr(db, 'postgres', False) else ''
            current=db.execute('SELECT * FROM books WHERE id=?' + lock,(row_id,)).fetchone()
            if not current:
                raise HTTPException(404,'Không tìm thấy biểu ghi.')
            if body.revision is not None and body.revision!=row_fingerprint(dict(current)):
                raise HTTPException(409,'Biểu ghi đã thay đổi. Hãy đóng biểu mẫu, làm mới danh mục và mở lại để đối chiếu.')
            row=save_book(db,body,row_id)
            audit(db,user['id'],'book.update',row_id)
    except (sqlite3.IntegrityError, UniqueViolation):
        raise HTTPException(409,'Nguồn biểu ghi đã thuộc bản ghi khác.')
    request.app.state.vectors.invalidate_books()
    return row


@router.delete('/admin/books/{row_id}')
def delete_book(row_id:Annotated[int,Path(gt=0,le=9223372036854775807)],request:Request,user:StaffUser):
    with staff_database(request,user,write=True) as db:
        if not db.execute('DELETE FROM books WHERE id=?',(row_id,)).rowcount:
            raise HTTPException(404,'Không tìm thấy biểu ghi.')
        audit(db,user['id'],'book.delete',row_id)
    request.app.state.vectors.invalidate_books()
    return {'ok':True}


class ImportBooks(BaseModel):
    items:list[BookInput]=Field(min_length=1,max_length=200)

    @model_validator(mode='after')
    def unique_sources(self):
        if len({b.source_url for b in self.items})!=len(self.items):
            raise ValueError('Tệp nhập có URL biểu ghi trùng lặp.')
        return self


@router.post('/admin/books/import',status_code=201)
def import_books(body:ImportBooks,request:Request,user:StaffUser):
    with staff_database(request,user,write=True) as db:
        before = {}
        for book in body.items:
            existing=db.execute('SELECT * FROM books WHERE source_url=?',(book.source_url,)).fetchone()
            row=save_book(db,book,existing['id'] if existing else None)
            before.setdefault(row['id'], dict(existing) if existing else None)
            audit(db,user['id'],'book.import',row['id'])
        remember_batch(db, 'books', user['id'], before)
    request.app.state.vectors.invalidate_books()
    return {'imported':len(body.items)}


@router.get('/admin/books/template', dependencies=[Depends(require_staff)])
def download_books_template(request: Request, user: StaffUser):
    with staff_database(request, user):
        pass
    content = build_books_template_xlsx()
    return Response(
        content=content,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': 'attachment; filename="mau-danh-muc-tai-lieu.xlsx"'},
    )


@router.post('/admin/books/import/parse', dependencies=[Depends(require_staff)])
def parse_book_files(
    request: Request,
    user: StaffUser,
    files: Annotated[list[UploadFile], File()],
    source_url: Annotated[str, Form()] = '',
    kind: Annotated[str, Form()] = 'books',
    checked_at: Annotated[str, Form()] = '',
    published: Annotated[str, Form()] = 'false',
    column_map: Annotated[str, Form(max_length=1500)] = '',
    enable_ocr: Annotated[str, Form()] = 'true',
    background: Annotated[bool, Form()] = False,
):
    with staff_database(request, user):
        pass
    uploads: list[tuple[str, bytes]] = []
    for upload in files:
        uploads.append((upload.filename or 'upload', upload.file.read()))
    try:
        def parse(files, **kwargs):
            if background:
                return request.app.state.import_queue.submit(preview_owner(user), files, **kwargs)
            preview = parse_uploaded_files(files, **kwargs)
            with staff_database(request, user) as db:
                return book_preview(db, preview)

        return parse(
            uploads,
            target='books',
            defaults={
                'source_url': source_url,
                'kind': kind,
                'checked_at': checked_at,
                'published': published,
                'enable_ocr': enable_ocr,
                'column_map': column_map,
            },
            existing_book_urls=None,
        )
    except DocumentImportError as exc:
        raise HTTPException(422, str(exc)) from None


class ImportBooksBatch(ImportBooks):
    duplicate_mode: Literal['skip', 'update'] = 'skip'
    expected_versions: dict[str, str | None] | None = Field(default=None, max_length=200)


@router.post('/admin/books/import/batch', status_code=201, dependencies=[Depends(require_staff)])
def import_books_batch(body: ImportBooksBatch, request: Request, user: StaffUser):
    if body.duplicate_mode == 'update' and len({b.source_url for b in body.items}) != len(body.items):
        raise HTTPException(422, 'Lô cập nhật có nhiều phiên bản cùng URL. Hãy chọn một bản trước khi lưu.')
    imported = 0
    updated = 0
    skipped = 0
    with staff_database(request, user, write=True) as db:
        before = {}
        for book in body.items:
            lock = ' FOR UPDATE' if getattr(db, 'postgres', False) else ''
            existing = db.execute('SELECT * FROM books WHERE source_url=?' + lock, (book.source_url,)).fetchone()
            if body.duplicate_mode == 'update' and body.expected_versions is not None:
                current = row_fingerprint(dict(existing)) if existing else None
                if book.source_url not in body.expected_versions or body.expected_versions[book.source_url] != current:
                    raise HTTPException(409, 'Danh mục đã thay đổi sau khi xem trước. Hãy phân tích lại tệp trước khi cập nhật.')
            if existing:
                if body.duplicate_mode == 'skip':
                    skipped += 1
                    continue
                before.setdefault(existing['id'], dict(existing))
                save_book(db, book, existing['id'])
                updated += 1
            else:
                row = save_book(db, book, None)
                before[row['id']] = None
                imported += 1
        if imported or updated:
            remember_batch(db, 'books', user['id'], before)
            audit(db, user['id'], 'book.import', f'thêm {imported}, cập nhật {updated}, bỏ qua {skipped}')
    if imported or updated:
        request.app.state.vectors.invalidate_books()
    return {'imported': imported, 'updated': updated, 'skipped': skipped}


class BulkBooksAction(BaseModel):
    ids: list[Annotated[int, Field(strict=True, gt=0, le=9223372036854775807)]] = Field(min_length=1, max_length=200)
    action: Literal['publish', 'unpublish', 'delete']


@router.post('/admin/books/bulk', dependencies=[Depends(require_staff)])
def bulk_books_action(body: BulkBooksAction, request: Request, user: StaffUser):
    unique_ids = list(dict.fromkeys(body.ids))
    placeholders = ','.join('?' for _ in unique_ids)
    with staff_database(request, user, write=True) as db:
        if body.action == 'publish':
            affected = db.execute(
                f'UPDATE books SET published=TRUE WHERE id IN ({placeholders})',
                tuple(unique_ids),
            ).rowcount
        elif body.action == 'unpublish':
            affected = db.execute(
                f'UPDATE books SET published=FALSE WHERE id IN ({placeholders})',
                tuple(unique_ids),
            ).rowcount
        else:
            affected = db.execute(
                f'DELETE FROM books WHERE id IN ({placeholders})',
                tuple(unique_ids),
            ).rowcount
        if affected:
            audit(db, user['id'], f'book.bulk.{body.action}', f'{affected} biểu ghi')
    if affected:
        request.app.state.vectors.invalidate_books()
    return {'ok': True, 'affected': int(affected)}


@router.get('/catalog/{row_id}')
def detail(row_id:Annotated[int,Path(gt=0,le=9223372036854775807)],request:Request):
    row=public_book(request.app.state.db,row_id)
    if not row:
        raise HTTPException(404,'Không tìm thấy biểu ghi đã công bố.')
    related=find_related_books(request.app.state.db,row,limit=3)
    extra = {}
    if getattr(request.app.state.settings, 'circulation', False):
        # Public inventory uses the same compact managed/active reads as catalogue cards.
        extra['circulation'] = attach_circulation_from_factory(
            request.app.state.db, [row], request.app.state.settings
        )[0]['circulation']
    return {**row,**extra,'related':related,'warning':'Thông tin có nguồn và ngày đối chiếu. Hãy kiểm tra tình trạng còn sách tại thư viện trước khi đến.'}
