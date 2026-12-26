from proof import score


def matrix(a: list[bool], b: list[bool]) -> score.Matrix:
    return {f"v{i}": {"A": {1: x}, "B": {1: y}} for i, (x, y) in enumerate(zip(a, b, strict=True))}


def test_sign_flip_matches_the_exact_value_for_six_one_sided_bugs() -> None:
    assert abs(score.sign_flip([1.0] * 6, 100_000, 1) - 0.03125) < 0.003


def test_no_difference_gives_p_one() -> None:
    assert score.sign_flip([0.0] * 30, 1000, 1) == 1.0


def test_interval_is_zero_when_arms_agree() -> None:
    same = matrix([True, False, True], [True, False, True])
    assert score.bootstrap(same, {"m": list(same)}, 500, 1) == [0.0, 0.0]


def test_interval_is_one_when_only_b_catches() -> None:
    gap = matrix([False] * 4, [True] * 4)
    assert score.bootstrap(gap, {"m": list(gap)}, 500, 1) == [1.0, 1.0]


def test_assertion_kinds() -> None:
    source = (
        "def test_x():\n    assert f() == 3\n    assert f() == g()\n    assert x is not None\n"
        "    with pytest.raises(ValueError):\n        f(0)\n"
    )
    assert score.assertion_kinds(source) == {
        "exact value": 1, "rule": 1, "error": 1, "existence only": 1
    }  # fmt: skip
