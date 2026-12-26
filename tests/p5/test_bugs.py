from pathlib import Path

from proof import bugs

ROOT = Path(__file__).resolve().parents[2]


def test_every_frozen_bug_has_a_witness_and_matches_its_hash() -> None:
    assert bugs.verify(ROOT, {"splitter": 10, "refunds": 10, "seats": 10}) == []


def test_bugs_are_all_different() -> None:
    shapes = [
        (b["module"], bugs.shape((ROOT / "bugs" / b["module"] / f"{b['id']}.py").read_text()))
        for b in bugs.load(ROOT)
    ]
    assert len(set(shapes)) == len(shapes)
