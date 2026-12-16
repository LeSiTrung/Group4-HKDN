import ssl
from pathlib import Path

import pytest
from app.database.shared import validate
from psycopg.conninfo import conninfo_to_dict


@pytest.mark.parametrize("suffix", ["", "?sslmode=require", "?sslmode=disable"])
def test_pooler_requires_verified_tls(suffix):
    host = "aws-1-ap-southeast-1.pooler.supabase.com"
    url = f"postgresql://postgres.example:p%40ss%23word@{host}:5432/postgres{suffix}"
    config = conninfo_to_dict(validate(url))
    assert config["host"] == host
    assert config["password"] == "p@ss#word"
    assert config["sslmode"] == "verify-full"
    ca = Path(config["sslrootcert"])
    assert ca.is_absolute()
    ctx = ssl.create_default_context(cafile=str(ca))
    assert ctx.cert_store_stats()["x509_ca"] == 1


def test_other_databases_do_not_inherit_supabase_ca():
    local = "postgresql://127.0.0.1/qa"
    assert validate(local) == local
    with pytest.raises(ValueError):
        validate("postgresql://example.pooler.supabase.com.invalid/postgres")
