"""Run the checks for phases 1 to N and stop at the first failure."""

import shlex
import subprocess
import sys

BASE = ["uv run ruff check .", "uv run mypy src"]
GATES: dict[int, list[str]] = {
    1: ["uv sync --locked", *BASE, "uv run pytest -q tests/p1"],
    2: ["uv run pytest -q tests/p2", "uv run proof selftest"],
    3: ["uv run pytest -q tests/p3", "uv run proof generate --verify"],
    4: [
        "uv run pytest -q tests/p4",
        "uv run proof triage --verify",
    ],
    5: [
        "uv run pytest -q tests/p5",
        "uv run proof bugs --verify --expect splitter=10,refunds=10,seats=10",
    ],
    6: ["uv run pytest -q tests/p6", "uv run proof mutants --verify"],
    7: ["uv run pytest -q tests/p7", "uv run proof score --verify-reproducible",
        "uv run proof round2 --verify",
        "uv run proof builder --verify"],
    8: [
        "uv run pytest -q tests/p8",
        "uv run python scripts/check_readme.py",
        "uv run python scripts/fill_resume.py --check",
    ],
}


def main() -> int:
    last = int(sys.argv[1]) if len(sys.argv) > 1 else max(GATES)
    done: set[str] = set()
    for phase in range(1, last + 1):
        for command in GATES[phase]:
            if command in done:
                continue
            done.add(command)
            print(f"[phase {phase}] {command}", flush=True)
            code = subprocess.run(shlex.split(command), check=False).returncode
            if code:
                print(f"FAILED at phase {phase}: {command} (exit {code})")
                return code
    print(f"Phases 1 to {last} pass.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
