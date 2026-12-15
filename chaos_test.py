"""Crash test for worker failure recovery.

Start 2 workers, submit NUM_JOBS jobs, hard-kill one worker mid-job,
check every job still finishes and at least one needed a retry.

Run the API first (uvicorn api:app), then: python chaos_test.py
"""
import os
import signal
import subprocess
import sys
import time

import requests

import db

API = os.environ.get("API_URL", "http://localhost:8000")
NUM_JOBS = 10
JOB_SECONDS = 4

env = dict(os.environ, HEARTBEAT_TIMEOUT="6", HEARTBEAT_INTERVAL="1")


def start_worker():
    kwargs = {}
    if os.name == "posix":
        kwargs["start_new_session"] = True
    return subprocess.Popen([sys.executable, "worker.py"], env=env, **kwargs)



def kill_hard(proc):
    if hasattr(os, "killpg"):
        os.killpg(proc.pid, signal.SIGKILL)
    else:
        proc.kill()
    proc.wait()


def main():
    with db.get_conn() as conn:
        conn.execute("TRUNCATE jobs RESTART IDENTITY")

    worker_a = start_worker()
    worker_b = start_worker()
    time.sleep(1)

    command = 'python -c "import time; time.sleep(' + str(JOB_SECONDS) + ')"'
    for i in range(NUM_JOBS):
        requests.post(API + "/jobs", json={"command": command})
    print("submitted", NUM_JOBS, "jobs")

    time.sleep(2)
    print("KILLING worker A mid-job")
    kill_hard(worker_a)

    deadline = time.time() + 120
    while time.time() < deadline:
        stats = requests.get(API + "/stats").json()
        print("stats:", stats)
        if stats["queued"] == 0 and stats["running"] == 0:
            break
        time.sleep(3)

    kill_hard(worker_b)

    jobs = requests.get(API + "/jobs").json()
    done = 0
    retried = 0
    for job in jobs:
        if job["status"] == "done":
            done += 1
        if job["attempts"] > 1:
            retried += 1

    print()
    print("jobs done:", done, "of", NUM_JOBS)
    print("jobs that needed a retry after the crash:", retried)
    if done == NUM_JOBS and retried >= 1:
        print("PASS")
    else:
        print("FAIL")
        sys.exit(1)

if __name__ == "__main__":
    main()
