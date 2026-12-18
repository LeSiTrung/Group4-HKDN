"""Optional PDF OCR service for scanned/image-only pages (Tesseract vie+eng or RapidOCR ONNX)."""

from __future__ import annotations

import importlib.util
import io
import logging
import math
import os
import re
import shutil
import subprocess
import threading
from typing import Any

logger = logging.getLogger('app.services.ocr_service')

DEFAULT_OCR_LANG = 'vie+eng'
DEFAULT_OCR_MAX_PAGES = 20
MAX_OCR_PAGES_HARD_CAP = 50
OCR_PAGE_TIMEOUT_SECONDS = 25
MAX_RENDER_PIXELS = 12_000_000
MAX_SCAN_IMAGE_BYTES = 10 * 1024 * 1024
MAX_SCAN_DIMENSION = 6000
# PDFium calls must be serialized across concurrent import workers.
_pdfium_lock = threading.RLock()
_ocr_slots = threading.BoundedSemaphore(2)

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


_tesseract_langs_lock = threading.Lock()
_tesseract_langs_cache: dict[str, tuple[str, ...]] = {}
_TESSERACT_LANGS_CACHE_MAX = 4


def _tesseract_langs(binary: str) -> tuple[str, ...]:
    with _tesseract_langs_lock:
        cached = _tesseract_langs_cache.get(binary)
    if cached is not None:
        return cached
    try:
        proc = subprocess.run(
            [binary, '--list-langs'],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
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
    result = tuple(langs)
    if result:
        with _tesseract_langs_lock:
            if len(_tesseract_langs_cache) >= _TESSERACT_LANGS_CACHE_MAX:
                _tesseract_langs_cache.pop(next(iter(_tesseract_langs_cache)))
            _tesseract_langs_cache[binary] = result
    return result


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
    return ''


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
        active_lang = _resolve_tesseract_lang(_env_lang(), langs) if langs else ''
        viet_ready = 'vie' in active_lang.split('+')
        detail = (
            'Tesseract không có ngôn ngữ phù hợp. Kiểm tra OCR_LANG và gói dữ liệu vie, eng.'
            if not active_lang
            else f'Tesseract sẵn sàng ({active_lang})'
            if viet_ready
            else f'Tesseract ({active_lang}) chưa bật tiếng Việt. Kiểm tra OCR_LANG và gói tesseract-ocr-vie.'
        )
        if active_lang or mode == 'tesseract' or not _has_rapidocr():
            return {
                'configured': bool(active_lang),
                'engine': 'tesseract' if active_lang else 'none',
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
        with _pdfium_lock:
            doc = pdfium.PdfDocument(pdf_bytes)
            try:
                total = len(doc)
                for page_no in unique_pages:
                    if page_no > total:
                        continue
                    page = doc[page_no - 1]
                    try:
                        width, height = page.get_size()
                        if width <= 0 or height <= 0:
                            continue
                        page_scale = min(scale, math.sqrt(MAX_RENDER_PIXELS / (width * height)),
                                         6000 / max(width, height))
                        bitmap = page.render(scale=page_scale)
                        try:
                            with bitmap.to_pil() as pil_img:
                                buf = io.BytesIO()
                                pil_img.save(buf, format='PNG')
                                rendered[page_no] = buf.getvalue()
                        finally:
                            bitmap.close()
                    finally:
                        page.close()
            finally:
                doc.close()
        return rendered

    # Fallback: extract largest bounded embedded image from each blank PDF page via pypdf
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(pdf_bytes))
    for page_no in unique_pages:
        if page_no > len(reader.pages):
            continue
        images = [
            img for img in (getattr(reader.pages[page_no - 1], 'images', []) or [])
            if getattr(img, 'data', None) and len(img.data) <= MAX_SCAN_IMAGE_BYTES
        ]
        if not images:
            continue
        largest = max(images, key=lambda img: len(img.data))
        rendered[page_no] = largest.data
    return rendered


def _prepare_scan(image_bytes: bytes, binary: str | None = None) -> bytes:
    """Correct quarter turns with OSD, then maximize horizontal text line contrast."""
    from PIL import Image, ImageOps, ImageStat

    if len(image_bytes) > MAX_SCAN_IMAGE_BYTES:
        raise ValueError('Image exceeds maximum allowed byte size for OCR')
    with Image.open(io.BytesIO(image_bytes)) as original:
        if getattr(original, 'n_frames', 1) > 1:
            raise ValueError('Multi-frame images are not supported for OCR')
        width, height = original.size
        if width <= 0 or height <= 0 or width * height > MAX_RENDER_PIXELS or max(width, height) > MAX_SCAN_DIMENSION:
            raise ValueError('Image dimensions exceed safe OCR pixel limit')
        gray = ImageOps.autocontrast(original.convert('L'))
    if binary:
        osd_buf = io.BytesIO()
        gray.save(osd_buf, format='PNG')
        try:
            osd = subprocess.run([binary, 'stdin', 'stdout', '--psm', '0', '-l', 'osd'],
                                 input=osd_buf.getvalue(), capture_output=True, timeout=8, check=False)
            output = osd.stdout.decode('utf8', errors='replace')
            turn = re.search(r'Rotate: (90|180|270)\b', output)
            confidence = re.search(r'Orientation confidence: ([0-9.]+)', output)
            if turn and confidence and float(confidence[1]) >= 2:
                gray = gray.rotate(-int(turn[1]), expand=True, fillcolor=255)
        except (OSError, subprocess.SubprocessError, ValueError):
            pass  # Sparse pages may not provide an orientation estimate.
    small = gray.copy()
    small.thumbnail((800, 800))
    # White margins keep the scoring area consistent for small rotations.
    small = ImageOps.expand(small, border=48, fill=255)
    def score(angle):
        sample = small.rotate(angle, fillcolor=255)
        profile = sample.resize((1, sample.height), resample=Image.Resampling.BOX)
        return ImageStat.Stat(profile).var[0]

    baseline = score(0)
    best = max(range(-6, 7), key=score)
    if best and score(best) > max(2, baseline * 1.18):
        angle = max((best + i / 4 for i in range(-2, 3)), key=score)
        gray = gray.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    buf = io.BytesIO()
    gray.save(buf, format='PNG', dpi=(200, 200))
    return buf.getvalue()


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


def _sanitize_single_frame_png(image_bytes: bytes) -> bytes:
    """Re-encode a validated single-frame image as PNG before falling back to Tesseract."""
    from PIL import Image

    if len(image_bytes) > MAX_SCAN_IMAGE_BYTES:
        raise ValueError('Image exceeds maximum allowed byte size for OCR')
    with Image.open(io.BytesIO(image_bytes)) as original:
        if getattr(original, 'n_frames', 1) > 1:
            raise ValueError('Multi-frame images are not supported for OCR')
        width, height = original.size
        if width <= 0 or height <= 0 or width * height > MAX_RENDER_PIXELS or max(width, height) > MAX_SCAN_DIMENSION:
            raise ValueError('Image dimensions exceed safe OCR pixel limit')
        buf = io.BytesIO()
        original.convert('RGB').save(buf, format='PNG')
        return buf.getvalue()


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
        prepared = _prepare_scan(image_bytes, binary if 'osd' in info.get('languages', []) else None)
        text = _run_tesseract_ocr(prepared, binary, lang)
        if text:
            return text, 'tesseract'
        return _run_tesseract_ocr(_sanitize_single_frame_png(image_bytes), binary, lang), 'tesseract'
    if engine == 'rapidocr':
        return _run_rapidocr(_prepare_scan(image_bytes)), 'rapidocr'
    return '', 'none'


def ocr_pdf_pages(
    pdf_bytes: bytes,
    page_numbers: list[int],
    *,
    max_pages: int | None = None,
    checkpoint=None,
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

    cap = min(MAX_OCR_PAGES_HARD_CAP, int(info['max_pages']))
    if max_pages is not None:
        cap = max(0, min(cap, max_pages))
    targets = sorted(set(page_numbers))
    selected = targets[:cap]
    skipped = max(0, len(targets) - len(selected))

    texts: dict[int, str] = {}
    failed = []
    for page_no in selected:
        if checkpoint:
            checkpoint()
        try:
            with _ocr_slots:
                with _pdfium_lock:
                    img = render_pdf_pages_png(pdf_bytes, [page_no]).get(page_no)
                text = ocr_image_bytes(img, status=info)[0] if img else ''
                del img
            if text.strip():
                texts[page_no] = text.strip()
            else:
                failed.append(page_no)
        except Exception as exc:  # noqa: BLE001 - isolate native renderer and OCR failures per page
            logger.warning('pdf_ocr_page_failed', extra={'error_type': type(exc).__name__})
            failed.append(page_no)

    warnings = []
    if skipped:
        warnings.append(f'OCR giới hạn tối đa {cap} trang scan/tệp. Đã bỏ qua {skipped} trang còn lại.')
    if failed:
        warnings.append('OCR không đọc được các trang ' + ', '.join(map(str, failed)) + '.')
    if texts and not info.get('vietnamese_ready'):
        warnings.append('OCR chưa dùng tiếng Việt. Vui lòng rà soát dấu trước khi lưu.')
    return {
        'texts': texts,
        'engine': info['engine'],
        'processed_pages': len(selected),
        'skipped_pages': skipped,
        'warning': ' '.join(warnings) or None,
    }
