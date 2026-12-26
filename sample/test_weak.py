from module import fee


def test_short_stay_is_free() -> None:
    assert fee(10) == 0


def test_long_stay() -> None:
    assert fee(1440) == 12000


def test_returns_a_number() -> None:
    assert isinstance(fee(95), int)
