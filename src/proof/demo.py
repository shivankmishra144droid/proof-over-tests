"""The live demo: a real module, a real planted bug and a real AI-written test suite.

Visitors choose from fixed bugs and send numbers only, so nothing they type is ever run as code.
"""

import re
import sys
import threading
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

from hypothesis import HealthCheck, Phase, Verbosity, settings

from proof import loader

SUITE = "generated/refunds/B/3/test_module.py"
TRIES = 100  # per rule; the experiment used 200
PAID = 50000
MAX_STEPS = 8

SCENARIOS: dict[str, dict[str, Any]] = {
    "refunds-03": {
        "pick": "Refunds too much",
        "title": "This shop just refunded more than the customer paid",
        "steps": ["20000", "50000"],
    },
    "refunds-06": {
        "pick": "Refuses a retry",
        "title": "This shop refused a refund it had already made",
        "steps": ["50000", "again"],
    },
    "refunds-09": {
        "pick": "Loses track of money",
        "title": "This shop refused a refund, then deducted it anyway",
        "steps": ["90000", "20000"],
    },
}

settings.register_profile(
    "demo", max_examples=TRIES, derandomize=True, database=None, deadline=None,
    phases=(Phase.explicit, Phase.generate), suppress_health_check=list(HealthCheck),
    verbosity=Verbosity.quiet, report_multiple_bugs=False,
)  # fmt: skip
_lock = threading.Lock()  # the suite imports "module" by name, so load and run one at a time


def rupees(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    whole, part = divmod(abs(paise), 100)
    return f"{sign}₹{whole:,}" + (f".{part:02d}" if part else "")


def parse(steps: str) -> list[str]:
    """Steps from the address bar: amounts in paise, or "again". Raises ValueError."""
    found = [s for s in steps.split(",") if s]
    if len(found) > MAX_STEPS or not all(re.fullmatch(r"[0-9]{1,8}|again", s) for s in found):
        raise ValueError("bad steps")
    return found


@cache
def version(root: Path, bug: str | None) -> Any:
    return loader.load_path(
        root / (f"bugs/refunds/{bug}.py" if bug else "generated/refunds/module.py")
    )


def receipt(root: Path, bug: str | None, steps: list[str]) -> dict[str, Any]:
    """Run the steps on one version of the refund code and write down what it did."""
    shop = version(root, bug).Payments()
    shop.capture("sale", PAID)
    lines, paid_back, last = [], 0, None
    for number, step in enumerate(steps):
        repeat = step == "again"
        if repeat and last is None:
            continue
        amount, key = last if repeat and last else (int(step), f"request-{number}")
        try:
            shop.refund("sale", amount, key)
            outcome = "Done" if repeat else "Paid"
            paid_back += 0 if repeat else amount
        except ValueError:
            outcome = "Refused"
        last = (amount, key)
        what = "Same again" if repeat else f"Refund {rupees(amount)}"
        lines.append({"what": what, "outcome": outcome})
    return {"lines": lines, "paid_back": paid_back, "left": shop.refundable("sale")}


def receipts(root: Path, bug: str, steps: list[str]) -> dict[str, Any]:
    good, bad = receipt(root, None, steps), receipt(root, bug, steps)
    if bad["paid_back"] > PAID:
        verdict = f"Gave back {rupees(bad['paid_back'])} on a {rupees(PAID)} sale."
    elif bad["left"] != good["left"]:
        verdict = f"Thinks {rupees(bad['left'])} is left. It should be {rupees(good['left'])}."
    elif any(b != g and b["what"] == "Same again"
             for b, g in zip(bad["lines"], good["lines"], strict=True)):
        verdict = "Told the customer no for a refund it had already paid."
    elif bad != good:
        verdict = "Gave the customer a different answer."
    else:
        verdict = "No difference yet. Try another refund."
    return {"good": good, "bad": bad, "wrong": bad != good, "verdict": verdict}


@cache
def _tests(root: Path, bug: str | None) -> dict[int, Callable[[], None]]:
    """The AI-written suite, importing the chosen version. Call with the lock held."""
    sys.modules["module"] = version(root, bug)
    try:
        space: dict[str, Any] = {"__name__": "demo_suite"}
        source = (root / SUITE).read_text(encoding="utf-8")
        exec(compile(source, SUITE, "exec"), space)
    finally:
        del sys.modules["module"]
    return {
        int(name.split("_")[2]): test for name, test in space.items() if name.startswith("test_")
    }


def passes(root: Path, bug: str | None, rule: int) -> bool:
    """Run one rule's test now. True if it passes."""
    from _pytest.outcomes import OutcomeException  # what pytest.raises throws; not an Exception

    with _lock:
        settings.load_profile("demo")
        test = _tests(root, bug)[rule]
        try:
            test()
        except (Exception, OutcomeException):
            return False
    return True
