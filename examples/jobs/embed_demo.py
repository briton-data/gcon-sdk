"""A tiny "embedding" job with no dependencies, for gcon-simulate.

It adds the same numbers in 32-bit precision. With GCON_DEMO_REVERSE=1 it adds
them in the opposite order, which changes the last digits, much as a different
chip or a parallel reduction does. It is an illustration, not a model.
"""
import json
import os
import struct


def f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def total(values):
    out = 0.0
    for v in values:
        out = f32(out + f32(v))
    return out


reverse = os.environ.get("GCON_DEMO_REVERSE") == "1"
embedding = []
for dim in range(1, 9):
    terms = [1.0 / (dim * 7 + k) for k in range(5000)]
    embedding.append(total(reversed(terms) if reverse else terms))

print(json.dumps({"model": "demo", "embedding": embedding}))
