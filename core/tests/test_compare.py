"""Tolerant comparison, replica consensus and the local simulator."""
import json
import pathlib
import sys

import pytest

from gcon_sdk.compare import compare_outputs
from gcon_sdk.simulate import main as simulate

ROOT = pathlib.Path(__file__).resolve().parents[2]
VECTORS = json.loads((pathlib.Path(__file__).parent / "compare_vectors.json").read_text(encoding="utf-8"))
DEMO = str(ROOT / "examples" / "jobs" / "embed_demo.py")


@pytest.mark.parametrize("case", VECTORS, ids=[c["name"] for c in VECTORS])
def test_vectors(case):
    matches, _score, reason = compare_outputs(case["a"], case["b"], case["mode"], case["parameter"])
    assert matches is case["matches"], reason


@pytest.mark.parametrize("flags, code", [([], 1), (["--atol", "1e-4"], 0), (["--cosine", "0.999"], 0),
                                         (["--atol", "1e-12"], 1)])
def test_simulate_demo(flags, code):
    assert simulate(flags + ["--env-b", "GCON_DEMO_REVERSE=1", "--", sys.executable, DEMO]) == code


def test_simulate_same_settings_agree():
    assert simulate(["--", sys.executable, DEMO]) == 0


def test_simulate_saved_outputs_including_utf16(tmp_path):
    (tmp_path / "a.txt").write_text("v 0.5\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("v 0.5000001\n", encoding="utf-16")
    assert simulate(["--outputs", str(tmp_path / "a.txt"), str(tmp_path / "b.txt"), "--atol", "1e-4"]) == 0


def test_simulate_failing_command():
    assert simulate(["--", sys.executable, "-c", "raise SystemExit(3)"]) == 2
