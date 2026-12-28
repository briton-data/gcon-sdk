"""Offline consensus over several replicas' receipts, and the extra single-receipt checks."""
import base64
import hashlib
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from gcon_sdk.evidence import canonical_bytes, main, verify_receipt, verify_replicas

COMMAND = "python eval.py"


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _receipt(node, output, key=None, hardware=None):
    key = key or Ed25519PrivateKey.generate()
    pem = key.public_key().public_bytes(serialization.Encoding.PEM,
                                        serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    payload = {"job_id": "j1", "node_id": node, "job_spec_hash": _sha(COMMAND), "output_hash": _sha(output),
               "status": "success", "timestamp": "2026-12-17T10:00:00+00:00"}
    if hardware is not None:
        payload["hardware"] = hardware
    receipt = {"job_id": "j1", "agent_id": node, "status": "success", "output_hash": _sha(output),
               "output": output, "issued_at": "2026-12-17T10:00:01+00:00",
               "worker_attestation": {"payload": payload, "public_key_pem": pem,
                                      "signature": base64.b64encode(key.sign(canonical_bytes(payload))).decode()}}
    return receipt, pem


def _pair(second="0.5000001", **kw):
    a, pa = _receipt("a", "0.5")
    b, pb = _receipt("b", second, **kw)
    return [a, b], {"a": pa, "b": pb}


def test_float_noise_needs_a_tolerance():
    receipts, keys = _pair()
    assert not verify_replicas(receipts, keys, command=COMMAND).ok
    assert verify_replicas(receipts, keys, command=COMMAND, atol=1e-4).ok


def test_edited_output_is_caught():
    receipts, keys = _pair()
    receipts[1]["output"] = "0.5"
    assert not verify_replicas(receipts, keys, atol=1e-4).ok


def test_wrong_command_is_caught():
    receipt, key = _receipt("a", "0.5")
    assert not verify_receipt(receipt, key, command="python other.py").ok


def test_issued_before_the_node_signed_is_caught():
    receipt, key = _receipt("a", "0.5")
    receipt["issued_at"] = "2026-12-17T09:00:00+00:00"
    assert not verify_receipt(receipt, key).ok


def test_one_key_signing_twice_is_not_consensus():
    key = Ed25519PrivateKey.generate()
    a, pa = _receipt("a", "0.5", key)
    b, pb = _receipt("b", "0.5", key)
    assert not verify_replicas([a, b], {"a": pa, "b": pb}).ok


def test_a_node_without_a_registered_key_fails():
    receipts, keys = _pair("0.5")
    del keys["b"]
    assert not verify_replicas(receipts, keys).ok
    assert verify_replicas(receipts, keys, allow_embedded_key=True).ok


def test_cli(tmp_path):
    receipts, keys = _pair()
    args = []
    for receipt in receipts:
        node = receipt["agent_id"]
        (tmp_path / f"{node}.json").write_text(json.dumps(receipt), encoding="utf-8")
        (tmp_path / f"{node}.pem").write_text(keys[node], encoding="utf-8")
        args.append(str(tmp_path / f"{node}.json"))
    args += ["--key", f"a={tmp_path / 'a.pem'}", "--key", f"b={tmp_path / 'b.pem'}"]
    assert main(args) == 1
    assert main(args + ["--atol", "1e-4"]) == 0


def test_hardware_is_shown_as_the_nodes_own_claim():
    a, pa = _receipt("a", "0.5", hardware={"vendor": "nvidia", "name": "Tesla T4", "runtime": "CUDA 12.2"})
    b, pb = _receipt("b", "0.5", hardware={"vendor": "amd", "name": "Instinct MI300X", "runtime": "ROCm 6.1", "source": "declared"})
    result = verify_replicas([a, b], {"a": pa, "b": pb})
    assert result.ok
    line = [c for c in result.checks if c.name.startswith("hardware")][0]
    assert "a: nvidia Tesla T4 (CUDA 12.2)" in line.detail and "b: amd Instinct MI300X (ROCm 6.1), declared by its operator" in line.detail
    plain, key = _receipt("c", "0.5")                     # a receipt with no hardware has no such line
    assert not [c for c in verify_receipt(plain, key).checks if c.name.startswith("hardware")]
