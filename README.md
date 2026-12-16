# Job Scheduler

A small job scheduler that survives worker crashes. You submit a command through a REST API, it is stored in PostgreSQL, and workers claim and run jobs. If a worker dies mid-job, another worker picks the job up and runs it again.

```
You / web page ──► API (FastAPI) ──► Postgres (the list of jobs)
                                         ▲
                       Worker 1 ─────────┤   takes a job, runs it,
                       Worker 2 ─────────┘   says "still alive" every 2 seconds
```

**Stack:** Python, FastAPI, PostgreSQL

## Run it

Needs Python 3.11+ and a Postgres database named `scheduler`.

```bash
createdb scheduler
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Start each of these in its own terminal:

```bash
uvicorn api:app      # API + status page at http://localhost:8000
python worker.py     # a worker (start as many as you like)
```

If your Postgres needs a user and password, set `DATABASE_URL="postgresql://USER:PASSWORD@localhost:5432/scheduler"` first.

## Crash test

`chaos_test.py` starts two workers, submits 10 jobs, and kills one worker in the middle of a job.

```bash
python -u chaos_test.py
```

**Result:** 3 of 3 runs passed. All 10 jobs finished every time, and the interrupted job was retried and completed. See [`crash_test_output.txt`](crash_test_output.txt).

## How it works

- **No duplicate jobs:** workers claim jobs with `FOR UPDATE SKIP LOCKED`, so two workers never get the same job.
- **Heartbeats:** a running worker updates `heartbeat_at` every 2 seconds. If it goes quiet for 10 seconds, the job is put back in the queue, or marked failed after 3 attempts.
- **Zombie guard:** a slow worker whose job was reassigned can't overwrite the new result.
- **At-least-once:** a job may run more than once, so jobs should be safe to repeat.

## Not done yet

- No login: the API runs any command it receives, so run it only on your own machine.
- No Docker, job priorities, metrics, or automated tests.
