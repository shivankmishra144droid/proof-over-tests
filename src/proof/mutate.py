"""Use mutmut only to create mutants, one file each, then keep those that behave differently."""

import concurrent.futures
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

from proof import bugs, differ, generate

# mutmut needs a passing test that calls the code. These are used for nothing else.
SMOKE = {
    "splitter": 'x = m.Ledger()\n    x.add_expense("a", 10, {"a": 1, "b": 1})\n'
    '    x.settle("b", "a", 5)\n    x.balances()\n    x.simplify()',
    "refunds": 'x = m.Payments()\n    x.capture("p", 10)\n    x.refund("p", 5, "k")\n'
    '    x.status("p")\n    x.refundable("p")',
    "seats": 'x = m.Seats(2, 5, lambda: 0)\n    x.hold("u", 1)\n    x.confirm("u", 1)\n'
    '    x.hold("u", 2)\n    x.release("u", 2)\n    x.state(1)\n    x.counts()',
}
PROJECT = (
    '[project]\nname = "scratch"\nversion = "0"\n[tool.mutmut]\nsource_paths = ["src/"]\n'
)  # fmt: skip


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def create(root: Path, module: str) -> list[str]:
    """All distinct mutants mutmut makes for one module, in mutmut's order."""
    scratch = root / ".work/mutmut" / module
    if scratch.exists():
        shutil.rmtree(scratch)
    original = bugs.paths(root, module)[0].read_text(encoding="utf-8")
    target = scratch / "src/target/module.py"
    _write(target, original)
    _write(scratch / "src/target/__init__.py", "")
    smoke = f"import target.module as m\n\n\ndef test_smoke() -> None:\n    {SMOKE[module]}\n"
    _write(scratch / "tests/test_smoke.py", smoke)
    _write(scratch / "pyproject.toml", PROJECT)
    env = {**os.environ, "PYTHONUTF8": "1"}
    # not `python -m mutmut`: on Windows its worker processes then fail to start
    program = "mutmut.exe" if sys.platform == "win32" else "mutmut"

    def mutmut(*args: str) -> str:
        done = subprocess.run(
            [str(Path(sys.executable).with_name(program)), *args], cwd=scratch, env=env, check=True,
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
        )  # fmt: skip
        return done.stdout

    mutmut("run")
    lines = mutmut("results", "--all", "true").splitlines()
    names = [line.strip().split(":")[0] for line in lines if "__mutmut_" in line]
    seen = {bugs.shape(original)}
    mutants = []
    for name in names:
        _write(target, original)
        mutmut("apply", name)
        text = target.read_text(encoding="utf-8").replace("\r\n", "\n")
        if bugs.shape(text) not in seen:
            seen.add(bugs.shape(text))
            mutants.append(text)
    return mutants


def build(root: Path) -> None:
    settings = generate.config(root)
    cap = settings["mutants_per_module"]
    index = []
    folder = root / "results/mutant_sources"
    if folder.exists():
        shutil.rmtree(folder)
    for module in generate.MODULES:
        mutants = create(root, module)
        random.Random(f"{settings['seed']}-{module}").shuffle(mutants)
        entries = []
        for number, text in enumerate(mutants[:cap], 1):
            path = folder / module / f"m{number:03d}.py"
            _write(path, text)
            entries.append({"id": f"{module}-m{number:03d}", "module": module,
                            "path": path.relative_to(root).as_posix()})  # fmt: skip

        def judge(entry: dict[str, str]) -> bool:
            original = bugs.paths(root, entry["module"])[0]
            found = differ.compare_files(entry["module"], original, root / entry["path"])
            return bool(found["differs"]) or "error" in found  # fails to import: a change

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            verdicts = list(pool.map(judge, entries))
        index += [{**e, "differs": d} for e, d in zip(entries, verdicts, strict=True)]
        print(f"{module}: {len(mutants)} mutants made, {len(entries)} chosen, "
              f"{sum(verdicts)} behave differently")  # fmt: skip
    generate.write_json(root / "results/mutant_index.json", index)


def verify(root: Path) -> list[str]:
    if not generate.config(root)["mutants"]:
        return []
    index = generate.read_json(root / "results/mutant_index.json", [])
    rows = generate.read_json(root / "results/mutants.json", [])
    if not index:
        return ["no mutants were built"]
    have = {(r["version"], r["suite"]) for r in rows}
    suites = {r["suite"]: r["module"] for r in rows}
    missing = sum(
        (m["id"], s) not in have
        for m in index if m["differs"]
        for s, module in suites.items() if module == m["module"]
    )  # fmt: skip
    return [f"{missing} mutant results missing"] if missing else []
