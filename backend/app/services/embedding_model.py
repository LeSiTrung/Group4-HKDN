"""Load only the local export whose runtime parity and assets were verified."""
import hashlib
import json
import math
import os
from pathlib import Path

from ..config import auto_fastembed_threads

_REPO_ROOT = Path(__file__).resolve().parents[3]
_FP32_ASSETS = {'model.onnx', 'config.json', 'tokenizer.json', 'tokenizer_config.json'}
_INT8_ASSETS = {'model_quantized.onnx', 'config.json', 'tokenizer.json', 'tokenizer_config.json'}


def _family(report):
    """Exports made before the base model was recorded are all MiniLM, and their index name must not change."""
    return 'uth-e5small-' if 'e5-small' in str(report.get('base_model') or '') else 'uth-minilm-'


def _is_finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _parity_passed(value):
    if not isinstance(value, dict):
        return False
    error, cosine = value.get('max_abs_error'), value.get('min_cosine')
    shape = value.get('embedding_shape')
    return (value.get('passed') is True and value.get('dtype') == 'float32'
            and isinstance(shape, list) and len(shape) == 2 and type(shape[0]) is int and shape[0] > 0
            and type(shape[1]) is int and shape[1] == 384
            and _is_finite_number(error) and 0 <= error < 1e-3
            and _is_finite_number(cosine) and 0.999 < cosine <= 1.00001)


def _int8_parity_passed(value):
    if not isinstance(value, dict):
        return False
    mean_cosine = value.get('mean_cosine')
    min_cosine = value.get('min_cosine')
    top5_overlap = value.get('top5_overlap')
    shape = value.get('embedding_shape')
    return (value.get('passed') is True and value.get('dtype') == 'float32'
            and isinstance(shape, list) and len(shape) == 2 and type(shape[0]) is int and shape[0] >= 10
            and type(shape[1]) is int and shape[1] == 384
            and _is_finite_number(mean_cosine) and 0.985 <= mean_cosine <= 1.00001
            and _is_finite_number(min_cosine) and 0.95 <= min_cosine <= 1.00001
            and _is_finite_number(top5_overlap) and 0.85 <= top5_overlap <= 1.00001)


def _valid_hashes(hashes, expected_files):
    if not isinstance(hashes, dict) or set(hashes) != expected_files:
        return False
    return not any(
        not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value)
        for value in hashes.values()
    )


def _resolve_report_path(path):
    raw_text = os.fspath(path)
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ValueError
    raw = Path(raw_text.strip())
    if raw.is_absolute():
        return raw.resolve()
    cwd_candidate = raw.resolve()
    if cwd_candidate.is_file():
        return cwd_candidate
    repo_candidate = (_REPO_ROOT / raw).resolve()
    if repo_candidate.is_file():
        return repo_candidate
    return cwd_candidate


def verify_assets(directory, expected):
    try:
        if {path.name for path in directory.iterdir()} != set(expected):
            raise ValueError
        for name, digest in expected.items():
            with (directory / name).open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                    raise ValueError
    except (OSError, ValueError):
        raise ValueError('Invalid embedding export assets') from None


def verified_export(path):
    try:
        report_path = _resolve_report_path(path)
        report = json.loads(report_path.read_text(encoding='utf-8'))
        if (not isinstance(report, dict)
                or report.get('passed') is not True
                or type(report.get('max_seq_length')) is not int or report.get('max_seq_length') != 128
                or report.get('pooling') != 'attention-mask mean'
                or report.get('normalized') is not True):
            raise ValueError
        hashes = report['artifact_sha256']
        if _valid_hashes(hashes, _FP32_ASSETS):
            if (not _parity_passed(report.get('fastembed'))
                    or not isinstance(report.get('onnx_batches'), list) or not report['onnx_batches']
                    or not all(_parity_passed(row) for row in report['onnx_batches'])):
                raise ValueError
            directory = report_path.parent / 'onnx' / 'model'
            model_file = 'model.onnx'
            quantization = 'fp32'
        elif _valid_hashes(hashes, _INT8_ASSETS):
            fastembed_report = report.get('fastembed')
            if (not isinstance(fastembed_report, dict)
                    or fastembed_report.get('passed') is not True
                    or not _int8_parity_passed(report.get('ort_parity'))
                    or not _int8_parity_passed(fastembed_report.get('parity_vs_fp32_fastembed'))):
                raise ValueError
            directory = report_path.parent / 'export-int8' / 'model'
            model_file = 'model_quantized.onnx'
            quantization = 'int8'
        else:
            raise ValueError
        verify_assets(directory, hashes)
        config = json.loads((directory / 'config.json').read_text(encoding='utf-8'))
        tokenizer = json.loads((directory / 'tokenizer_config.json').read_text(encoding='utf-8'))
        tokens = json.loads((directory / 'tokenizer.json').read_text(encoding='utf-8'))
        if (not isinstance(config, dict) or not isinstance(tokenizer, dict) or not isinstance(tokens, dict)
                or type(config.get('hidden_size')) is not int or config.get('hidden_size') != 384
                or type(tokenizer.get('model_max_length')) is not int or tokenizer.get('model_max_length') != 128
                or not isinstance(tokens.get('truncation'), dict)
                or type(tokens['truncation'].get('max_length')) is not int or tokens['truncation'].get('max_length') != 128):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError('Invalid embedding export report or assets') from None
    identity = hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {
        'name': 'local/' + _family(report) + identity,
        'directory': directory,
        'hashes': hashes,
        'model_file': model_file,
        'quantization': quantization,
    }


def _resolve_threads(threads):
    if threads is not None and threads > 0:
        return auto_fastembed_threads(threads)
    env_raw = os.getenv('RAG_FASTEMBED_THREADS', '').strip()
    if env_raw:
        try:
            return auto_fastembed_threads(int(env_raw))
        except ValueError:
            pass
    return auto_fastembed_threads(0)


def load_local_model(export, threads=None):
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType
    verify_assets(export['directory'], export['hashes'])
    model_file = export.get('model_file', 'model.onnx')
    if not any(row['model'] == export['name'] for row in TextEmbedding.list_supported_models()):
        TextEmbedding.add_custom_model(model=export['name'], pooling=PoolingType.MEAN, normalization=True,
            sources=ModelSource(hf='local/unused-offline'), dim=384, model_file=model_file, output_name='last_hidden_state')
    return TextEmbedding(model_name=export['name'], specific_model_path=str(export['directory']),
        local_files_only=True, threads=_resolve_threads(threads), providers=['CPUExecutionProvider'], cuda=False)
