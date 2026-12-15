"""HTTP API for submitting and viewing jobs.

POST /jobs        add a job
GET  /jobs        list jobs
GET  /jobs/{id}   one job (404 if missing)
GET  /stats       counts by status
GET  /            index.html
"""
import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import db

db.init_db()
app = FastAPI(title="Job Scheduler")


class JobRequest(BaseModel):
   command: str = Field(min_length=1)
   max_attempts: int = Field(default = 3, ge=1, le=10)


@app.post("/jobs", status_code=201)
def submit_job(req: JobRequest):
    with db.get_conn() as conn:
        row = conn.execute(
            "INSERT INTO jobs (command, max_attempts) VALUES (%s, %s) RETURNING id",
            (req.command, req.max_attempts),).fetchone()
    if row is None:
        raise HTTPException(status_code=500, detail="failed to create job")
    return {"id": row["id"], "status":"queued"}


@app.get("/jobs")
def list_jobs(limit: int = 100):
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM jobs ORDER BY id DESC LIMIT %s",
            (limit,),).fetchall()
    return rows



@app.get("/jobs/{job_id}")
def get_job(job_id: int):
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM jobs WHERE id = %s",
            (job_id,),).fetchone()
        if row is None:
            raise HTTPException(status_code = 404, detail = "job not found")
    return row


@app.get("/stats")
def stats():
    counts = {"queued": 0, "running": 0, "done": 0, "failed": 0}
    with db.get_conn() as conn:
        rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status",
            (),).fetchall()
        for row in rows:
            counts[row["status"]] = row["n"]
    return counts



@app.get("/")
def home():
    return FileResponse(os.path.join(os.path.dirname(__file__), "index.html"))
