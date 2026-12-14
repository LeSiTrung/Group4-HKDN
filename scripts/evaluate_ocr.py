"""Measure character errors on synthetic Vietnamese scans using the configured OCR engine."""

import io
import sys
import unicodedata
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.services.ocr_service import ocr_pdf_pages, ocr_status

LINES = [
    'Quy định mượn sách tại thư viện',
    'Sinh viên được mượn tối đa 5 cuốn sách trong 14 ngày.',
    'Bạn đọc cần xuất trình thẻ sinh viên khi mượn tài liệu.',
    'Giờ mở cửa từ 07:30 đến 17:00, thứ Hai đến thứ Sáu.',
    'Vui lòng trả sách đúng hạn để tránh phát sinh phí.',
]


def distance(expected: str, actual: str) -> int:
    row = list(range(len(actual) + 1))
    for i, left in enumerate(expected, 1):
        previous, row = row, [i]
        for j, right in enumerate(actual, 1):
            row.append(min(row[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
    return row[-1]


def main() -> None:
    info = ocr_status()
    if not info['configured']:
        raise SystemExit(info['detail'])
    print(info['detail'])
    try:
        font = ImageFont.truetype('DejaVuSans.ttf', 48)
    except OSError:
        font = ImageFont.truetype('arial.ttf', 48)
    page = Image.new('RGB', (1800, 640), 'white')
    draw = ImageDraw.Draw(page)
    for i, line in enumerate(LINES):
        draw.text((90, 70 + 100 * i), line, font=font, fill='black')
    samples = {
        '200 dpi': page,
        '200 dpi, skew 3 deg': page.rotate(3, resample=Image.Resampling.BICUBIC, fillcolor='white'),
        'low contrast': page.point(lambda pixel: 160 + pixel * 0.16),
        '90 deg': page.transpose(Image.Transpose.ROTATE_90),
        '180 deg': page.transpose(Image.Transpose.ROTATE_180),
        '100 dpi': page.resize((900, 320)),
        '50 dpi': page.resize((450, 160)),
    }
    expected = ' '.join(LINES)
    for label, image in samples.items():
        pdf = io.BytesIO()
        image.save(pdf, format='PDF', resolution=200 * max(image.size) / page.width, quality=95)
        start = perf_counter()
        result = ocr_pdf_pages(pdf.getvalue(), [1])
        elapsed = perf_counter() - start
        actual = unicodedata.normalize('NFC', ' '.join(result['texts'].get(1, '').split()))
        errors = distance(expected, actual)
        print(f'{label}: CER {errors / len(expected):.2%} ({errors}/{len(expected)}), {elapsed:.2f}s')
        if errors:
            print(actual or result['warning'])


if __name__ == '__main__':
    main()
