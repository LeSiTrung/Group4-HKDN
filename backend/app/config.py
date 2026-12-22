import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')


def clamped_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, '').strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(minimum, min(maximum, value))


def auto_llm_num_thread(configured: int = 0) -> int:
    if configured > 0:
        return max(1, min(64, configured))
    return min(8, max(2, (os.cpu_count() or 4) // 2))


def auto_fastembed_threads(configured: int = 0) -> int:
    if configured > 0:
        return max(1, min(32, configured))
    return min(4, max(2, (os.cpu_count() or 4) // 2))


@dataclass
class Settings:
    data_dir: Path
    testing: bool = False
    secure_cookies: bool = False
    origins: tuple = ('http://localhost:5173', 'http://127.0.0.1:5173', 'http://localhost:8000', 'http://127.0.0.1:8000')
    demo_reservations: bool = False
    circulation: bool = True
    circulation_default_copies: int = 3
    circulation_max_active_loans: int = 5
    circulation_loan_days: int = 14
    circulation_renew_days: int = 7
    circulation_opac_sync: bool = False
    circulation_opac_ttl: int = 180
    llm_keep_alive: str = '30m'
    llm_num_ctx: int = 3072
    llm_num_thread: int = 0
    rag_fastembed_threads: int = 0
    llm_cache_ttl: int = 120
    tts_model_dir: Path | None = None
    # Library rules, article 7 (signed 01/11/2022): 1,000 VND per copy and day overdue. 0 disables fees.
    circulation_late_fee_per_day: int = 1000
    # False: only library staff confirm that a book was handed over or returned.
    circulation_self_service: bool = False
    # Days a reserved copy waits at the desk before the slip is cancelled. 0 keeps it until someone cancels.
    circulation_hold_days: int = 3
    # Highest late fee per copy in VND. 0 means no ceiling.
    circulation_late_fee_max: int = 0

    @property
    def resolved_llm_num_thread(self) -> int:
        return auto_llm_num_thread(self.llm_num_thread)

    @property
    def resolved_fastembed_threads(self) -> int:
        return auto_fastembed_threads(self.rag_fastembed_threads)

    @classmethod
    def load(cls, data_dir=None, testing=False):
        directory = Path(data_dir or os.getenv('DATA_DIR', str(ROOT / 'runtime')))
        if not directory.is_absolute():
            anchored = ROOT / directory
            legacy = Path.cwd() / directory
            if legacy.resolve() != anchored.resolve() and (legacy / 'library.sqlite3').is_file():
                raise RuntimeError('Ambiguous legacy DATA_DIR. Set an absolute path to the existing database before continuing.')
            directory = anchored
        keep_alive = os.getenv('LLM_KEEP_ALIVE', '30m').strip() or '30m'
        raw_tts_dir = os.getenv('TTS_MODEL_DIR', '').strip()
        tts_model_dir = Path(raw_tts_dir).resolve() if raw_tts_dir else None
        return cls(
            directory.resolve(),
            testing,
            os.getenv('COOKIE_SECURE', 'false').lower() == 'true',
            tuple(x.strip().rstrip('/') for x in os.getenv('ALLOWED_ORIGINS', ','.join(cls.origins)).split(',') if x.strip()),
            os.getenv('ENABLE_DEMO_RESERVATIONS', 'false').lower() == 'true',
            os.getenv('ENABLE_CIRCULATION', 'true').lower() != 'false',
            clamped_int('CIRCULATION_DEFAULT_COPIES', 3, 1, 99),
            clamped_int('CIRCULATION_MAX_ACTIVE_LOANS', 5, 1, 20),
            clamped_int('CIRCULATION_LOAN_DAYS', 14, 1, 90),
            clamped_int('CIRCULATION_RENEW_DAYS', 7, 1, 60),
            False,  # Legacy OPAC sync settings cannot enable external lookups.
            clamped_int('CIRCULATION_OPAC_TTL', 180, 30, 1800),
            keep_alive,
            clamped_int('LLM_NUM_CTX', 3072, 1024, 16384),
            clamped_int('LLM_NUM_THREAD', 0, 0, 64),
            clamped_int('RAG_FASTEMBED_THREADS', 0, 0, 32),
            clamped_int('LLM_CACHE_TTL', 120, 0, 86400),
            tts_model_dir,
            clamped_int('CIRCULATION_LATE_FEE_PER_DAY', 1000, 0, 1000000),
            os.getenv('CIRCULATION_SELF_SERVICE', 'false').lower() == 'true',
            clamped_int('CIRCULATION_HOLD_DAYS', 3, 0, 30),
            clamped_int('CIRCULATION_LATE_FEE_MAX', 0, 0, 100000000),
        )
