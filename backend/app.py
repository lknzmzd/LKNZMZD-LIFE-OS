from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

VERSION = "0.1.0"
app = FastAPI(title="LKNZMZD LIFE OS", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None)

class Module(BaseModel):
    id: str
    title: str
    description: str
    status: Literal["available", "planned"]

MODULES = (
    Module(id="tasks", title="Life planner", description="Temporary priorities and daily tasks", status="available"),
    Module(id="finance", title="Personal finance", description="Budget, savings and recurring expenses", status="planned"),
    Module(id="projects", title="Project portfolio", description="Read-only summaries from Control Center", status="planned"),
    Module(id="career", title="Career", description="Career Manager goals and milestones", status="planned"),
    Module(id="documents", title="Documents", description="Private document expiry and renewal metadata", status="planned"),
    Module(id="home", title="Home", description="Bills, maintenance and household routines", status="planned"),
    Module(id="knowledge", title="Knowledge", description="Second Brain references and Lab Manager summaries", status="planned"),
    Module(id="automation", title="Automation", description="Approved reminders and integration status", status="planned"),
)

@app.get("/api/health")
def health():
    return {"status": "ok", "version": VERSION, "mode": "local-preview"}

@app.get("/api/modules", response_model=list[Module])
def modules():
    return list(MODULES)

# API routes are registered before the optional compiled UI.
dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
