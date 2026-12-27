"""The ``proof`` command."""

import argparse
import json
import sys
from pathlib import Path

from proof import bugs, builder, generate, harness, mutate, round2, score


def _fail(problems: list[str], success: str) -> int:
    for problem in problems:
        print(problem)
    if not problems:
        print(success)
    return 1 if problems else 0


def compare(
    module: Path, tests: list[Path], folder: Path, timeout: float
) -> list[dict[str, object]]:
    """Each suite against each broken version of one module."""
    source = module.read_text(encoding="utf-8")
    broken = sorted(folder.glob("*.py"))
    report: list[dict[str, object]] = []
    for test in tests:
        text = test.read_text(encoding="utf-8")
        clean = harness.run_suite(source, text, timeout=timeout)
        if clean.collect_error or clean.timed_out or not clean.outcomes:
            raise SystemExit(f"{test}: does not run on the original module")
        tasks = [
            harness.Task(p.stem, p.read_text(encoding="utf-8"), text, timeout, clean.failed)
            for p in broken
        ]
        cache = Path(".work/run.jsonl")
        results = harness.run_many(tasks, cache)
        report.append({
            "tests": str(test), "removed": clean.failed,
            "caught": sorted(n for n, r in results.items() if r["caught"]),
            "missed": sorted(n for n, r in results.items() if not r["caught"]),
        })  # fmt: skip
    return report


def selftest() -> list[str]:
    sample = Path("sample")
    expected = json.loads((sample / "expected.json").read_text(encoding="utf-8"))
    suites = [sample / "test_weak.py", sample / "test_strong.py"]
    report = compare(sample / "module.py", suites, sample / "bugs", 60)
    problems = []
    for name, got in zip(("weak", "strong"), report, strict=True):
        if got["caught"] != sorted(expected[name]):
            problems.append(f"{name} suite caught {got['caught']}, expected {expected[name]}")
    loop = (sample / "module.py").read_text(encoding="utf-8").replace(
        "    if minutes <= FREE_MINUTES:", "    while True:\n        pass\n    if False:"
    )  # fmt: skip
    run = harness.run_suite(loop, suites[1].read_text(encoding="utf-8"), timeout=8)
    if harness.verdict(run)[1] != "timeout":
        problems.append(f"endless loop was not reported as a timeout: {harness.verdict(run)}")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(prog="proof", description="Do these tests catch bugs?")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="check tests against broken versions of a module")
    run.add_argument("--module", type=Path, required=True)
    run.add_argument("--tests", type=Path, action="append", required=True)
    run.add_argument("--bugs", type=Path, required=True, help="folder of broken copies")
    run.add_argument("--timeout", type=float, default=60)
    commands.add_parser("selftest", help="run the harness on the sample module")
    gen = commands.add_parser("generate")
    gen.add_argument("--verify", action="store_true")
    gen.add_argument("--prepare", choices=["modules", "suites", "bugs"])
    gen.add_argument("--run", metavar="JOB")
    gen.add_argument("--ingest", metavar="JOB")
    gen.add_argument("--transcript", type=Path)
    triage = commands.add_parser("triage")
    triage.add_argument("--verify", action="store_true")
    planted = commands.add_parser("bugs")
    planted.add_argument("--check", type=Path)
    planted.add_argument("--module", choices=generate.MODULES)
    planted.add_argument("--build", action="store_true")
    planted.add_argument("--run", action="store_true")
    planted.add_argument("--verify", action="store_true")
    planted.add_argument("--expect", default="splitter=10,refunds=10,seats=10")
    mutants = commands.add_parser("mutants")
    mutants.add_argument("--build", action="store_true")
    mutants.add_argument("--run", action="store_true")
    mutants.add_argument("--verify", action="store_true")
    scoring = commands.add_parser("score")
    scoring.add_argument("--verify-reproducible", action="store_true")
    second = commands.add_parser("round2", help="the round with hard bugs")
    for flag in ("--build", "--run", "--run-without-random", "--score", "--verify"):
        second.add_argument(flag, action="store_true")
    own = commands.add_parser("builder", help="the builder's own tests and bugs")
    for flag in ("--freeze", "--run", "--verify"):
        own.add_argument(flag, action="store_true")
    commands.add_parser("freeze-byhand")
    args = parser.parse_args()
    root = Path.cwd()

    if args.command == "run":
        for row in compare(args.module, args.tests, args.bugs, args.timeout):
            print(json.dumps(row, indent=2))
    elif args.command == "selftest":
        sys.exit(_fail(selftest(), "The harness gives the expected answers on the sample."))
    elif args.command == "generate":
        if args.prepare:
            for job in generate.prepare(root, args.prepare):
                print(job["id"], job["module"], job.get("arm", ""), job.get("run", ""))
        elif args.run:
            code = generate.run_command_line(root, args.run)
            sys.exit(code or _fail(generate.ingest(root, args.run, None), "Frozen."))
        elif args.ingest:
            sys.exit(_fail(generate.ingest(root, args.ingest, args.transcript), "Frozen."))
        else:
            sys.exit(_fail(generate.verify(root), "All frozen files match."))
    elif args.command == "triage":
        if args.verify:
            sys.exit(_fail(score.verify_triage(root), "Every test has a category."))
        score.triage(root)
    elif args.command == "bugs":
        if args.check:
            reason, witness = bugs.check(root, args.module, args.check)
            print(reason or f"valid: {json.dumps(witness)}")
            sys.exit(1 if reason else 0)
        if args.build:
            bugs.build(root)
        if args.run:
            score.planted(root)
        if args.verify:
            expect = {k: int(v) for k, v in (p.split("=") for p in args.expect.split(","))}
            sys.exit(_fail(bugs.verify(root, expect), "All planted bugs are frozen and proven."))
    elif args.command == "mutants":
        if args.build:
            mutate.build(root)
        if args.run:
            score.mutant_runs(root)
        if args.verify:
            sys.exit(_fail(mutate.verify(root), "Every chosen mutant has its results."))
    elif args.command == "score":
        summary = score.summarize(root)
        path = root / "results/summary.json"
        if args.verify_reproducible:
            same = json.loads(json.dumps(summary)) == generate.read_json(path, None)
            sys.exit(_fail([] if same else ["summary.json differs from a fresh scoring"],
                           "Scoring the saved results again gives the same summary."))  # fmt: skip
        generate.write_json(path, summary)
        print(f"Wrote {path}")
    elif args.command == "round2":
        path = root / "results/round2_summary.json"
        if args.build:
            round2.build(root)
        if args.run:
            round2.run(root)
        if args.run_without_random:
            round2.run_without_random(root)
        if args.score:
            generate.write_json(path, round2.summarize(root))
        if args.verify:
            problems = round2.verify(root)
            if json.loads(json.dumps(round2.summarize(root))) != generate.read_json(path, None):
                problems.append("round2_summary.json differs from a fresh scoring")
            sys.exit(_fail(problems, "Round two's bugs are frozen, rare and scored."))
    elif args.command == "builder":
        if args.freeze:
            sys.exit(_fail(builder.freeze(root), "The builder's tests and bugs are frozen."))
        if args.run:
            builder.run(root)
        if args.verify:
            sys.exit(_fail(builder.verify(root), "The builder's work is unchanged and scored."))
    elif args.command == "freeze-byhand":
        print("\n".join(score.freeze_byhand(root)))
