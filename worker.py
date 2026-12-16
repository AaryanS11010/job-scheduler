"""Worker process: claims jobs, runs them, and sends heartbeats.

Forever:
  1. requeue jobs left by dead workers
  2. claim a job (sleep POLL_INTERVAL if none)
  3. start heartbeat thread (own DB connection)
  4. run the command (shlex.split, NOT shell=True)
  5. stop heartbeat, finish_job
"""
import os
import shlex
import socket
import subprocess
import threading
import time

import db

HEARTBEAT_INTERVAL = int(os.environ.get("HEARTBEAT_INTERVAL", "2"))
POLL_INTERVAL = 1
JOB_TIMEOUT = int(os.environ.get("JOB_TIMEOUT", "3600"))

WORKER_ID = socket.gethostname() + "-" + str(os.getpid())


def heartbeat_loop(job_id, stop_event):
    """Background thread: send a heartbeat every HEARTBEAT_INTERVAL until stopped."""
    conn = db.get_conn()
    while not stop_event.is_set():
        db.send_heartbeat(conn, job_id, WORKER_ID)
        stop_event.wait(HEARTBEAT_INTERVAL)
    conn.close()


def run_job(job):
    """Run job["command"]. Returns (status, output)."""
    try:
        result = subprocess.run(
            shlex.split(job["command"]),
            capture_output=True,
            text=True,
            timeout=JOB_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return "failed", "timed out"
    except FileNotFoundError:
        return "failed", "command not found"

    output = result.stdout + result.stderr
    if result.returncode == 0:
        return "done", output
    return "failed", output + "\nexit code " + str(result.returncode)


def main():
    print("worker", WORKER_ID, "started", flush=True)
    db.init_db()  # create the jobs table if the API hasn't yet
    conn = db.get_conn()

    while True:
        for row in db.requeue_dead_jobs(conn):
            print("requeued job", row["id"], "->", row["status"], flush=True)

        job = db.claim_job(conn, WORKER_ID)
        if job is None:
            time.sleep(POLL_INTERVAL)
            continue

        print("running job", job["id"], "attempt", job["attempts"], flush=True)

        stop_event = threading.Event()
        hb_thread = threading.Thread(
            target=heartbeat_loop, args=(job["id"], stop_event), daemon=True
        )
        hb_thread.start()
        status, output = run_job(job)
        stop_event.set()
        hb_thread.join()

        applied = db.finish_job(conn, job["id"], WORKER_ID, status, output)
        if applied:
            print("job", job["id"], status, flush=True)
        else:
            print("job", job["id"], "was reassigned, result discarded", flush=True)


if __name__ == "__main__":
    main()
