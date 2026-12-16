import pytest

import db
import report_metrics


@pytest.fixture
def conn():
    db.init_db()
    c = db.get_conn()
    c.execute("TRUNCATE jobs RESTART IDENTITY")
    yield c
    c.close()


def test_collect_counts_and_age(conn):
    conn.execute("INSERT INTO jobs (command) VALUES ('python jobs/sleep_job.py 1')")
    conn.execute("INSERT INTO jobs (command, status) VALUES ('python jobs/sleep_job.py 1', 'failed')")
    conn.execute("UPDATE jobs SET created_at = now() - interval '120 seconds' WHERE id = 1")

    metrics = report_metrics.collect(conn)
    assert metrics["QueuedJobs"] == 1
    assert metrics["FailedJobsTotal"] == 1
    assert 119 <= metrics["OldestQueuedSeconds"] <= 125


def test_oldest_age_is_zero_when_nothing_is_waiting(conn):
    metrics = report_metrics.collect(conn)
    assert metrics["OldestQueuedSeconds"] == 0


def test_metric_data_format():
    data = report_metrics.to_metric_data({"QueuedJobs": 3, "OldestQueuedSeconds": 9.5})
    assert data[0] == {"MetricName": "QueuedJobs", "Value": 3, "Unit": "Count"}
    assert data[1]["Unit"] == "Seconds"
