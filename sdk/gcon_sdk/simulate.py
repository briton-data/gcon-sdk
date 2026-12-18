"""
Local dry run of a replicated job: run it twice on your machine and compare the
printed output the way GCON compares replicas. Nothing is sent to a server and
no receipt is produced. Standard library only.

    gcon-simulate -- python job.py                       # is it deterministic?
    gcon-simulate --env-a CUDA_VISIBLE_DEVICES= --env-b CUDA_VISIBLE_DEVICES=0 \\
                  --atol 1e-4 -- python job.py           # CPU vs GPU 0
    gcon-simulate --outputs nvidia.txt amd.txt --atol 1e-4   # outputs from two machines

Exit codes: 0 = the outputs agree, 1 = they do not, 2 = could not run.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
from typing import List, Optional

from .compare import compare_outputs


def _environment(pairs: List[str]) -> dict:
    env = dict(os.environ)
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise ValueError(f"expected KEY=VALUE, got {pair!r}")
        env[key] = value
    return env


def _run(command: List[str], pairs: List[str], timeout: float) -> str:
    done = subprocess.run(command, env=_environment(pairs), stdout=subprocess.PIPE, timeout=timeout)
    if done.returncode != 0:
        raise RuntimeError(f"command exited with code {done.returncode}")
    return done.stdout.decode("utf-8", errors="replace")


def _read(path: str) -> str:
    with open(path, "rb") as f:
        raw = f.read()
    # PowerShell's ">" writes UTF-16 with a byte-order mark.
    encoding = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    return raw.decode(encoding, errors="replace").replace("\r\n", "\n")


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command: List[str] = []
    if "--" in argv:
        i = argv.index("--")
        argv, command = argv[:i], argv[i + 1:]

    ap = argparse.ArgumentParser(prog="gcon-simulate",
                                 description="Run a command twice locally and compare the outputs.",
                                 epilog="Put the command to run after --")
    ap.add_argument("--env-a", action="append", default=[], metavar="KEY=VALUE", help="set for run A")
    ap.add_argument("--env-b", action="append", default=[], metavar="KEY=VALUE", help="set for run B")
    ap.add_argument("--outputs", nargs=2, metavar=("A", "B"), help="compare two saved outputs instead of running")
    ap.add_argument("--timeout", type=float, default=600, help="seconds per run (default 600)")
    tolerance = ap.add_mutually_exclusive_group()
    tolerance.add_argument("--atol", type=float, help="allow numbers to differ by this much")
    tolerance.add_argument("--cosine", type=float, metavar="THRESHOLD", help="require this cosine similarity")
    args = ap.parse_args(argv)

    if bool(command) == bool(args.outputs):
        ap.error("give either a command after -- or --outputs A B")
    if args.atol is not None and not args.atol > 0:
        ap.error("--atol must be greater than 0")
    if args.cosine is not None and not 0 < args.cosine <= 1:
        ap.error("--cosine must be greater than 0 and at most 1")

    try:
        if args.outputs:
            a, b = (_read(p) for p in args.outputs)
        else:
            a, b = (_run(command, env, args.timeout) for env in (args.env_a, args.env_b))
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    for label, text in (("A", a), ("B", b)):
        print(f"run {label}: sha256 {hashlib.sha256(text.encode()).hexdigest()}  ({len(text)} characters)")
    if command and args.env_a == args.env_b:
        print("note: both runs used the same settings, so this checks determinism, not two devices")

    if a == b:
        print("AGREED - identical output")
        return 0
    if args.atol is None and args.cosine is None:
        print("DISPUTED - output differs (try --atol or --cosine if this is float noise)")
        return 1
    mode, parameter = ("atol", args.atol) if args.atol is not None else ("cosine_similarity", args.cosine)
    matches, score, reason = compare_outputs(a, b, mode, parameter)
    if matches:
        label = "largest difference" if mode == "atol" else "cosine similarity"
        print(f"AGREED - within {mode} {parameter:g} ({label} {score:.8g})")
        return 0
    print(f"DISPUTED - {reason}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
