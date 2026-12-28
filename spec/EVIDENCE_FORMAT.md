# GCON Evidence Record, draft v0.1

**Status:** draft. Feedback is welcome in the issue tracker. This is not an industry standard.

## 1. Purpose

A GCON receipt records that a worker node ran a job and what happened. This document defines the part of a receipt that **anyone can verify without trusting GCON's servers or holding any GCON secret**: the worker attestation. The reference verifier is `gcon_sdk.evidence`.

Goals: independent verification, and a format other tools can implement.
Non-goals: proving the job's output is correct, hiding job data, or describing GCON's internals.

## 2. Receipt fields used for verification

| Field | Type | Meaning |
|---|---|---|
| `spec` | string | Optional. `"gcon.evidence/v0.1"`. Absent on earlier receipts. |
| `receipt_id` | string | Receipt identifier. |
| `job_id` | string | Job identifier. |
| `agent_id` | string | Node recorded as having run the job. |
| `status` | string | Outcome, for example `completed` or `failed`. |
| `output_hash` | string | SHA-256 hex digest of the job output. |
| `output` | string | Optional. The job's output (a replica's own output, on a replica receipt). Counts only if it is not cut short (a value ending `... (truncated)` is not the full output). |
| `issued_at` | string | Optional. When GCON issued the receipt. Not signed by the node. |
| `worker_attestation` | object | The independently verifiable part (section 3). |

Other fields on a receipt, such as `proof`, `usage` and `assurance`, are issued by GCON and are not covered by this document.

## 3. Worker attestation

```json
"worker_attestation": {
  "payload":        { ... },
  "signature":      "<base64 Ed25519 signature>",
  "public_key_pem": "<PEM, Ed25519 public key>",
  "canon":          "jcs"
}
```

`canon` is optional and names the canonicalization (section 4). If absent, it is `legacy`.

### 3.1 Signed payload

The node signs the payload with its own Ed25519 private key.

| Field | Meaning |
|---|---|
| `job_id` | Job. |
| `attempt_id` | Which attempt of the job. |
| `node_id` | The node's own identity. |
| `job_spec_hash` | Hash of the command the node received. |
| `output_hash` | The node's own hash of its output. |
| `status` | Outcome as the node saw it. |
| `timestamp` | When the node produced the result. |
| `execution_backend` | Optional. `docker` or `subprocess`. |
| `hardware` | Optional. What the node says it ran on: `vendor`, `name`, `runtime` (for example `CUDA 12.2`), `driver`, `memory_mb`, `count`, `cpu_arch`, and `source` (`detected` by the node, or `declared` by its operator). The node's own claim, like `execution_backend`. |

A verifier checks the payload exactly as stored. Later minor versions may add optional fields without breaking receipts that lack them.

## 4. Canonicalization

The signature is over the canonical bytes of `payload`.

- **`legacy`** (default): Python `json.dumps(payload, sort_keys=True)` encoded as UTF-8, with its default `", "` and `": "` separators and ASCII escaping. It exists so earlier receipts verify.
- **`jcs`**: RFC 8785 JSON Canonicalization Scheme. Keys are sorted by UTF-16 code units, with no whitespace and no escaping of non-ASCII characters.

In `jcs` payloads every value must be a string, an integer in the range ±(2^53 − 1), a boolean, null, an array or an object. **Floats are forbidden**, because their canonical text differs between languages.

## 5. Signature and keys

- Algorithm: Ed25519. The signature is the base64 of the 64-byte signature over the canonical payload bytes.
- A key embedded in a receipt proves **only that the record was not altered after signing**. It does not prove who signed, because anyone can generate a keypair. To establish identity, compare it with the **registered public key**, the key the node enrolled with.
- A GCON service may return the key a node registered (`GET /nodes/{node_id}/public-key`, for the caller's own nodes and any node that ran the caller's jobs). A key obtained this way is as trustworthy as that service: it shows the signature matches the service's records, not who operates the node. For an independent check, obtain the key from the node's operator.
- A verifier must fail closed when no registered key is available, unless the caller explicitly asks for an integrity-only check and the result says so.

## 6. Verification procedure

1. If `spec` is present, it must start with `gcon.evidence/v0.`.
2. `worker_attestation` must contain `payload`, `signature` and `public_key_pem`. If not, the receipt has no independently verifiable evidence.
3. Select the canonicalization from `canon` (default `legacy`). An unknown value fails.
4. If a registered key is given, `public_key_pem` must equal it, ignoring whitespace. If none is given, fail unless an integrity-only check was requested.
5. Verify the Ed25519 signature over the canonical payload bytes.
6. The payload must agree with the receipt: `job_id`, `node_id` with `agent_id`, `status` and `output_hash`.
7. Optional checks. If the full `output` is present, its SHA-256 must equal `output_hash`. If the verifier knows the submitted command, its SHA-256 must equal the payload's `job_spec_hash`. `issued_at` must not be earlier than the payload's `timestamp` by more than a few minutes of clock skew.

### 6.1 Replicas

Given the receipts of one replicated job, a verifier checks each as above, then that they have the same `job_id` and `job_spec_hash`, come from different `agent_id`s that signed with different keys, and agree. Agreement means equal `output_hash`, or, if the verifier chose a tolerance, outputs (each matching its signed `output_hash`) that match under it: the text around the numbers and every integer identical, and the other numbers within an absolute tolerance or a cosine similarity (reference: `core/sdk/gcon_sdk/compare.py`, vectors in `core/tests/compare_vectors.json`). The tolerance recorded in `execution_proof` is not signed by the nodes, so a verifier takes it from its own caller.

Do not store a "verified" flag in a record. Check every time.

## 7. What a valid record does and does not prove

**Proves:** the holder of the node's registered key signed exactly this payload, the receipt agrees with it, and nothing in the payload was changed afterwards.

**Does not prove:** that the node told the truth. A dishonest node could report a false `output_hash`, or sign `execution_backend: "docker"` while running the job directly on the host. A valid record establishes who made a claim, not that the claim is correct.

## 8. Versioning

`spec` carries `gcon.evidence/v<major>.<minor>`. Minor versions only add optional fields. A major version may change the verification rules.

## 9. Reference verifier and test vectors

```bash
pip install -e "sdk[verify]"
gcon-verify examples/evidence/valid_legacy.json --key examples/evidence/node.pub.pem
```

Test vectors are in `examples/evidence/` and are regenerated by `tools/make_vectors.py`. Their key is derived from a public string, so it is for tests only and must never be registered for a real node.
