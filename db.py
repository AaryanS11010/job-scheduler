"""All database logic for the job scheduler.

Four ideas:
  1. claim_job       - FOR UPDATE SKIP LOCKED so no job goes to two workers
  2. send_heartbeat  - running worker says "still alive"
  3. requeue_dead_jobs - stale heartbeat -> back to queue (or failed)
  4. finish_job      - zombie guard: only applies if job still belongs to worker
"""
import os

import psycopg
from psycopg.rows import dict_row

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://localhost:5432/scheduler"
)

HEARTBEAT_TIMEOUT = int(os.environ.get("HEARTBEAT_TIMEOUT", "10"))


def get_conn():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, autocommit= True)

def init_db():
    """Create the jobs table from schema.sql if it doesn't exist yet."""
    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(schema_path) as f:
        sql = f.read()
    with get_conn() as conn:
        # The API and every worker call this at startup. The lock makes them
        # take turns, so two containers never create the table at the same time.
        conn.execute("SELECT pg_advisory_lock(42)")
        conn.execute(sql)
        conn.execute("SELECT pg_advisory_unlock(42)")


def claim_job(conn, worker_id):
    """Atomically take the oldest queued job. Returns the job row, or None."""
    row = conn.execute(
        """
        UPDATE jobs
        SET status = 'running',
            worker_id = %s,
            attempts = attempts + 1,
            started_at = now(),
            heartbeat_at = now()
        WHERE id = (
            SELECT id FROM jobs
            WHERE status = 'queued'
            ORDER by id
            LIMIT 1
            FOR UPDATE SKIP LOCKED
        
        )
        RETURNING id, command, attempts
        """, (worker_id,),).fetchone()
    return row


def send_heartbeat(conn, job_id, worker_id):
    """Update heartbeat_at for a running job owned by this worker."""
    conn.execute(
        """
        UPDATE jobs SET heartbeat_at  = now()
        WHERE id = %s AND worker_id = %s AND status = 'running'
        """,(job_id, worker_id),
    )


def finish_job(conn, job_id, worker_id, status, output):
    """Mark done/failed. Returns True only if the update applied."""
    curr = conn.execute(
        """
        UPDATE jobs
        SET status = %s, output = %s, finished_at = now()
        WHERE id = %s AND worker_id = %s AND status = 'running'
        """, (status, output, job_id, worker_id),
    )
    return curr.rowcount == 1


def requeue_dead_jobs(conn):
    """Requeue (or fail) running jobs with a stale heartbeat. Returns changed rows."""
    rows = conn.execute(
        """
        UPDATE jobs
        SET status = CASE WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
            output = 'worker stopped responding',
            worker_id = NULL,
            finished_at = CASE WHEN attempts >= max_attempts THEN now() ELSE NULL END
            WHERE status = 'running' AND heartbeat_at < now() - make_interval(secs=>%s)
            RETURNING id, status, attempts
            """,(HEARTBEAT_TIMEOUT,),).fetchall()
    return rows
