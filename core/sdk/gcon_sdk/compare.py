"""
Compare two job outputs the way GCON compares replicas in its tolerant modes.

Standard library only. The rules are the server's (verify["mode"]):
  atol               -- same text, and every non-integer number within atol.
  cosine_similarity  -- same text, and the non-integer numbers, read in order as
                        one vector, have a cosine similarity of at least threshold.
In both, the text around the numbers and every integer must be identical.
"""
from __future__ import annotations

import math
import re
from typing import List, Optional, Tuple

DEFAULT_COSINE_THRESHOLD = 0.999

_NUMBER = re.compile(
    r"(?<![\w.])([-+]?(?:(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?|(?:nan|inf(?:inity)?)\b))(?![\w.])",
    re.IGNORECASE,
)
_INTEGER = re.compile(r"[-+]?\d+")
_TRUNCATED = "\n[output truncated: "


def compare_outputs(a: str, b: str, mode: str, parameter: float) -> Tuple[bool, Optional[float], str]:
    """Compare two outputs under a tolerant mode: (matches, score, reason).

    score is the largest absolute difference (atol) or the cosine similarity; None when the
    outputs could not be compared numerically at all.
    """
    if _TRUNCATED in a or _TRUNCATED in b:
        return False, None, "output was truncated, so it cannot be compared in full"
    # re.split with one capture group: text at even positions, numbers at odd ones.
    parts_a, parts_b = _NUMBER.split(a), _NUMBER.split(b)
    if len(parts_a) != len(parts_b) or parts_a[::2] != parts_b[::2]:
        return False, None, "the text around the numbers differs"

    xs: List[float] = []
    ys: List[float] = []
    for x, y in zip(parts_a[1::2], parts_b[1::2]):
        if _INTEGER.fullmatch(x) and _INTEGER.fullmatch(y):
            if x.lstrip("+") != y.lstrip("+"):
                return False, None, f"integer values differ: {x} and {y}"
            continue
        fx, fy = float(x), float(y)
        if not (math.isfinite(fx) and math.isfinite(fy)):
            return False, None, f"non-finite value in the output: {x} and {y}"
        xs.append(fx)
        ys.append(fy)

    if mode == "atol":
        worst = max((abs(x - y) for x, y in zip(xs, ys)), default=0.0)
        if worst > parameter:
            return False, worst, f"largest difference {worst:.6g} exceeds atol {parameter:g}"
        return True, worst, ""

    # The cosine of one-element vectors is 1 for any two values of the same sign, so it proves nothing.
    if len(xs) < 2:
        return False, None, "cosine_similarity needs at least 2 non-integer numbers; use atol for scalars"
    norm_x, norm_y = math.hypot(*xs), math.hypot(*ys)
    if norm_x == 0 or norm_y == 0:
        if norm_x == norm_y:
            return True, 1.0, ""
        return False, None, "one output is all zeros and the other is not"
    cosine = max(-1.0, min(1.0, math.fsum((x / norm_x) * (y / norm_y) for x, y in zip(xs, ys))))
    if cosine < parameter:
        return False, cosine, f"cosine similarity {cosine:.6f} is below the threshold {parameter:g}"
    return True, cosine, ""
