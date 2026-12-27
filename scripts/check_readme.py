"""Fail if the README's numbers differ from the results, or a section is missing."""

import sys
from pathlib import Path

from fill_readme import block

SECTIONS = ["## What it found", "## How it works", "## Check your own tests",
            "## Decisions", "## Limits", "## Next steps"]  # fmt: skip


def main() -> int:
    root = Path.cwd()
    readme = (root / "README.md").read_text(encoding="utf-8")
    problems = [f"missing section: {s}" for s in SECTIONS if s not in readme]
    if block(root) not in readme:
        problems.append("the results block doesn't match results/summary.json")
    if block(root) not in (root / "docs/REPORT.md").read_text(encoding="utf-8"):
        problems.append("the results block in docs/REPORT.md is out of date")
    print("\n".join(problems) or "README matches the results.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
