"""Runtime LLM provider & FreeLLMAPI gateway configuration service (hot-swappable, zero secret leaks)."""
from __future__ import annotations

import json
import time
import urllib.request
from pathlib import Path
from typing import Any

from project import config
from web.backend.security_guard import safe_urlopen, validate_public_http_url
from web.backend.workspace import WEB_DATA_DIR, ensure_workspace

LLM_CFG_PATH = WEB_DATA_DIR / "llm_runtime.json"

PRESETS = [
    {
        "id": "default",
        "label": "默认配置（NVIDIA NIM / 服务端密钥）",
        "base_url": config.BASE_URL,
        "model": config.MODEL,
        "hint": "默认走 NVIDIA NIM 官方接口，使用 .secrets/nvidia.key（支持上方 30+ 免费模型热切换）",
    },
    {
        "id": "freellmapi",
        "label": "FreeLLMAPI 本地免费聚合网关",
        "base_url": "http://localhost:3001/v1",
        "model": "auto",
        "hint": "配合 tashfeenahmed/freellmapi 本地容器使用，自动聚合多厂免费额度与 429 故障转移",
    },
    {
        "id": "custom",
        "label": "自定义 OpenAI 兼容端点",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "hint": "兼容 Groq / OpenRouter / DeepSeek / 硅基流动 / Ollama 等标准 /v1 接口",
    },
]

_DEFAULT_BASE_URL = config.BASE_URL
_DEFAULT_MODEL = config.MODEL


def _mask_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return "(使用默认服务端 NVIDIA 密钥)"
    if len(k) <= 8:
        return "****"
    return f"{k[:4]}****{k[-4:]}"


def _read_saved() -> dict[str, Any]:
    ensure_workspace()
    if LLM_CFG_PATH.exists():
        try:
            return json.loads(LLM_CFG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "preset": "default",
        "base_url": _DEFAULT_BASE_URL,
        "model": _DEFAULT_MODEL,
        "api_key": "",
    }


def apply_runtime_config() -> dict[str, Any]:
    saved = _read_saved()
    config.BASE_URL = saved.get("base_url") or _DEFAULT_BASE_URL
    config.MODEL = saved.get("model") or _DEFAULT_MODEL
    config.RUNTIME_API_KEY_OVERRIDE = saved.get("api_key") or None
    return get_public_config()


def get_public_config() -> dict[str, Any]:
    saved = _read_saved()
    cached = saved.get("cached_models") or []
    cur_model = saved.get("model") or _DEFAULT_MODEL
    if cur_model and cur_model not in cached:
        cached = [cur_model, *cached]
    custom_key = (saved.get("api_key") or "").strip()
    server_key = ""
    if not custom_key:
        try:
            server_key = config.get_api_key().strip()
        except Exception:
            server_key = ""
    has_effective_key = bool(custom_key or server_key)
    if custom_key:
        masked = _mask_key(custom_key)
    elif server_key:
        masked = f"服务端内置 {_mask_key(server_key)}"
    else:
        masked = "未配置密钥"
    return {
        "preset": saved.get("preset", "default"),
        "base_url": saved.get("base_url") or _DEFAULT_BASE_URL,
        "model": cur_model,
        "has_custom_key": bool(custom_key),
        "has_effective_key": has_effective_key,
        "masked_key": masked,
        "cached_models": cached,
        "presets": PRESETS,
    }


def save_runtime_config(
    *,
    preset: str,
    base_url: str,
    model: str,
    api_key: str | None = None,
    clear_custom_key: bool = False,
    cached_models: list[str] | None = None,
) -> dict[str, Any]:
    ensure_workspace()
    cur = _read_saved()
    new_url = (base_url or _DEFAULT_BASE_URL).strip().rstrip("/")
    validate_public_http_url(new_url, allow_local_freellmapi=True)
    prev_url = (cur.get("base_url") or "").strip().rstrip("/")
    supplied_key = api_key.strip() if api_key is not None and api_key.strip() else ""
    if clear_custom_key:
        new_key = ""
    elif supplied_key:
        new_key = supplied_key
    elif new_url == prev_url:
        new_key = cur.get("api_key", "")
    else:
        # Switching to a different gateway URL without supplying a key never reuses an old gateway's key
        new_key = ""
    if cached_models is not None:
        new_cached = [str(x).strip() for x in cached_models if str(x).strip()]
    elif new_url == prev_url:
        new_cached = cur.get("cached_models") or []
    else:
        new_cached = []
    data = {
        "preset": preset or "custom",
        "base_url": new_url,
        "model": (model or _DEFAULT_MODEL).strip(),
        "api_key": new_key,
        "cached_models": new_cached,
    }
    LLM_CFG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return apply_runtime_config()


def test_connection(base_url: str, model: str, api_key: str | None = None) -> dict[str, Any]:
    """Probe /models endpoint on the target OpenAI-compatible gateway (SSRF-checked & zero key leakage)."""
    saved = _read_saved()
    saved_url = (saved.get("base_url") or _DEFAULT_BASE_URL).strip().rstrip("/")
    eff_url = (base_url or saved_url).strip().rstrip("/")
    validate_public_http_url(eff_url, allow_local_freellmapi=True)

    # CRITICAL SECURITY INVARIANT: Never send server's stored API key to a different/unknown base_url!
    supplied_key = (api_key or "").strip()
    if supplied_key:
        eff_key = supplied_key
    elif eff_url == saved_url:
        eff_key = (saved.get("api_key") or "").strip()
        if not eff_key:
            try:
                eff_key = config.get_api_key()
            except Exception:
                eff_key = ""
    else:
        eff_key = ""

    models_url = f"{eff_url}/models"
    t0 = time.time()
    try:
        headers = {"User-Agent": "CleanVault-DataVerse/2.0"}
        if eff_key:
            headers["Authorization"] = f"Bearer {eff_key}"
        req = urllib.request.Request(models_url, headers=headers)
        with safe_urlopen(req, timeout=6, allow_local_freellmapi=True) as resp:
            ms = int((time.time() - t0) * 1000)
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
            models = sorted(
                {str(m.get("id")).strip() for m in (body.get("data") or []) if isinstance(m, dict) and m.get("id")}
            )
            # Cache discovered models when probing the currently configured endpoint (or keep ready for inline picker)
            if models and eff_url == (saved.get("base_url") or _DEFAULT_BASE_URL).strip().rstrip("/"):
                saved["cached_models"] = models
                LLM_CFG_PATH.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
            return {
                "ok": True,
                "status": resp.status,
                "latency_ms": ms,
                "endpoint": models_url,
                "available_models_count": len(models),
                "sample_models": models,
                "message": f"连通成功（{ms}ms，发现 {len(models)} 个可用模型）",
            }
    except Exception as exc:
        ms = int((time.time() - t0) * 1000)
        return {
            "ok": False,
            "status": 0,
            "latency_ms": ms,
            "endpoint": models_url,
            "available_models_count": 0,
            "sample_models": [],
            "message": f"连接失败：{exc}",
        }
