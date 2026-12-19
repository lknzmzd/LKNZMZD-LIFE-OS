from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware
from backend.db import connection, migrate
from backend.security import SESSION_SECONDS, new_session_token, normalize_email, token_hash, verify_password

VERSION = "0.2.0"
COOKIE = "lifeos_session"
ORIGINS = {f"http://{host}:{port}" for host in ("127.0.0.1","localhost") for port in (5173,8000,8080)}


@asynccontextmanager
async def lifespan(app):
    migrate()
    yield


app = FastAPI(title="LKNZMZD LIFE OS", version=VERSION, docs_url=None, redoc_url=None,
              openapi_url=None, lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1","localhost"])


@app.middleware("http")
async def request_policy(request, call_next):
    api = request.url.path.startswith("/api/")
    if api and request.method not in {"GET","HEAD","OPTIONS"}:
        origin = request.headers.get("origin")
        if origin not in ORIGINS or origin != f"http://{request.headers.get('host')}" or request.headers.get("x-lifeos-request")!="1":
            return JSONResponse({"detail":"Request origin rejected"}, status_code=403, headers={"Cache-Control":"no-store"})
    response = await call_next(request)
    if api:
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    return JSONResponse({"detail":"Invalid request fields"}, status_code=422)


class Module(BaseModel):
    id: str
    title: str
    description: str
    status: Literal["available", "planned"]

MODULES = (
    Module(id="tasks", title="Life planner", description="Persistent priorities and daily tasks", status="available"),
    Module(id="finance", title="Personal finance", description="Budget, savings and recurring expenses", status="planned"),
    Module(id="projects", title="Project portfolio", description="Read-only summaries from Control Center", status="planned"),
    Module(id="career", title="Career", description="Career Manager goals and milestones", status="planned"),
    Module(id="documents", title="Documents", description="Private document expiry and renewal metadata", status="planned"),
    Module(id="home", title="Home", description="Bills, maintenance and household routines", status="planned"),
    Module(id="knowledge", title="Knowledge", description="Second Brain references and Lab Manager summaries", status="planned"),
    Module(id="automation", title="Automation", description="Approved reminders and integration status", status="planned"),
)

class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=1,max_length=254)
    password: str = Field(min_length=1,max_length=128)


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=120)]
    priority: Literal["Normal","High"] = "Normal"


class TaskPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    done: bool = Field(strict=True)


class Task(BaseModel):
    id: int
    title: str
    priority: Literal["Normal","High"]
    done: bool


def session_token(request):
    token = request.cookies.get(COOKIE)
    return token if token and len(token)==43 else None


def authenticated(conn, request):
    conn.execute("SELECT pg_advisory_xact_lock_shared(75203403)")
    token = session_token(request)
    if not token:
        raise HTTPException(401,"Sign in required")
    owner = conn.execute(
        """SELECT a.id,a.email FROM sessions s JOIN owner_account a ON a.id=s.owner_id
           WHERE s.token_hash=%s AND s.expires_at>now() FOR SHARE OF s""",
        (token_hash(token),),
    ).fetchone()
    if not owner:
        raise HTTPException(401,"Session expired or revoked")
    return owner


@app.get("/api/health")
def health():
    return {"status":"ok","version":VERSION,"mode":"local-owner"}


@app.post("/api/login")
def login(body: Login, request: Request, response: Response):
    try:
        email = normalize_email(body.email)
    except ValueError:
        email = ""
    result, token = "invalid", None
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(75203403)")
        throttle = conn.execute("SELECT failures,window_start>now()-interval '60 seconds' AS active FROM login_throttle WHERE id=1 FOR UPDATE").fetchone()
        if not throttle["active"]:
            conn.execute("UPDATE login_throttle SET failures=0,window_start=now() WHERE id=1")
            throttle["failures"] = 0
        if throttle["failures"]>=5:
            result = "limited"
        else:
            owner = conn.execute("SELECT email,password_hash FROM owner_account WHERE id=1").fetchone()
            valid = verify_password(body.password, owner["password_hash"]) if owner else False
            if owner and valid and owner["email"]==email:
                conn.execute("UPDATE login_throttle SET failures=0,window_start=now() WHERE id=1")
                conn.execute("DELETE FROM sessions WHERE expires_at<=now()")
                previous = session_token(request)
                if previous:
                    conn.execute("DELETE FROM sessions WHERE token_hash=%s", (token_hash(previous),))
                token = new_session_token()
                conn.execute("INSERT INTO sessions VALUES (%s,1,now()+(%s * interval '1 second'))",(token_hash(token),SESSION_SECONDS))
                result = "ok"
            else:
                conn.execute("UPDATE login_throttle SET failures=failures+1 WHERE id=1")
    if result=="limited":
        raise HTTPException(429,"Too many attempts. Try again in one minute.",headers={"Retry-After":"60"})
    if result!="ok":
        raise HTTPException(401,"Invalid email or password")
    response.set_cookie(COOKIE,token,max_age=SESSION_SECONDS,httponly=True,secure=False,samesite="strict",path="/")
    return {"email":email}


@app.get("/api/session")
def session(request: Request):
    with connection() as conn:
        return {"email":authenticated(conn,request)["email"]}


@app.post("/api/logout",status_code=204)
def logout(request: Request):
    token = session_token(request)
    if token:
        with connection() as conn:
            conn.execute("SELECT pg_advisory_xact_lock_shared(75203403)")
            conn.execute("DELETE FROM sessions WHERE token_hash=%s",(token_hash(token),))
    response = Response(status_code=204)
    response.delete_cookie(COOKIE,path="/",httponly=True,samesite="strict")
    return response


@app.get("/api/modules",response_model=list[Module])
def modules(request: Request):
    with connection() as conn:
        authenticated(conn,request)
        return list(MODULES)


@app.get("/api/tasks",response_model=list[Task])
def list_tasks(request: Request):
    with connection() as conn:
        owner = authenticated(conn,request)
        return conn.execute("SELECT id,title,priority,done FROM tasks WHERE owner_id=%s ORDER BY id",(owner["id"],)).fetchall()


@app.post("/api/tasks",response_model=Task,status_code=201)
def create_task(body: TaskCreate,request: Request):
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(75203404)")
        owner = authenticated(conn,request)
        if conn.execute("SELECT count(*) AS n FROM tasks WHERE owner_id=%s",(owner["id"],)).fetchone()["n"]>=100:
            raise HTTPException(409,"Task limit reached")
        return conn.execute("INSERT INTO tasks(owner_id,title,priority) VALUES (%s,%s,%s) RETURNING id,title,priority,done",(owner["id"],body.title,body.priority)).fetchone()


@app.patch("/api/tasks/{task_id}",response_model=Task)
def update_task(task_id: int,body: TaskPatch,request: Request):
    with connection() as conn:
        owner = authenticated(conn,request)
        task = conn.execute("UPDATE tasks SET done=%s WHERE id=%s AND owner_id=%s RETURNING id,title,priority,done",(body.done,task_id,owner["id"])).fetchone()
        if not task:
            raise HTTPException(404,"Task not found")
        return task


@app.delete("/api/tasks/{task_id}",status_code=204)
def delete_task(task_id: int,request: Request):
    with connection() as conn:
        owner = authenticated(conn,request)
        if conn.execute("DELETE FROM tasks WHERE id=%s AND owner_id=%s",(task_id,owner["id"])).rowcount!=1:
            raise HTTPException(404,"Task not found")
    return Response(status_code=204)


dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")

