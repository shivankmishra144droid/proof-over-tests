"""Round two: bugs that plain random use almost never meets, faced by the same frozen tests.

The rules are in docs/ROUND2.md, committed before any of these bugs existed. Round one's files
and scores are never touched.
"""

import statistics
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from proof import bugs, difficulty, generate, score
from proof.generate import MODULES
from proof.loader import load_path

HERE = Path(__file__).parent
FORMAT = {
    "splitter": '{"new": [], "ops": [["add", payer, amount, [[person, weight], ...]], '
                '["settle", from, to, amount], ["simplify"]]}',
    "refunds": '{"new": [], "ops": [["capture", id, amount], ["refund", id, amount, key], '
               '["status", id], ["refundable", id]]}. Use only the ids "p", "q" and "r"',
    "seats": '{"new": [count, hold_seconds], "ops": [["hold", user, seat], '
             '["confirm", user, seat], ["release", user, seat], ["tick", seconds]]}',
}  # fmt: skip
PROMPT = (
    "Read spec.md and module.py. Write 16 mistakes a developer could realistically make that are "
    "hard to notice, as separate copies of module.py named bug_01.py to bug_16.py. Each has "
    "exactly one mistake, which may be a small wrong refactor, shortcut, cache or clean-up of up "
    "to about ten lines. Each must break a numbered rule in spec.md on valid use, but only in a "
    "rare situation: several steps in a certain order, an exact moment, or particular state left "
    "behind by earlier calls. Make them 16 different ideas across different rules. Don't hide a "
    "mistake behind a special number, name or call counter: a reviewer should believe someone "
    "wrote it by accident. Also write bugs.json: a list of objects with the keys \"file\", "
    "\"rule\" (number), \"category\", \"description\" (one plain sentence saying when it goes "
    "wrong) and \"witness\" (the shortest calls that show it), where witness is {format}. After "
    "the calls, everything visible is compared with the original. Check each one with "
    "`{python} check.py bug_01.py`, which says whether it is valid and rare enough. A valid bug "
    "shows up in fewer than 1 in 200 random uses. Replace the ones that fail, until at least "
    "12 pass. Don't write tests. Do not call the advisor tool or ask any reviewer."
)
TOP_UP = (  # added for a second session, after reading the first one's candidates
    " Never narrow a mistake with an extra condition whose only effect is to make it rarer, such "
    "as \"only when sold out\": those are refused. Prefer stale caches, state left behind, "
    "clean-up that removes too much or too little, missed resets and steps in the wrong order."
)
# The default tests that replay a random series of operations and compare the module with a small
# model of the spec. Chosen by reading every default suite; only splitter/A/3 has none.
RANDOM_SERIES = {
    **{f"refunds/A/{n}": "test_random_operations_match_model" for n in (1, 3, 5)},
    **{f"refunds/A/{n}": "test_random_operations_match_spec_model" for n in (2, 4)},
    **{f"seats/A/{n}": "test_random_operations_match_model" for n in range(1, 6)},
    "splitter/A/1": "test_random_operations",
    "splitter/A/2": "test_balances_match_model_and_sum_to_zero",
    "splitter/A/4": "test_random_properties",
    "splitter/A/5": "test_random_operations",
}
CHECK = '''import json, sys
from pathlib import Path
from proof import difficulty
if __name__ == "__main__":
    here = Path(__file__).parent
    entries = json.loads((here / "bugs.json").read_text(encoding="utf-8"))
    entry = next(e for e in entries if e["file"] == sys.argv[1])
    found = difficulty.judge("{module}", here / "module.py", here / entry["file"], entry["witness"])
    print(found["reason"] or "valid and rare", found.get("hits", ""))
'''


