"""Sends queue metrics to AWS CloudWatch once a minute.

The most useful one is OldestQueuedSeconds: if it keeps growing, jobs are
waiting and nobody is picking them up (workers are down or stuck).
"""
import os
import time

import db

INTERVAL = int(os.environ.get("METRICS_INTERVAL", "60"))
NAMESPACE = "JobScheduler"


def collect(conn):
    """Read the current numbers from the database."""
    counts = {"queued": 0, "running": 0, "done": 0, "failed": 0}
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM jobs GROUP BY status"
    ).fetchall()
    for row in rows:
        counts[row["status"]] = row["n"]

    # How long has the oldest waiting job been waiting? 0 if nothing is waiting.
    row = conn.execute(
        """
        SELECT COALESCE(EXTRACT(EPOCH FROM now() - MIN(created_at)), 0) AS age
        FROM jobs WHERE status = 'queued'
        """
    ).fetchone()

    return {
        "QueuedJobs": counts["queued"],
        "RunningJobs": counts["running"],
        "FailedJobsTotal": counts["failed"],
        "OldestQueuedSeconds": float(row["age"]),
    }


def to_metric_data(metrics):
    """Turn our numbers into the format CloudWatch expects."""
    data = []
    for name, value in metrics.items():
        unit = "Seconds" if name == "OldestQueuedSeconds" else "Count"
        data.append({"MetricName": name, "Value": value, "Unit": unit})
    return data


def main():
    import boto3  # imported here so the rest of the file works without AWS

    cloudwatch = boto3.client("cloudwatch")
    conn = db.get_conn()
    print("reporting metrics every", INTERVAL, "seconds", flush=True)

    while True:
        metrics = collect(conn)
        cloudwatch.put_metric_data(
            Namespace=NAMESPACE, MetricData=to_metric_data(metrics)
        )
        print("sent", metrics, flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
