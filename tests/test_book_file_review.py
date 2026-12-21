import io

import openpyxl
import pytest
from app.services.document_import import DocumentImportError, parse_uploaded_files


def parse(name, data, **defaults):
    return parse_uploaded_files([(name, data)], target='books', defaults=defaults)


def test_custom_headers_do_not_convert_identifiers_or_publishers_to_catalog_fields():
    table = ('sep=;\r\nMã sách;Nhà xuất bản;Tên ấn phẩm;Tác giả chính;URL nguồn (HTTPS);Năm XB;Xuất bản\r\n'
             'MS01;Có;Hàng hải;Nguyễn Văn A;https://example.org/1;2020;Có')
    result = parse('muc-luc.csv', table.encode('utf-16'))
    layout = result['files'][0]['layouts'][0]
    assert layout['row'] == 2
    assert [c['field'] for c in layout['columns']] == [None, None, 'title', 'author', 'source_url', 'year', 'published']
    book = result['items'][0]['data']
    assert (book['title'], book['author'], book['year'], book['published']) == ('Hàng hải', 'Nguyễn Văn A', '2020', False)
    assert parse('a.csv', table.encode(), published='true')['items'][0]['data']['published']
    assert not parse('a.csv', table.replace('2020;Có', '2020;Không').encode(),
                     published='true')['items'][0]['data']['published']


def test_excel_column_review_supports_unknown_headers_and_explicit_skip():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['Bảng danh mục'])
    ws.append(['Mã sách', 'Tên riêng', 'Tác giả', 'Chủ biên', 'URL nguồn'])
    ws.append(['MS01', 'Cơ học', 'A', 'B', 'https://example.org/2'])
    buffer = io.BytesIO()
    wb.save(buffer)
    data = buffer.getvalue()
    result = parse('data.xlsx', data)
    assert result['files'][0]['layouts'][0]['columns'][3]['duplicate']
    assert not result['items'][0]['valid']
    result = parse('data.xlsx', data, column_map='Tên riêng=title\nTác giả=ignore')
    assert result['items'][0]['valid']
    assert result['items'][0]['data']['author'] == 'B'
    assert result['items'][0]['data']['title'] == 'Cơ học'


def test_unknown_csv_can_be_mapped_even_without_any_initial_match():
    raw = b'Label,URI\nStudy,https://example.org/a'
    result = parse('data.csv', raw)
    assert not result['items']
    assert [c['name'] for c in result['files'][0]['layouts'][0]['columns']] == ['Label', 'URI']
    assert parse('data.csv', raw, column_map='Label=title\nURI=source_url')['items'][0]['valid']


def test_malformed_year_kind_and_date_are_not_silently_defaulted():
    raw = ('Nhan đề,URL,Năm,Loại,Ngày đối chiếu\n'
           'Sách A,https://example.org/a,202O,không rõ,31/02/2025\n'
           'Sách B,https://example.org/b,2024.0,Sách điện tử,01/12/2025').encode()
    first, second = parse('data.csv', raw)['items']
    assert not first['valid']
    assert {e.split(':')[0] for e in first['errors']} == {'year', 'kind', 'checked_at'}
    assert first['data']['year'] == '202O'
    assert second['valid'] and second['data']['kind'] == 'digital'
    assert second['data']['year'] == '2024' and second['data']['checked_at'] == '2025-12-01'


def test_rejects_shifted_csv_and_overlong_title_instead_of_truncating():
    with pytest.raises(DocumentImportError, match='dòng 2'):
        parse('data.csv', b'title,author,url\nBook,One,Two,https://example.org/a')
    with pytest.raises(DocumentImportError, match='500'):
        parse('data.csv', b'title,url\n' + b'x' * 501 + b',https://example.org/a')


def test_banner_row_is_skipped_and_samples_and_iso_timestamps_work():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['DANH MỤC TÀI LIỆU THƯ VIỆN 2026'])
    ws.append(['Tên riêng', 'Liên kết ngoài', 'Ngày nhập'])
    ws.append(['Giáo trình Hàng hải', 'https://example.org/m1', '2025-12-01T08:30:00Z'])
    ws.append(['Giáo trình Logistics', 'https://example.org/m2', '2025-12-01abc'])
    buf = io.BytesIO()
    wb.save(buf)
    raw = buf.getvalue()
    initial = parse('banner.xlsx', raw)
    layout = initial['files'][0]['layouts'][0]
    assert layout['row'] == 2
    assert [c['name'] for c in layout['columns']] == ['Tên riêng', 'Liên kết ngoài', 'Ngày nhập']
    assert layout['columns'][0]['sample'] == 'Giáo trình Hàng hải'
    mapped = parse('banner.xlsx', raw, column_map='Tên riêng=title\nLiên kết ngoài=source_url\nNgày nhập=checked_at')
    first, second = mapped['items']
    assert first['valid'] and first['data']['checked_at'] == '2025-12-01'
    assert not second['valid'] and any(err.startswith('checked_at:') for err in second['errors'])


def test_knowledge_column_layouts_draft_safety_and_strict_status_dates():
    csv_text = (
        'Mã câu hỏi;Nhà xuất bản;Hỏi đáp;Giải đáp;URL nguồn;Ngày đối chiếu;Trạng thái;Xuất bản\n'
        'KH01;Có;Mượn sách ở đâu?;Tại quầy tầng 1.;https://lic.ut.edu.vn/q1;2025-12-01;không rõ;Có\n'
        'KH02;Không;Thẻ sinh viên bị mất?;Liên hệ quầy cấp lại.;https://lic.ut.edu.vn/q2;31/02/2025;Đã duyệt;Có\n'
    )
    csv_raw = csv_text.encode('utf-8-sig')
    first = parse_uploaded_files([('faq.csv', csv_raw)], target='knowledge', defaults={})
    layout = first['files'][0]['layouts'][0]
    assert [c['field'] for c in layout['columns']] == [
        None, None, None, 'answer', 'source_url', 'checked_at', 'status', 'published',
    ]
    assert layout['columns'][2]['sample'] == 'Mượn sách ở đâu?'
    mapped = parse_uploaded_files(
        [('faq.csv', csv_raw)],
        target='knowledge',
        defaults={'column_map': 'Hỏi đáp=question\nMã câu hỏi=ignore'},
    )
    row1, row2 = mapped['items']
    assert not row1['valid'] and any(err.startswith('status:') for err in row1['errors'])
    assert not row2['valid'] and any(err.startswith('checked_at:') for err in row2['errors'])
    assert row1['data']['published'] is False and row2['data']['published'] is False
    published = parse_uploaded_files(
        [('faq.csv', csv_text.replace('không rõ', 'Đã duyệt').replace('31/02/2025', '01/12/2025').encode('utf-8-sig'))],
        target='knowledge',
        defaults={'column_map': 'Hỏi đáp=question', 'published': 'true'},
    )
    assert all(item['valid'] and item['data']['published'] for item in published['items'])


