"""Write docs/RESUME.md from the results files. --check compares instead of writing."""

import json
import sys
from pathlib import Path

from proof import report


def text(root: Path) -> str:
    summary = json.loads((root / "results/summary.json").read_text(encoding="utf-8"))
    hard = json.loads((root / "results/round2_summary.json").read_text(encoding="utf-8"))
    return (
        "# Resume line\n\n"
        f"{report.resume_line(summary, hard)}\n\n"
        "Before using it: an AI agent wrote the harness, the tests and the planted bugs. "
        "Claim only what you can explain, and say which parts you did.\n"
    )


def main() -> int:
    root = Path.cwd()
    path = root / "docs/RESUME.md"
    if "--check" in sys.argv:
        ok = path.exists() and path.read_text(encoding="utf-8") == text(root)
        print("Resume line matches the results." if ok else "docs/RESUME.md is out of date.")
        return 0 if ok else 1
    path.write_text(text(root), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
