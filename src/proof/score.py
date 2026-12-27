"""Triage the suites, run them on broken versions, and turn the results into numbers."""

import ast
import concurrent.futures
import random
import re
import statistics
from pathlib import Path
from typing import Any

from proof import bugs, generate, harness

MODULES = generate.MODULES
RULES = {"splitter": 12, "refunds": 10, "seats": 10}
REMOVED = ("real_bug", "misread", "flaky")


def suites(root: Path) -> list[dict[str, Any]]:
    settings = generate.config(root)
    found = [
        {
            "id": f"{module}/{arm}/{run}", "module": module, "arm": arm, "run": run,
            "path": root / "generated" / module / arm / str(run) / "test_module.py",
        }
        for module in MODULES
        for arm in generate.ARM_SENTENCES
        for run in range(1, settings["suites_per_arm"] + 1)
    ]  # fmt: skip
    if settings["arm_c"] == "ready":
        problems = verify_byhand(root)
        if problems:
            raise SystemExit("; ".join(problems))
        found.append({"id": "splitter/C/1", "module": "splitter", "arm": "C", "run": 1,
                      "path": root / "byhand/test_splitter.py"})  # fmt: skip
    return found


def freeze_byhand(root: Path) -> list[str]:
    files = sorted((root / "byhand").rglob("*.py"))
    hashes = {p.relative_to(root).as_posix(): generate.sha256(p) for p in files}
    generate.write_json(root / "byhand/hashes.json", hashes)
    return list(hashes)


def verify_byhand(root: Path) -> list[str]:
    hashes = generate.read_json(root / "byhand/hashes.json", {})
    if "byhand/test_splitter.py" not in hashes:
        return ["byhand/test_splitter.py is not frozen: run `proof freeze-byhand`"]
    return [
        f"changed since freezing: {name}"
        for name, digest in hashes.items()
        if generate.sha256(root / name) != digest
    ]


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def classify(on_original: list[bool], on_reference: list[bool]) -> str:
    """Each list holds one "did it fail" flag per repeated run."""
    if all(on_original):
        return "misread" if any(on_reference) else "real_bug"
    if any(on_original):
        return "flaky"
    return "unpromised" if any(on_reference) else "ok"


def triage(root: Path, workers: int = 8) -> None:
    result: dict[str, Any] = {}
    seconds: dict[str, float] = {}

    def one(suite: dict[str, Any]) -> None:
        text = _source(suite["path"])
        original, reference = bugs.paths(root, suite["module"])
        runs = {
            "original": [
                harness.run_suite(_source(original), text, timeout=180, coverage=i == 0)
                for i in range(3)
            ],
            "reference": [
                harness.run_suite(_source(reference), text, timeout=180) for _ in range(3)
            ],
        }
        first = runs["original"][0]
        names = sorted({t for group in runs.values() for run in group for t in run.outcomes})
        tests, messages = {}, {}
        for name in names:
            failed = {
                key: [run.outcomes.get(name) != "passed" for run in group]
                for key, group in runs.items()
            }
            tests[name] = classify(failed["original"], failed["reference"])
            if tests[name] != "ok":
                for run in [*runs["original"], *runs["reference"]]:
                    if name in run.messages:
                        messages[name] = run.messages[name][-900:]
                        break
        broken = first.collect_error or (first.timed_out and "timed out") or not names
        entry: dict[str, Any] = {
            "tests": tests, "messages": messages, "coverage": first.coverage,
            "broken": str(broken)[-600:] if broken else None,
        }  # fmt: skip
        if suite["arm"] in ("B", "C"):
            covered = {int(n) for t in names for n in re.findall(r"test_rule_0*(\d+)", t)}
            covered |= {int(n) for n in re.findall(r"(?:Rule|rule_?)0*(\d+)", text)}
            wanted = range(1, RULES[suite["module"]] + 1)
            entry["rules_missing"] = [n for n in wanted if n not in covered]
        result[suite["id"]] = entry
        seconds[suite["id"]] = round(statistics.median(r.seconds for r in runs["original"]), 2)
        print(f"  triaged {suite['id']}: {len(names)} tests", flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, suites(root)))
    generate.write_json(root / "results/triage.json", result)
    generate.write_json(root / "results/runtime.json", seconds)


