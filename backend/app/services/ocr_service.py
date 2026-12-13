"""Optional PDF OCR service for scanned/image-only pages (Tesseract vie+eng or RapidOCR ONNX)."""

from __future__ import annotations

import importlib.util
import io
import logging
import os
import shutil
import subprocess
import threading
from functools import lru_cache
from typing import Any

logger = logging.getLogger('app.services.ocr_service')

DEFAULT_OCR_LANG = 'vie+eng'
DEFAULT_OCR_MAX_PAGES = 20
MAX_OCR_PAGES_HARD_CAP = 50
OCR_PAGE_TIMEOUT_SECONDS = 25

_rapid_lock = threading.Lock()
_rapid_engine = None


def _env_engine() -> str:
    raw = os.getenv('OCR_ENGINE', 'auto').strip().lower()
    return raw if raw in {'auto', 'tesseract', 'rapidocr', 'none'} else 'auto'


def _env_lang() -> str:
    raw = os.getenv('OCR_LANG', DEFAULT_OCR_LANG).strip()
    if not raw or not all(ch.isalnum() or ch in '+_-' for ch in raw):
        return DEFAULT_OCR_LANG
    return raw


def _env_max_pages() -> int:
    raw = os.getenv('OCR_MAX_PAGES', str(DEFAULT_OCR_MAX_PAGES)).strip()
    try:
        val = int(raw)
    except ValueError:
        return DEFAULT_OCR_MAX_PAGES
    return max(1, min(MAX_OCR_PAGES_HARD_CAP, val))


def _tesseract_binary() -> str | None:
    configured = os.getenv('TESSERACT_CMD', '').strip()
    if configured:
        if os.path.isfile(configured):
            return configured
        found = shutil.which(configured)
        if found:
            return found
    return shutil.which('tesseract')


@lru_cache(maxsize=4)
def _tesseract_langs(binary: str) -> tuple[str, ...]:
    try:
        proc = subprocess.run(
            [binary, '--list-langs'],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ()
    if proc.returncode != 0:
        return ()
    langs: list[str] = []
    for line in (proc.stdout or '').splitlines():
        token = line.strip()
        if not token or token.lower().startswith('list of available'):
            continue
        langs.append(token)
    return tuple(langs)


def _has_pypdfium2() -> bool:
    return importlib.util.find_spec('pypdfium2') is not None


def _has_rapidocr() -> bool:
    return importlib.util.find_spec('rapidocr_onnxruntime') is not None


def _resolve_tesseract_lang(requested: str, available: tuple[str, ...]) -> str:
    if not available:
        return requested
    avail_set = set(available)
    chosen = [part for part in requested.split('+') if part in avail_set]
    if chosen:
        return '+'.join(chosen)
    if 'vie' in avail_set:
        return 'vie'
    if 'eng' in avail_set:
        return 'eng'
    return available[0]


def ocr_status() -> dict[str, Any]:
    """Inspect available OCR engine, Vietnamese language support, and PDF page renderer."""
    mode = _env_engine()
    max_pages = _env_max_pages()
    renderer = 'pypdfium2' if _has_pypdfium2() else 'pypdf_images'
    if mode == 'none':
        return {
            'configured': False,
            'engine': 'none',
            'languages': [],
            'vietnamese_ready': False,
            'renderer': renderer,
            'max_pages': max_pages,
            'detail': 'OCR đang tắt theo cấu hình OCR_ENGINE=none.',
        }

    tess_bin = _tesseract_binary() if mode in {'auto', 'tesseract'} else None
    if tess_bin:
        langs = _tesseract_langs(tess_bin)
        viet_ready = 'vie' in langs
        active_lang = _resolve_tesseract_lang(_env_lang(), langs)
        detail = (
            f'Tesseract sẵn sàng ({active_lang})'
            if viet_ready
            else f'Tesseract sẵn sàng ({active_lang}); chưa có gói tiếng Việt (tesseract-ocr-vie)'
        )
        return {
            'configured': True,
            'engine': 'tesseract',
            'languages': list(langs),
            'active_lang': active_lang,
            'vietnamese_ready': viet_ready,
            'renderer': renderer,
            'max_pages': max_pages,
            'detail': detail,
        }

    if mode in {'auto', 'rapidocr'} and _has_rapidocr():
        return {
            'configured': True,
            'engine': 'rapidocr',
            'languages': ['latin', 'multi'],
            'active_lang': 'rapidocr',
            'vietnamese_ready': False,
            'renderer': renderer,
            'max_pages': max_pages,
            'detail': 'RapidOCR ONNX sẵn sàng (nên rà soát lại dấu tiếng Việt ở bước xem trước).',
        }

    return {
        'configured': False,
        'engine': 'none',
        'languages': [],
        'vietnamese_ready': False,
        'renderer': renderer,
        'max_pages': max_pages,
        'detail': 'Chưa cài Tesseract OCR (tesseract-ocr + tesseract-ocr-vie). Dùng Docker build với INSTALL_OCR=true hoặc cài Tesseract trên máy chủ.',
    }


def render_pdf_pages_png(pdf_bytes: bytes, page_numbers: list[int], *, dpi: int = 200) -> dict[int, bytes]:
    """Render 1-indexed PDF pages to PNG bytes using pypdfium2 (with pypdf embedded-image fallback)."""
    unique_pages = sorted({p for p in page_numbers if isinstance(p, int) and p >= 1})
    if not unique_pages:
        return {}
    rendered: dict[int, bytes] = {}
    if _has_pypdfium2():
        import pypdfium2 as pdfium

        scale = max(1.0, min(3.0, dpi / 72.0))
        doc = pdfium.PdfDocument(pdf_bytes)
        try:
            total = len(doc)
            for page_no in unique_pages:
                if page_no > total:
                    continue
                page = doc[page_no - 1]
                try:
                    bitmap = page.render(scale=scale)
                    pil_img = bitmap.to_pil()
                    buf = io.BytesIO()
                    pil_img.save(buf, format='PNG')
                    rendered[page_no] = buf.getvalue()
                finally:
                    page.close()
        finally:
            doc.close()
        return rendered

    # Fallback: extract largest embedded image from each blank PDF page via pypdf
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(pdf_bytes))
    for page_no in unique_pages:
        if page_no > len(reader.pages):
            continue
        images = list(getattr(reader.pages[page_no - 1], 'images', []) or [])
        if not images:
            continue
        largest = max(images, key=lambda img: len(getattr(img, 'data', b'') or b''))
        if getattr(largest, 'data', None):
            rendered[page_no] = largest.data
    return rendered


