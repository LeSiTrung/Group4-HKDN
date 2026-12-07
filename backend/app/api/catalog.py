import re
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request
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
from ..services.circulation import (
    build_book_circulation,
    is_book_locally_managed,
    sync_book_opac_snapshot,
)
from ..services.rag_service import row_fingerprint
from .admin import audit
from .auth import AdminUser, admin_database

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
def preview_indexing(row_id:Annotated[int,Path(gt=0,le=9223372036854775807)],request:Request,user:AdminUser):
    with admin_database(request,user) as db:
        return indexing_preview(indexing_row(db,row_id))


@router.post('/admin/books/{row_id}/indexing')
def approve_indexing(row_id:Annotated[int,Path(gt=0,le=9223372036854775807)],body:IndexingApproval,
                     request:Request,user:AdminUser):
    with admin_database(request,user,write=True) as db:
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


@router.get('/admin/books')
def list_books(
    request: Request,
    user: AdminUser,
    q: Annotated[str, Query(max_length=500)] = '',
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
    kind: Literal['all', 'books', 'digital'] = 'all',
    published: Literal['all', 'published', 'draft'] = 'all',
):
    q = q.strip()
    with admin_database(request,user) as db:
        clauses = []
        params = []
        if kind != 'all':
            clauses.append('b.kind=?')
            params.append(kind)
        if published != 'all':
            clauses.append('b.published=?')
            params.append(1 if published == 'published' else 0)
        from_clause = 'FROM books b'
        if q:
            fts_expr = _admin_fts_expr(q)
            if fts_expr:
                from_clause = 'FROM books b JOIN books_fts f ON f.rowid=b.id'
                clauses.append('books_fts MATCH ?')
                params.append(fts_expr)
            else:
                db.create_function('casefold',1,str.casefold,deterministic=True)
                clauses.append("instr(casefold(b.title||' '||b.author||' '||b.subjects),?)>0")
                params.append(q.casefold())
        where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
        total=db.execute(f'SELECT COUNT(*) {from_clause}{where}',tuple(params)).fetchone()[0]
        page=min(page,max(1,(total+page_size-1)//page_size))
        rows=db.execute(
            f'SELECT b.* {from_clause}{where} ORDER BY b.id DESC LIMIT ? OFFSET ?',
            (*params,page_size,(page-1)*page_size),
        )
        return {'items':[{**item(r),'revision':row_fingerprint(dict(r))} for r in rows],'total':total,'page':page,'page_size':page_size}


@router.post('/admin/books',status_code=201)
def create_book(body:BookInput,request:Request,user:AdminUser):
    try:
        with admin_database(request,user,write=True) as db:
            row=save_book(db,body)
            audit(db,user['id'],'book.create',row['id'])
    except sqlite3.IntegrityError:
        raise HTTPException(409,'Nguồn biểu ghi đã tồn tại; hãy sửa bản ghi hiện có.')
    request.app.state.vectors.invalidate_books()
    return row


class BookEdit(BookInput):
    revision:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$',exclude=True)


@router.put('/admin/books/{row_id}')
def update_book(row_id:Annotated[int,Path(gt=0,le=9223372036854775807)],body:BookEdit,request:Request,user:AdminUser):
    try:
        with admin_database(request,user,write=True) as db:
            current=db.execute('SELECT * FROM books WHERE id=?',(row_id,)).fetchone()
            if not current:
                raise HTTPException(404,'Không tìm thấy biểu ghi.')
            if body.revision is not None and body.revision!=row_fingerprint(dict(current)):
                raise HTTPException(409,'Biểu ghi đã thay đổi. Hãy đóng biểu mẫu, làm mới danh mục và mở lại để đối chiếu.')
            row=save_book(db,body,row_id)
            audit(db,user['id'],'book.update',row_id)
    except sqlite3.IntegrityError:
        raise HTTPException(409,'Nguồn biểu ghi đã thuộc bản ghi khác.')
    request.app.state.vectors.invalidate_books()
    return row


@router.delete('/admin/books/{row_id}')
def delete_book(row_id:Annotated[int,Path(gt=0,le=9223372036854775807)],request:Request,user:AdminUser):
    with admin_database(request,user,write=True) as db:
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
def import_books(body:ImportBooks,request:Request,user:AdminUser):
    with admin_database(request,user,write=True) as db:
        for book in body.items:
            existing=db.execute('SELECT id FROM books WHERE source_url=?',(book.source_url,)).fetchone()
            row=save_book(db,book,existing['id'] if existing else None)
            audit(db,user['id'],'book.import',row['id'])
    request.app.state.vectors.invalidate_books()
    return {'imported':len(body.items)}


@router.get('/catalog/{row_id}')
def detail(row_id:Annotated[int,Path(gt=0,le=9223372036854775807)],request:Request):
    row=public_book(request.app.state.db,row_id)
    if not row:
        raise HTTPException(404,'Không tìm thấy biểu ghi đã công bố.')
    related=find_related_books(request.app.state.db,row,limit=3)
    extra = {}
    if getattr(request.app.state.settings, 'circulation', False):
        with request.app.state.db() as db:
            managed = is_book_locally_managed(db, row['id'])
        opac_snapshot = (
            None
            if managed
            else sync_book_opac_snapshot(row, request.app.state.settings, live=True, max_pacing_wait=1.5)
        )
        with request.app.state.db() as db:
            extra['circulation'] = build_book_circulation(
                db, row, request.app.state.settings, opac_snapshot=opac_snapshot
            )
    return {**row,**extra,'related':related,'warning':'Thông tin có nguồn và ngày đối chiếu. Hãy kiểm tra tình trạng còn sách tại thư viện trước khi đến.'}