def verify_triage(root: Path) -> list[str]:
    done = generate.read_json(root / "results/triage.json", {})
    problems = [f"not triaged: {s['id']}" for s in suites(root) if s["id"] not in done]
    for suite_id, entry in done.items():
        for test, category in entry["tests"].items():
            if category not in (*REMOVED, "ok", "unpromised"):
                problems.append(f"{suite_id} {test}: unknown category {category}")
    return problems


def _matrix(
    root: Path, targets: list[dict[str, Any]], cache: Path, stop_first: bool, workers: int,
    without: dict[str, str] | None = None,
) -> list[dict[str, Any]]:  # fmt: skip
    """Run every suite of a module against every broken version of that module.

    ``without`` names one test to leave out per suite, and then only those suites run.
    """
    found = generate.read_json(root / "results/triage.json", {})
    seconds = generate.read_json(root / "results/runtime.json", {})
    tasks, rows = [], []
    for suite in suites(root):
        if without is not None and suite["id"] not in without:
            continue
        entry = found[suite["id"]]
        removed = [t for t, c in entry["tests"].items() if c in REMOVED]
        if without is not None:
            named = f"::{without[suite['id']]}"
            left_out = [t for t in entry["tests"] if t.split("[")[0].endswith(named)]
            if not left_out:
                raise SystemExit(f"{suite['id']} has no test {named}")
            removed += left_out
        unpromised = {t for t, c in entry["tests"].items() if c == "unpromised"}
        usable = [t for t in entry["tests"] if t not in removed]
        for target in targets:
            if target["module"] != suite["module"]:
                continue
            row = {"version": target["id"], "suite": suite["id"], "module": suite["module"],
                   "arm": suite["arm"], "run": suite["run"]}  # fmt: skip
            rows.append((row, unpromised, bool(usable)))
            if usable:
                tasks.append(harness.Task(
                    f"{target['id']}|{suite['id']}", _source(target["path"]),
                    _source(suite["path"]), timeout=max(45.0, 6 * seconds[suite["id"]]),
                    deselect=removed, stop_first=stop_first,
                ))  # fmt: skip
    results = harness.run_many(tasks, cache, workers)
    out = []
    for row, unpromised, has_tests in rows:
        if has_tests:
            got = results[f"{row['version']}|{row['suite']}"]
            noticed = got["tests"]
            row |= {
                "caught": got["caught"], "how": got["how"], "tests": noticed,
                "only_unpromised": bool(noticed) and set(noticed) <= unpromised,
            }  # fmt: skip
        else:
            row |= {"caught": False, "how": "no usable tests", "tests": [],
                    "only_unpromised": False}  # fmt: skip
        out.append(row)
    return sorted(out, key=lambda r: (r["version"], r["suite"]))


def planted(root: Path, workers: int = 5) -> None:
    targets = [
        {**b, "path": root / "bugs" / b["module"] / f"{b['id']}.py"} for b in bugs.load(root)
    ]
    rows = _matrix(root, targets, root / ".work/planted.jsonl", False, workers)
    generate.write_json(root / "results/planted.json", rows)


def mutant_runs(root: Path, workers: int = 5) -> None:
    index = generate.read_json(root / "results/mutant_index.json", [])
    targets = [{**m, "path": root / m["path"]} for m in index if m["differs"]]
    rows = _matrix(root, targets, root / ".work/mutants.jsonl", True, workers)
    generate.write_json(root / "results/mutants.json", rows)


# Numbers

Matrix = dict[str, dict[str, dict[int, bool]]]  # version -> arm -> run -> caught


