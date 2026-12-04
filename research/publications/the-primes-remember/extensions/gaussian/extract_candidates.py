"""Extract rational proposals from the archived modulus-8 control. No zero finding."""

import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path

import numpy as np


SOURCE_HASHES = {
    "echo_toy_zeros.npz": "33771feeed9464714921cb3ed3c81f4042e775251c8265e23e030fb8d66b8279",
    "echo_toy.json": "4193f77d2daa68ed71e34c5463a3b904f745d526de7215d25c338a4964caa899",
    "echo_check.py": "a733e219197011fcf47fa02ded801c48a21bdbf6d0f4a9771356b5bbae17ae76",
    "silence_principle.py": "5146ba13589d8fc4de44cb23229c2c8ef0bffbe33be8b0e2cdddbeb2628ca1a6",
}
COUNTS = [202, 289, 333, 333, 325, 413, 457, 457]
CONDUCTORS = [1, 4, 8, 8, 7, 28, 56, 56]
SCALE = 10**9
LIMIT = 80


def endpoint(grid_integer):
    whole, frac = divmod(grid_integer, SCALE)
    return f"{whole}.{frac:09d}"


def extract(source):
    for name, expected in SOURCE_HASHES.items():
        actual = hashlib.sha256((source / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Input changed: {name} has SHA-256 {actual}")
    header = json.loads((source / "echo_toy.json").read_text())
    rows = header["zero_counts_conductor_found_expected"]
    if [header[k] for k in ("Q", "d", "h")] != [8, 7, 4]:
        raise ValueError("Wrong control")
    if [r[0] for r in rows] != CONDUCTORS or [r[1] for r in rows] != COUNTS:
        raise ValueError("Unexpected archive layout")
    result = {
        "Q": 8, "d": 7, "h": 4, "cut": LIMIT, "source_sha256": SOURCE_HASHES,
        "source_row_sizes": COUNTS, "source_row_conductors": CONDUCTORS, "twists": [],
    }
    with np.load(source / "echo_toy_zeros.npz", allow_pickle=False) as original:
        gam, sgn = original["gam"], original["sgn"]
        if gam.shape != (sum(COUNTS),) or sgn.shape != gam.shape:
            raise ValueError("Unexpected archive dimensions")
        offset = 0
        for i, length in enumerate(COUNTS):
            g = gam[offset:offset + length]
            signs = sgn[offset:offset + length]
            offset += length
            if not (np.isfinite(g).all() and (g > 0).all() and (np.diff(g) > 0).all()):
                raise ValueError(f"Invalid sorted row {i + 1}")
            if not (signs == (1 if i < 4 else -1)).all():
                raise ValueError(f"Wrong sign for row {i + 1}")
            if i < 4:
                continue
            proposed = []
            for ordinate in g[g < LIMIT]:
                mid = round(Fraction.from_float(float(ordinate)) * SCALE)
                # The numerical proposal only chooses endpoints. Hardy Z must change sign.
                proposed.append([endpoint(mid - 10), endpoint(mid + 10)])
            result["twists"].append({"source_row": i + 1, "positive": proposed})
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original_check_directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(extract(args.original_check_directory), indent=1) + "\n")
