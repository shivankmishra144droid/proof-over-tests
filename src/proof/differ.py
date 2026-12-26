"""Tell two versions of a module apart by sending both the same random calls.

Only what the spec promises is compared: return values, the kind of error (never its wording)
and visible state. ``simplify`` may have many right answers, so its output is checked against
the rules instead of being compared.
"""

import json
import random
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from proof.loader import load_path

Trace = dict[str, Any]


def outcome(call: Callable[[], Any], keep: Callable[[Any], Any] | None = None) -> list[Any]:
    try:
        value = call()
        return ["ok", None if keep is None else keep(value)]
    except KeyError:
        return ["raise", "KeyError"]
    except ValueError:
        return ["raise", "ValueError"]
    except Exception as error:  # a variant may raise anything
        return ["raise", type(error).__name__]


def exact(kind: type) -> Callable[[Any], Any]:
    return lambda value: value if type(value) is kind else f"not a {kind.__name__}: {value!r}"


# splitter

NAMES = ["a", "b", "B", "c", "d"]
AMOUNTS = [-1, 0, 1, 2, 3, 5, 7, 10, 100, 101, 1000, 10**17 + 1, 3 * 10**18 + 7]


def _balances(ledger: Any) -> list[Any]:
    def tidy(value: Any) -> Any:
        return sorted([str(k), exact(int)(v)] for k, v in value.items())

    return outcome(ledger.balances, tidy)


def _check_payments(ledger: Any) -> str:
    before = dict(ledger.balances())
    payments = list(ledger.simplify())
    if dict(ledger.balances()) != before:
        return "changed the ledger"
    left = dict(before)
    for giver, taker, amount in payments:
        if type(amount) is not int or amount <= 0 or giver == taker:
            return "bad payment"
        left[giver] = left.get(giver, 0) + amount
        left[taker] = left.get(taker, 0) - amount
    if any(left.values()):
        return "does not settle everyone"
    if len(payments) > max(sum(1 for b in before.values() if b) - 1, 0):
        return "too many payments"
    return "ok"


def _splitter_sample(rng: random.Random) -> Trace:
    ops: list[list[Any]] = []
    for _ in range(rng.randint(1, 10)):
        kind = rng.choices(["add", "settle", "simplify", "meddle"], [6, 2, 1, 1])[0]
        if kind == "add":
            people = rng.sample(NAMES, rng.choice([0, 1, 2, 2, 3, 3, 4, 5]))
            weights = [rng.choice([1, 1, 1, 1, 2, 3, 7, 0, -1]) for _ in people]
            if rng.random() < 0.7:
                weights = [max(w, 1) for w in weights]
            amount = rng.choice(AMOUNTS)
            ops.append(["add", rng.choice(NAMES), amount, list(zip(people, weights, strict=True))])
        elif kind == "settle":
            ops.append(["settle", rng.choice(NAMES), rng.choice(NAMES), rng.choice(AMOUNTS)])
        else:
            ops.append([kind])
    return {"new": [], "watch": rng.random() < 0.5, "ops": ops}


def _splitter_run(module: Any, trace: Trace) -> list[Any]:
    start = outcome(module.Ledger)
    if start[0] == "raise":
        return [start]
    ledger = module.Ledger()
    log: list[Any] = []
    for kind, *args in trace["ops"]:
        if kind == "add":
            payer, amount, pairs = args
            log.append(outcome(lambda: ledger.add_expense(payer, amount, dict(pairs))))  # noqa: B023
        elif kind == "settle":
            log.append(outcome(lambda: ledger.settle(*args)))  # noqa: B023
        elif kind == "simplify":
            log.append(outcome(lambda: _check_payments(ledger), str))
        else:  # edit what was returned; the ledger must not notice
            log.append(outcome(lambda: (ledger.balances().clear(), ledger.simplify().clear())))
            log.append(_balances(ledger))
        if trace["watch"]:
            log.append(_balances(ledger))
    log.append(_balances(ledger))
    log.append(outcome(lambda: _check_payments(ledger), str))
    return log


# refunds

IDS = ["p", "q", "r"]


def _refunds_sample(rng: random.Random) -> Trace:
    ops: list[list[Any]] = []
    for _ in range(rng.randint(1, 12)):
        kind = rng.choices(["capture", "refund", "replay", "status", "refundable"], [3, 6, 2, 1, 1])
        earlier = [op for op in ops if op[0] == "refund"]
        if kind[0] == "capture":
            ops.append(["capture", rng.choice(IDS), rng.choice([10, 10, 100, 5, 1, 0, -1])])
        elif kind[0] == "replay" and earlier:
            ops.append(list(rng.choice(earlier)))
        elif kind[0] in ("refund", "replay"):
            amount = rng.choice([1, 2, 3, 5, 5, 9, 10, 10, 11, 100, 101, 0, -1])
            ops.append(["refund", rng.choice(IDS), amount, rng.choice(["k1", "k2", "k3", "k4"])])
        else:
            ops.append([kind[0], rng.choice([*IDS, "zz"])])
    return {"new": [], "watch": rng.random() < 0.5, "ops": ops}


def _refunds_look(payments: Any) -> list[Any]:
    return [
        [outcome(lambda: payments.status(i), str), outcome(lambda: payments.refundable(i), exact(int))]  # noqa: B023, E501
        for i in [*IDS, "zz"]
    ]  # fmt: skip


