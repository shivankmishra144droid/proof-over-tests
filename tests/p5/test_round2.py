from pathlib import Path

from proof import difficulty, round2

ROOT = Path.cwd()
SEATS = ROOT / "generated/seats/module.py"


def test_round_one_bug_is_too_easy() -> None:
    calls = {"new": [3, 5], "ops": [["hold", "u", 2], ["hold", "u", 3], ["release", "u", 3]]}
    found = difficulty.judge("seats", SEATS, ROOT / "bugs/seats/seats-10.py", calls, 2000)
    assert found["witness_shows_it"] and found["reason"].startswith("too easy")


def test_unbroken_copy_is_refused() -> None:
    calls = {"new": [3, 5], "ops": [["hold", "u", 2]]}
    found = difficulty.judge("seats", SEATS, SEATS, calls, 500)
    assert found["reason"] == "its call sequence does not show the bug"


def test_special_numbers_are_refused(tmp_path: Path) -> None:
    source = SEATS.read_text(encoding="utf-8")
    trick = tmp_path / "trick.py"
    trick.write_text(source.replace("return True", "return seat != 4817"), encoding="utf-8")
    assert "4817" in difficulty.judge("seats", SEATS, trick, None)["reason"]


def test_frozen_round_two_bugs_hold_up() -> None:
    assert round2.verify(ROOT) == []