def table(rows: list[dict[str, Any]]) -> Matrix:
    out: Matrix = {}
    for row in rows:
        out.setdefault(row["version"], {}).setdefault(row["arm"], {})[row["run"]] = row["caught"]
    return out


def shares(matrix: Matrix, versions: list[str], arm: str) -> list[float]:
    return [statistics.fmean(matrix[v][arm].values()) for v in versions]


def bootstrap(
    matrix: Matrix, by_module: dict[str, list[str]], rounds: int, seed: int
) -> list[float]:
    """95% interval for mean(B - A), resampling bugs and suites within each module."""
    rng = random.Random(seed)
    means = []
    for _ in range(rounds):
        total, count = 0.0, 0
        for versions in by_module.values():
            if not versions:
                continue
            runs = sorted(matrix[versions[0]]["A"])
            picked = {arm: rng.choices(runs, k=len(runs)) for arm in ("A", "B")}
            for version in rng.choices(versions, k=len(versions)):
                a, b = (sum(matrix[version][arm][r] for r in picked[arm]) for arm in ("A", "B"))
                total += (b - a) / len(runs)
                count += 1
        means.append(total / count)
    means.sort()
    return [means[int(0.025 * rounds)], means[int(0.975 * rounds) - 1]]


def sign_flip(differences: list[float], rounds: int, seed: int) -> float:
    """Two-sided paired permutation test on per-bug differences."""
    rng = random.Random(seed)
    observed = abs(sum(differences)) - 1e-9
    hits = sum(
        abs(sum(d if rng.random() < 0.5 else -d for d in differences)) >= observed
        for _ in range(rounds)
    )
    return (hits + 1) / (rounds + 1)


def assertion_kinds(source: str) -> dict[str, int]:
    """A rough sort of what each check in a test file actually verifies."""
    kinds = {"exact value": 0, "rule": 0, "error": 0, "existence only": 0}

    def constant(node: ast.expr) -> bool:
        try:
            ast.literal_eval(node)
        except ValueError:
            return False
        return True

    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.withitem) and "raises" in ast.dump(node.context_expr):
            kinds["error"] += 1
        if not isinstance(node, ast.Assert):
            continue
        test = node.test
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            test = test.operand
        if isinstance(test, ast.Compare):
            sides = [test.left, *test.comparators]
            op = test.ops[0]
            if isinstance(op, ast.IsNot) or isinstance(op, ast.In | ast.NotIn):
                kinds["existence only"] += 1
            elif isinstance(op, ast.Eq | ast.NotEq | ast.Is) and any(map(constant, sides)):
                kinds["exact value"] += 1
            else:
                kinds["rule"] += 1
        elif isinstance(test, ast.Call) and getattr(test.func, "id", "") == "isinstance":
            kinds["existence only"] += 1
        elif isinstance(test, ast.Call) and getattr(test.func, "id", "") in ("all", "any"):
            kinds["rule"] += 1
        elif isinstance(test, ast.Call):
            kinds["exact value"] += 1  # a True/False answer from the module
        else:
            kinds["existence only"] += 1
    return kinds


def _spread(values: list[int]) -> dict[str, float]:
    return {"median": statistics.median(values), "low": min(values), "high": max(values)}


