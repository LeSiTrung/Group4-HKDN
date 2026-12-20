import pytest

from scripts.benchmark_load import loopback_url, summarize


@pytest.mark.parametrize('url',[
    'https://library.example/', 'http://127.0.0.1.evil.test',
    'http://user:secret@127.0.0.1:8000', 'http://127.0.0.1:8000/api',
    'http://127.0.0.1:8000?token=secret', 'http://127.0.0.1:8000/#chat',
])
def test_load_test_rejects_non_loopback_or_credential_urls(url):
    with pytest.raises(ValueError):
        loopback_url(url)


def test_load_summary_counts_wrong_answers_and_rate_limits_as_failures():
    rows=[{'elapsed_ms':10,'http_status':200,'ok':True,'mode':'faq'},
          {'elapsed_ms':30,'http_status':200,'ok':False,'mode':'fallback'},
          {'elapsed_ms':20,'http_status':429,'ok':False,'mode':None}]
    result=summarize(rows,2)
    assert result['requests']==3 and result['successful']==1 and result['failed']==2
    assert result['http_statuses']=={'200':2,'429':1}
    assert result['modes']=={'faq':1,'fallback':1}
    assert result['p50_ms']==20 and result['p95_ms']==29
    assert result['requests_per_second']==1.5


def test_catalog_gate_requires_every_run_and_matches_reference_payload():
    from scripts.catalog_gate import EXPECTED, passed

    def trial():
        return {
            path: {
                "probes": [{"ok": True, "mode": digest} for _ in range(4)],
                "phases": [
                    {"users": users, "failed": 0, "modes": {digest: 100}, "p95_ms": 500}
                    for users in (10, 25, 50)
                ],
            } for path, digest in EXPECTED.items()
        }

    runs = [trial() for _ in range(5)]
    assert passed(runs)
    assert not passed(runs[:4])
    phase = runs[-1]["/api/catalog?q=Python"]["phases"][-1]
    phase["p95_ms"] = 500.01
    assert not passed(runs)
    phase["p95_ms"] = 499
    phase["failed"] = 1
    assert not passed(runs)
    phase["failed"] = 0
    phase["modes"] = {"changed": 100}
    assert not passed(runs)


@pytest.mark.parametrize(
    ('dsn', 'env'),
    [
        ('host=127.0.0.1 port=55432 dbname=postgres user=qa', {}),
        ('host=db.example.test port=55432 dbname=postgres user=qa', {'UTH_BENCHMARK_DISPOSABLE_PG': '1'}),
        ('host=127.0.0.1 dbname=postgres user=qa', {'UTH_BENCHMARK_DISPOSABLE_PG': '1'}),
        ('host=127.0.0.1 port=55432 dbname=postgres user=qa hostaddr=192.0.2.1', {'UTH_BENCHMARK_DISPOSABLE_PG': '1'}),
        ('host=127.0.0.1 port=55432 dbname=postgres user=qa', {'UTH_BENCHMARK_DISPOSABLE_PG': '1','PGSERVICE':'fixture'}),
    ],
)
def test_local_benchmark_refuses_ambiguous_database_target(dsn, env):
    from scripts.benchmark_isolated import require_disposable_postgres

    with pytest.raises(ValueError):
        require_disposable_postgres(dsn, env)


def test_local_benchmark_accepts_explicit_disposable_loopback_target():
    from scripts.benchmark_isolated import require_disposable_postgres

    require_disposable_postgres(
        'postgresql://qa@127.0.0.1:55432/postgres',
        {'UTH_BENCHMARK_DISPOSABLE_PG': '1'},
    )
