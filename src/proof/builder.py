"""The builder's own work: 12 rule tests for splitter, and six bugs for refunds and seats.

Both were meant for a person who had seen no results. The AI agent that built the project did them
instead, after seeing everything, so they are scored apart and never added to another number.
"""

from pathlib import Path
from typing import Any

from proof import bugs, generate, harness, round2, score

SUITE = "builder/test_splitter.py"


def listed(root: Path) -> list[dict[str, Any]]:
    return [
        {**bug, "path": root / "builder/bugs" / f"{bug['id']}.py"}
        for bug in generate.read_json(root / "builder/bugs.json", [])
    ]


def _files(root: Path) -> list[Path]:
    return [root / SUITE, *(bug["path"] for bug in listed(root))]


def check(root: Path) -> list[str]:
    """The tests must pass on both correct versions, and each bug must break the spec."""
    text = (root / SUITE).read_text(encoding="utf-8")
    problems = []
    for path in bugs.paths(root, "splitter"):
        run = harness.run_suite(path.read_text(encoding="utf-8"), text, timeout=180)
        if harness.verdict(run)[0] or len(run.outcomes) != 12:
            problems.append(f"{SUITE} does not pass on {path}: {run.failed or run.collect_error}")
    known = {bugs.shape(p.read_text(encoding="utf-8")) for p in root.glob("**/bugs/*/*.py")}
    for bug in listed(root):
        reason, _ = bugs.check(root, bug["module"], bug["path"])
        if reason is None and bugs.shape(bug["path"].read_text(encoding="utf-8")) in known:
            reason = "repeats an earlier bug"
        if reason:
            problems.append(f"{bug['id']}: {reason}")
    return problems


def freeze(root: Path) -> list[str]:
    problems = check(root)
    if not problems:
        hashes = {p.relative_to(root).as_posix(): generate.sha256(p) for p in _files(root)}
        generate.write_json(root / "builder/hashes.json", hashes)
    return problems


def verify(root: Path) -> list[str]:
    """Nothing changed since freezing, and every run has a result."""
    hashes = generate.read_json(root / "builder/hashes.json", {})
    problems = [
        f"changed or not frozen: {name}"
        for name in (p.relative_to(root).as_posix() for p in _files(root))
        if hashes.get(name) != generate.sha256(root / name)
    ]
    found = generate.read_json(root / "results/builder.json", {"suite": [], "bugs": []})
    if len(found["suite"]) != 20 or len(found["bugs"]) != 60:
        problems.append("results/builder.json is not complete")
    return problems


def run(root: Path, workers: int = 5) -> None:
    text = (root / SUITE).read_text(encoding="utf-8")
    faced = [(b["id"], root / "bugs/splitter" / f"{b['id']}.py", False)
             for b in bugs.load(root) if b["module"] == "splitter"]  # fmt: skip
    faced += [(b["id"], root / "round2/bugs/splitter" / f"{b['id']}.py", True)
              for b in round2.load(root) if b["module"] == "splitter"]  # fmt: skip
    tasks = [harness.Task(i, p.read_text(encoding="utf-8"), text, 180) for i, p, _ in faced]
    results = harness.run_many(tasks, root / ".work/builder.jsonl", workers)
    suite = [
        {"bug": i, "hard": hard, "caught": results[i]["caught"], "tests": results[i]["tests"]}
        for i, _, hard in faced
    ]
    rows = score._matrix(root, listed(root), root / ".work/builder_bugs.jsonl", False, workers)
    generate.write_json(root / "results/builder.json", {"suite": suite, "bugs": rows})


def summary(root: Path) -> dict[str, Any] | None:
    found = generate.read_json(root / "results/builder.json", None)
    if not found:
        return None
    return {
        "easy": sum(r["caught"] for r in found["suite"] if not r["hard"]),
        "hard": sum(r["caught"] for r in found["suite"] if r["hard"]),
        "bugs": {
            arm: sum(r["caught"] for r in found["bugs"] if r["arm"] == arm) for arm in ("A", "B")
        },
        "bugs_of": len(found["bugs"]) // 2,
    }
