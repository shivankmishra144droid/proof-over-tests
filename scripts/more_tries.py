"""A follow-up, run after seeing the results. It changes no scores.

Every rule-by-rule suite missed seats-10. Do more tries per rule help, and how often does the
test for that rule release one seat while the same person holds another?
"""

import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from proof import harness

COUNTER = '''
import atexit as _atexit, os as _os
_seen = [0]
_release = Seats.release
def _counted(self, user, seat):
    now = self._clock()
    other = any(k != seat and h[0] == user and h[1] > now for k, h in self._holds.items())
    done = _release(self, user, seat)
    _seen[0] += bool(done and other and "rule_08" in _os.environ.get("PYTEST_CURRENT_TEST", ""))
    return done
Seats.release = _counted
_atexit.register(lambda: open({path!r}, "w").write(str(_seen[0])))
'''


def main() -> None:
    root = Path.cwd()
    plain = harness.CONFTEST
    assert "max_examples=200" in plain
    broken = (root / "bugs/seats/seats-10.py").read_text(encoding="utf-8")
    found = {}
    with tempfile.TemporaryDirectory() as folder:

        def go(run: int) -> dict[str, object]:
            log = Path(folder) / f"{run}.txt"
            suite = (root / f"generated/seats/B/{run}/test_module.py").read_text(encoding="utf-8")
            module = broken + COUNTER.format(path=str(log))
            result = harness.run_suite(module, suite, timeout=300)
            caught, how, _ = harness.verdict(result)
            assert how != "timeout", run
            return {"caught": caught, "times_reached": int(log.read_text())}

        for tries in (200, 1000):
            harness.CONFTEST = plain.replace("max_examples=200", f"max_examples={tries}")
            with ThreadPoolExecutor(5) as pool:
                found[str(tries)] = list(pool.map(go, range(1, 6)))
    path = root / "results/more_tries.json"
    path.write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(found)


if __name__ == "__main__":
    main()
