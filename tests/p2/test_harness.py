import json
from pathlib import Path

from proof import bugs, differ, harness
from proof.loader import load_path

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "sample"

MODULE = "def add(a: int, b: int) -> int:\n    return a + b\n"
SUITE = """
from module import add


def test_sum():
    assert add(2, 2) == 4


def test_zero():
    assert add(0, 0) == 0
"""


def test_passing_suite_misses() -> None:
    assert harness.verdict(harness.run_suite(MODULE, SUITE)) == (False, "missed", [])


def test_failing_test_is_named() -> None:
    run = harness.run_suite(MODULE.replace("a + b", "a * b + 1"), SUITE)
    assert harness.verdict(run) == (
        True, "failed", ["test_module.py::test_sum", "test_module.py::test_zero"]
    )  # fmt: skip


def test_deselected_tests_do_not_count() -> None:
    run = harness.run_suite(
        MODULE.replace("a + b", "a * b"), SUITE, deselect=["test_module.py::test_sum"]
    )
    assert run.failed == []


def test_endless_loop_times_out_and_names_the_test() -> None:
    run = harness.run_suite(MODULE.replace("return a + b", "while True: pass"), SUITE, timeout=6)
    assert harness.verdict(run) == (True, "timeout", ["test_module.py::test_sum"])


def test_module_that_fails_to_import_is_caught() -> None:
    assert harness.verdict(harness.run_suite("raise RuntimeError", SUITE))[0]


def test_saved_results_are_reused(tmp_path: Path) -> None:
    cache = tmp_path / "cache.jsonl"
    task = harness.Task("x", MODULE, SUITE, 60)
    first = harness.run_many([task], cache)
    assert harness.run_many([task], cache) == first
    assert len(cache.read_text().splitlines()) == 1


def test_sample_weak_suite_catches_only_what_is_expected() -> None:
    expected = json.loads((SAMPLE / "expected.json").read_text())
    weak = (SAMPLE / "test_weak.py").read_text()
    caught = [
        p.stem
        for p in sorted((SAMPLE / "bugs").glob("*.py"))
        if harness.verdict(harness.run_suite(p.read_text(), weak))[0]
    ]
    assert caught == expected["weak"]


def test_comparer_agrees_on_identical_code() -> None:
    for module in ("splitter", "refunds", "seats"):
        reference = load_path(ROOT / "reference" / module / "module.py")
        assert differ.find_difference(module, reference, reference, rounds=300) is None


def test_bug_check_needs_a_real_difference(tmp_path: Path) -> None:
    source = (ROOT / "generated/seats/module.py").read_text()
    same = tmp_path / "same.py"
    same.write_text(source + "\n# only a comment\n")
    assert bugs.check(ROOT, "seats", same) == ("identical to the original", None)


def test_comparer_finds_a_seeded_bug_and_shrinks_it() -> None:
    reference = ROOT / "reference/refunds/module.py"
    broken_source = reference.read_text().replace("amount_paise > available", "False")
    from proof.loader import load_source

    witness = differ.find_difference(
        "refunds", load_path(reference), load_source(broken_source, "broken")
    )
    assert witness is not None
    assert len(witness["ops"]) <= 3


def test_a_version_that_eats_memory_is_stopped_and_caught() -> None:
    hog = MODULE.replace("return a + b", "x = [0] * (10**9)\n    return x")
    run = harness.run_suite(hog, SUITE)
    assert harness.verdict(run)[0] and "MemoryError" in "".join(run.messages.values())


def test_failure_with_no_logged_test_is_still_a_catch() -> None:
    assert harness.verdict(harness.Run({}, {}, exit_code=1)) == (True, "crash", [])
