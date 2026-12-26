"""Check planted bugs, and freeze the first valid ones each writer gave."""

import ast
from pathlib import Path
from typing import Any

from proof import differ, generate

QUOTA = {"splitter": 10, "refunds": 10, "seats": 10}


def shape(source: str) -> str:
    """The code with comments and layout ignored."""
    return ast.dump(ast.parse(source))


def paths(root: Path, module: str) -> tuple[Path, Path]:
    return (
        root / "generated" / module / "module.py",
        root / "reference" / module / "module.py",
    )


def check(root: Path, module: str, candidate: Path) -> tuple[str | None, dict[str, Any] | None]:
    """Return why the bug is not valid, or the witness that shows it is."""
    original, reference = paths(root, module)
    try:
        mutated = shape(candidate.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError) as error:
        return f"does not parse: {error}", None
    if mutated == shape(original.read_text(encoding="utf-8")):
        return "identical to the original", None
    found = differ.compare_files(module, original, candidate, reference)
    if "error" in found:
        return "does not run: " + found["error"].strip().splitlines()[-1], None
    if not found["differs"]:
        return "no call sequence found that breaks the spec", None
    return None, {"calls": found["witness"], "hangs": found.get("hangs", False)}


def build(root: Path) -> None:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for module, quota in QUOTA.items():
        folder = root / "generated" / module / "bug_candidates"
        seen: set[str] = set()
        kept = 0
        for entry in generate.read_json(folder / "bugs.json", []):
            candidate = folder / Path(str(entry["file"])).name
            if kept == quota:
                break
            reason, witness = check(root, module, candidate) if candidate.exists() else (
                "file missing", None)  # fmt: skip
            if reason is None and shape(candidate.read_text(encoding="utf-8")) in seen:
                reason = "repeats an earlier bug"
            if reason is not None:
                rejected.append({"module": module, "file": candidate.name, "reason": reason})
                continue
            kept += 1
            seen.add(shape(candidate.read_text(encoding="utf-8")))
            bug_id = f"{module}-{kept:02d}"
            target = root / "bugs" / module / f"{bug_id}.py"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(candidate.read_bytes().replace(b"\r\n", b"\n"))
            accepted.append({
                "id": bug_id, "module": module, "author": "ai",
                "rule": int(entry["rule"]), "category": str(entry.get("category", "")),
                "description": str(entry["description"]), "witness": witness,
                "sha256": generate.sha256(target),
            })  # fmt: skip
        print(f"{module}: {kept}/{quota} valid bugs")
    generate.write_json(root / "bugs/manifest.json", {"bugs": accepted, "rejected": rejected})
    lines = "".join(f"{b['sha256']}  bugs/{b['module']}/{b['id']}.py\n" for b in accepted)
    (root / "results/bugs.sha256").write_text(lines, encoding="utf-8", newline="\n")


def load(root: Path) -> list[dict[str, Any]]:
    bugs: list[dict[str, Any]] = generate.read_json(root / "bugs/manifest.json", {"bugs": []})[
        "bugs"
    ]
    return bugs


def verify(root: Path, expect: dict[str, int]) -> list[str]:
    bugs = load(root)
    problems = []
    for module, wanted in expect.items():
        found = sum(1 for b in bugs if b["module"] == module)
        if found != wanted:
            problems.append(f"{module}: {found} bugs, expected {wanted}")
    for bug in bugs:
        path = root / "bugs" / bug["module"] / f"{bug['id']}.py"
        if not path.exists() or generate.sha256(path) != bug["sha256"]:
            problems.append(f"{bug['id']}: changed or missing")
        elif not bug["witness"]:
            problems.append(f"{bug['id']}: no witness")
    return problems
