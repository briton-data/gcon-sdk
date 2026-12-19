# Changelog

All notable changes to the GCON Python SDK are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/). The GCON API is in alpha, so interfaces may change.

## [Unreleased]

### Added

- Replica comparison with a tolerance, for float differences between chips: `verify={"replicas": 2, "atol": 1e-4}` or `verify={"replicas": 2, "mode": "cosine_similarity", "threshold": 0.999}`. `gcon_sdk.compare` applies the same rules offline.
- `gcon-verify` now takes several receipts and checks that the replicas are independent and agree (`--atol` or `--cosine`), and on any receipt checks that the output on it matches the signed hash, that the node signed your `--command`, and that the timestamps are consistent.
- `gcon-simulate`: run a command twice locally, or compare two saved outputs, and see whether a tolerance would accept the difference. `examples/jobs/embed_demo.py` is a dependency-free input.
- `submit_job` takes `code_bundle`, `github`, `include_repo_in_receipt` and `confirm_rerun`; new `upload_code_bundle`, GitHub token and worker-lease methods. These had been missing, and the server refuses a job that names no code.

- `py.typed` marker, so type checkers use the SDK's type hints.
- Project metadata: authors, URLs, keywords and classifiers.
- `examples/` with a submit-and-check-receipt script and a replicated-job script.
- `gcon_sdk.evidence` and the `gcon-verify` command: check a receipt's worker attestation yourself, using only the node's public key. Install with `pip install -e "sdk[verify]"`.
- `spec/EVIDENCE_FORMAT.md`: draft v0.1 of the evidence record format, with test vectors in `examples/evidence/`.
- Tests for the evidence verifier in `core/tests/`.

### Fixed

- The README, SDK README and examples submitted jobs with no code, which the server refuses. They now upload code first.
- The CI workflow now installs the SDK before running the tests.

## [1.0.0] - 2026-10-13

First release of the SDK in its own public repository.

### Added

- `GconClient`, a synchronous client for the GCON API, usable as a context manager.
- Jobs: `submit_job`, `get_job`, `list_jobs`, `get_job_attempts`, `cancel_job`, `retry_job` and `clear_jobs`.
- Job options: `resourced` jobs with `requires`, `staged` jobs with `stages`, replicated execution with `verify`, `dataset_artifacts`, `callback_url`, `client_reference` and `idempotency_key`.
- Workflows: `submit_workflow` and `list_workflows`.
- Receipts: `list_receipts` and `get_receipt`, including the assurance verdict.
- Artifacts and telemetry: `list_artifacts` and `get_telemetry_events`.
- Account and billing (read-only): `whoami`, `get_plan`, `get_pricing`, `get_usage`, `list_invoices` and `get_invoice`.
- Status methods: `get_cluster`, `get_health`, `get_metrics`, `list_nodes`, `get_node` and `get_node_enrollment_history`.
- `GconAPIError`, raised for any non-2xx response, with `status_code` and `detail`.

[Unreleased]: https://github.com/briton-data/gcon-sdk/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/briton-data/gcon-sdk/releases/tag/v1.0.0
