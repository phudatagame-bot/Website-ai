"""ROXBOY AI VIP - FastAPI application (API + web dashboard)."""
import hmac
import uuid
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.agents.orchestrator import (clean_title, compose_system_prompt, run_compare, run_fusion, run_single,
                                     run_smart)
from app.config import (describe_env, APP_ACCESS_KEY, APP_NAME, APP_VERSION, MAX_HISTORY_MESSAGES, MAX_UPLOAD_MB,
                        RATE_LIMIT_PER_MIN, STATIC_PATH, SYSTEM_PROMPT_PATH)
from app.models import ChatRequest, ProviderSettings
from app.providers.base import PROVIDERS, configured_providers, default_model, generate_reliable
from app.services import env_store
from app.services.file_analyzer import analyze_upload
from app.services.memory import (add_message, create_conversation, delete_conversation, get_messages,
                                 init_db, list_conversations)
from app.services.prompting import build_prompt
from app.services.ratelimit import RateLimiter
from app.services.skills import load_skills, resolve_skill_ids, select_skills

limiter = RateLimiter(RATE_LIMIT_PER_MIN)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_PATH), name="static")


def guard(request: Request) -> None:
    """Optional shared-key protection for /api/* (set APP_ACCESS_KEY in api_keys.py)."""
    if APP_ACCESS_KEY:
        sent = request.headers.get("x-access-key", "")
        if not hmac.compare_digest(sent.encode(), APP_ACCESS_KEY.encode()):
            raise HTTPException(401, "Access key required.")


api = APIRouter(prefix="/api", dependencies=[Depends(guard)])


# ---------- pages: every .html inside /static is served automatically ----------
@app.get("/")
async def index():
    return FileResponse(STATIC_PATH / "index.html")


@app.get("/{page}.html")
async def page(page: str):
    target = (STATIC_PATH / f"{page}.html").resolve()
    if target.parent != STATIC_PATH.resolve() or not target.is_file():
        raise HTTPException(404, "Page not found.")
    return FileResponse(target)


@app.get("/api/health")
async def health():
    return {"status": "ok", "app": APP_NAME, "version": APP_VERSION, "auth_required": bool(APP_ACCESS_KEY)}


# ---------- API ----------
@api.get("/providers")
async def providers():
    return {"providers": [{"id": k, "configured": v, "default_model": default_model(k)}
                          for k, v in configured_providers().items()]}


@api.get("/skills")
async def skills():
    return [{"id": s["id"], "name": s["name"], "description": s["description"]} for s in load_skills()]


@api.get("/conversations")
async def conversations():
    return list_conversations()


@api.get("/conversations/{conversation_id}")
async def conversation(conversation_id: str):
    msgs = get_messages(conversation_id, 100)
    if not msgs:
        raise HTTPException(404, "Conversation not found.")
    return {"id": conversation_id, "messages": msgs}


@api.delete("/conversations/{conversation_id}")
async def remove_conversation(conversation_id: str):
    if not delete_conversation(conversation_id):
        raise HTTPException(404, "Conversation not found.")
    return {"deleted": True}


@api.post("/chat")
async def chat(req: ChatRequest, request: Request):
    client = request.client.host if request.client else "local"
    if not limiter.allow(client):
        raise HTTPException(429, "Too many requests. Please wait a moment.")
    ready = configured_providers()
    if not any(ready.values()):
        raise HTTPException(400, "No provider configured. Open \"Cài đặt API\" (⚙) and paste a key, or edit api_keys.py. " + describe_env())

    skill_ids = resolve_skill_ids(req.skill_ids, req.message, req.auto_skills)
    system = compose_system_prompt(SYSTEM_PROMPT_PATH.read_text(encoding="utf-8"), select_skills(skill_ids))
    cid = req.conversation_id or str(uuid.uuid4())
    create_conversation(cid, clean_title(req.message))
    history = get_messages(cid, MAX_HISTORY_MESSAGES)
    attachments = [a.model_dump() for a in req.attachments]
    prompt = build_prompt(req.message, history, attachments)
    add_message(cid, "user", req.message)
    model = req.model if req.provider != "auto" else None

    try:
        if req.mode == "compare":
            chosen = list(dict.fromkeys(req.compare_providers))
            if len(chosen) < 2:
                raise HTTPException(400, "Choose at least two providers for comparison.")
            missing = [p for p in chosen if not ready[p]]
            if missing:
                raise HTTPException(400, "Missing API key for: " + ", ".join(missing))
            results = await run_compare(chosen, prompt, system)
            add_message(cid, "assistant", "\n\n".join(f"[{r['provider']}]\n{r['answer']}" for r in results), "compare")
            return {"conversation_id": cid, "mode": "compare", "results": results, "skills_used": skill_ids}

        if req.mode == "fast":
            r = await run_single(req.provider, prompt, system, model)
            out = {"answer": r.text, "provider": r.provider, "model": r.model, "notes": r.notes,
                   "trace": [{"step": "answer", "provider": r.provider, "model": r.model, "ok": True}],
                   "plan": "", "pipeline": "direct"}
        elif req.mode == "fusion":
            ready_list = [p for p in PROVIDERS if ready[p]]
            out = await run_fusion(prompt, system, ready_list,
                                   has_attachments=bool(attachments), original_message=req.message)
        else:
            out = await run_smart(req.provider, prompt, system, model,
                                  has_attachments=bool(attachments), original_message=req.message)

        add_message(cid, "assistant", out["answer"], out["provider"])
        return {"conversation_id": cid, "mode": req.mode, "skills_used": skill_ids, **out}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Provider request failed: {type(exc).__name__}: {str(exc)[:400]}")


def _local_or_keyed(request: Request) -> None:
    """Changing API keys is only allowed from this machine unless APP_ACCESS_KEY protects the server."""
    host = request.client.host if request.client else ""
    if not APP_ACCESS_KEY and host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(403, "Settings can only be changed from localhost (or set APP_ACCESS_KEY).")


@api.get("/settings")
async def get_settings():
    configured_providers()  # refresh from api_keys.py first
    return {"providers": env_store.status(), "diagnostics": describe_env()}


@api.post("/settings")
async def save_settings(body: ProviderSettings, request: Request):
    _local_or_keyed(request)
    try:
        env_store.update(body.provider, body.api_key, body.model, body.clear)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"providers": env_store.status()}


@api.post("/settings/test")
async def test_settings(body: ProviderSettings, request: Request):
    _local_or_keyed(request)
    if not configured_providers()[body.provider]:
        raise HTTPException(400, "No API key set for this provider.")
    try:
        r = await generate_reliable(body.provider, "Reply with exactly: OK", "You are a connectivity test.", retries=0)
        return {"ok": True, "model": r.model, "reply": r.text[:40]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}


@api.post("/analyze")
async def analyze(file: UploadFile = File(...)):
    limit = MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"Upload limit is {MAX_UPLOAD_MB} MB.")
    try:
        return analyze_upload(file.filename or "upload", data)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


app.include_router(api)