def _run_tesseract_ocr(image_bytes: bytes, binary: str, lang: str) -> str:
    proc = subprocess.run(
        [binary, 'stdin', 'stdout', '-l', lang, '--oem', '1', '--psm', '3'],
        input=image_bytes,
        capture_output=True,
        timeout=OCR_PAGE_TIMEOUT_SECONDS,
        check=False,
    )
    if proc.returncode != 0:
        logger.warning('tesseract_ocr_failed', extra={'error_type': f'exit_{proc.returncode}'})
        return ''
    return proc.stdout.decode('utf-8', errors='replace').strip()


def _run_rapidocr(image_bytes: bytes) -> str:
    global _rapid_engine
    with _rapid_lock:
        if _rapid_engine is None:
            from rapidocr_onnxruntime import RapidOCR

            _rapid_engine = RapidOCR()
        engine = _rapid_engine
    result, _ = engine(image_bytes)
    if not result:
        return ''
    lines = [str(item[1]).strip() for item in result if isinstance(item, (list, tuple)) and len(item) >= 2 and str(item[1]).strip()]
    return '\n'.join(lines).strip()


def ocr_image_bytes(image_bytes: bytes, *, status: dict[str, Any] | None = None) -> tuple[str, str]:
    """Run the active OCR engine on a single image payload and return (text, engine_name)."""
    if not image_bytes:
        return '', 'none'
    info = status or ocr_status()
    engine = info.get('engine', 'none')
    if engine == 'tesseract':
        binary = _tesseract_binary()
        if not binary:
            return '', 'none'
        lang = info.get('active_lang') or _env_lang()
        return _run_tesseract_ocr(image_bytes, binary, lang), 'tesseract'
    if engine == 'rapidocr':
        return _run_rapidocr(image_bytes), 'rapidocr'
    return '', 'none'


def ocr_pdf_pages(
    pdf_bytes: bytes,
    page_numbers: list[int],
    *,
    max_pages: int | None = None,
) -> dict[str, Any]:
    """Render and OCR selected scanned PDF pages up to a safe cap."""
    info = ocr_status()
    if not info['configured'] or not page_numbers:
        return {
            'texts': {},
            'engine': info['engine'],
            'processed_pages': 0,
            'skipped_pages': len(page_numbers),
            'warning': None,
        }

    cap = max_pages if max_pages is not None else int(info['max_pages'])
    targets = sorted(set(page_numbers))
    selected = targets[:cap]
    skipped = max(0, len(targets) - len(selected))

    try:
        rendered = render_pdf_pages_png(pdf_bytes, selected)
    except Exception as exc:  # noqa: BLE001
        logger.warning('pdf_ocr_render_failed', extra={'error_type': type(exc).__name__})
        return {
            'texts': {},
            'engine': info['engine'],
            'processed_pages': 0,
            'skipped_pages': len(targets),
            'warning': 'Không thể kết xuất trang PDF sang ảnh để chạy OCR.',
        }

    texts: dict[int, str] = {}
    for page_no in selected:
        img = rendered.get(page_no)
        if not img:
            continue
        try:
            text, _ = ocr_image_bytes(img, status=info)
        except (OSError, subprocess.SubprocessError) as exc:
            logger.warning('pdf_ocr_page_failed', extra={'error_type': type(exc).__name__})
            text = ''
        if text.strip():
            texts[page_no] = text.strip()

    warning = None
    if skipped > 0:
        warning = f'OCR giới hạn tối đa {cap} trang scan/tệp; đã bỏ qua {skipped} trang scan còn lại.'
    elif texts and not info.get('vietnamese_ready'):
        warning = 'OCR đã chạy nhưng chưa có gói ngôn ngữ tiếng Việt (vie); vui lòng rà soát dấu câu trước khi lưu.'
    return {
        'texts': texts,
        'engine': info['engine'],
        'processed_pages': len(selected),
        'skipped_pages': skipped,
        'warning': warning,
    }
