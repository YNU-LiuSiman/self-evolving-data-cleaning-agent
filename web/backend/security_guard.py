"""Web security guardrails: Passcode auth, SSRF IP firewall, concurrency cap & daily LLM quota breaker."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Request

from project import config
from web.backend.workspace import WEB_DATA_DIR, ensure_workspace

PASSCODE_FILE = config.ROOT / ".secrets" / "demo_passcode.txt"
QUOTA_FILE = WEB_DATA_DIR / "daily_quota.json"
COOKIE_NAME = "cleanvault_session"
SESSION_TTL_S = 86400  # 24h

MAX_CONCURRENT_LLM = int(os.environ.get("CLEANVAULT_MAX_CONCURRENT", "2"))
DAILY_LLM_LIMIT = int(os.environ.get("CLEANVAULT_DAILY_LIMIT", "80"))

_GUARD_LOCK = threading.Lock()
_ACTIVE_DISTILL_COUNT = 0


def get_passcode() -> str:
    """Return configured demo passcode (env CLEANVAULT_ACCESS_CODE > .secrets/demo_passcode.txt)."""
    env_code = (os.environ.get("CLEANVAULT_ACCESS_CODE") or "").strip()
    if env_code:
        return env_code
    if PASSCODE_FILE.exists():
        val = PASSCODE_FILE.read_text(encoding="utf-8").strip()
        if val:
            return val
    # Auto-provision a clean per-deployment passcode if missing (never committed to git)
    PASSCODE_FILE.parent.mkdir(parents=True, exist_ok=True)
    generated = f"CV-{secrets.token_hex(4).upper()}"
    PASSCODE_FILE.write_text(generated + "\n", encoding="utf-8")
    try:
        os.chmod(PASSCODE_FILE, 0o600)
    except Exception:
        pass
    return generated


def _signing_key() -> bytes:
    code = get_passcode()
    return hashlib.sha256(f"{code}:cleanvault_v2_hmac".encode("utf-8")).digest()


def issue_session_token() -> str:
    exp = int(time.time()) + SESSION_TTL_S
    msg = str(exp).encode("utf-8")
    sig = hmac.new(_signing_key(), msg, hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def verify_session_token(token: str | None) -> bool:
    if not token or "." not in token:
        return False
    parts = token.strip().split(".", 1)
    if len(parts) != 2:
        return False
    exp_str, sig = parts
    try:
        exp = int(exp_str)
    except ValueError:
        return False
    if exp < int(time.time()):
        return False
    expected = hmac.new(_signing_key(), exp_str.encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def verify_passcode(candidate: str | None) -> bool:
    cand = (candidate or "").strip()
    if not cand:
        return False
    return hmac.compare_digest(cand, get_passcode())


def is_auth_required() -> bool:
    """Return False when explicitly disabled for trusted campus/intranet deployment."""
    val = (os.environ.get("CLEANVAULT_AUTH_REQUIRED", "1") or "1").strip().lower()
    return val not in ("0", "false", "no", "off")


def is_request_unlocked(request: Request) -> bool:
    if not is_auth_required():
        return True
    header_tok = request.headers.get("X-Demo-Token") or request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if verify_passcode(header_tok) or verify_session_token(header_tok):
        return True
    cookie_tok = request.cookies.get(COOKIE_NAME)
    if verify_session_token(cookie_tok):
        return True
    return False


def require_unlocked(request: Request) -> None:
    if not is_auth_required():
        return
    if not is_request_unlocked(request):
        raise HTTPException(
            status_code=401,
            detail="当前为公开只读展示模式：请输入演示口令解锁 AI 运行与编辑权限（浏览器仅需输入一次）",
        )


def _load_quota_unlocked() -> dict[str, Any]:
    ensure_workspace()
    today = time.strftime("%Y-%m-%d")
    if QUOTA_FILE.exists():
        try:
            data = json.loads(QUOTA_FILE.read_text(encoding="utf-8"))
            if data.get("date") == today:
                return data
        except Exception:
            pass
    return {"date": today, "used": 0}


def get_quota_status(active_clean_jobs: int = 0) -> dict[str, Any]:
    with _GUARD_LOCK:
        q = _load_quota_unlocked()
        active_total = active_clean_jobs + _ACTIVE_DISTILL_COUNT
        return {
            "date": q["date"],
            "used_today": int(q.get("used", 0)),
            "daily_limit": DAILY_LLM_LIMIT,
            "remaining_today": max(0, DAILY_LLM_LIMIT - int(q.get("used", 0))),
            "active_llm_jobs": active_total,
            "max_concurrent_llm": MAX_CONCURRENT_LLM,
        }


def check_and_consume_llm_quota(active_clean_jobs: int = 0) -> dict[str, Any]:
    """Enforce global concurrency limit and daily LLM call budget."""
    with _GUARD_LOCK:
        active_total = active_clean_jobs + _ACTIVE_DISTILL_COUNT
        if active_total >= MAX_CONCURRENT_LLM:
            raise HTTPException(
                status_code=429,
                detail=f"并发保护已触发：当前已有 {active_total} 个后台 AI 任务正在执行（上限 {MAX_CONCURRENT_LLM}），请等待完成后再试",
            )
        q = _load_quota_unlocked()
        used = int(q.get("used", 0))
        if used >= DAILY_LLM_LIMIT:
            raise HTTPException(
                status_code=429,
                detail=f"今日 AI 预算已达上限（{used}/{DAILY_LLM_LIMIT} 次），已自动熔断保护 API 额度；只读浏览与历史重放仍可正常使用",
            )
        q["used"] = used + 1
        QUOTA_FILE.write_text(json.dumps(q, ensure_ascii=False), encoding="utf-8")
        return {"used_today": q["used"], "daily_limit": DAILY_LLM_LIMIT}


def enter_distill_slot(active_clean_jobs: int = 0) -> None:
    global _ACTIVE_DISTILL_COUNT
    check_and_consume_llm_quota(active_clean_jobs=active_clean_jobs)
    with _GUARD_LOCK:
        _ACTIVE_DISTILL_COUNT += 1


def leave_distill_slot() -> None:
    global _ACTIVE_DISTILL_COUNT
    with _GUARD_LOCK:
        _ACTIVE_DISTILL_COUNT = max(0, _ACTIVE_DISTILL_COUNT - 1)


_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _is_forbidden_ip(ip_str: str, *, allow_fake_ip_dns: bool = False) -> bool:
    ip = ipaddress.ip_address(ip_str)
    if allow_fake_ip_dns and ip.version == 4 and ip in _FAKE_IP_NET:
        # Local Clash/Sing-box TUN Fake-IP DNS maps public domains onto 198.18.0.0/15;
        # literal IP URLs (http://198.18.x.x) and all RFC1918/loopback/IMDS remain blocked.
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_http_url(url: str, *, allow_local_freellmapi: bool = False) -> str:
    """Strictly validate outbound URLs against SSRF (blocks localhost, RFC1918 private nets, Azure IMDS 169.254.169.254)."""
    raw = (url or "").strip()
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("仅支持 http:// 或 https:// 协议的公开地址")
    if parsed.username or parsed.password:
        raise ValueError("URL 中禁止嵌入用户名/密码凭据")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL 缺少有效主机名")

    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    # Explicit narrow opt-in ONLY for local FreeLLMAPI container on port 3001
    if allow_local_freellmapi and host in ("localhost", "127.0.0.1") and port == 3001:
        return raw

    if (
        host in ("localhost", "localhost.localdomain")
        or host.endswith(".local")
        or host.endswith(".internal")
        or host.endswith(".arpa")
    ):
        raise ValueError(f"SSRF 安全拦截：禁止访问本地或内网域名 ({host})")

    allow_fake_ip_dns = (not _is_ip_literal(host)) and ("." in host)

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"域名解析失败 ({host}): {exc}") from exc

    if not infos:
        raise ValueError(f"无法解析目标主机 ({host})")

    for info in infos:
        ip_str = info[4][0].split("%")[0]
        if _is_forbidden_ip(ip_str, allow_fake_ip_dns=allow_fake_ip_dns):
            raise ValueError(f"SSRF 安全拦截：目标 {host} 解析到受保护的内网/回环/云元数据 IP ({ip_str})")

    return raw


class SafeNoPrivateRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Prevent HTTP 301/302 redirects from jumping onto private/IMDS IPs."""

    def __init__(self, allow_local_freellmapi: bool = False) -> None:
        self.allow_local_freellmapi = allow_local_freellmapi

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        validate_public_http_url(newurl, allow_local_freellmapi=self.allow_local_freellmapi)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def safe_urlopen(req: urllib.request.Request, *, timeout: int = 10, allow_local_freellmapi: bool = False):
    validate_public_http_url(req.full_url, allow_local_freellmapi=allow_local_freellmapi)
    opener = urllib.request.build_opener(SafeNoPrivateRedirectHandler(allow_local_freellmapi=allow_local_freellmapi))
    return opener.open(req, timeout=timeout)
