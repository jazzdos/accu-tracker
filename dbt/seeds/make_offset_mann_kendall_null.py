"""Write the exact null distribution of the Mann-Kendall S statistic to a seed CSV.

For n distinct values in a random order, S is the sum over all pairs i < j of
sign(x[j] - x[i]). Its null distribution depends only on the n! orderings, so this script
enumerates every permutation of range(n) for n from N_MIN to N_MAX and counts how many give each
S. Enumeration is used instead of a recursion or a formula so the table is easy to audit; the
whole run takes about one second (10! is 3,628,800 permutations).

The output has the header ``n,s,permutations`` with rows sorted by n then s. Two identical seeds
are written: offset_mann_kendall_null.csv, read by
dbt/models/marts/fct_offset_vegetation_summary.sql and tagged offsets, and mann_kendall_null.csv,
read by dbt/models/marts/fct_vegetation_summary.sql. The ACCU copy exists because the ACCU build
runs ``dbt build --exclude tag:offsets`` and so cannot read a seed tagged offsets.

Run from the repository root:

    python dbt/seeds/make_offset_mann_kendall_null.py

``--out <path>`` writes one file at that path instead of the two seeds.
tests/test_offset_mann_kendall_seed.py checks that both committed CSVs equal render().
"""

from __future__ import annotations

import argparse
import itertools
import math
from pathlib import Path

import numpy as np

SEED_DIR = Path(__file__).parent
SEED_NAMES = ("offset_mann_kendall_null.csv", "mann_kendall_null.csv")
N_MIN = 4
N_MAX = 10


def counts(n: int) -> dict[int, int]:
    """Return {S: number of permutations of range(n) with that S}."""
    perms = np.fromiter(
        itertools.chain.from_iterable(itertools.permutations(range(n))),
        dtype=np.int8,
        count=math.factorial(n) * n,
    ).reshape(-1, n)
    s = np.zeros(perms.shape[0], dtype=np.int16)
    for i in range(n - 1):
        for j in range(i + 1, n):
            s += np.sign(perms[:, j] - perms[:, i]).astype(np.int16)
    values, tallies = np.unique(s, return_counts=True)
    return {int(v): int(c) for v, c in zip(values, tallies, strict=True)}


def render() -> str:
    """Return the seed CSV text."""
    lines = ["n,s,permutations"]
    for n in range(N_MIN, N_MAX + 1):
        for s, c in sorted(counts(n).items()):
            lines.append(f"{n},{s},{c}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="write one CSV file here instead of the two seeds",
    )
    args = parser.parse_args(argv)
    text = render()
    targets = [args.out] if args.out else [SEED_DIR / name for name in SEED_NAMES]
    for target in targets:
        target.write_text(text, newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
