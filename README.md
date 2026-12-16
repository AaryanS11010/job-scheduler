# Job Scheduler

![CI](https://github.com/AaryanS11010/job-scheduler/actions/workflows/ci.yml/badge.svg)

A small job scheduler that survives worker crashes. You submit a command through a REST API, it is stored in PostgreSQL, and workers claim and run jobs. If a worker dies mid-job, another worker picks the job up and runs it again.

**Stack:** Python, FastAPI, PostgreSQL, Docker, GitHub Actions, AWS (EC2, CloudWatch, IAM, SNS)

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

## Deployed on AWS

Runs on one EC2 server (Ubuntu, t3.micro) with Docker Compose: the API, two workers, Postgres, and a metrics reporter.

- **Network:** the security group only accepts SSH and port 8000 from my IP.
- **No AWS keys on the server:** the instance uses an IAM role that can only send metrics to the `JobScheduler` CloudWatch namespace.
- **Metrics:** `report_metrics.py` sends queued, running, and failed job counts, plus the age of the oldest waiting job, to CloudWatch every minute.

## Monitoring

A CloudWatch alarm fires when the oldest queued job has waited more than 5 minutes for 3 minutes in a row, and emails me through SNS. This catches the quiet failure where jobs pile up because no worker is running. Missing data also counts as a problem, so the alarm fires if the server or reporter goes down.

To test it, I stopped every worker and submitted one job. The job's wait time crossed 300 seconds and the alarm emailed me:

<img src="docs/alarm-email.png" width="360" alt="CloudWatch alarm email">

## Runbook

| Symptom | Check | Fix |
|---|---|---|
| Alarm: oldest queued job over 5 minutes | `docker compose ps` | Restart workers: `docker compose --profile aws up -d --scale worker=2` |
| Page won't load | Security group IP, then `docker compose logs api` | Update my IP in the security group, or restart the API |
| `/health` returns 503 | `docker compose logs db` | `docker compose restart db` |
| Metrics show `NoCredentialsError` | Is the IAM role attached? Is the metadata hop limit 2? | Attach `job-scheduler-ec2`, set hop limit to 2 |
| Many jobs failing | The job's output on the page | Fix the job script, then resubmit |

## What went wrong while building it

- **Workers crashed on first start.** Only the API created the `jobs` table, and in Docker the workers sometimes started before it did, so they failed with `relation "jobs" does not exist`. Docker's restart policy recovered them, but I fixed the cause: every service now creates the table at startup, and a Postgres advisory lock makes them take turns so two containers never create it at the same time. I tested it with 6 processes starting at once, 10 times, with 0 errors.
- **SSH said "Permission denied" on the new server.** The key file was correct, but the server had launched with Amazon Linux instead of Ubuntu, so the username was `ec2-user`, not `ubuntu`. I relaunched on Ubuntu, because the setup steps and Docker Compose install are written for it.
- **Metrics failed with `NoCredentialsError`.** The relaunched server had no IAM role attached. I confirmed it by querying the instance metadata service, which returned 404 for the role. Attaching the role and setting the metadata hop limit to 2, so containers can reach the credentials, fixed it with no AWS keys on the server.

## Security

- **API key:** submitting a job needs an `X-API-Key` header (set `API_KEY`).
- **Command allowlist:** only commands starting with `python jobs/` are accepted (set `ALLOWED_COMMAND_PREFIXES`).
- Both are off when the variables are empty, so local development works without them.

## Known limitations

- Plain HTTP, no HTTPS.
- One server, and the database runs on the same machine (no failover).
- Deploys are manual: `git pull` and rebuild on the server.
- Not done yet: job priorities and a login page.
