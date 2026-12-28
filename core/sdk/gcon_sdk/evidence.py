#!/usr/bin/env python3
"""
Verify the worker attestation on a GCON receipt (format draft v0.1), and, given
the receipts of a replicated job, check that the replicas agree.

Uses only the node's Ed25519 public key. It needs no GCON secret and no call
to a GCON server. See spec/EVIDENCE_FORMAT.md for the format and for what a
passing result does and does not prove.

Usage:
    gcon-verify receipt.json --key node.pub.pem
    gcon-verify receipt.json --allow-embedded-key      # integrity only
    gcon-verify receipt.json --key node.pub.pem --command "python eval.py"
    gcon-verify a.json b.json --key NODE_A=a.pem --key NODE_B=b.pem --atol 1e-4
    python -m gcon_sdk.evidence receipt.json --key node.pub.pem

Exit codes: 0 = all checks passed, 1 = a check failed, 2 = bad input.

Install: pip install -e "sdk[verify]"
"""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .compare import compare_outputs

SPEC = "gcon.evidence/v0.1"
CANON_LEGACY = "legacy"  # json.dumps(payload, sort_keys=True): what GCON emits today
CANON_JCS = "jcs"        # RFC 8785 (JSON Canonicalization Scheme), integers/strings only
_MAX_SAFE_INT = 2**53 - 1
_SHORTENED = "... (truncated)"      # how the API marks an output it did not return in full
_CLOCK_SKEW = timedelta(minutes=5)  # between the node's clock and the server's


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


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="surrogatepass")).hexdigest()


def _full_output(receipt: dict) -> Optional[str]:
    output = receipt.get("output")
    if isinstance(output, str) and not output.endswith(_SHORTENED):
        return output
    return None


def _time(value: Any) -> Optional[datetime]:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _hardware(receipt: dict) -> str:
    """What the node says it ran on, as one line (it is the node's own claim)."""
    h = _payload(receipt).get("hardware")
    if not isinstance(h, dict):
        return "not recorded"
    if h.get("vendor") == "none":
        return "cpu only" + (f" ({h['cpu_arch']})" if h.get("cpu_arch") else "")
    text = " ".join(str(p) for p in (h.get("vendor"), h.get("name")) if p) or "unknown"
    text += f" ({h['runtime']})" if h.get("runtime") else ""
    return text + (", declared by its operator" if h.get("source") == "declared" else "")


