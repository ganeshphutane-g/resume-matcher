"""Create the two demo organisations and generate the sample resumes.

    uv run python -m backend.seed
"""
import subprocess
import sys

from backend import db

DEMO_ORGS = [("Acme Recruiting", "acme-demo-key"), ("Globex Talent", "globex-demo-key")]

if __name__ == "__main__":
    for name, key in DEMO_ORGS:
        db.create_org(name, key)
        print(f"org ready: {name}  (key: {key})")
    subprocess.run([sys.executable, "-m", "backend.make_samples", "--n", "60", "--out", "sample_resumes"], check=True)