def _refunds_run(module: Any, trace: Trace) -> list[Any]:
    start = outcome(module.Payments)
    if start[0] == "raise":
        return [start]
    payments = module.Payments()
    log: list[Any] = []
    for kind, *args in trace["ops"]:
        if kind == "capture":
            log.append(outcome(lambda: payments.capture(*args)))  # noqa: B023
        elif kind == "refund":
            log.append(outcome(lambda: payments.refund(*args), exact(int)))  # noqa: B023
        elif kind == "status":
            log.append(outcome(lambda: payments.status(*args), str))  # noqa: B023
        else:
            log.append(outcome(lambda: payments.refundable(*args), exact(int)))  # noqa: B023
        if trace["watch"]:
            log.append(_refunds_look(payments))
    log.append(_refunds_look(payments))
    return log


# seats


def _seats_sample(rng: random.Random) -> Trace:
    count = rng.choice([1, 2, 2, 3, 3, 3, 0, -1])
    hold = rng.choice([1, 2, 5, 5, 5, 0, -1]) if rng.random() < 0.3 else rng.choice([2, 5])
    seats = [*range(1, max(count, 1) + 1)] * 4 + [0, -1, max(count, 0) + 1]
    ops: list[list[Any]] = []
    for _ in range(rng.randint(1, 14)):
        kind = rng.choices(["hold", "confirm", "release", "state", "counts", "tick"],
                           [5, 3, 2, 1, 1, 4])[0]  # fmt: skip
        if kind == "tick":
            ops.append(["tick", rng.choice([0, 1, 1, max(hold - 1, 0), max(hold, 0), hold + 1 if hold > 0 else 1])])  # noqa: E501
        elif kind == "counts":
            ops.append(["counts"])
        elif kind == "state":
            ops.append(["state", rng.choice(seats)])
        else:
            ops.append([kind, rng.choice(["u", "u", "v"]), rng.choice(seats)])
    return {"new": [count, hold], "watch": rng.random() < 0.5, "ops": ops}


def _counts(value: Any) -> Any:
    return [exact(int)(value.get(k)) for k in ("free", "held", "confirmed")]


def _seats_run(module: Any, trace: Trace) -> list[Any]:
    now = [100]
    count, hold = trace["new"]
    start = outcome(lambda: module.Seats(count, hold, lambda: now[0]))
    if start[0] == "raise":
        return [start]
    seats = module.Seats(count, hold, lambda: now[0])

    def look() -> list[Any]:
        states = [outcome(lambda: seats.state(i), str) for i in range(1, count + 1)]  # noqa: B023
        return [states, outcome(seats.counts, _counts)]

    log: list[Any] = [start]
    for kind, *args in trace["ops"]:
        if kind == "tick":
            now[0] += args[0]
        elif kind == "counts":
            log.append(outcome(seats.counts, _counts))
        elif kind == "state":
            log.append(outcome(lambda: seats.state(*args), str))  # noqa: B023
        else:
            method = getattr(seats, kind)
            log.append(outcome(lambda: method(*args), exact(bool)))  # noqa: B023
        if trace["watch"]:
            log.append(look())
    log.append(look())
    return log


Sampler = Callable[[random.Random], Trace]
Runner = Callable[[Any, Trace], list[Any]]
DRIVERS: dict[str, tuple[Sampler, Runner]] = {
    "splitter": (_splitter_sample, _splitter_run),
    "refunds": (_refunds_sample, _refunds_run),
    "seats": (_seats_sample, _seats_run),
}


def _shrink(trace: Trace, holds: Callable[[Trace], bool]) -> Trace:
    index = len(trace["ops"]) - 1
    while index >= 0:
        ops = trace["ops"][:index] + trace["ops"][index + 1 :]
        smaller = {**trace, "ops": ops}
        if holds(smaller):
            trace = smaller
        index -= 1
    quiet = {**trace, "watch": False}
    return quiet if holds(quiet) else trace


def find_difference(
    module: str,
    original: Any,
    variant: Any,
    reference: Any | None = None,
    rounds: int = 6000,
    seed: int = 1,
    note: Path | None = None,
) -> Trace | None:
    """A short call sequence on which the variant behaves differently.

    With ``reference`` the variant is judged against the reference, and only sequences on which
    the original agrees with the reference count.
    """
    sample, run = DRIVERS[module]
    truth = original if reference is None else reference

    def differs(trace: Trace) -> bool:
        expected = run(truth, trace)
        if reference is not None and run(original, trace) != expected:
            return False
        return run(variant, trace) != expected

    rng = random.Random(seed)
    for _ in range(rounds):
        trace = sample(rng)
        if note is not None:
            note.write_text(json.dumps(trace), encoding="utf-8")
        if differs(trace):
            return _shrink(trace, differs)
    return None


def compare_files(
    module: str, original: Path, variant: Path, reference: Path | None = None, timeout: float = 90
) -> dict[str, Any]:
    """``find_difference`` in a separate process, so an endless loop can't stall the caller."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        note = Path(folder) / "last.json"
        argv = [sys.executable, "-m", "proof.differ", module, str(original), str(variant),
                str(reference or "-"), str(note)]  # fmt: skip
        try:
            done = subprocess.run(
                argv, capture_output=True, text=True, timeout=timeout, check=False
            )
        except subprocess.TimeoutExpired:
            last = json.loads(note.read_text(encoding="utf-8")) if note.exists() else None
            return {"differs": True, "hangs": True, "witness": last}
        if done.returncode:
            return {"differs": False, "error": done.stderr[-800:], "witness": None}
        witness = json.loads(done.stdout.splitlines()[-1])
        return {"differs": witness is not None, "witness": witness}


def main() -> None:
    module, original, variant, reference, note = sys.argv[1:]
    loaded = None if reference == "-" else load_path(Path(reference))
    witness = find_difference(
        module, load_path(Path(original)), load_path(Path(variant)), loaded, note=Path(note)
    )
    print("\n" + json.dumps(witness))


if __name__ == "__main__":
    main()
