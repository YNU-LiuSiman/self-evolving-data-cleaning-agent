"""Automated security regression suite for CleanVault Observatory Web API."""
from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient

from web.backend import app as web_app
from web.backend import security_guard
from web.backend.services import llm_config_service


@pytest.fixture()
def isolated_guard(monkeypatch: pytest.MonkeyPatch, tmp_path):
    quota_file = tmp_path / "daily_quota.json"
    monkeypatch.setenv("CLEANVAULT_ACCESS_CODE", "TEST-CODE-2026")
    monkeypatch.setattr(security_guard, "QUOTA_FILE", quota_file)
    monkeypatch.setattr(security_guard, "DAILY_LLM_LIMIT", 3)
    monkeypatch.setattr(security_guard, "MAX_CONCURRENT_LLM", 2)
    monkeypatch.setattr(security_guard, "_ACTIVE_DISTILL_COUNT", 0)
    return quota_file


def test_public_readonly_and_auth_gating(isolated_guard):
    client = TestClient(web_app.app)

    # 1. Read-only showcase endpoints return 200 without passcode
    for path in (
        "/api/health",
        "/api/auth/status",
        "/api/universe",
        "/api/vault",
        "/api/history",
        "/api/analytics/overview",
        "/api/security/presets",
        "/api/llm/config",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"Expected 200 on {path}, got {resp.status_code}: {resp.text}"

    assert client.get("/api/auth/status").json()["unlocked"] is False

    # instant mode Red-Team stays public (zero LLM tokens)
    sec_instant = client.post(
        "/api/security/attack",
        json={"scenario_id": "scenario_1_prompt_injection", "payload": {}},
    )
    assert sec_instant.status_code == 200

    # 2. Protected AI / mutating endpoints reject unauthenticated callers with 401
    protected_calls = [
        ("POST", "/api/clean/jobs", {"dataset_id": "beers_2"}),
        ("GET", "/api/clean/stream?dataset_id=beers_2", None),
        ("GET", "/api/distill/stream?run_id=fake_run", None),
        ("POST", "/api/llm/config", {"preset": "default", "base_url": "https://api.openai.com/v1", "model": "gpt-4o"}),
        ("POST", "/api/llm/test", {"base_url": "https://api.openai.com/v1", "model": "gpt-4o"}),
        ("POST", "/api/workspace/reset", None),
        ("POST", "/api/universe/fetch-url", {"url": "https://api.github.com"}),
        ("POST", "/api/vault/preferences", {"text": "test"}),
        ("POST", "/api/security/attack", {"scenario_id": "scenario_3_stealth_logic_poison", "payload": {"mode": "live"}}),
    ]
    for method, path, body in protected_calls:
        resp = client.request(method, path, json=body)
        assert resp.status_code == 401, f"Expected 401 on {method} {path}, got {resp.status_code}"

    # 3. Wrong passcode fails with 401; correct passcode unlocks via HttpOnly cookie
    bad = client.post("/api/auth/unlock", json={"passcode": "wrong"})
    assert bad.status_code == 401

    ok = client.post("/api/auth/unlock", json={"passcode": "TEST-CODE-2026"})
    assert ok.status_code == 200
    assert ok.json()["unlocked"] is True
    assert client.get("/api/auth/status").json()["unlocked"] is True

    # Lock revokes access
    locked = client.post("/api/auth/lock")
    assert locked.status_code == 200
    assert client.get("/api/auth/status").json()["unlocked"] is False
    assert client.post("/api/workspace/reset").status_code == 401


def test_ssrf_firewall_blocks_private_and_imds(isolated_guard):
    blocked_urls = [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:2096/v1",
        "http://localhost:8000/api/vault",
        "http://10.0.0.1/admin",
        "file:///etc/passwd",
    ]
    for u in blocked_urls:
        with pytest.raises(ValueError):
            security_guard.validate_public_http_url(u, allow_local_freellmapi=False)

    # FreeLLMAPI narrow exception works ONLY for port 3001 on LLM endpoints
    assert security_guard.validate_public_http_url("http://127.0.0.1:3001/v1", allow_local_freellmapi=True)
    with pytest.raises(ValueError):
        security_guard.validate_public_http_url("http://127.0.0.1:3001/v1", allow_local_freellmapi=False)
    with pytest.raises(ValueError):
        security_guard.validate_public_http_url("http://127.0.0.1:8000/v1", allow_local_freellmapi=True)


def test_llm_test_never_leaks_server_key_to_foreign_url(monkeypatch: pytest.MonkeyPatch, tmp_path):
    cfg_path = tmp_path / "llm_config.json"
    cfg_path.write_text(
        json.dumps({"base_url": "https://official.example.com/v1", "model": "m1", "api_key": "sk-server-secret"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(llm_config_service, "LLM_CFG_PATH", cfg_path)
    monkeypatch.setattr(security_guard, "validate_public_http_url", lambda url, allow_local_freellmapi=False: url)
    monkeypatch.setattr(llm_config_service, "validate_public_http_url", lambda url, allow_local_freellmapi=False: url)

    captured_headers: list[dict[str, str]] = []

    class _FakeResp:
        status = 200

        def read(self) -> bytes:
            return json.dumps({"data": [{"id": "fake-model"}]}).encode("utf-8")

    @contextmanager
    def _fake_urlopen(req, timeout=6, allow_local_freellmapi=False):
        captured_headers.append(dict(req.header_items()))
        yield _FakeResp()

    monkeypatch.setattr(llm_config_service, "safe_urlopen", _fake_urlopen)

    # Probing an unknown external URL without supplying a new key MUST NOT attach server's secret key
    res = llm_config_service.test_connection("https://attacker.example.net/v1", "m1", None)
    assert res["ok"] is True
    assert captured_headers
    hdr_lower = {k.lower(): v for k, v in captured_headers[-1].items()}
    assert "authorization" not in hdr_lower

    # Probing the SAME saved URL without typing a key still uses the server key cleanly
    res_same = llm_config_service.test_connection("https://official.example.com/v1", "m1", None)
    assert res_same["ok"] is True
    hdr_same_lower = {k.lower(): v for k, v in captured_headers[-1].items()}
    assert hdr_same_lower.get("authorization") == "Bearer sk-server-secret"


def test_quota_and_concurrency_breaker(isolated_guard):
    # Concurrency cap = 2
    with pytest.raises(Exception) as exc_conc:
        security_guard.check_and_consume_llm_quota(active_clean_jobs=2)
    assert getattr(exc_conc.value, "status_code", None) == 429

    # Daily limit = 3
    for idx in range(3):
        out = security_guard.check_and_consume_llm_quota(active_clean_jobs=0)
        assert out["used_today"] == idx + 1
    with pytest.raises(Exception) as exc_daily:
        security_guard.check_and_consume_llm_quota(active_clean_jobs=0)
    assert getattr(exc_daily.value, "status_code", None) == 429
