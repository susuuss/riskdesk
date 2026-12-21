"""FastAPI layer: JSON API + the single-page UI."""
import json
import os
from typing import List

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agent import PRESETS, run_agent

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(BASE, "static")

# Demo identities. In production this would come from the company IdP (SSO);
# here a dropdown stands in, so the per-user audit trail is still visible.
USERS = ["analyst.a", "analyst.b", "ops.lead"]


class ChatIn(BaseModel):
    workspace_id: str
    bot_id: str
    user: str
    message: str


class BotIn(BaseModel):
    workspace_id: str
    name: str
    system_prompt: str
    description: str = ""
    tools: List[str] = []
    skills: List[str] = []


class ArtifactIn(BaseModel):
    workspace_id: str
    title: str
    content: str
    created_by: str
    source: str = "chat"


class SkillIn(BaseModel):
    workspace_id: str
    user: str
    name: str
    title: str
    content: str


class RoutineIn(BaseModel):
    workspace_id: str
    user: str
    bot_id: str
    name: str
    prompt: str
    interval_minutes: int


def provider_label():
    p = os.environ.get("RISKDESK_PROVIDER", "").lower()
    if p == "anthropic":
        return "claude: " + os.environ.get("RISKDESK_MODEL", "claude-sonnet-5-5")
    if p in PRESETS or p == "openai":
        preset = PRESETS.get(p, {})
        return p + ": " + os.environ.get("RISKDESK_MODEL",
                                         preset.get("model", "custom"))
    return "mock (no API key needed)"


def create_app(store, broker, scheduler=None):
    app = FastAPI(title="RiskDesk", docs_url="/api/docs")

    @app.get("/api/state")
    def state():
        return {
            "workspaces": store.workspaces(),
            "bots": store.bots(),
            "users": USERS,
            "tools": broker.catalog(),
            "skills": store.skills(),
            "provider": provider_label(),
        }

    @app.post("/api/chat")
    def chat(body: ChatIn):
        bot = store.bot(body.bot_id)
        if not bot or bot["workspace_id"] != body.workspace_id:
            raise HTTPException(404, "bot not found in this workspace")
        if body.user not in USERS:
            raise HTTPException(400, "unknown user")
        try:
            events = run_agent(store, broker, body.workspace_id, bot,
                               body.user, body.message)
        except RuntimeError as exc:  # provider/config errors
            raise HTTPException(502, str(exc))
        return {"events": events}

    @app.post("/api/bots")
    def create_bot(body: BotIn):
        known = {t["name"] for t in broker.catalog()}
        bad = [t for t in body.tools if t not in known]
        if bad:
            raise HTTPException(400, "unknown tools: %s" % ", ".join(bad))
        if not any(w["id"] == body.workspace_id for w in store.workspaces()):
            raise HTTPException(404, "no such workspace")
        bid = store.add_bot(body.workspace_id, body.name, body.system_prompt,
                            body.description, body.tools, body.skills)
        return store.bot(bid)

    @app.post("/api/skills")
    def create_skill(body: SkillIn):
        # Approval endpoint: the model only drafts; a human decides what is
        # saved. The save itself is audited under that human's identity.
        slug = body.name.strip().lower().replace(" ", "-")
        if not slug:
            raise HTTPException(400, "skill name required")
        store.add_skill(slug, body.title.strip() or slug, body.content)
        store.add_audit(body.workspace_id, body.user, "(ui)", "skill_create",
                        json.dumps({"name": slug}), True, "")
        return store.skill(slug)

    @app.post("/api/routines")
    def create_routine(body: RoutineIn):
        bot = store.bot(body.bot_id)
        if not bot or bot["workspace_id"] != body.workspace_id:
            raise HTTPException(404, "bot not found in this workspace")
        if body.interval_minutes < 1:
            raise HTTPException(400, "interval must be at least 1 minute")
        rid = store.add_routine(body.workspace_id, body.bot_id, body.name,
                                body.prompt, body.interval_minutes)
        store.add_audit(body.workspace_id, body.user, "(ui)", "routine_create",
                        json.dumps({"routine": body.name, "bot": bot["name"]}),
                        True, "")
        return store.routine(rid)

    @app.get("/api/artifacts")
    def artifacts(workspace_id: str):
        return {"artifacts": store.artifacts(workspace_id)}

    @app.get("/api/artifacts/{aid}")
    def artifact(aid: str):
        a = store.artifact(aid)
        if not a:
            raise HTTPException(404, "no such artifact")
        return a

    @app.post("/api/artifacts")
    def save_artifact(body: ArtifactIn):
        aid = store.add_artifact(body.workspace_id, body.title, body.content,
                                 body.created_by, body.source)
        return store.artifact(aid)

    @app.get("/api/routines")
    def routines(workspace_id: str):
        return {"routines": store.routines(workspace_id)}

    @app.post("/api/routines/{rid}/run")
    def run_routine(rid: str):
        r = store.routine(rid)
        if not r:
            raise HTTPException(404, "no such routine")
        if scheduler is None:
            raise HTTPException(503, "scheduler not running")
        return {"status": scheduler.run_routine(r)}

    @app.get("/api/audit")
    def audit(workspace_id: str, limit: int = 200):
        return {"audit": store.audit(workspace_id, limit)}

    @app.get("/")
    def index():
        return FileResponse(os.path.join(STATIC, "index.html"))

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
