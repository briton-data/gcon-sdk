"""Tests for gcon_sdk.evidence. Run from the repository root: pytest -q"""
import copy
import json
import os

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from gcon_sdk.evidence import CANON_JCS, CANON_LEGACY, canonical_bytes, main, verify_receipt
from make_vectors import PUBLIC_PEM, make_receipt, sha256_hex


# ---- canonicalization -----------------------------------------------------

def test_legacy_matches_python_default_serialization():
    # GCON today: json.dumps(payload, sort_keys=True) -- note the spaces.
    assert canonical_bytes({"b": 1, "a": "x"}, CANON_LEGACY) == b'{"a": "x", "b": 1}'


def test_jcs_sorts_keys_and_has_no_whitespace():
    assert canonical_bytes({"b": 1, "a": 2}, CANON_JCS) == b'{"a":2,"b":1}'


def test_jcs_does_not_escape_non_ascii():
    assert canonical_bytes({"k": "é"}, CANON_JCS) == '{"k":"é"}'.encode("utf-8")


def test_jcs_sorts_keys_by_utf16_code_units():
    # U+FF5E (BMP) sorts AFTER U+1F600 (astral, surrogate pair D83D..) in UTF-16,
    # but BEFORE it by code point. RFC 8785 requires the UTF-16 order.
    out = canonical_bytes({"\uff5e": 1, "\U0001f600": 2}, CANON_JCS).decode()
    assert out.index("\U0001f600") < out.index("\uff5e")


def test_jcs_escapes_control_characters():
    assert canonical_bytes({"k": "a\nb\x01"}, CANON_JCS) == b'{"k":"a\\nb\\u0001"}'


@pytest.mark.parametrize("bad", [1.5, 2**60, {"x": 0.1}, [1.0]])
def test_jcs_rejects_floats_and_unsafe_ints(bad):
    with pytest.raises(ValueError):
        canonical_bytes({"v": bad}, CANON_JCS)


def test_unknown_canonicalization_rejected():
    with pytest.raises(ValueError):
        canonical_bytes({}, "nope")


# ---- verification: passing cases -------------------------------------------

@pytest.mark.parametrize("canon", [CANON_LEGACY, CANON_JCS])
def test_valid_receipt_with_registered_key(canon):
    res = verify_receipt(make_receipt(canon), registered_public_key_pem=PUBLIC_PEM)
    assert res.ok, [c for c in res.checks if not c.ok]


def test_registered_key_comparison_ignores_whitespace():
    spaced = PUBLIC_PEM.replace("\n", "\r\n  ")
    assert verify_receipt(make_receipt(), registered_public_key_pem=spaced).ok


def test_failed_job_receipts_verify_too():
    # Failure evidence is the point: a "failed" status is attested like any other.
    assert verify_receipt(make_receipt(status="failed"), registered_public_key_pem=PUBLIC_PEM).ok


# ---- verification: failing cases -------------------------------------------

def test_receipt_status_altered_after_signing():
    r = make_receipt()
    r["status"] = "failed"
    assert not verify_receipt(r, PUBLIC_PEM).ok


def test_payload_altered_after_signing():
    r = make_receipt()
    r["worker_attestation"]["payload"]["output_hash"] = sha256_hex("other")
    res = verify_receipt(r, PUBLIC_PEM)
    assert not res.ok
    assert any(c.name == "signature valid" and not c.ok for c in res.checks)


def test_receipt_relayed_under_another_node():
    r = make_receipt()
    r["agent_id"] = "node-test-02"
    assert not verify_receipt(r, PUBLIC_PEM).ok


def test_signed_by_a_different_key_than_registered():
    other = Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ).decode()
    res = verify_receipt(make_receipt(), registered_public_key_pem=other)
    assert not res.ok


def test_no_registered_key_fails_closed_by_default():
    assert not verify_receipt(make_receipt()).ok


