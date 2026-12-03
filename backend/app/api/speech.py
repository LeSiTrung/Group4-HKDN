import io
import logging
import subprocess
import sys
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Lock

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(tags=['speech'])
logger = logging.getLogger('app.api.speech')
speech_slot = BoundedSemaphore()
_voice_lock = Lock()
_voice_cache: dict[tuple[str, int, int], object] = {}


class SpeechRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=4000, strict=True)


def _load_voice(model: Path, config: Path):
    stat = model.stat()
    if stat.st_size == 0:
        return None
    key = (str(model.resolve()), stat.st_mtime_ns, stat.st_size)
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


def speech_model_paths(data_dir: Path) -> tuple[Path, Path]:
    model = data_dir / 'tts' / 'vi_VN-vais1000-medium.onnx'
    return model, model.with_suffix('.onnx.json')


def speech_configured(data_dir: Path) -> bool:
    model, config = speech_model_paths(data_dir)
    return model.is_file() and config.is_file()


@router.post('/speech', response_class=Response)
def speech(payload: SpeechRequest, request: Request):
    model, config = speech_model_paths(request.app.state.settings.data_dir)
    if not model.is_file() or not config.is_file():
        raise HTTPException(503, 'Máy chủ chưa cài giọng đọc tiếng Việt.')
    if not speech_slot.acquire(blocking=False):
        raise HTTPException(429, 'Giọng đọc tiếng Việt đang bận. Bạn hãy thử lại sau vài giây.')
    try:
        audio = _synthesize_in_process(model, config, payload.text)
        if audio is None:
            audio = _synthesize_subprocess(model, payload.text)
        if len(audio) <= 44:
            raise HTTPException(422, 'Không tìm thấy nội dung có thể đọc thành tiếng.')
        return Response(audio, media_type='audio/wav')
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning('speech_synthesis_failed', extra={'error_type': type(exc).__name__})
        raise HTTPException(503, 'Chưa tạo được giọng đọc tiếng Việt. Bạn hãy thử lại.') from None
    finally:
        speech_slot.release()
