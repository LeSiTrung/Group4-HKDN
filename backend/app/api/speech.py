import hashlib
import io
import logging
import subprocess
import sys
import wave
from collections import OrderedDict
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

router = APIRouter(tags=['speech'])
logger = logging.getLogger('app.api.speech')
speech_slot = BoundedSemaphore()
_voice_lock = Lock()
_voice_cache: dict[tuple[str, int, int], object] = {}
_AUDIO_CACHE_MAX_ENTRIES = 16
_AUDIO_CACHE_MAX_BYTES = 8 * 1024 * 1024
_audio_cache_lock = Lock()
_audio_cache: OrderedDict[tuple[tuple[str, int, int], bytes], bytes] = OrderedDict()
_audio_cache_bytes = 0
SPEECH_MODEL_FILENAME = 'vi_VN-vais1000-medium.onnx'


class SpeechRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4000, strict=True)

    @field_validator('text')
    @classmethod
    def valid_utf8(cls, value: str) -> str:
        try:
            value.encode('utf-8')
        except UnicodeEncodeError as exc:
            raise ValueError('Văn bản chứa ký tự Unicode không hợp lệ.') from exc
        return value


def _model_cache_key(model: Path) -> tuple[str, int, int] | None:
    try:
        stat = model.stat()
    except OSError:
        return None
    if stat.st_size == 0:
        return None
    return (str(model.resolve()), stat.st_mtime_ns, stat.st_size)


def _audio_cache_get(model_key: tuple[str, int, int], text: str) -> bytes | None:
    key = (model_key, hashlib.sha256(text.encode('utf-8')).digest())
    with _audio_cache_lock:
        cached = _audio_cache.get(key)
        if cached is not None:
            _audio_cache.move_to_end(key)
        return cached


def _audio_cache_put(model_key: tuple[str, int, int], text: str, audio: bytes) -> None:
    global _audio_cache_bytes
    if len(audio) > _AUDIO_CACHE_MAX_BYTES:
        return
    key = (model_key, hashlib.sha256(text.encode('utf-8')).digest())
    with _audio_cache_lock:
        previous = _audio_cache.pop(key, None)
        if previous is not None:
            _audio_cache_bytes -= len(previous)
        _audio_cache[key] = audio
        _audio_cache_bytes += len(audio)
        while len(_audio_cache) > _AUDIO_CACHE_MAX_ENTRIES or _audio_cache_bytes > _AUDIO_CACHE_MAX_BYTES:
            _, evicted = _audio_cache.popitem(last=False)
            _audio_cache_bytes -= len(evicted)


def _clear_audio_cache() -> None:
    global _audio_cache_bytes
    with _audio_cache_lock:
        _audio_cache.clear()
        _audio_cache_bytes = 0


def _load_voice(model: Path, config: Path):
    key = _model_cache_key(model)
    if key is None:
        return None
    with _voice_lock:
        voice = _voice_cache.get(key)
        if voice is not None:
            return voice
    try:
        from piper.voice import PiperVoice
    except ImportError:
        return None
    try:
        loaded = PiperVoice.load(str(model), config_path=str(config))
    except Exception as exc:  # noqa: BLE001 - fall back to subprocess Piper CLI on any runtime error
        logger.warning('speech_in_process_load_failed', extra={'error_type': type(exc).__name__})
        return None
    with _voice_lock:
        if len(_voice_cache) >= 2:
            _voice_cache.clear()
        _voice_cache[key] = loaded
    return loaded


def _synthesize_in_process(model: Path, config: Path, text: str) -> bytes | None:
    voice = _load_voice(model, config)
    if voice is None:
        return None
    try:
        buffer = io.BytesIO()
        with wave.open(buffer, 'wb') as wav_file:
            voice.synthesize_wav(text, wav_file)
        return buffer.getvalue()
    except Exception as exc:  # noqa: BLE001 - fall back to subprocess Piper CLI on any synthesis error
        logger.warning('speech_in_process_synth_failed', extra={'error_type': type(exc).__name__})
        return None


def _synthesize_subprocess(model: Path, text: str) -> bytes:
    with TemporaryDirectory() as directory:
        wav_path = Path(directory) / 'speech.wav'
        subprocess.run(
            [sys.executable, '-X', 'utf8', '-m', 'piper', '-m', str(model), '-f', str(wav_path)],
            input=text.encode('utf-8'),
            capture_output=True,
            timeout=20,
            check=True,
        )
        return wav_path.read_bytes()


def speech_model_paths(data_dir: Path, fallback_dir: Path | None = None) -> tuple[Path, Path]:
    primary = data_dir / 'tts' / SPEECH_MODEL_FILENAME
    primary_config = primary.with_suffix('.onnx.json')
    if primary.is_file() and primary_config.is_file():
        return primary, primary_config
    if fallback_dir is not None:
        bundled = fallback_dir / SPEECH_MODEL_FILENAME
        bundled_config = bundled.with_suffix('.onnx.json')
        if bundled.is_file() and bundled_config.is_file():
            return bundled, bundled_config
    return primary, primary_config


def speech_configured(data_dir: Path, fallback_dir: Path | None = None) -> bool:
    model, config = speech_model_paths(data_dir, fallback_dir)
    return model.is_file() and config.is_file()


@router.post('/speech', response_class=Response)
def speech(payload: SpeechRequest, request: Request):
    settings = request.app.state.settings
    model, config = speech_model_paths(settings.data_dir, settings.tts_model_dir)
    if not model.is_file() or not config.is_file():
        raise HTTPException(503, 'Máy chủ chưa cài giọng đọc tiếng Việt.')
    model_key = _model_cache_key(model)
    if model_key is not None:
        cached_audio = _audio_cache_get(model_key, payload.text)
        if cached_audio is not None:
            return Response(cached_audio, media_type='audio/wav')
    if not speech_slot.acquire(blocking=False):
        raise HTTPException(429, 'Giọng đọc tiếng Việt đang bận. Bạn hãy thử lại sau vài giây.')
    try:
        audio = _synthesize_in_process(model, config, payload.text)
        from_in_process = audio is not None
        if audio is None:
            audio = _synthesize_subprocess(model, payload.text)
        if len(audio) <= 44:
            raise HTTPException(422, 'Không tìm thấy nội dung có thể đọc thành tiếng.')
        if len(audio) > _AUDIO_CACHE_MAX_BYTES:
            raise HTTPException(422, 'Đoạn âm thanh vượt quá giới hạn cho phép. Hãy gửi nội dung ngắn hơn.')
        if from_in_process and model_key is not None:
            _audio_cache_put(model_key, payload.text, audio)
        return Response(audio, media_type='audio/wav')
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning('speech_synthesis_failed', extra={'error_type': type(exc).__name__})
        raise HTTPException(503, 'Chưa tạo được giọng đọc tiếng Việt. Bạn hãy thử lại.') from None
    finally:
        speech_slot.release()
