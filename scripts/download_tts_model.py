"""Download and SHA-256-verify the pinned Piper Vietnamese TTS voice model."""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import urllib.request
from pathlib import Path

PIPER_VOICES_REPO = 'rhasspy/piper-voices'
PIPER_VOICES_REV = '670c4b326e8dfbdbbe6c14a9c5f56d4bb93dcd05'
VOICE_SUBPATH = 'vi/vi_VN/vais1000/medium'
MODEL_NAME = 'vi_VN-vais1000-medium'

MODEL_FILES: dict[str, dict[str, object]] = {
    f'{MODEL_NAME}.onnx': {
        'sha256': '0567643f67b8329a46b3f0b549befc58e1e7e21ef558677768068d23a41d8471',
        'size': 63221984,
    },
    f'{MODEL_NAME}.onnx.json': {
        'sha256': '19240ab1eb13e5eb9c7dd00f9d1de5db08ff88d591c5008cbd24f1a25f51e13a',
        'size': 6197,
    },
}

_CHUNK_SIZE = 1024 * 1024


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(_CHUNK_SIZE), b''):
            digest.update(chunk)
    return digest.hexdigest()


def build_download_url(filename: str, revision: str = PIPER_VOICES_REV) -> str:
    return f'https://huggingface.co/{PIPER_VOICES_REPO}/resolve/{revision}/{VOICE_SUBPATH}/{filename}'


def verify_model_dir(dest: Path) -> dict[str, str]:
    verified: dict[str, str] = {}
    for filename, meta in MODEL_FILES.items():
        target = dest / filename
        if not target.is_file():
            raise FileNotFoundError(f'Missing TTS model file: {target}')
        actual_sha = file_sha256(target)
        expected_sha = str(meta['sha256'])
        if actual_sha != expected_sha:
            raise ValueError(f'SHA-256 mismatch for {filename}: got {actual_sha}, expected {expected_sha}')
        verified[filename] = actual_sha
    return verified


def download_and_verify(dest: Path, *, revision: str = PIPER_VOICES_REV, timeout: int = 120) -> dict[str, str]:
    dest.mkdir(parents=True, exist_ok=True)
    verified: dict[str, str] = {}
    for filename, meta in MODEL_FILES.items():
        target = dest / filename
        expected_sha = str(meta['sha256'])
        if target.is_file() and file_sha256(target) == expected_sha:
            verified[filename] = expected_sha
            continue

        url = build_download_url(filename, revision=revision)
        temp_path = dest / f'.{filename}.download'
        digest = hashlib.sha256()
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'uth-library-tts-downloader/1.0'})
            with urllib.request.urlopen(request, timeout=timeout) as response, temp_path.open('wb') as out:
                while True:
                    chunk = response.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    out.write(chunk)
                    digest.update(chunk)
            actual_sha = digest.hexdigest()
            if actual_sha != expected_sha:
                raise ValueError(f'SHA-256 mismatch for {filename}: got {actual_sha}, expected {expected_sha}')
            os.replace(temp_path, target)
            try:
                os.chmod(target, 0o644)
            except OSError:
                pass
            verified[filename] = actual_sha
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
    return verified


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Download and verify pinned Piper Vietnamese TTS model files.')
    parser.add_argument('--dest', type=Path, required=True, help='Target directory for the .onnx and .onnx.json files.')
    parser.add_argument('--verify-only', action='store_true', help='Verify existing files without downloading.')
    parser.add_argument('--timeout', type=int, default=120, help='HTTP timeout per file in seconds.')
    args = parser.parse_args(argv)

    if args.verify_only:
        verified = verify_model_dir(args.dest)
    else:
        verified = download_and_verify(args.dest, timeout=args.timeout)
    for name, sha in verified.items():
        print(f'Verified {name} (sha256={sha})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
