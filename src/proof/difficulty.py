"""How often does plain random use of a module run into a bug?

Two kinds of random use: ``small`` (few names, amounts near the edges, short histories) and
``wide`` (more names, any amount, longer histories). Neither looks at any test suite.
"""

import ast
import json
import random
import subprocess
import sys
from pathlib import Path
from typing import Any

from proof import differ
from proof.loader import load_path

TRIES = 10000  # of each kind
LIMIT = 10  # a hard bug shows in fewer than this many of them: under 1 in 1,000
PLAIN_NUMBERS = {-1, 0, 1, 2}


def _wide_splitter(rng: random.Random) -> differ.Trace:
    names = "abcdefgh"[: rng.randint(2, 8)]
    top = 10 ** rng.choice([2, 4, 6])
    ops: list[list[Any]] = []
    for _ in range(rng.randint(1, 30)):
        kind = rng.choices(["add", "settle", "simplify", "meddle"], [6, 3, 1, 1])[0]
        if kind == "add":
            people = rng.sample(names, rng.randint(1, len(names)))
            shares = [[p, rng.randint(1, rng.choice([1, 3, 10]))] for p in people]
            ops.append(["add", rng.choice(names), rng.randint(1, top), shares])
        elif kind == "settle":
            ops.append(["settle", *rng.sample(names, 2), rng.randint(1, top)])
        else:
            ops.append([kind])
    return {"new": [], "watch": rng.random() < 0.5, "ops": ops}


def _wide_refunds(rng: random.Random) -> differ.Trace:
    top = 10 ** rng.choice([1, 2, 4, 6])
    keys = [f"k{n}" for n in range(1, 9)]
    paid: dict[str, int] = {}
    ops: list[list[Any]] = []
    for _ in range(rng.randint(1, 30)):
        earlier = [op for op in ops if op[0] == "refund"]
        kind = rng.choices(["capture", "refund", "replay", "look"], [2, 6, 2, 1])[0]
        name = rng.choice(differ.IDS)
        if kind == "capture" or not paid:
            amount = rng.randint(1, top)
            paid.setdefault(name, amount)
            ops.append(["capture", name, amount])
        elif kind == "replay" and earlier:
            ops.append(list(rng.choice(earlier)))
        elif kind == "look":
            ops.append([rng.choice(["status", "refundable"]), name])
        else:
            part = max(1, paid.get(name, top) // rng.choice([1, 2, 5]))
            ops.append(["refund", name, rng.randint(1, part), rng.choice(keys)])
    return {"new": [], "watch": rng.random() < 0.5, "ops": ops}


def _wide_seats(rng: random.Random) -> differ.Trace:
    count, hold = rng.randint(1, 8), rng.randint(1, 20)
    ops: list[list[Any]] = []
    for _ in range(rng.randint(1, 40)):
        kind = rng.choices(["hold", "confirm", "release", "tick"], [6, 2, 2, 3])[0]
        if kind == "tick":
            ops.append(["tick", rng.randint(0, hold + 1)])
        else:
            ops.append([kind, rng.choice("uvwx"), rng.randint(1, count)])
    return {"new": [count, hold], "watch": rng.random() < 0.5, "ops": ops}


WIDE = {"splitter": _wide_splitter, "refunds": _wide_refunds, "seats": _wide_seats}


def shows(module: str, original: Any, variant: Any, trace: differ.Trace) -> bool:
    run = differ.DRIVERS[module][1]
    return run(variant, trace) != run(original, trace)


def measure(
    module: str, original: Any, variant: Any, tries: int = TRIES, seed: int = 2
) -> dict[str, Any]:
    """Hits per kind of random use, and the first short call sequence found."""
    witness = None
    hits = {}
    for kind, sample in (("small", differ.DRIVERS[module][0]), ("wide", WIDE[module])):
        rng = random.Random(seed)
        hits[kind] = 0
        for _ in range(tries):
            trace = sample(rng)
            if shows(module, original, variant, trace):
                hits[kind] += 1
                witness = witness or trace
    if witness:
        witness = differ._shrink(witness, lambda t: shows(module, original, variant, t))
    return {"tries": tries, "hits": hits, "found": witness}


def magic_numbers(original: str, variant: str) -> list[str]:
    """Numbers the broken version uses that the original doesn't. A bug can't be hidden behind
    "if amount == 4817"."""

    def numbers(source: str) -> set[int | float | complex]:
        return {
            node.value for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Constant)
            and isinstance(node.value, int | float | complex)
            and not isinstance(node.value, bool)
        }  # fmt: skip

    new = numbers(variant) - numbers(original) - PLAIN_NUMBERS
    return sorted(map(str, new))


def judge(
    module: str, original: Path, variant: Path, witness: Any, tries: int = TRIES
) -> dict[str, Any]:
    """Why a candidate isn't a valid hard bug (or None), and how rare it is."""
    try:
        magic = magic_numbers(
            original.read_text(encoding="utf-8"), variant.read_text(encoding="utf-8")
        )
    except (SyntaxError, UnicodeDecodeError, OSError) as error:
        return {"reason": f"cannot be read: {error}"}
    if magic:
        return {"reason": f"uses numbers the original does not: {', '.join(magic)}"}
    argv = [sys.executable, "-m", "proof.difficulty", module, str(original), str(variant),
            str(tries), json.dumps(witness)]  # fmt: skip
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=240, check=False)
    except subprocess.TimeoutExpired:
        return {"reason": "random use never finished"}
    if done.returncode:
        return {"reason": "does not run: " + (done.stderr.strip().splitlines() or ["?"])[-1]}
    found: dict[str, Any] = json.loads(done.stdout.splitlines()[-1])
    found["reason"] = None
    if not found["witness_shows_it"]:
        found["reason"] = "its call sequence does not show the bug"
    elif max(found["hits"].values()) >= LIMIT:
        found["reason"] = f"too easy: random use hit it {found['hits']} times in {tries} each"
    return found


def main() -> None:
    module, original, variant, tries, witness = sys.argv[1:]
    good, bad = load_path(Path(original)), load_path(Path(variant))
    try:
        shown = shows(module, good, bad, {"watch": False, **json.loads(witness)})
    except Exception:  # a call sequence in the wrong format shows nothing
        shown = False
    found = measure(module, good, bad, int(tries))
    print("\n" + json.dumps({**found, "witness_shows_it": shown}))


if __name__ == "__main__":
    main()