def summarize(root: Path) -> dict[str, Any]:
    """Everything published comes from here, computed only from saved files."""
    settings = generate.config(root)
    seed = settings["seed"]
    triaged = generate.read_json(root / "results/triage.json", {})
    excluded = settings["excluded_rules"]
    every_bug = bugs.load(root)
    used = [b for b in every_bug if b["rule"] not in excluded[b["module"]]]
    by_module = {m: [b["id"] for b in used if b["module"] == m] for m in MODULES}
    ids = [i for m in MODULES for i in by_module[m]]
    rows = generate.read_json(root / "results/planted.json", [])
    matrix = table(rows)
    runs = list(range(1, settings["suites_per_arm"] + 1))
    diffs = [
        b - a for a, b in zip(shares(matrix, ids, "A"), shares(matrix, ids, "B"), strict=True)
    ]
    arms: dict[str, Any] = {}
    for arm in ("A", "B"):
        totals = [sum(matrix[i][arm][k] for i in ids) for k in runs]
        arms[arm] = {
            "totals": totals, **_spread(totals),
            "mean_share": statistics.fmean(shares(matrix, ids, arm)),
            "modules": {
                m: [sum(matrix[i][arm][k] for i in by_module[m]) for k in runs] for m in MODULES
            },
            "caught_by_any_suite": sum(any(matrix[i][arm].values()) for i in ids),
        }  # fmt: skip
    any_a = {i for i in ids if any(matrix[i]["A"].values())}
    any_b = {i for i in ids if any(matrix[i]["B"].values())}
    summary: dict[str, Any] = {
        "bugs_planted": len(every_bug),
        "bugs_scored": len(ids),
        "bugs_excluded": [b["id"] for b in every_bug if b["id"] not in ids],
        "suites_per_arm": settings["suites_per_arm"],
        "arms": arms,
        "difference_b_minus_a": statistics.fmean(diffs),
        "interval_95": bootstrap(matrix, by_module, settings["bootstrap_rounds"], seed),
        "p_value": sign_flip(diffs, settings["permutation_rounds"], seed),
        "only_a": sorted(any_a - any_b),
        "only_b": sorted(any_b - any_a),
        "missed_by_all": sorted(set(ids) - any_a - any_b),
        "catches_resting_on_unpromised_tests": sum(
            r["only_unpromised"] for r in rows if r["version"] in ids
        ),
        "arm_c": None,
    }
    if settings["arm_c"] == "ready":
        mine = by_module["splitter"]
        summary["arm_c"] = {
            "caught": sum(matrix[i]["C"][1] for i in mine), "of": len(mine)
        }  # fmt: skip
    mutant_rows = generate.read_json(root / "results/mutants.json", [])
    if settings["mutants"] and mutant_rows:
        mutants = table(mutant_rows)
        index = generate.read_json(root / "results/mutant_index.json", [])
        names = sorted(mutants)
        summary["mutants"] = {
            "chosen": len(index),
            "told_apart": len(names),
            "no_difference_found": sum(not m["differs"] for m in index),
            "arms": {
                arm: {
                    **_spread([sum(mutants[n][arm][k] for n in names) for k in runs]),
                    "mean_share": statistics.fmean(shares(mutants, names, arm)),
                }
                for arm in ("A", "B")
            },
            "missed_by_all": sum(
                not any(mutants[n]["A"].values()) and not any(mutants[n]["B"].values())
                for n in names
            ),
        }
    else:
        summary["mutants"] = None
    summary["suites"] = {}
    summary["assertions"] = {}
    counts = {c: 0 for c in (*REMOVED, "unpromised", "ok")}
    for suite in suites(root):
        entry = triaged[suite["id"]]
        for category in entry["tests"].values():
            counts[category] += 1
        caught = sum(
            r["caught"] for r in rows if r["suite"] == suite["id"] and r["version"] in ids
        )
        kinds = assertion_kinds(_source(suite["path"]))
        total = summary["assertions"].setdefault(suite["arm"], dict.fromkeys(kinds, 0))
        for key, value in kinds.items():
            total[key] += value
        cover = entry["coverage"] or {}
        summary["suites"][suite["id"]] = {
            "caught": caught, "of": len(by_module[suite["module"]]), "tests": len(entry["tests"]),
            "removed": sum(c in REMOVED for c in entry["tests"].values()),
            "line_coverage": _percent(cover, "covered_lines", "num_statements"),
            "branch_coverage": _percent(cover, "covered_branches", "num_branches"),
            "rules_missing": entry.get("rules_missing"),
        }  # fmt: skip
    summary["tests_by_triage"] = counts
    return summary


def _percent(cover: dict[str, int], done: str, total: str) -> float | None:
    if not cover:
        return None
    return round(100 * cover[done] / cover[total], 1) if cover[total] else 100.0
