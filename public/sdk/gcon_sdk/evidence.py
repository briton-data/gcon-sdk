#!/usr/bin/env python3
"""
Verify the worker attestation on a GCON receipt (format draft v0.1).

Uses only the node's Ed25519 public key. It needs no GCON secret and no call
to a GCON server. See spec/EVIDENCE_FORMAT.md for the format and for what a
passing result does and does not prove.

Usage:
    gcon-verify receipt.json --key node.pub.pem
    gcon-verify receipt.json --allow-embedded-key      # integrity only
    python -m gcon_sdk.evidence receipt.json --key node.pub.pem

Exit codes: 0 = all checks passed, 1 = a check failed, 2 = bad input.

Install: pip install "gcon-sdk[verify]"
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
import sys
from dataclasses import dataclass, field
from typing import Any, List, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

SPEC = "gcon.evidence/v0.1"
CANON_LEGACY = "legacy"  # json.dumps(payload, sort_keys=True): what GCON emits today
CANON_JCS = "jcs"        # RFC 8785 (JSON Canonicalization Scheme), integers/strings only
_MAX_SAFE_INT = 2**53 - 1


# --------------------------------------------------------------------------
# Canonicalization
# --------------------------------------------------------------------------

def _jcs(value: Any) -> str:
    """RFC 8785 serialization for the value types allowed in signed payloads.

    Floats are rejected on purpose: their canonical form differs between
    languages, so signed payloads must carry integers or strings instead.
    """
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        if abs(value) > _MAX_SAFE_INT:
            raise ValueError("integer outside the safe range (+/-2^53-1); use a string")
        return str(value)
    if isinstance(value, float):
        raise ValueError("floats are not allowed in signed payloads; use an integer or a string")
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("string contains a lone surrogate")
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_jcs(v) for v in value) + "]"
    if isinstance(value, dict):
        for k in value:
            if not isinstance(k, str):
                raise ValueError("object keys must be strings")
        # RFC 8785 sorts keys by UTF-16 code units, not by code points.
        keys = sorted(value, key=lambda s: s.encode("utf-16-be", "surrogatepass"))
        return "{" + ",".join(_jcs(k) + ":" + _jcs(value[k]) for k in keys) + "}"
    raise ValueError(f"unsupported type in signed payload: {type(value).__name__}")


def canonical_bytes(payload: dict, canon: str = CANON_LEGACY) -> bytes:
    if canon == CANON_LEGACY:
        # Byte-for-byte what gcon.execution.worker_identity._canonical_bytes does.
        return json.dumps(payload, sort_keys=True).encode()
    if canon == CANON_JCS:
        return _jcs(payload).encode("utf-8")
    raise ValueError(f"unknown canonicalization: {canon!r}")


# --------------------------------------------------------------------------
# Verification
# --------------------------------------------------------------------------

@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


@dataclass
class Result:
    checks: List[Check] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks)

    def add(self, name: str, ok: bool, fail_detail: str = "", note: str = "") -> bool:
        """Record a check. fail_detail is kept only if it failed; note only if it passed."""
        self.checks.append(Check(name, ok, note if ok else fail_detail))
        return ok


def _same_key(a: str, b: str) -> bool:
    return "".join(a.split()) == "".join(b.split())


def _verify_signature(public_key_pem: str, message: bytes, signature_b64: str) -> bool:
    try:
        key = serialization.load_pem_public_key(public_key_pem.encode())
        if not isinstance(key, Ed25519PublicKey):
            return False
        key.verify(base64.b64decode(signature_b64, validate=True), message)
        return True
    except (InvalidSignature, ValueError, TypeError, binascii.Error):
        return False


def verify_receipt(
    receipt: dict,
    registered_public_key_pem: Optional[str] = None,
    allow_embedded_key: bool = False,
) -> Result:
    """Check a receipt's worker attestation, mirroring GCON's own rules.

    registered_public_key_pem: the key the node enrolled with. This is the only
        key that proves WHO signed.
    allow_embedded_key: verify against the key inside the receipt when no
        registered key is given. That proves the record was not altered after
        signing, but not who signed it (anyone can generate a keypair).
    """
    res = Result()

    spec = receipt.get("spec")
    if spec is not None:
        if not res.add("spec", isinstance(spec, str) and spec.startswith("gcon.evidence/v0."),
                       f"spec = {spec!r}"):
            return res

    att = receipt.get("worker_attestation")
    if not att:
        res.add("attestation present", False, "no worker_attestation block on this receipt")
        return res
    payload, sig, embedded = att.get("payload"), att.get("signature"), att.get("public_key_pem")
    if not (isinstance(payload, dict) and sig and embedded):
        if sig and embedded and payload is None:
            why = ("the receipt shows an attestation summary but not the signed payload, "
                   "so the signature cannot be re-checked offline")
        else:
            why = "missing payload, signature or public key"
        res.add("attestation present", False, why)
        return res
    res.add("attestation present", True)

    canon = att.get("canon", CANON_LEGACY)
    try:
        message = canonical_bytes(payload, canon)
    except ValueError as e:
        res.add("canonicalization", False, str(e))
        return res
    res.add("canonicalization", True, note=canon)

    if registered_public_key_pem is not None:
        if not res.add("signing key is the registered key",
                       _same_key(embedded, registered_public_key_pem),
                       "attestation key differs from the key registered for this node"):
            return res
        verify_key = registered_public_key_pem
    elif allow_embedded_key:
        res.add("signing key is the registered key", True,
                note="SKIPPED: no registered key given; identity of signer not established")
        verify_key = embedded
    else:
        res.add("signing key is the registered key", False,
                "no registered key given (pass one, or allow the embedded key for an integrity-only check)")
        return res

    if not res.add("signature valid", _verify_signature(verify_key, message, sig),
                   "Ed25519 signature does not match the payload"):
        return res

    # What the node signed must be what the receipt says happened.
    pairs = (("job_id", "job_id"), ("node_id", "agent_id"),
             ("status", "status"), ("output_hash", "output_hash"))
    for pfield, rfield in pairs:
        res.add(f"payload.{pfield} == receipt.{rfield}",
                payload.get(pfield) == receipt.get(rfield),
                f"attestation says {payload.get(pfield)!r}, receipt says {receipt.get(rfield)!r}")
    return res


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="gcon-verify", description="Verify a GCON receipt's worker attestation.")
    ap.add_argument("receipt", help="path to a receipt JSON file")
    ap.add_argument("--key", help="path to the node's registered Ed25519 public key (PEM)")
    ap.add_argument("--allow-embedded-key", action="store_true",
                    help="if no --key is given, verify against the key embedded in the receipt "
                         "(integrity only; does not prove who signed)")
    args = ap.parse_args(argv)

    try:
        with open(args.receipt, encoding="utf-8") as f:
            receipt = json.load(f)
        key_pem = open(args.key, encoding="utf-8").read() if args.key else None
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not isinstance(receipt, dict):
        print("error: receipt must be a JSON object", file=sys.stderr)
        return 2

    result = verify_receipt(receipt, key_pem, args.allow_embedded_key)
    for c in result.checks:
        print(f"  [{'ok' if c.ok else 'FAIL'}] {c.name}" + (f" - {c.detail}" if c.detail else ""))
    print("PASS" if result.ok else "FAIL")
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
