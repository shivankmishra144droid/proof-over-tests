"""Write the README's results block from the results files. Nothing is typed by hand."""

import json
from pathlib import Path

from proof import report

START, END = "<!-- results:start -->", "<!-- results:end -->"


def block(root: Path) -> str:
    summary = json.loads((root / "results/summary.json").read_text(encoding="utf-8"))
    hard = json.loads((root / "results/round2_summary.json").read_text(encoding="utf-8"))
    both = "\n".join(f"| {' | '.join(row)} |" for row in report.rounds_table(summary, hard))
    rows = "\n".join(f"| {n} | {a} | {b} |" for n, a, b in report.results_table(summary))
    return (
        f"{START}\n| Runs that caught the bug | Default tests | One test per rule | Both |\n"
        f"| --- | --- | --- | --- |\n{both}\n\n"
        f"**Hard bugs.** {report.hard_headline(hard)}\n{report.difference(hard)}\n\n"
        f"**Easy bugs.** {report.headline(summary)}\n\n"
        f"| Measure | Default tests | One test per rule |\n| --- | --- | --- |\n{rows}\n\n"
        f"{report.difference(summary)}\n{END}"
    )


def split(readme: str) -> tuple[str, str]:
    before, rest = readme.split(START, 1)
    return before, rest.split(END, 1)[1]


def main() -> None:
    root = Path.cwd()
    path = root / "README.md"
    before, after = split(path.read_text(encoding="utf-8"))
    path.write_text(before + block(root) + after, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
