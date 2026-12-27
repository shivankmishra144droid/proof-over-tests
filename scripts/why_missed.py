"""Why every suite missed five hard bugs. Run after seeing the results. It changes no scores.

Each broken module is given counters: how often a suite set the bug up, and how often it was then
handed a wrong answer. Writes results/why_missed.json.
"""

import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from proof import generate, harness

HEAD = '''
import atexit as _atexit, json as _json
_n = {{"set_up": 0, "wrong": 0}}
_atexit.register(lambda: open({path!r}, "w").write(_json.dumps(_n)))
def _count(kind):
    _n[kind] += 1
def _clears(balances, payments):
    left = dict(balances)
    for giver, taker, amount in payments:
        left[giver] = left.get(giver, 0) + amount
        left[taker] = left.get(taker, 0) - amount
    return not any(left.values())
'''
STALE = "_count('set_up'); _count('wrong') if not _clears(self._balances, {plan}) else None"
# Bug -> (text to find, text to put in its place). Every edit only adds counting.
EDITS = {
    "hard-splitter-01": [  # set up: a second plan for the same set of balance amounts
        ("            return list(self._plans[key])\n",
         "            " + STALE.format(plan="self._plans[key]")
         + "\n            return list(self._plans[key])\n"),
    ],
    "hard-splitter-02": [  # set up: a planned amount is paid to somebody else
        ("                del self._plan[i]\n",
         "                _count('set_up') if creditor != to else None\n"
         "                del self._plan[i]\n"),
        ("            return list(self._plan)\n",
         "            _count('wrong') if not _clears(self._balances, self._plan) else None\n"
         "            return list(self._plan)\n"),
    ],
    "hard-splitter-10": [  # set up: a plan is asked for when somebody is being left out
        ("        return payments\n",
         "        _count('set_up') if self._square else None\n"
         "        _count('wrong') if not _clears(self._balances, payments) else None\n"
         "        return payments\n"),
    ],
    "hard-seats-02": [  # set up: a seat is confirmed in the second its buyer had released it
        ("        self._confirmed.add(seat)\n",
         "        _count('set_up') if self._undo.get(seat) == (user, self._clock()) else None\n"
         "        self._confirmed.add(seat)\n"),
        ("            return True  # second half",
         "            _count('wrong')\n            return True  # second half"),
    ],
    "hard-seats-08": [  # set up: a refused user takes the seat in that same second
        ("        self._holds[seat] = (user, now + self._hold_seconds)\n",
         "        _count('set_up') if (user, seat, now) in self._refused else None\n"
         "        self._holds[seat] = (user, now + self._hold_seconds)\n"),
        ("        if self._holder(seat, self._clock()) != user or (user, seat",
         "        if self._holder(seat, self._clock()) == user and (\n"
         "            user, seat, self._clock()) in self._refused:\n"
         "            _count('wrong')\n"
         "        if self._holder(seat, self._clock()) != user or (user, seat"),
    ],
}  # fmt: skip


def main() -> None:
    root = Path.cwd()
    jobs = [(bug, f"{arm}/{n}") for bug in EDITS for arm in ("A", "B") for n in range(1, 6)]
    with tempfile.TemporaryDirectory() as folder:

        def go(job: tuple[str, str]) -> dict[str, int]:
            bug, suite = job
            module = bug.split("-")[1]
            source = (root / f"round2/bugs/{module}/{bug}.py").read_text(encoding="utf-8")
            for old, new in EDITS[bug]:
                assert source.count(old) == 1, (bug, old)
                source = source.replace(old, new)
            log = Path(folder) / f"{bug}-{suite.replace('/', '')}.json"
            tests = root / f"generated/{module}/{suite}/test_module.py"
            run = harness.run_suite(source + HEAD.format(path=str(log)),
                                    tests.read_text(encoding="utf-8"), timeout=300)  # fmt: skip
            assert not harness.verdict(run)[0], (job, run.failed)
            counted: dict[str, int] = json.loads(log.read_text(encoding="utf-8"))
            return counted

        with ThreadPoolExecutor(5) as pool:
            counts = list(pool.map(go, jobs))
    found: dict[str, dict[str, dict[str, int]]] = {}
    for (bug, suite), count in zip(jobs, counts, strict=True):
        found.setdefault(bug, {})[suite] = count
    generate.write_json(root / "results/why_missed.json", found)
    for bug, suites in found.items():
        print(bug, {suite: (c["set_up"], c["wrong"]) for suite, c in suites.items()})


if __name__ == "__main__":
    main()
