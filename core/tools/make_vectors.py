#!/usr/bin/env python3
"""
Generate deterministic test vectors into examples/evidence/.

Run from the repository root:  python tools/make_vectors.py

The signing key is derived from a fixed public string. It is a TEST KEY ONLY:
anyone can reproduce it, so never register it for a real node.
"""
import base64
import hashlib
import json
import os

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from gcon_sdk.evidence import CANON_JCS, CANON_LEGACY, canonical_bytes

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "examples", "evidence")

SEED = hashlib.sha256(b"gcon-evidence-test-vector-key-DO-NOT-USE").digest()
PRIVATE = Ed25519PrivateKey.from_private_bytes(SEED)
PUBLIC_PEM = PRIVATE.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
).decode()


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def make_receipt(canon: str = CANON_LEGACY, status: str = "completed") -> dict:
    output_hash = sha256_hex("stdout of the job")
    payload = {
        "job_id": "job-0001",
        "attempt_id": "job-0001-a1",
        "node_id": "node-test-01",
        "job_spec_hash": sha256_hex("the command this node received"),
        "output_hash": output_hash,
        "status": status,
        "timestamp": "2026-11-05T10:04:12+00:00",
        "execution_backend": "docker",
    }
    attestation = {
        "payload": payload,
        "signature": base64.b64encode(PRIVATE.sign(canonical_bytes(payload, canon))).decode(),
        "public_key_pem": PUBLIC_PEM,
    }
    if canon != CANON_LEGACY:
        attestation["canon"] = canon  # absent means legacy, so old receipts verify unchanged
    receipt = {
        "receipt_id": "0123456789abcdef",
        "job_id": "job-0001",
        "agent_id": "node-test-01",
        "status": status,
        "input_hash": "",
        "output_hash": output_hash,
        "issued_at": "2026-11-05T10:04:13+00:00",
        "worker_attestation": attestation,
    }
    if canon == CANON_JCS:
        receipt["spec"] = "gcon.evidence/v0.1"
    return receipt


def write(name: str, obj) -> None:
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        if isinstance(obj, str):
            f.write(obj)
        else:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.write("\n")


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    write("node.pub.pem", PUBLIC_PEM)
    write("valid_legacy.json", make_receipt(CANON_LEGACY))
    write("valid_jcs.json", make_receipt(CANON_JCS))

    t = make_receipt(CANON_LEGACY)
    t["status"] = "failed"  # receipt altered after signing; attestation still says "completed"
    write("tampered_receipt_status.json", t)

    t = make_receipt(CANON_LEGACY)
    t["worker_attestation"]["payload"]["output_hash"] = sha256_hex("something else")
    write("tampered_payload.json", t)

    t = make_receipt(CANON_LEGACY)
    t["agent_id"] = "node-test-02"  # relayed under a different node's name
    write("wrong_node.json", t)
    print("wrote vectors to", OUT)


if __name__ == "__main__":
    main()
