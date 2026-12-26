import pytest

from proof import score


@pytest.mark.parametrize(
    ("original", "reference", "expected"),
    [
        ([True] * 3, [False] * 3, "real_bug"),
        ([True] * 3, [True] * 3, "misread"),
        ([True, False, False], [False] * 3, "flaky"),
        ([False] * 3, [True] * 3, "unpromised"),
        ([False] * 3, [False] * 3, "ok"),
    ],
)
def test_classify(original: list[bool], reference: list[bool], expected: str) -> None:
    assert score.classify(original, reference) == expected
