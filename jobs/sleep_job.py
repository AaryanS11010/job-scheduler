"""A tiny demo job: sleep for N seconds, then print a message.

Usage: python jobs/sleep_job.py 5
"""
import sys
import time

seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 3
time.sleep(seconds)
print("slept for", seconds, "seconds")
