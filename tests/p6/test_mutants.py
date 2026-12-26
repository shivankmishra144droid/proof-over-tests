from pathlib import Path

from proof import bugs, generate

ROOT = Path(__file__).resolve().parents[2]


def test_mutants_are_distinct_from_the_original_and_within_the_cap() -> None:
    index = generate.read_json(ROOT / "results/mutant_index.json", [])
    cap = generate.config(ROOT)["mutants_per_module"]
    for module in generate.MODULES:
        chosen = [m for m in index if m["module"] == module]
        assert 0 < len(chosen) <= cap
        original = bugs.shape(bugs.paths(ROOT, module)[0].read_text())
        for mutant in chosen:
            assert bugs.shape((ROOT / mutant["path"]).read_text()) != original