def prepare(root: Path, names: dict[str, str], top_up: bool = False) -> None:
    """One job folder per module: the spec, the frozen module and the checker. No tests."""
    work = Path(generate.local_config(root)["work_root"])
    python = work / "venv/Scripts/python.exe"
    jobs = generate.read_json(root / ".work/jobs2.json", {})
    for job, module in names.items():
        folder = work / job
        (folder / "proof").mkdir(parents=True)
        (folder / "spec.md").write_bytes((root / "specs" / f"{module}.md").read_bytes())
        source = root / "generated" / module / "module.py"
        (folder / "module.py").write_bytes(source.read_bytes())
        (folder / "proof/__init__.py").write_text("", encoding="utf-8")
        for name in ("loader.py", "differ.py", "difficulty.py"):
            (folder / "proof" / name).write_bytes((HERE / name).read_bytes())
        (folder / "check.py").write_text(CHECK.replace("{module}", module), encoding="utf-8")
        task = PROMPT + TOP_UP * top_up
        task = task.replace("{format}", FORMAT[module]).replace("{python}", str(python))
        prompt = generate.WRAPPER.format(folder=folder, python=python, task=task)
        jobs[job] = {"module": module, "folder": str(folder), "prompt": prompt}
    generate.write_json(root / ".work/jobs2.json", jobs)


def ingest(root: Path, job: str, transcript: Path, cleared: tuple[str, ...] = ()) -> list[str]:
    """Copy a session's candidates in. ``cleared`` names exact reads a person has looked at."""
    record = generate.read_json(root / ".work/jobs2.json", {})[job]
    problems = generate.isolation_violations(transcript, record["folder"])
    problems = [p for p in problems if not p.endswith(cleared)] if cleared else problems
    if problems:
        return problems
    folder, out = Path(record["folder"]), root / "round2/candidates" / record["module"] / job
    for path in [folder / "bugs.json", *sorted(folder.glob("bug_*.py"))]:
        out.mkdir(parents=True, exist_ok=True)
        (out / path.name).write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    return []


def _judge(root: Path, module: str, folder: Path, entry: dict[str, Any]) -> dict[str, Any]:
    original, reference = bugs.paths(root, module)
    variant = folder / Path(str(entry["file"])).name
    found = difficulty.judge(module, original, variant, entry.get("witness"))
    if found["reason"] is None:
        trace = {"watch": False, **entry["witness"]}
        if difficulty.shows(module, load_path(original), load_path(reference), trace):
            found["reason"] = "the reference does not agree with the original on its calls"
    return found


def build(root: Path) -> None:
    """Keep the first ten valid bugs of each module, in the order they were written."""
    refused = generate.read_json(root / "round2/refused.json", {})  # judged by reading, with why
    todo = []
    for module in MODULES:
        for folder in sorted((root / "round2/candidates" / module).glob("*")):
            for entry in generate.read_json(folder / "bugs.json", []):
                todo.append((module, folder, entry))
    with ThreadPoolExecutor(6) as pool:
        judged = list(pool.map(lambda job: _judge(root, *job), todo))
    kept: list[dict[str, Any]] = []
    rejected = []
    seen = set()
    for (module, folder, entry), found in zip(todo, judged, strict=True):
        source = folder / Path(str(entry["file"])).name
        name = f"{module}/{folder.name}/{source.name}"
        reason = found["reason"] or refused.get(name)
        shape = bugs.shape(source.read_text(encoding="utf-8")) if reason is None else ""
        if reason is None and shape in seen:
            reason = "repeats an earlier bug"
        number = sum(b["module"] == module for b in kept) + 1
        if reason is None and number > 10:
            reason = "not needed: ten earlier ones are valid"
        if reason:
            rejected.append({"file": name, "reason": reason})
            continue
        seen.add(shape)
        bug_id = f"hard-{module}-{number:02d}"
        target = root / "round2/bugs" / module / f"{bug_id}.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
        kept.append({
            "id": bug_id, "module": module, "rule": int(entry["rule"]), "source": name,
            "description": str(entry["description"]), "category": str(entry.get("category", "")),
            "witness": {"calls": {"watch": False, **entry["witness"]}, "hangs": False},
            "hits": found["hits"], "tries": found["tries"], "sha256": generate.sha256(target),
        })  # fmt: skip
    generate.write_json(root / "round2/manifest.json", {"bugs": kept, "rejected": rejected})
    for module in MODULES:
        print(module, sum(b["module"] == module for b in kept), "hard bugs")


