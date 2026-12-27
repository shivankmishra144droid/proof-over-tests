"""How often random use meets each round one bug. Writes results/round1_difficulty.json."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from proof import bugs, difficulty, generate

ROOT = Path.cwd()


def measure(bug: dict[str, Any]) -> dict[str, Any]:
    original, _ = bugs.paths(ROOT, bug["module"])
    broken = ROOT / "bugs" / bug["module"] / f"{bug['id']}.py"
    return difficulty.judge(bug["module"], original, broken, bug["witness"]["calls"])["hits"]


if __name__ == "__main__":
    listed = bugs.load(ROOT)
    with ThreadPoolExecutor(5) as pool:
        hits = dict(zip([b["id"] for b in listed], pool.map(measure, listed), strict=True))
    rarest = min(max(h.values()) for h in hits.values())
    found = {"tries": difficulty.TRIES, "rarest_hits": rarest, "hits": hits}
    generate.write_json(ROOT / "results/round1_difficulty.json", found)
    print("The rarest round one bug shows in 1 of", round(difficulty.TRIES / rarest))
