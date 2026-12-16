import threading

import pytest

import db


@pytest.fixture
def conn():
    db.init_db()
    c = db.get_conn()
    c.execute("TRUNCATE jobs RESTART IDENTITY")
    yield c
    c.close()


def add_jobs(conn, count, max_attempts=3):
    for i in range(count):
        conn.execute(
            "INSERT INTO jobs (command, max_attempts) VALUES (%s, %s)",
            ("python jobs/sleep_job.py " + str(i), max_attempts),
        )


def make_heartbeat_stale(conn, job_id):
    conn.execute(
        "UPDATE jobs SET heartbeat_at = now() - interval '1 hour' WHERE id = %s",
        (job_id,),
    )


def test_each_job_is_claimed_once(conn):
    add_jobs(conn, 3)
    claimed = []
    for i in range(4):  # one more try than there are jobs
        job = db.claim_job(conn, "worker-1")
        if job is not None:
            claimed.append(job["id"])
    assert sorted(claimed) == [1, 2, 3]


def test_concurrent_workers_never_share_a_job(conn):
    add_jobs(conn, 40)
    claimed = []
    lock = threading.Lock()

    def work(name):
        c = db.get_conn()
        while True:
            job = db.claim_job(c, name)
            if job is None:
                break
            with lock:
                claimed.append(job["id"])
        c.close()

    threads = []
    for i in range(4):
        threads.append(threading.Thread(target=work, args=("worker-" + str(i),)))
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(claimed) == 40
    assert len(set(claimed)) == 40  # no job was claimed twice


def test_healthy_job_is_not_requeued(conn):
    add_jobs(conn, 1)
    db.claim_job(conn, "worker-1")
    assert db.requeue_dead_jobs(conn) == []


def test_dead_worker_job_is_requeued_and_retried(conn):
    add_jobs(conn, 1)
    job = db.claim_job(conn, "worker-1")
    make_heartbeat_stale(conn, job["id"])

    rows = db.requeue_dead_jobs(conn)
    assert rows[0]["status"] == "queued"

    retry = db.claim_job(conn, "worker-2")
    assert retry["id"] == job["id"]
    assert retry["attempts"] == 2


def test_job_fails_when_attempts_run_out(conn):
    add_jobs(conn, 1, max_attempts=1)
    job = db.claim_job(conn, "worker-1")
    make_heartbeat_stale(conn, job["id"])

    rows = db.requeue_dead_jobs(conn)
    assert rows[0]["status"] == "failed"


def test_late_result_from_presumed_dead_worker_is_ignored(conn):
    add_jobs(conn, 1)
    job = db.claim_job(conn, "worker-1")
    make_heartbeat_stale(conn, job["id"])
    db.requeue_dead_jobs(conn)
    db.claim_job(conn, "worker-2")

    assert db.finish_job(conn, job["id"], "worker-1", "done", "late") is False
    assert db.finish_job(conn, job["id"], "worker-2", "done", "real") is True

    row = conn.execute("SELECT status, output FROM jobs WHERE id = %s", (job["id"],)).fetchone()
    assert row["status"] == "done"
    assert row["output"] == "real"
