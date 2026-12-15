# Job Scheduler

When a machine running a long job dies halfway through, the work is lost unless something notices and runs it again. This is a small job scheduler that handles that. You submit a command through a REST API (or the web page), it is stored in PostgreSQL, and a pool of workers claims and runs jobs. Each worker sends a heartbeat while it runs a job. If a worker crashes, its heartbeat stops, and another worker puts the job back in the queue and runs it again, up to a maximum number of attempts.

```
You / web page ──► API (FastAPI) ──► Postgres (the list of jobs)
                                         ▲
                       Worker 1 ─────────┤   takes a job, runs it,
                       Worker 2 ─────────┘   says "still alive" every 2 seconds
```

**Stack:** Python, FastAPI, PostgreSQL (psycopg 3), plain HTML/JS status page.

## How it works

A job moves through four states: `queued` → `running` → `done` or `failed`.

| File | Role |
|---|---|
| `schema.sql` | The `jobs` table: command, status, attempts, owning worker, output, timestamps, last heartbeat |
| `db.py` | All queue logic: claim a job, send a heartbeat, finish a job, requeue jobs from dead workers |
| `api.py` | REST API: `POST /jobs`, `GET /jobs`, `GET /jobs/{id}`, `GET /stats`, and the status page at `/` |
| `worker.py` | Loop: requeue dead jobs → claim a job → start heartbeat thread → run the command → report the result |
| `index.html` | Status page that refreshes every 2 seconds and has a box to submit jobs |
| `chaos_test.py` | Crash test: kills a worker mid-job and checks that every job still finishes |

## Run it

You need Python 3.11+ and PostgreSQL with a database named `scheduler`.

```bash
createdb scheduler
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

The default database address is `postgresql://localhost:5432/scheduler`. If your Postgres needs a user and password, set it first:

```bash
export DATABASE_URL="postgresql://USER:PASSWORD@localhost:5432/scheduler"
```

Then, each in its own terminal with the venv active:

```bash
uvicorn api:app          # terminal 1: API + status page
python worker.py         # terminal 2: worker
python worker.py         # terminal 3: second worker
```

Open http://localhost:8000 and submit a command, for example `python -c "import time; time.sleep(5)"`.

| Setting | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `postgresql://localhost:5432/scheduler` | Where Postgres is |
| `HEARTBEAT_INTERVAL` | `2` | Seconds between heartbeats |
| `HEARTBEAT_TIMEOUT` | `10` | Seconds without a heartbeat before a worker is treated as dead |
| `JOB_TIMEOUT` | `3600` | Seconds before a running command is killed |

## Crash test

`chaos_test.py` starts two workers, submits 10 jobs that each take 4 seconds, then hard-kills one worker (`SIGKILL` on its whole process group, so no cleanup runs) while it is in the middle of a job. It then waits for the queue to drain and checks the results.

With the API running and no other workers running:

```bash
python -u chaos_test.py
```

**Result: 3 of 3 runs passed.** In every run, all 10 of 10 jobs completed, and the job that was running on the killed worker was requeued and finished on its second attempt. Full output is in [`crash_test_output.txt`](crash_test_output.txt). An excerpt:

```
running job 1 attempt 1        <- worker A takes job 1, then is killed
requeued job 1 -> queued       <- worker B sees the stale heartbeat
running job 1 attempt 2
job 1 done

jobs done: 10 of 10
jobs that needed a retry after the crash: 1
PASS
```

The test uses a 6-second heartbeat timeout instead of 10 so it finishes faster.

## Design decisions

- **Postgres as the queue.** Jobs survive restarts, and claiming a job and changing its status happen in a single SQL statement, so there is no gap where a job is claimed but not recorded. `FOR UPDATE SKIP LOCKED` lets many workers claim at once without two of them getting the same job. The tradeoff is that workers poll the table, which is fine at this scale but would not suit very high job rates; a dedicated queue would be the next step there.
- **Heartbeats.** A crashed process can't announce that it crashed, so liveness is inferred from silence: each running job's worker updates `heartbeat_at` every 2 seconds from a background thread with its own database connection. A job whose heartbeat is older than the timeout is requeued, or marked `failed` once it has used all its attempts. Any worker can do this cleanup, so there is no separate supervisor process that could itself fail.
- **Zombie guard.** A worker that is slow rather than dead may have its job requeued and finished by someone else. When the slow worker finally reports, `finish_job` only updates the row if the job is still `running` and still owned by that worker. The late result matches zero rows and is discarded, so the first valid result wins.
- **At-least-once delivery.** If a worker finishes a job but crashes before recording the result, the job runs again. Jobs are therefore expected to be safe to run more than once (idempotent). Exactly-once would need much more coordination for little benefit here.
- **No shell.** Commands are split with `shlex.split` and run without `shell=True`, so `&&`, `;` and pipes in a job are passed as plain arguments rather than run as extra commands. The status page writes job output with `textContent`, so output can't inject HTML.
- **Timeout choice.** The 10-second heartbeat timeout is a tradeoff: shorter detects crashes faster but risks declaring a slow-but-alive worker dead; longer is safer but recovery takes longer.

## Not done yet

- **No authentication.** The API runs any command it receives. Run it only on your own machine, never on a public server.
- No Docker image or Docker Compose setup for the app.
- No job priorities or scheduling by resource (for example, GPU-only jobs).
- No result cache: identical jobs are run again.
- No metrics or monitoring export.
- Workers poll the database every second instead of being notified of new jobs.
- No automated unit tests or CI; correctness is checked by the crash test.
