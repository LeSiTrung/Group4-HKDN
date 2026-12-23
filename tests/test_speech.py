import hashlib
import io
import sys
import types
from pathlib import Path

import pytest
from app.api import speech
from app.main import create_app
from fastapi.testclient import TestClient


def _clear_audio_cache():
    speech._audio_cache.clear()
    speech._audio_cache_bytes = 0


def test_speech_uses_local_vietnamese_model(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.delenv('TTS_MODEL_DIR', raising=False)
    speech._voice_cache.clear()
    _clear_audio_cache()
    model = tmp_path / 'tts' / 'vi_VN-vais1000-medium.onnx'
    model.parent.mkdir()
    model.touch()
    model.with_suffix('.onnx.json').touch()
    text = 'Bạn có thể tra cứu tài liệu tại thư viện.'

    def synthesize(command, **options):
        assert command[1:4] == ['-X', 'utf8', '-m'] and command[4] == 'piper'
        assert str(model) in command
        assert options['input'] == text.encode('utf-8') and options['timeout'] == 20
        Path(command[-1]).write_bytes(b'RIFF0000WAVE' + bytes(40))

    with TestClient(create_app(tmp_path, testing=True)) as client:
        assert client.get('/health').json()['capabilities']['speech_configured'] is True
        monkeypatch.setattr(subprocess, 'run', synthesize)
        headers = {'X-Requested-With': 'LibraryAssistant'}
        response = client.post('/api/speech', json={'text': text}, headers=headers)
        assert response.status_code == 200 and response.headers['content-type'] == 'audio/wav'
        assert response.content.startswith(b'RIFF')
        assert client.post('/api/speech', json={'text': text}).status_code == 403
        assert client.post('/api/speech', json={'text': ' ' * 3}, headers=headers).status_code == 422
        assert client.post('/api/speech', json={'text': 'a' * 4001}, headers=headers).status_code == 422


def test_speech_unavailable_without_model(tmp_path, monkeypatch):
    monkeypatch.delenv('TTS_MODEL_DIR', raising=False)
    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.get('/health').json()['capabilities']['speech_configured'] is False
        response = client.post('/api/speech', json={'text': 'Thư viện UTH'})
        assert response.status_code == 503 and 'giọng đọc tiếng Việt' in response.json()['detail']


def test_speech_bundled_tts_model_dir_fallback_and_precedence(tmp_path, monkeypatch):
    data_dir = tmp_path / 'runtime'
    data_dir.mkdir()
    bundled_dir = tmp_path / 'bundled-voices'

    # Minimal image case: TTS_MODEL_DIR points to a directory without model files -> false / 503.
    monkeypatch.setenv('TTS_MODEL_DIR', str(bundled_dir))
    with TestClient(create_app(data_dir, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.get('/health').json()['capabilities']['speech_configured'] is False
        assert client.post('/api/speech', json={'text': 'Thư viện UTH'}).status_code == 503

    # Bundled model present -> speech_model_paths resolves bundled model and /health reports true.
    bundled_dir.mkdir()
    bundled_model = bundled_dir / 'vi_VN-vais1000-medium.onnx'
    bundled_model.write_bytes(b'bundled-onnx')
    bundled_model.with_suffix('.onnx.json').write_text('{}', encoding='utf-8')
    assert speech.speech_model_paths(data_dir, bundled_dir)[0] == bundled_model
    with TestClient(create_app(data_dir, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.get('/health').json()['capabilities']['speech_configured'] is True

    # DATA_DIR/tts override takes precedence over TTS_MODEL_DIR.
    override_model = data_dir / 'tts' / 'vi_VN-vais1000-medium.onnx'
    override_model.parent.mkdir()
    override_model.write_bytes(b'override-onnx')
    override_model.with_suffix('.onnx.json').write_text('{}', encoding='utf-8')
    assert speech.speech_model_paths(data_dir, bundled_dir)[0] == override_model

    # Explicitly blank TTS_MODEL_DIR disables bundled fallback when DATA_DIR/tts is absent.
    override_model.unlink()
    monkeypatch.setenv('TTS_MODEL_DIR', '')
    with TestClient(create_app(data_dir, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        assert client.get('/health').json()['capabilities']['speech_configured'] is False
        assert client.post('/api/speech', json={'text': 'Thư viện UTH'}).status_code == 503


def test_speech_audio_cache_reuses_repeated_text_and_invalidates_on_model_change(tmp_path, monkeypatch):
    monkeypatch.delenv('TTS_MODEL_DIR', raising=False)
    model = tmp_path / 'tts' / 'vi_VN-vais1000-medium.onnx'
    model.parent.mkdir()
    model.write_bytes(b'fake-model-v1')
    model.with_suffix('.onnx.json').write_text('{}', encoding='utf-8')
    speech._voice_cache.clear()
    _clear_audio_cache()
    synth_calls: list[str] = []

    class FakeVoice:
        def synthesize_wav(self, text, wav_file):
            synth_calls.append(text)
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(22050)
            wav_file.writeframes(b'\x00\x01' * 80)

    class FakePiperVoice:
        @staticmethod
        def load(model_path, config_path=None):
            return FakeVoice()

    fake_piper = types.ModuleType('piper')
    fake_voice_mod = types.ModuleType('piper.voice')
    fake_voice_mod.PiperVoice = FakePiperVoice
    monkeypatch.setitem(sys.modules, 'piper', fake_piper)
    monkeypatch.setitem(sys.modules, 'piper.voice', fake_voice_mod)

    with TestClient(create_app(tmp_path, testing=True), headers={'X-Requested-With': 'LibraryAssistant'}) as client:
        r1 = client.post('/api/speech', json={'text': 'Thư viện mở cửa lúc bảy giờ ba mươi.'})
        assert r1.status_code == 200 and r1.content.startswith(b'RIFF')
        assert len(synth_calls) == 1

        # Second identical request hits cache even when speech_slot is busy.
        assert speech.speech_slot.acquire(blocking=False)
        try:
            r2 = client.post('/api/speech', json={'text': 'Thư viện mở cửa lúc bảy giờ ba mươi.'})
            assert r2.status_code == 200 and r2.content == r1.content
            assert len(synth_calls) == 1
        finally:
            speech.speech_slot.release()

        # Different text synthesizes fresh audio.
        r3 = client.post('/api/speech', json={'text': 'Hướng dẫn tra cứu OPAC.'})
        assert r3.status_code == 200
        assert len(synth_calls) == 2

        # Updating model weights invalidates cache key.
        model.write_bytes(b'fake-model-v2-updated-bytes')
        r4 = client.post('/api/speech', json={'text': 'Thư viện mở cửa lúc bảy giờ ba mươi.'})
        assert r4.status_code == 200
        assert len(synth_calls) == 3


def test_download_tts_model_verifies_sha256_and_rejects_mismatch(tmp_path, monkeypatch):
    from scripts import download_tts_model

    good_onnx = b'mock-onnx-weights-payload'
    good_json = b'{"sample_rate":22050}'
    payloads = {
        'vi_VN-vais1000-medium.onnx': good_onnx,
        'vi_VN-vais1000-medium.onnx.json': good_json,
    }
    monkeypatch.setattr(
        download_tts_model,
        'MODEL_FILES',
        {
            name: {'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)}
            for name, data in payloads.items()
        },
    )
    fetch_calls: list[str] = []

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    def fake_urlopen(request, timeout=120):
        url = request.full_url
        fetch_calls.append(url)
        filename = url.rsplit('/', 1)[-1]
        return FakeResponse(payloads[filename])

    monkeypatch.setattr(download_tts_model.urllib.request, 'urlopen', fake_urlopen)
    dest = tmp_path / 'voices'
    verified = download_tts_model.download_and_verify(dest)
    assert len(fetch_calls) == 2
    assert verified['vi_VN-vais1000-medium.onnx'] == hashlib.sha256(good_onnx).hexdigest()
    assert download_tts_model.verify_model_dir(dest) == verified

    # Second call reuses already verified files without downloading again.
    download_tts_model.download_and_verify(dest)
    assert len(fetch_calls) == 2

    # Corrupted payload raises ValueError and leaves no file behind.
    bad_dest = tmp_path / 'bad-voices'
    payloads['vi_VN-vais1000-medium.onnx'] = b'corrupted-bytes'
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        download_tts_model.download_and_verify(bad_dest)
    assert not (bad_dest / 'vi_VN-vais1000-medium.onnx').exists()
    assert not list(bad_dest.glob('.*.download'))


def test_dockerfile_and_compose_tts_contract():
    root = Path(__file__).resolve().parents[1]
    dockerfile = (root / 'Dockerfile').read_text(encoding='utf-8')
    compose = (root / 'compose.yaml').read_text(encoding='utf-8')
    assert 'ARG INSTALL_TTS=true' in dockerfile
    assert 'ARG PIPER_TTS_VERSION=1.8.0' in dockerfile
    assert 'download_tts_model.py --dest /opt/piper-voices' in dockerfile
    assert 'TTS_MODEL_DIR=/opt/piper-voices' in dockerfile
    assert 'INSTALL_TTS: ${INSTALL_TTS:-true}' in compose