def verify_receipt(
    receipt: dict,
    registered_public_key_pem: Optional[str] = None,
    allow_embedded_key: bool = False,
    command: Optional[str] = None,
) -> Result:
    """Check a receipt's worker attestation, mirroring GCON's own rules.

    registered_public_key_pem: the key the node enrolled with. This is the only
        key that proves WHO signed.
    allow_embedded_key: verify against the key inside the receipt when no
        registered key is given. That proves the record was not altered after
        signing, but not who signed it (anyone can generate a keypair).
    command: the command you submitted. If given, the node must have signed its hash.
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

    if command is not None:
        res.add("signed command hash == your command", payload.get("job_spec_hash") == _sha256(command),
                "the node signed a different command")

    output = _full_output(receipt)
    if output is None:
        res.add("output matches output_hash", True,
                note="NOT CHECKED: the receipt does not carry the full output")
    else:
        res.add("output matches output_hash", _sha256(output) == receipt.get("output_hash"),
                "the output on the receipt is not what the node hashed and signed")

    if payload.get("hardware") is not None:
        res.add("hardware (the node's own claim)", True, note=_hardware(receipt))

    signed_at = _time(payload.get("timestamp"))
    issued = receipt.get("issued_at")
    if signed_at is None:
        res.add("timestamps", False, f"the signed timestamp is not a date: {payload.get('timestamp')!r}")
    elif issued is None:
        res.add("timestamps", True, note=f"node signed at {payload.get('timestamp')}; no issued_at on receipt")
    else:
        issued_at = _time(issued)
        res.add("timestamps", issued_at is not None and issued_at >= signed_at - _CLOCK_SKEW,
                f"receipt issued_at {issued!r} is earlier than the node's signed time {payload.get('timestamp')!r}",
                note=f"node signed at {payload.get('timestamp')}, issued at {issued}")
    return res


def _payload(receipt: dict) -> dict:
    payload = (receipt.get("worker_attestation") or {}).get("payload")
    return payload if isinstance(payload, dict) else {}


def verify_replicas(
    receipts: List[dict],
    registered_keys: Optional[Dict[str, str]] = None,
    allow_embedded_key: bool = False,
    command: Optional[str] = None,
    atol: Optional[float] = None,
    cosine_threshold: Optional[float] = None,
) -> Result:
    """Check each replica's receipt, then that they are independent and agree.

    registered_keys maps node_id to that node's registered public key.
    Outputs must be identical unless you pass atol or cosine_threshold. The
    mode recorded on a receipt is not signed by the nodes, so it is not used:
    you choose how strict to be.
    """
    if atol is not None and cosine_threshold is not None:
        raise ValueError("pass atol or cosine_threshold, not both")
    res = Result()
    keys = registered_keys or {}
    for receipt in receipts:
        node = str(receipt.get("agent_id"))
        one = verify_receipt(receipt, keys.get(node), allow_embedded_key, command)
        res.checks.extend(Check(f"{node}: {c.name}", c.ok, c.detail) for c in one.checks)

    res.add("at least 2 receipts", len(receipts) >= 2, "consensus needs 2 or more")
    if any(_payload(r).get("hardware") is not None for r in receipts):
        res.add("hardware (each node's own claim)", True,
                note="; ".join(f"{r.get('agent_id')}: {_hardware(r)}" for r in receipts))
    res.add("same job", len({r.get("job_id") for r in receipts}) == 1, "receipts are for different jobs")
    res.add("same command", len({_payload(r).get("job_spec_hash") for r in receipts}) == 1,
            "the nodes signed different commands")
    signers = ["".join(str((r.get("worker_attestation") or {}).get("public_key_pem")).split()) for r in receipts]
    res.add("different nodes and keys",
            len({r.get("agent_id") for r in receipts}) == len(receipts) == len(set(signers)),
            "two receipts come from the same node or signing key, so they are not independent")
    # Files a code-bundle job wrote. Listed in GCON's part of the receipt, not the node's.
    files = [sorted((str(f.get("path")), str(f.get("sha256"))) for f in (r.get("proof") or {}).get("output_files") or [])
             for r in receipts]
    if any(files):
        res.add("same output files", all(f == files[0] for f in files), "the replicas wrote different files")

    if len({r.get("output_hash") for r in receipts}) == 1:
        res.add("replicas agree", True, note="identical output")
        return res
    if atol is None and cosine_threshold is None:
        res.add("replicas agree", False, "output hashes differ (pass atol or cosine_threshold to allow float noise)")
        return res
    outputs = [_full_output(r) for r in receipts]
    if any(o is None or _sha256(o) != r.get("output_hash") for o, r in zip(outputs, receipts)):
        res.add("replicas agree", False, "a receipt lacks the full output its node hashed, so it cannot be compared")
        return res
    mode, parameter = ("atol", atol) if atol is not None else ("cosine_similarity", cosine_threshold)
    for i, first in enumerate(outputs):
        for second in outputs[i + 1:]:
            matches, _score, reason = compare_outputs(first, second, mode, parameter)
            if not matches:
                res.add("replicas agree", False, reason)
                return res
    res.add("replicas agree", True, note=f"within {mode} {parameter:g}")
    return res


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="gcon-verify", description="Verify GCON receipts offline.")
    ap.add_argument("receipts", nargs="+", metavar="receipt",
                    help="receipt JSON file; give one per replica to check consensus")
    ap.add_argument("--key", action="append", default=[], metavar="[NODE_ID=]PEM",
                    help="the node's registered Ed25519 public key; use NODE_ID=path, once per node, for replicas")
    ap.add_argument("--allow-embedded-key", action="store_true",
                    help="if no --key is given, verify against the key embedded in the receipt "
                         "(integrity only; does not prove who signed)")
    ap.add_argument("--command", help="the command you submitted, to check the node ran that one")
    tolerance = ap.add_mutually_exclusive_group()
    tolerance.add_argument("--atol", type=float, help="replicas: allow numbers to differ by this much")
    tolerance.add_argument("--cosine", type=float, metavar="THRESHOLD",
                           help="replicas: require this cosine similarity of the numbers")
    args = ap.parse_args(argv)

    try:
        receipts = []
        for path in args.receipts:
            with open(path, encoding="utf-8-sig") as f:
                receipts.append(json.load(f))
        keys: Dict[Optional[str], str] = {}
        for spec in args.key:
            node, sep, path = spec.partition("=")
            with open(path if sep else spec, encoding="utf-8") as f:
                keys[node if sep else None] = f.read()
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if not all(isinstance(r, dict) for r in receipts):
        print("error: receipt must be a JSON object", file=sys.stderr)
        return 2

    if len(receipts) == 1:
        key = keys.get(receipts[0].get("agent_id"), keys.get(None))
        if args.key and key is None:
            print("error: no --key given for this receipt's node", file=sys.stderr)
            return 2
        result = verify_receipt(receipts[0], key, args.allow_embedded_key, args.command)
    else:
        if None in keys:
            print("error: with several receipts, give keys as --key NODE_ID=path", file=sys.stderr)
            return 2
        result = verify_replicas(receipts, keys, args.allow_embedded_key, args.command, args.atol, args.cosine)
    for c in result.checks:
        print(f"  [{'ok' if c.ok else 'FAIL'}] {c.name}" + (f" - {c.detail}" if c.detail else ""))
    print("PASS" if result.ok else "FAIL")
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
