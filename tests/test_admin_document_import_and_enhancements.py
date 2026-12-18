"""Tests for multi-format admin document import (DOCX, PDF, XLSX, CSV, JSON),
templates, export, bulk actions, schedule edit/bulk, and security defenses.
"""

from __future__ import annotations

import io
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

import openpyxl
import pytest
from app.main import create_app
from app.services.knowledge import today
from fastapi.testclient import TestClient

PASSWORD = 'Admin-Import-Password-2026!'
HEADERS = {'X-Requested-With': 'LibraryAssistant'}


@pytest.fixture
def admin_client(tmp_path, monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'none')
    monkeypatch.setenv('ENABLE_VECTORS', 'false')
    monkeypatch.setenv('COOKIE_SECURE', 'false')
    with TestClient(create_app(tmp_path, testing=True), headers=HEADERS) as client:
        res = client.post('/api/auth/register', json={
            'email': 'admin@ut.edu.vn',
            'name': 'Thủ thư Quản trị',
            'password': PASSWORD,
        })
        assert res.status_code == 201
        with client.app.state.db() as db:
            db.execute("UPDATE users SET role='admin'")
        yield client


def make_docx(paragraphs: list[tuple[str | None, str]], tables: list[list[list[str]]] | None = None) -> bytes:
    """Create a valid minimal .docx archive with optional heading styles and tables."""
    body_parts: list[str] = []
    for style, text in paragraphs:
        ppr = f'<w:pPr><w:pStyle w:val="{escape(style)}"/></w:pPr>' if style else ''
        body_parts.append(f'<w:p>{ppr}<w:r><w:t>{escape(text)}</w:t></w:r></w:p>')
    for table in tables or []:
        rows_xml = []
        for row in table:
            cells_xml = ''.join(
                f'<w:tc><w:p><w:r><w:t>{escape(cell)}</w:t></w:r></w:p></w:tc>'
                for cell in row
            )
            rows_xml.append(f'<w:tr>{cells_xml}</w:tr>')
        body_parts.append(f'<w:tbl>{"".join(rows_xml)}</w:tbl>')

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{"".join(body_parts)}</w:body>'
        '</w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>'
    )
    buf = io.BytesIO()
    with ZipFile(buf, 'w', ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', content_types)
        zf.writestr('word/document.xml', document_xml)
    return buf.getvalue()


def make_xlsx(sheets: dict[str, list[list[str]]]) -> bytes:
    wb = openpyxl.Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(name)
        ws.title = name
        first = False
        for row in rows:
            ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def make_simple_pdf(pages_lines: list[list[str]]) -> bytes:
    """Build a valid minimal PDF with Helvetica text streams (ASCII safe for pypdf)."""
    objects: list[bytes] = []

    def add_obj(data: bytes) -> int:
        objects.append(data)
        return len(objects)

    catalog_id = add_obj(b'')  # placeholder 1
    pages_id = add_obj(b'')    # placeholder 2
    font_id = add_obj(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>')

    page_ids: list[int] = []
    for lines in pages_lines:
        if lines:
            cmds = ['BT', '/F1 12 Tf', '50 750 Td']
            for idx, line in enumerate(lines):
                safe = line.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
                if idx > 0:
                    cmds.append('0 -18 Td')
                cmds.append(f'({safe}) Tj')
            cmds.append('ET')
            stream_data = '\n'.join(cmds).encode('latin-1')
        else:
            stream_data = b''
        content_id = add_obj(
            f'<< /Length {len(stream_data)} >>\nstream\n'.encode('ascii')
            + stream_data
            + b'\nendstream'
        )
        page_id = add_obj(
            f'<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 612 792] '
            f'/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>'.encode('ascii')
        )
        page_ids.append(page_id)

    kids = ' '.join(f'{pid} 0 R' for pid in page_ids)
    objects[pages_id - 1] = f'<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>'.encode('ascii')
    objects[catalog_id - 1] = f'<< /Type /Catalog /Pages {pages_id} 0 R >>'.encode('ascii')

    out = io.BytesIO()
    out.write(b'%PDF-1.4\n')
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f'{idx} 0 obj\n'.encode('ascii'))
        out.write(obj)
        out.write(b'\nendobj\n')
    xref_pos = out.tell()
    out.write(f'xref\n0 {len(objects) + 1}\n'.encode('ascii'))
    out.write(b'0000000000 65535 f \n')
    for off in offsets[1:]:
        out.write(f'{off:010d} 00000 n \n'.encode('ascii'))
    out.write(
        f'trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n'
        f'startxref\n{xref_pos}\n%%EOF\n'.encode('ascii')
    )
    return out.getvalue()


def test_knowledge_template_roundtrip_and_excel_export(admin_client):
    tpl = admin_client.get('/api/admin/knowledge/template')
    assert tpl.status_code == 200
    assert 'spreadsheetml.sheet' in tpl.headers['content-type']
    assert 'mau-kho-tri-thuc.xlsx' in tpl.headers['content-disposition']

    # Round-trip the downloaded template right back into parse (Guide sheet auto-skipped).
    parsed = admin_client.post(
        '/api/admin/knowledge/import/parse',
        files=[('files', ('mau-kho-tri-thuc.xlsx', tpl.content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'))],
        data={'checked_at': today().isoformat()},
    )
    assert parsed.status_code == 200, parsed.text
    payload = parsed.json()
    assert payload['summary']['total'] == 2
    assert payload['summary']['valid'] == 2
    assert payload['summary']['invalid'] == 0

    # Commit parsed items, then re-commit to verify skip_duplicates works.
    items = [entry['data'] for entry in payload['items']]
    commit = admin_client.post('/api/admin/knowledge/import', json={'items': items, 'skip_duplicates': True})
    assert commit.status_code == 201, commit.text
    assert commit.json()['imported'] == 2
    assert commit.json()['skipped'] == 0

    commit_again = admin_client.post('/api/admin/knowledge/import', json={'items': items, 'skip_duplicates': True})
    assert commit_again.status_code == 201
    assert commit_again.json()['imported'] == 0
    assert commit_again.json()['skipped'] == 2

    # Export Excel and JSON
    exported_xlsx = admin_client.get('/api/admin/knowledge/export')
    assert exported_xlsx.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(exported_xlsx.content))
    assert wb.active.max_row >= 3

    exported_json = admin_client.get('/api/admin/knowledge/export', params={'format': 'json'})
    assert exported_json.status_code == 200
    assert isinstance(exported_json.json(), list)
    assert any('thẻ thư viện' in row['question'].lower() for row in exported_json.json())


def test_knowledge_multi_file_upload_docx_pdf_csv(admin_client):
    docx_qa = make_docx([
        (None, 'Câu hỏi: Làm sao gia hạn thẻ bạn đọc?'),
        (None, 'Trả lời: Mang thẻ sinh viên đến quầy lưu thông cơ sở 1 để gia hạn miễn phí.'),
        (None, 'Câu hỏi: Thư viện có phòng tự học nhóm không?'),
        (None, 'Trả lời: Có phòng thảo luận nhóm tại tầng 2, đăng ký trước tại quầy.'),
    ])
    docx_table = make_docx(
        [],
        tables=[[
            ['Câu hỏi', 'Nội dung trả lời', 'Danh mục'],
            ['Wifi thư viện kết nối thế nào?', 'Dùng mạng UTH-Library với mã số sinh viên.', 'resources'],
        ]],
    )
    pdf_bytes = make_simple_pdf([
        ['1. Quy dinh phong doc', 'Sinh vien giu trat tu trong phong doc va khong mang thuc an.'],
        [],  # Blank/scanned page -> triggers needs_ocr_pages warning
    ])
    csv_bytes = 'Câu hỏi,Câu trả lời,Danh mục\n"Có máy in tài liệu không?","Có dịch vụ in ấn tại sảnh tầng 1.",support\n'.encode('utf-8-sig')

    res = admin_client.post(
        '/api/admin/knowledge/import/parse',
        files=[
            ('files', ('faq.docx', docx_qa, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')),
            ('files', ('bang.docx', docx_table, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')),
            ('files', ('noiquy.pdf', pdf_bytes, 'application/pdf')),
            ('files', ('bo_sung.csv', csv_bytes, 'text/csv')),
        ],
        data={
            'source_url': 'https://lic.ut.edu.vn/upload/noi-quy-2026.pdf',
            'source_title': 'Quy định LIC 2026',
            'category': 'policy',
            'checked_at': today().isoformat(),
            'status': 'reviewed_public',
            'published': 'false',
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert len(data['files']) == 4
    assert data['summary']['total'] == 5
    assert data['summary']['valid'] == 5
    assert any('trang không có lớp văn bản' in w for w in data['warnings'])

    # PDF item automatically gets #page=1 appended to source_url.
    pdf_item = next(item for item in data['items'] if item['source_file'] == 'noiquy.pdf')
    assert pdf_item['data']['source_url'] == 'https://lic.ut.edu.vn/upload/noi-quy-2026.pdf#page=1'
    assert pdf_item['data']['published'] is False
    assert pdf_item['data']['source_title'].endswith(' · Trang 1')
    first_doc = next(item for item in data['items'] if item['source_file'] == 'faq.docx')
    assert 'gia hạn thẻ bạn đọc' in first_doc['data']['source_title']


def test_books_template_roundtrip_docx_pdf_xlsx_and_duplicate_modes(admin_client):
    tpl = admin_client.get('/api/admin/books/template')
    assert tpl.status_code == 200
    assert 'mau-danh-muc-tai-lieu.xlsx' in tpl.headers['content-disposition']

    docx_bib = make_docx([
        (None, '1. Kỹ thuật lập trình C++ hiện đại - Phạm Văn C (2024)'),
        (None, '2. Quản trị chuỗi cung ứng hàng hải - Lê Thị D (2025)'),
    ])
    pdf_book = make_simple_pdf([
        ['Title: Giao trinh Co so du lieu', 'Author: Nguyen Van E', 'Year: 2023', 'Description: Tai lieu giang day CNTT.'],
    ])

    parsed = admin_client.post(
        '/api/admin/books/import/parse',
        files=[
            ('files', ('mau.xlsx', tpl.content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')),
            ('files', ('danh_sach.docx', docx_bib, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')),
            ('files', ('sach_moi.pdf', pdf_book, 'application/pdf')),
        ],
        data={
            'source_url': 'https://opacthuvien.ut.edu.vn/opac/bo-sung-2026',
            'kind': 'books',
            'checked_at': today().isoformat(),
            'published': 'false',
        },
    )
    assert parsed.status_code == 200, parsed.text
    payload = parsed.json()
    assert payload['summary']['total'] == 5
    assert payload['summary']['valid'] == 5
    # Digital kind from Excel Vietnamese column normalized cleanly
    digital_items = [it for it in payload['items'] if it['data']['kind'] == 'digital']
    assert len(digital_items) == 1
    # Unique source URLs auto-derived for records without explicit URLs
    urls = [it['data']['source_url'] for it in payload['items']]
    assert len(set(urls)) == 5

    # Commit batch, then re-commit with skip vs update
    batch_items = [it['data'] for it in payload['items']]
    res1 = admin_client.post('/api/admin/books/import/batch', json={'items': batch_items, 'duplicate_mode': 'skip'})
    assert res1.status_code == 201, res1.text
    assert res1.json() == {'imported': 5, 'updated': 0, 'skipped': 0}

    res2 = admin_client.post('/api/admin/books/import/batch', json={'items': batch_items, 'duplicate_mode': 'skip'})
    assert res2.status_code == 201
    assert res2.json() == {'imported': 0, 'updated': 0, 'skipped': 5}

    batch_items[0]['author'] = 'Nguyễn Văn A (Đã cập nhật)'
    res3 = admin_client.post('/api/admin/books/import/batch', json={'items': [batch_items[0]], 'duplicate_mode': 'update'})
    assert res3.status_code == 201
    assert res3.json() == {'imported': 0, 'updated': 1, 'skipped': 0}


def test_document_import_security_rejects_malicious_and_legacy_files(admin_client):
    # Legacy .xls rejected with helpful guidance
    r_xls = admin_client.post(
        '/api/admin/knowledge/import/parse',
        files=[('files', ('old.xls', b'fake-xls', 'application/vnd.ms-excel'))],
    )
    assert r_xls.status_code == 422
    assert '.xlsx' in r_xls.json()['detail']

    # Spoofed PDF without %PDF- magic header rejected
    r_pdf = admin_client.post(
        '/api/admin/knowledge/import/parse',
        files=[('files', ('fake.pdf', b'<html>not a pdf</html>', 'application/pdf'))],
    )
    assert r_pdf.status_code == 422

    # DOCX with XML DOCTYPE / ENTITY (XXE / Billion Laughs) rejected
    buf = io.BytesIO()
    with ZipFile(buf, 'w', ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', '<Types/>')
        zf.writestr('word/document.xml', '<!DOCTYPE foo [<!ENTITY xxe "boom">]><w:document/>')
    r_xxe = admin_client.post(
        '/api/admin/knowledge/import/parse',
        files=[('files', ('xxe.docx', buf.getvalue(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'))],
    )
    assert r_xxe.status_code == 422
    assert 'không an toàn' in r_xxe.json()['detail']


def test_bulk_actions_schedule_edit_bulk_and_enriched_status(admin_client):
    # 1. Knowledge bulk publish / unpublish / delete
    rows = admin_client.get('/api/admin/knowledge').json()
    target_ids = [rows[0]['id'], rows[1]['id']]
    res_unpub = admin_client.post('/api/admin/knowledge/bulk', json={'ids': target_ids, 'action': 'unpublish'})
    assert res_unpub.status_code == 200
    assert res_unpub.json()['affected'] == 2
    res_pub = admin_client.post('/api/admin/knowledge/bulk', json={'ids': target_ids, 'action': 'publish'})
    assert res_pub.status_code == 200
    assert res_pub.json()['affected'] == 2

    # 2. Books bulk publish / unpublish / delete
    b1 = admin_client.post('/api/admin/books', json={
        'title': 'Sách thử 1',
        'source_url': 'https://opacthuvien.ut.edu.vn/opac/bulk-1',
        'checked_at': today().isoformat(),
        'published': False,
    }).json()
    b2 = admin_client.post('/api/admin/books', json={
        'title': 'Sách thử 2',
        'source_url': 'https://opacthuvien.ut.edu.vn/opac/bulk-2',
        'checked_at': today().isoformat(),
        'published': False,
    }).json()
    assert admin_client.post('/api/admin/books/bulk', json={'ids': [b1['id'], b2['id']], 'action': 'publish'}).json()['affected'] == 2
    assert admin_client.post('/api/admin/books/bulk', json={'ids': [b1['id'], b2['id']], 'action': 'delete'}).json()['affected'] == 2

    # 3. Schedules bulk create & edit (PUT)
    sched_bulk = admin_client.post('/api/admin/schedules/bulk', json={
        'branch': '1',
        'weekdays': [0, 1, 2, 3, 4],
        'opens': '07:30',
        'closes': '17:00',
        'valid_from': today().isoformat(),
        'valid_until': today().isoformat(),
        'note': 'Lịch học kỳ chuẩn',
        'verified_by': 'LIC UTH',
        'source_url': 'https://lic.ut.edu.vn/lich-phuc-vu/',
        'source_title': 'Lịch LIC',
        'checked_at': today().isoformat(),
        'closed': False,
    })
    assert sched_bulk.status_code == 201, sched_bulk.text
    assert sched_bulk.json()['created'] == 5
    first_id = sched_bulk.json()['items'][0]['id']

    sched_edit = admin_client.put(f'/api/admin/schedules/{first_id}', json={
        'branch': '1',
        'weekday': 0,
        'opens': '07:30',
        'closes': '19:00',
        'valid_from': today().isoformat(),
        'valid_until': today().isoformat(),
        'note': 'Mở cửa ngoài giờ',
        'verified_by': 'LIC UTH',
        'source_url': 'https://lic.ut.edu.vn/lich-phuc-vu/',
        'source_title': 'Lịch LIC',
        'checked_at': today().isoformat(),
        'closed': False,
    })
    assert sched_edit.status_code == 200, sched_edit.text
    assert sched_edit.json()['closes'] == '19:00'

    # 4. Status includes actor_name in audit log & circulation counts in operations
    st = admin_client.get('/api/admin/status').json()
    assert st['audit'][0]['actor_name'] == 'Thủ thư Quản trị'
    assert 'circulation_overdue' in st['overview']['operations']
    assert 'circulation_reserved' in st['overview']['operations']


def test_normalized_faq_keys_and_distinct_pages(admin_client):
    item = {'title': 'Thông tin', 'question': 'Tìm sách ở đâu?', 'answer': 'Tại quầy thư viện.',
                'source_url': 'https://example.org/book#page=2', 'category': 'opac', 'source_title': 'LIC',
                'checked_at': today().isoformat(), 'status': 'reviewed_public', 'published': False}
    path = '/api/admin/knowledge/import'
    variant = dict(item, question='TÌM   SÁCH ở đâu?')
    res = admin_client.post(path, json={'items':[item, variant, dict(item, source_url='https://example.org/book#page=3')]})
    assert res.status_code == 201 and res.json()['imported'] == 2
    assert admin_client.post(path, json={'items':[variant]}).json()['skipped'] == 1


def test_book_undo_preserves_reader_notes(admin_client):
    book = {'title': 'Bản kiểm tra', 'source_url': 'https://example.org/undo-note',
                'checked_at': today().isoformat(), 'published': True}
    path = '/api/admin/books/import/batch'
    assert admin_client.post(path, json={'items':[book, book], 'duplicate_mode':'update'}).status_code == 422
    assert admin_client.post(path, json={'items':[book]}).status_code == 201
    with admin_client.app.state.db() as db:
        batch = db.execute('SELECT max(id) FROM import_batches').fetchone()[0]
        db.execute("INSERT INTO study_shelf SELECT users.id,books.id,'Đọc','Ghi chú' FROM users,books WHERE books.source_url=?", (book['source_url'],))
    assert admin_client.post(f'/api/admin/imports/{batch}/undo').status_code == 409
    with admin_client.app.state.db() as db:
        assert db.execute('SELECT note FROM study_shelf').fetchone()[0] == 'Ghi chú'


def test_book_import_rejects_stale_preview_atomically(admin_client):
    path = '/api/admin/books/import'
    template = admin_client.get('/api/admin/books/template').content

    def preview():
        response = admin_client.post(path + '/parse', files={'files': ('books.xlsx', template)},
                                     data={'checked_at': today().isoformat()})
        assert response.status_code == 200, response.text
        return response.json()['items'][0]

    first = preview()
    assert first['revision'] is None
    original = first['data']
    assert admin_client.post(path + '/batch', json={'items': [original]}).status_code == 201
    stale = preview()
    assert stale['duplicate'] and len(stale['revision']) == 64
    url = original['source_url']
    update = {'items': [dict(original, title='Bản cập nhật')], 'duplicate_mode':'update',
              'expected_versions': {url: stale['revision']}}
    assert admin_client.post(path + '/batch', json=update).status_code == 201
    extra = 'https://example.org/rollback'
    update['items'].insert(0, dict(original, source_url=extra))
    update['expected_versions'][extra] = None
    assert admin_client.post(path + '/batch', json=update).status_code == 409
    with admin_client.app.state.db() as db:
        assert not db.execute('SELECT id FROM books WHERE source_url=?', (extra,)).fetchone()
        assert db.execute('SELECT title FROM books WHERE source_url=?', (url,)).fetchone()[0] == 'Bản cập nhật'


def test_preview_distinguishes_file_duplicates_from_saved_faq(admin_client):
    path = '/api/admin/knowledge/import'
    row = {'title': 'Thử nghiệm', 'question': 'Tìm mục nào?', 'answer': 'Tại quầy.',
               'source_url': 'https://example.org/check-preview', 'category': 'opac',
               'source_title': 'LIC', 'checked_at': today().isoformat(), 'status': 'reviewed_public'}
    import json
    content = json.dumps([row, dict(row, question='TÌM    MỤC NÀO?', answer='Tại sảnh.')]).encode()

    def preview():
        response = admin_client.post(path + '/parse', files={'files': ('list.json', content)},
                                     data={'checked_at': today().isoformat()})
        assert response.status_code == 200, response.text
        return [(i['duplicate'], i['already_saved']) for i in response.json()['items']]

    assert preview() == [(False, False), (True, False)]
    assert admin_client.post(path, json={'items': [row]}).status_code == 201
    assert preview() == [(True, True), (True, True)]
