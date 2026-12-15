-- The jobs table.
-- States: queued -> running -> done | failed

CREATE TABLE IF NOT EXISTS jobs (
    id            SERIAL PRIMARY KEY,
    command       TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'queued',
    attempts      INTEGER NOT NULL DEFAULT 0,
    max_attempts  INTEGER NOT NULL DEFAULT 3,
    worker_id     TEXT,
    output        TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at    TIMESTAMPTZ,
    finished_at   TIMESTAMPTZ,
    heartbeat_at  TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_jobs_status on jobs (status);