# Changelog

All notable changes to the GCON Python SDK are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/). The GCON API is in alpha, so interfaces may change.

## [Unreleased]

Nothing yet.

## [1.0.0] - 2026-12-27

First release on PyPI. The repository has been public since 2026-10-13.

### Added

- `GconClient`, a synchronous client for the GCON API, usable as a context manager.
- Jobs: `submit_job`, `get_job`, `list_jobs`, `get_job_attempts`, `cancel_job`, `retry_job` and `clear_jobs`.
- Job options: `resourced` jobs with `requires`, `staged` jobs with `stages`, replicated execution with `verify`, `dataset_artifacts`, `callback_url`, `client_reference`, `idempotency_key`, and `confirm_rerun`.
- The code a job runs: `code_bundle` (with `upload_code_bundle`) or `github` (with `include_repo_in_receipt` and the GitHub token methods). The server refuses a job that names no code.
- Replica comparison with a tolerance, for float differences between chips: `verify={"replicas": 2, "atol": 1e-4}` or `verify={"replicas": 2, "mode": "cosine_similarity", "threshold": 0.999}`. `gcon_sdk.compare` applies the same rules offline.
- Workflows: `submit_workflow` and `list_workflows`.
- Receipts: `list_receipts` and `get_receipt`, including the assurance verdict.
- The receipt's worker attestation can say which accelerator and runtime the worker ran on (`hardware`); `gcon-verify` shows it, as the node's own claim, and for replicas lists each node's.
- Worker keys: `get_node_public_key` returns the signing key a worker registered, for your own workers and any worker that ran one of your jobs.
- GCON-hosted workers: `list_worker_leases`, `request_workers` and `release_worker`.
- Artifacts and telemetry: `list_artifacts` and `get_telemetry_events`.
- Account and billing (read-only): `whoami`, `get_plan`, `get_pricing`, `get_usage`, `list_invoices` and `get_invoice`.
- Status methods: `get_cluster`, `get_health`, `get_metrics`, `list_nodes`, `get_node` and `get_node_enrollment_history`.
- `GconAPIError`, raised for any non-2xx response, with `status_code` and `detail`.
- `gcon-verify`: check a receipt's worker attestation yourself, using only the worker's public key. It also checks that the output on the receipt matches the signed hash, that the worker signed your `--command`, and that the timestamps are consistent. Given several receipts it checks that the replicas are independent and agree (`--atol` or `--cosine`). Install with `pip install "gcon-sdk[verify]"`.
- `gcon-simulate`: run a command twice locally, or compare two saved outputs, and see whether a tolerance would accept the difference. `examples/jobs/embed_demo.py` is a dependency-free input.
- `spec/EVIDENCE_FORMAT.md`: draft v0.1 of the evidence record format, with test vectors in `examples/evidence/`.
- `py.typed` marker, so type checkers use the SDK's type hints.
- Project metadata: authors, URLs, keywords and classifiers.
- `examples/` with a submit-and-check-receipt script and a replicated-job script.
- Tests for the SDK in `core/tests/`.

[Unreleased]: https://github.com/gcon-compute/gcon-sdk/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/gcon-compute/gcon-sdk/releases/tag/v1.0.0
