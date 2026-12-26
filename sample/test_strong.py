import pytest
from module import fee, total


@pytest.mark.parametrize(
    ("minutes", "paise"),
    [(0, 0), (30, 0), (31, 2000), (90, 2000), (91, 4000), (1440, 12000)],
)
def test_exact_fees(minutes: int, paise: int) -> None:
    assert fee(minutes) == paise


@pytest.mark.parametrize("minutes", [-1, 1441])
def test_rejected(minutes: int) -> None:
    with pytest.raises(ValueError):
        fee(minutes)


def test_total() -> None:
    assert total([31, 91]) == 6000
