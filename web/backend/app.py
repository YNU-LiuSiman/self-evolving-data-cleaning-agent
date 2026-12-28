"""CleanVault Observatory FastAPI Server (SSE streaming + Zero-Trust Vault + Red-Team Arena + Analytics)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from web.backend.security_guard import (
    COOKIE_NAME,
    SESSION_TTL_S,
    check_and_consume_llm_quota,
    get_quota_status,
    is_auth_required,
    is_request_unlocked,
    issue_session_token,
    require_unlocked,
    verify_passcode,
)
from web.backend.services import (
    analytics_service,
    cleaning_service,
    distill_service,
    llm_config_service,
    security_service,
    universe_service,
    vault_service,
)
from web.backend.workspace import ensure_workspace, reset_to_baseline

app = FastAPI(title="CleanVault Observatory API", version="2.0.0")

ALLOWED_ORIGINS = [
    "http://cleanvault.mddcommunity.top",
    "https://cleanvault.mddcommunity.top",
    "http://cleanvault.mddcommunity.top:80",
    "https://cleanvault.mddcommunity.top:80",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _on_startup() -> None:
    ensure_workspace()
    llm_config_service.apply_runtime_config()


class LlmConfigReq(BaseModel):
    preset: str = "default"
    base_url: str
    model: str
    api_key: str | None = None
    clear_custom_key: bool = False
    cached_models: list[str] | None = None


class LlmTestReq(BaseModel):
    base_url: str
    model: str
    api_key: str | None = None


class UnlockReq(BaseModel):
    passcode: str


@app.get("/api/auth/status")
def auth_status(request: Request) -> dict[str, Any]:
    return {
        "unlocked": is_request_unlocked(request),
        "auth_required": is_auth_required(),
        "quota": get_quota_status(active_clean_jobs=cleaning_service.active_clean_job_count()),
    }


@app.post("/api/auth/unlock")
def auth_unlock(req: UnlockReq, request: Request, response: Response) -> dict[str, Any]:
    if not verify_passcode(req.passcode):
        raise HTTPException(status_code=401, detail="访问口令错误，请重试（或继续使用只读模式浏览与重放历史）")
    token = issue_session_token()
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_S,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )
    return {
        "unlocked": True,
        "token": token,
        "quota": get_quota_status(active_clean_jobs=cleaning_service.active_clean_job_count()),
    }


@app.post("/api/auth/lock")
def auth_lock(response: Response) -> dict[str, Any]:
    response.delete_cookie(key=COOKIE_NAME, path="/")
    return {"unlocked": False}


@app.get("/api/llm/config")
def get_llm_config() -> dict[str, Any]:
    return llm_config_service.get_public_config()


@app.post("/api/llm/config", dependencies=[Depends(require_unlocked)])
def save_llm_config(req: LlmConfigReq) -> dict[str, Any]:
    try:
        return llm_config_service.save_runtime_config(
            preset=req.preset,
            base_url=req.base_url,
            model=req.model,
            api_key=req.api_key,
            clear_custom_key=req.clear_custom_key,
            cached_models=req.cached_models,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/llm/test", dependencies=[Depends(require_unlocked)])
def test_llm_config(req: LlmTestReq) -> dict[str, Any]:
    try:
        return llm_config_service.test_connection(req.base_url, req.model, req.api_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/health")
def health() -> dict[str, Any]:
    ensure_workspace()
    return {"status": "ok", "service": "CleanVault Observatory"}


@app.post("/api/workspace/reset", dependencies=[Depends(require_unlocked)])
def workspace_reset() -> dict[str, Any]:
    return reset_to_baseline()


# ==================== 0. Public-APIs Resource Universe ====================
class FetchUrlReq(BaseModel):
    url: str
    title: str = ""


@app.get("/api/universe")
def get_universe() -> dict[str, Any]:
    return universe_service.list_universe()


@app.get("/api/universe/{planet_id}/fetch")
def fetch_planet(planet_id: str, force_live: bool = False) -> dict[str, Any]:
    try:
        return universe_service.fetch_planet_data(planet_id, force_live=force_live)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/universe/fetch-url", dependencies=[Depends(require_unlocked)])
def fetch_custom_url(req: FetchUrlReq) -> dict[str, Any]:
    try:
        return universe_service.fetch_arbitrary_public_url(req.url, req.title)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/universe/{planet_id}/raw-csv")
def download_raw_planet_csv(planet_id: str):
    try:
        task, _, _ = cleaning_service.resolve_dataset(planet_id)
        return FileResponse(str(task.dirty_path), filename=f"{planet_id}_raw.csv", media_type="text/csv")
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# ==================== 1. Live Cleaning Studio & Replay History ====================
@app.get("/api/datasets")
def get_datasets() -> dict[str, Any]:
    return cleaning_service.list_datasets()


@app.get("/api/datasets/{dataset_id}/preview")
def get_dataset_preview(dataset_id: str, limit: int = Query(40, ge=5, le=200)) -> dict[str, Any]:
    try:
        return cleaning_service.preview_dataset(dataset_id, limit=limit)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=str(exc))


MAX_UPLOAD_BYTES = 5 * 1024 * 1024


@app.post("/api/datasets/upload", dependencies=[Depends(require_unlocked)])
async def upload_dataset(
    dirty_file: UploadFile = File(...),
    clean_file: UploadFile | None = File(None),
    fd_rules: str = Form(""),
) -> dict[str, Any]:
    dirty_bytes = await dirty_file.read(MAX_UPLOAD_BYTES + 1)
    if len(dirty_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="CSV 文件过大（上限 5 MB）")
    clean_bytes = await clean_file.read(MAX_UPLOAD_BYTES + 1) if clean_file else None
    if clean_bytes and len(clean_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="真值 CSV 文件过大（上限 5 MB）")
    try:
        return cleaning_service.save_uploaded_dataset(
            filename=dirty_file.filename or "uploaded.csv",
            dirty_bytes=dirty_bytes,
            clean_bytes=clean_bytes,
            fd_text=fd_rules,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"CSV parse error: {exc}")


class StartCleanJobReq(BaseModel):
    dataset_id: str
    use_memory: bool = True
    max_rows: int | None = None
    model: str | None = None


@app.post("/api/clean/jobs", dependencies=[Depends(require_unlocked)])
def create_clean_job(req: StartCleanJobReq) -> dict[str, Any]:
    return cleaning_service.start_clean_job(
        dataset_id=req.dataset_id,
        use_memory=req.use_memory,
        max_rows=req.max_rows,
        model_name=req.model,
    )


@app.get("/api/clean/jobs")
def get_clean_jobs() -> dict[str, Any]:
    return cleaning_service.list_clean_jobs()


@app.post("/api/clean/jobs/{job_id}/stop", dependencies=[Depends(require_unlocked)])
def stop_clean_job(job_id: str) -> dict[str, Any]:
    try:
        return cleaning_service.stop_clean_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/clean/stream", dependencies=[Depends(require_unlocked)])
def clean_stream(
    dataset_id: str = "",
    use_memory: bool = True,
    max_rows: int | None = None,
    job_id: str | None = None,
    cursor: int = 0,
    model: str | None = None,
) -> StreamingResponse:
    return StreamingResponse(
        cleaning_service.stream_live_clean(
            dataset_id=dataset_id,
            use_memory=use_memory,
            max_rows=max_rows,
            job_id=job_id,
            cursor=cursor,
            model_name=model,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/history")
def list_history(limit: int = Query(80, ge=1, le=200)) -> dict[str, Any]:
    return cleaning_service.list_history(limit=limit)


@app.get("/api/history/{run_id}")
def get_history_detail(run_id: str) -> dict[str, Any]:
    try:
        return cleaning_service.get_history_detail(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/history/{run_id}/csv")
def download_cleaned_csv(run_id: str):
    try:
        rec = cleaning_service.get_history_detail(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    cpath = rec.get("cleaned_csv_path")
    if not cpath or not Path(cpath).exists():
        raise HTTPException(status_code=404, detail="Cleaned CSV artifact not available for this run")
    return FileResponse(cpath, filename=f"{run_id}_cleaned.csv", media_type="text/csv")


# ==================== 2. Memory Distillation & CEGAR Forge ====================
@app.get("/api/distill/stream", dependencies=[Depends(require_unlocked)])
def distill_stream(run_id: str, run_gate3_live: bool = False, model: str | None = None) -> StreamingResponse:
    return StreamingResponse(
        distill_service.stream_distill_from_run(run_id=run_id, run_gate3_live=run_gate3_live, model_name=model),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/distill/cegar-showcase")
def cegar_showcase() -> dict[str, Any]:
    return distill_service.get_real_cegar_showcase()


# ==================== 3. Tangible Memory Vault (Zero-Trust CRUD + .mempack.json) ====================
class MemoryEditReq(BaseModel):
    memory_type: str = "GUARDRAIL"
    title: str
    trigger_features: dict[str, Any] = {}
    condition: str
    contraindications: str
    recommended_action: str
    code_template: str = ""
    max_change_ratio_hint: float = 0.15
    evidence: str = ""
    confidence: float = 0.45
    reason: str = "Edited in CleanVault Memory Vault"


class StatusChangeReq(BaseModel):
    status: str
    admin_override: bool = False
    note: str = ""


class RollbackReq(BaseModel):
    target_version: int


@app.get("/api/vault")
def get_vault() -> dict[str, Any]:
    return vault_service.list_vault()


@app.post("/api/vault/memories", dependencies=[Depends(require_unlocked)])
def create_memory(req: MemoryEditReq) -> dict[str, Any]:
    return vault_service.create_or_edit_memory(
        memory_id=None,
        payload=req.model_dump(),
        origin="HUMAN_CREATED",
        reason=req.reason,
    )


@app.put("/api/vault/memories/{memory_id}", dependencies=[Depends(require_unlocked)])
def edit_memory(memory_id: str, req: MemoryEditReq) -> dict[str, Any]:
    return vault_service.create_or_edit_memory(
        memory_id=memory_id,
        payload=req.model_dump(),
        origin="HUMAN_EDITED",
        reason=req.reason,
    )


@app.patch("/api/vault/memories/{memory_id}/status", dependencies=[Depends(require_unlocked)])
def patch_status(memory_id: str, req: StatusChangeReq) -> dict[str, Any]:
    try:
        return vault_service.update_memory_status(
            memory_id, req.status, admin_override=req.admin_override, note=req.note
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/vault/memories/{memory_id}/rollback", dependencies=[Depends(require_unlocked)])
def rollback_mem(memory_id: str, req: RollbackReq) -> dict[str, Any]:
    try:
        return vault_service.rollback_memory(memory_id, req.target_version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get("/api/vault/export")
def export_pack(ids: str | None = None) -> JSONResponse:
    id_list = [x.strip() for x in ids.split(",") if x.strip()] if ids else None
    pack = vault_service.export_mempack(id_list)
    return JSONResponse(
        content=pack,
        headers={"Content-Disposition": 'attachment; filename="cleanvault_pack.mempack.json"'},
    )


class PreferenceReq(BaseModel):
    text: str
    title: str = ""


@app.post("/api/vault/preferences", dependencies=[Depends(require_unlocked)])
def add_user_preference(req: PreferenceReq) -> dict[str, Any]:
    try:
        return vault_service.create_user_preference(req.text, req.title)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/vault/import", dependencies=[Depends(require_unlocked)])
def import_pack(pack: dict[str, Any]) -> dict[str, Any]:
    try:
        return vault_service.import_mempack(pack)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ==================== 4. Red-Team Adversarial Security Arena ====================
class AttackReq(BaseModel):
    scenario_id: str
    payload: dict[str, Any] = {}


@app.get("/api/security/presets")
def security_presets() -> dict[str, Any]:
    return security_service.get_presets()


@app.post("/api/security/attack")
def run_attack(req: AttackReq, request: Request) -> dict[str, Any]:
    if str((req.payload or {}).get("mode") or "").lower() == "live":
        require_unlocked(request)
        check_and_consume_llm_quota(active_clean_jobs=cleaning_service.active_clean_job_count())
    try:
        return security_service.run_attack_scenario(req.scenario_id, req.payload)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ==================== 5. Experiment Observatory Dashboard ====================
@app.get("/api/analytics/overview")
def analytics_overview() -> dict[str, Any]:
    return analytics_service.get_experiment_overview()


# Static mounts: publication figures & built frontend (if present)
FIGURES_DIR = ROOT / "docs" / "figures"
if FIGURES_DIR.exists():
    app.mount("/figures", StaticFiles(directory=str(FIGURES_DIR)), name="figures")

FRONTEND_DIST = ROOT / "web" / "frontend" / "dist"
if FRONTEND_DIST.exists():
    @app.get("/")
    def serve_index():
        return FileResponse(
            str(FRONTEND_DIST / "index.html"),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
        )

    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
