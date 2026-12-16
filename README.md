# Job Scheduler

![CI](https://github.com/AaryanS11010/job-scheduler/actions/workflows/ci.yml/badge.svg)

A small job scheduler that survives worker crashes. You submit a command through a REST API, it is stored in PostgreSQL, and workers claim and run jobs. If a worker dies mid-job, another worker picks the job up and runs it again.

**Stack:** Python, FastAPI, PostgreSQL, Docker, GitHub Actions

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

## Run it with Docker

```bash
cp .env.example .env     # then put long random letters/numbers in .env
docker compose up -d --build --scale worker=2
```

Open http://localhost:8000 and enter your `API_KEY` to submit jobs. Only commands starting with `python jobs/` are accepted, for example `python jobs/sleep_job.py 5`.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q      # 13 tests; uses DATABASE_URL, so point it at a test database
```

The tests run on every push with GitHub Actions.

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

## Security

- **API key:** submitting a job needs an `X-API-Key` header (set `API_KEY`).
- **Command allowlist:** only commands starting with `python jobs/` are accepted (set `ALLOWED_COMMAND_PREFIXES`).
- Both are off when the variables are empty, so local development works without them.

## Known limitations

- Plain HTTP, no HTTPS.
- One server, and the database runs on the same machine.
- Not done yet: job priorities and a login page.
