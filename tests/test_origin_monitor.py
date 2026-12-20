"""The local monitoring hook must fail closed and never echo an upstream body."""

import json

import httpx
import pytest

from scripts.check_origin import check, loopback_url


@pytest.fixture
def probes():
    return {
        "/health": {
            "status": "ok",
            "database": True,
            "database_engine": "postgresql",
            "capabilities": {
                "vectors": {"configured": True, "storage": "server", "ready": True},
                "llm_provider": "ollama",
                "llm_degraded": False,
            },
        },
        "/ready": {
            "status": "ready",
            "cluster": "qa",
            "node": "laptop",
            "checks": {"database": True, "model": True},
        },
    }


def sample(probes, *, require_catalog=False):
    def handler(request):
        data = probes[request.url.path]
        return (
            data if isinstance(data, httpx.Response) else httpx.Response(200, json=data)
        )

    with httpx.Client(
        base_url="http://127.0.0.1", transport=httpx.MockTransport(handler)
    ) as client:
        return check(
            client,
            cluster="qa",
            node="laptop",
            require_vectors=True,
            require_ollama=True,
            require_catalog=require_catalog,
        )


def test_monitor_stops_after_shared_probe_limit(probes):
    probes["/health"] = httpx.Response(429, text="private details")
    assert sample(probes) == {
        "ok": False, "http": {"/health": 429}, "alerts": ["/health:rate_limited"]
    }


def test_deployment_can_require_catalog_warmup(probes):
    for status in (None, "warming", "failed", "disabled", "ready"):
        probes["/health"]["capabilities"]["catalog_warmup"] = status
        assert sample(probes)["ok"]
        assert sample(probes, require_catalog=True)["ok"] == (status == "ready")


def test_monitor_detects_identity_and_inference_changes(probes):
    assert sample(probes)["ok"]
    probes["/health"]["capabilities"]["llm_degraded"] = True
    probes["/health"]["capabilities"]["vectors"]["ready"] = False
    probes["/ready"].update(node="instabox", cluster="other")
    result = sample(probes)
    assert not result["ok"]
    assert set(result["alerts"]) == {
        "inference_degraded_or_unknown",
        "vector_index_not_ready",
        "wrong_cluster",
        "wrong_node",
    }


@pytest.mark.parametrize(
    "bad",
    [
        httpx.Response(302, headers={"location": "https://private.example.test"}),
        httpx.Response(503, text="private details"),
        httpx.Response(200, text="private invalid json"),
        ["private details"],
        {"checks": "private details"},
    ],
)
def test_monitor_rejects_bad_replies_without_disclosure(probes, bad):
    probes["/ready"] = bad
    result = sample(probes)
    assert not result["ok"] and result["alerts"]
    assert "private" not in json.dumps(result)


@pytest.mark.parametrize(
    "url", ["https://example.test", "http://reader@127.0.0.1", "http://localhost/api"]
)
def test_monitor_rejects_external_urls_and_credentials(url):
    with pytest.raises(ValueError):
        loopback_url(url)