def test_embedded_key_allowed_only_when_asked_and_flagged():
    res = verify_receipt(make_receipt(), allow_embedded_key=True)
    assert res.ok
    assert any("SKIPPED" in c.detail for c in res.checks)


def test_attacker_swapping_in_own_key_and_signature_fails_registered_check():
    # Anyone can re-sign a doctored receipt with their own key; the registered key stops it.
    r = make_receipt()
    attacker = Ed25519PrivateKey.generate()
    payload = r["worker_attestation"]["payload"]
    payload["status"] = "completed"
    import base64
    r["worker_attestation"]["signature"] = base64.b64encode(
        attacker.sign(canonical_bytes(payload, CANON_LEGACY))).decode()
    r["worker_attestation"]["public_key_pem"] = attacker.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    assert verify_receipt(r, allow_embedded_key=True).ok          # integrity-only: looks fine
    assert not verify_receipt(r, PUBLIC_PEM).ok                    # identity check: rejected


def test_missing_attestation():
    r = make_receipt()
    del r["worker_attestation"]
    res = verify_receipt(r, PUBLIC_PEM)
    assert not res.ok and "no worker_attestation" in res.checks[0].detail


def test_garbage_signature_and_key_do_not_raise():
    r = make_receipt()
    r["worker_attestation"]["signature"] = "!!!not base64!!!"
    assert not verify_receipt(r, PUBLIC_PEM).ok
    r = make_receipt()
    r["worker_attestation"]["public_key_pem"] = "not a pem"
    assert not verify_receipt(r, allow_embedded_key=True).ok


def test_unknown_canon_value_fails():
    r = make_receipt()
    r["worker_attestation"]["canon"] = "something-new"
    assert not verify_receipt(r, PUBLIC_PEM).ok


def test_wrong_spec_version_fails():
    r = make_receipt(CANON_JCS)
    r["spec"] = "other/v9"
    assert not verify_receipt(r, PUBLIC_PEM).ok


# ---- CLI --------------------------------------------------------------------

def test_cli_exit_codes(tmp_path):
    good = tmp_path / "r.json"
    key = tmp_path / "k.pem"
    good.write_text(json.dumps(make_receipt()))
    key.write_text(PUBLIC_PEM)
    assert main([str(good), "--key", str(key)]) == 0

    bad = copy.deepcopy(make_receipt())
    bad["status"] = "failed"
    (tmp_path / "bad.json").write_text(json.dumps(bad))
    assert main([str(tmp_path / "bad.json"), "--key", str(key)]) == 1
    assert main([str(tmp_path / "missing.json")]) == 2


# ---- committed vectors ---------------------------------------------------------

VECTORS = os.path.join(os.path.dirname(__file__), "..", "..", "examples", "evidence")


def _load(name):
    with open(os.path.join(VECTORS, name), encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.parametrize("name", ["valid_legacy.json", "valid_jcs.json"])
def test_committed_valid_vectors_verify(name):
    key = open(os.path.join(VECTORS, "node.pub.pem"), encoding="utf-8").read()
    assert verify_receipt(_load(name), registered_public_key_pem=key).ok


@pytest.mark.parametrize("name", ["tampered_payload.json", "tampered_receipt_status.json", "wrong_node.json"])
def test_committed_bad_vectors_are_rejected(name):
    key = open(os.path.join(VECTORS, "node.pub.pem"), encoding="utf-8").read()
    assert not verify_receipt(_load(name), registered_public_key_pem=key).ok


def test_receipt_with_summary_but_no_signed_payload_explains_itself():
    # The shape some API responses have: attestation summary, signature and key, but no payload.
    r = make_receipt()
    att = r["worker_attestation"]
    r["worker_attestation"] = {"verified": True, "node_id": "node-test-01",
                               "signature": att["signature"], "public_key_pem": att["public_key_pem"],
                               "job_spec_hash": att["payload"]["job_spec_hash"]}
    res = verify_receipt(r, PUBLIC_PEM)
    assert not res.ok and "signed payload" in res.checks[0].detail