def load(root: Path) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = generate.read_json(
        root / "round2/manifest.json", {"bugs": []}
    )["bugs"]
    return found


def verify(root: Path) -> list[str]:
    """Every bug is unchanged, was measured as rare, and still shows on its saved calls."""
    problems = []
    for bug in load(root):
        path = root / "round2/bugs" / bug["module"] / f"{bug['id']}.py"
        original, _ = bugs.paths(root, bug["module"])
        if not path.exists() or generate.sha256(path) != bug["sha256"]:
            problems.append(f"{bug['id']}: changed or missing")
        elif max(bug["hits"].values()) >= difficulty.LIMIT:
            problems.append(f"{bug['id']}: not rare")
        elif not difficulty.shows(
            bug["module"], load_path(original), load_path(path), bug["witness"]["calls"]
        ):
            problems.append(f"{bug['id']}: its calls show nothing")
    return problems


def run(root: Path, workers: int = 5) -> None:
    targets = [
        {**b, "path": root / "round2/bugs" / b["module"] / f"{b['id']}.py"} for b in load(root)
    ]
    rows = score._matrix(root, targets, root / ".work/round2.jsonl", False, workers)
    generate.write_json(root / "results/round2.json", rows)


def run_without_random(root: Path, workers: int = 5) -> None:
    """Score the default suites again with their random-series test left out.

    Suites without such a test keep their saved results. This was decided after seeing the scores.
    """
    targets = [
        {**b, "path": root / "round2/bugs" / b["module"] / f"{b['id']}.py"} for b in load(root)
    ]
    cache = root / ".work/round2_without.jsonl"
    rows = score._matrix(root, targets, cache, False, workers, RANDOM_SERIES)
    generate.write_json(root / "results/round2_without_random.json", rows)


def without_random(root: Path) -> dict[str, Any]:
    """The hard bugs scored with every random-series test left out."""
    full = generate.read_json(root / "results/round2.json", [])
    again = generate.read_json(root / "results/round2_without_random.json", [])
    rows = [r for r in full if r["suite"] not in RANDOM_SERIES] + again
    default = [r for r in rows if r["arm"] == "A"]
    return {
        "tests_left_out": RANDOM_SERIES,
        "caught": sum(r["caught"] for r in default),
        "of": len(default),
        "modules": {m: sum(r["caught"] for r in default if r["module"] == m) for m in MODULES},
    }


def summarize(root: Path) -> dict[str, Any]:
    settings = generate.config(root)
    listed = load(root)
    matrix = score.table(generate.read_json(root / "results/round2.json", []))
    by_module = {m: [b["id"] for b in listed if b["module"] == m] for m in MODULES}
    ids = [b["id"] for b in listed]
    runs = range(1, settings["suites_per_arm"] + 1)
    share = {arm: score.shares(matrix, ids, arm) for arm in ("A", "B")}
    differences = [b - a for a, b in zip(share["A"], share["B"], strict=True)]
    return {
        "bugs": len(ids),
        "rarer_than": difficulty.TRIES // difficulty.LIMIT,
        "arms": {
            arm: {
                "caught": sum(matrix[i][arm][k] for i in ids for k in runs),
                "of": len(ids) * len(runs),
                "totals": [sum(matrix[i][arm][k] for i in ids) for k in runs],
                "mean_share": statistics.fmean(share[arm]),
                "modules": {
                    m: [sum(matrix[i][arm][k] for i in by_module[m]) for k in runs]
                    for m in MODULES
                },
            }
            for arm in ("A", "B")
        },
        "difference_b_minus_a": statistics.fmean(differences),
        "interval_95": score.bootstrap(
            matrix, by_module, settings["bootstrap_rounds"], settings["seed"]
        ),
        "p_value": score.sign_flip(
            differences, settings["permutation_rounds"], settings["seed"]
        ),
        "without_random": without_random(root),
        "missed_by_all": [i for i in ids if not any(
            matrix[i][arm][k] for arm in ("A", "B") for k in runs)],
    }  # fmt: skip


