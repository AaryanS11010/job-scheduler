import hmac
import os

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import db

# API_KEY: if set, submitting a job requires the header  X-API-Key: <key>
# If it's empty (local development), no key is needed.
API_KEY = os.environ.get("API_KEY", "")

# ALLOWED_COMMAND_PREFIXES: comma-separated, for example "python jobs/".
# If set, only commands that start with one of these are accepted.
# If it's empty (local development), any command is accepted.
ALLOWED_PREFIXES = []
for prefix in os.environ.get("ALLOWED_COMMAND_PREFIXES", "").split(","):
    if prefix.strip():
        ALLOWED_PREFIXES.append(prefix.strip())

db.init_db()
app = FastAPI(title="Job Scheduler")


def require_key(x_api_key: str = Header(default="")):
    # compare_digest avoids leaking the key through response timing
    if API_KEY and not hmac.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="missing or wrong API key")


def command_is_allowed(command):
    if not ALLOWED_PREFIXES:
        return True
    if ".." in command:  # block paths like "python jobs/../evil.py"
        return False
    for prefix in ALLOWED_PREFIXES:
        if command.startswith(prefix):
            return True
    return False


class JobRequest(BaseModel):
    command: str = Field(min_length=1)
    max_attempts: int = Field(default=3, ge=1, le=10)


@app.post("/jobs", status_code=201, dependencies=[Depends(require_key)])
def submit_job(req: JobRequest):
    if not command_is_allowed(req.command):
        raise HTTPException(status_code=400, detail="command not allowed")
    with db.get_conn() as conn:
        row = conn.execute(
            "INSERT INTO jobs (command, max_attempts) VALUES (%s, %s) RETURNING id",
            (req.command, req.max_attempts),
        ).fetchone()
    return {"id": row["id"], "status": "queued"}


@app.get("/jobs")
def list_jobs(limit: int = 100):
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY id DESC LIMIT %s", (limit,)
        ).fetchall()
    return rows


@app.get("/jobs/{job_id}")
def get_job(job_id: int):
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = %s", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="job not found")
    return row


@app.get("/stats")
def stats():
    counts = {"queued": 0, "running": 0, "done": 0, "failed": 0}
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status"
        ).fetchall()
    for row in rows:
        counts[row["status"]] = row["n"]
    return counts


@app.get("/health")
def health():
    """Used by Docker and monitoring: is the API up and can it reach the database?"""
    try:
        with db.get_conn() as conn:
            conn.execute("SELECT 1")
    except Exception:
        raise HTTPException(status_code=503, detail="database unreachable")
    return {"status": "ok"}


@app.get("/")
def home():
    return FileResponse(os.path.join(os.path.dirname(__file__), "index.html"))
