"""Run one job on two independent nodes and compare their results.

Use this for work where a wrong answer is costly, or where different chips can
give slightly different numbers. The job prints a small "embedding"; the
replicas agree if its numbers have a cosine similarity of at least 0.999. The
command must print only results: no timestamps, device names or other text that
changes between runs. You need at least two free workers.

Usage:
    export GCON_URL="<your GCON service URL>"
    export GCON_KEY="gcon_..."
    python examples/02_replicated_job.py
"""
import io
import os
import pathlib
import sys
import time
import zipfile

from gcon_sdk import GconClient, GconAPIError

FINISHED = {"completed", "failed", "cancelled"}


def wait_for_job(client, job_id, timeout=600):
    """Poll until the job reaches a final status."""
    deadline = time.time() + timeout
    job = client.get_job(job_id)
    while job["status"] not in FINISHED:
        if time.time() > deadline:
            sys.exit("Timed out waiting for the job to finish.")
        time.sleep(3)
        job = client.get_job(job_id)
    return job


def make_bundle():
    """A zip holding jobs/embed_demo.py, the job both replicas run."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.write(pathlib.Path(__file__).parent / "jobs" / "embed_demo.py", "embed_demo.py")
    return buffer.getvalue()


def main():
    client = GconClient(api_key=os.environ["GCON_KEY"], base_url=os.environ["GCON_URL"])

    try:
        code = client.upload_code_bundle(make_bundle())["code_bundle"]
        submitted = client.submit_job(
            "replicated-1",
            "python embed_demo.py",
            code_bundle=code,
            verify={"replicas": 2, "mode": "cosine_similarity", "threshold": 0.999},
        )
        job = wait_for_job(client, submitted["job_id"])
    except GconAPIError as e:
        sys.exit(f"GCON API error {e.status_code}: {e.detail}")

    print("job id: ", job["job_id"])
    print("status: ", job["status"])

    if job["status"] != "completed":
        sys.exit(f"Job {job['status']}: {job.get('error')}")

    # "agreed", "disputed" or "unavailable". A disputed job still has the
    # status "completed", so always check this before using the output.
    outcome = (job.get("verification") or {}).get("outcome")
    print("replicas:", outcome)
    if outcome != "agreed":
        sys.exit("The replicas did not agree. Do not use this result.")

    receipt = client.get_receipt(job["receipt_id"])
    for replica in receipt.get("replicas") or []:
        print("  node", replica["node_id"], "output hash", replica["output_hash"])

    assurance = receipt["assurance"]
    print("verdict: ", assurance["level"])
    print("reasons: ", assurance["reasons"])

    if assurance["level"] != "verified":
        sys.exit("Do not rely on this result: it is not verified.")
    print("Result verified by independent replicas:", job.get("output"))


if __name__ == "__main__":
    main()
