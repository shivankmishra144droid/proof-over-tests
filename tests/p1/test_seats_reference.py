from pathlib import Path
from typing import Any

import pytest

from proof.loader import load_path

Seats: Any = load_path(Path(__file__).resolve().parents[2] / "reference/seats/module.py").Seats


class Clock:
    now = 100

    def __call__(self) -> int:
        return self.now


def make(count: int = 3, hold: int = 10) -> tuple[Any, Clock]:
    clock = Clock()
    return Seats(count, hold, clock), clock


def test_rule_01_and_10_states_and_counts() -> None:
    seats, _ = make()
    seats.hold("u", 1)
    seats.hold("u", 2)
    seats.confirm("u", 2)
    assert [seats.state(s) for s in (1, 2, 3)] == ["held", "confirmed", "free"]
    assert seats.counts() == {"free": 1, "held": 1, "confirmed": 1}


def test_rule_02_held_seat() -> None:
    seats, _ = make()
    assert seats.hold("u", 1)
    assert not seats.hold("v", 1)


def test_rule_03_expiry_boundary() -> None:
    seats, clock = make()
    seats.hold("u", 1)
    clock.now += 9
    assert seats.state(1) == "held"
    clock.now += 1
    assert seats.state(1) == "free"


def test_rule_04_only_holder_confirms_before_expiry() -> None:
    seats, clock = make()
    seats.hold("u", 1)
    assert not seats.confirm("v", 1)
    clock.now += 10
    assert not seats.confirm("u", 1)


def test_rule_05_confirmed_is_final() -> None:
    seats, clock = make()
    seats.hold("u", 1)
    assert seats.confirm("u", 1)
    clock.now += 100
    assert not seats.hold("u", 1)
    assert not seats.confirm("u", 1)
    assert not seats.release("u", 1)
    assert seats.state(1) == "confirmed"


def test_rule_06_release_only_your_hold() -> None:
    seats, _ = make()
    seats.hold("u", 1)
    assert not seats.release("v", 1)
    assert seats.release("u", 1)
    assert not seats.release("u", 1)


def test_rule_07_holding_again_does_not_extend() -> None:
    seats, clock = make()
    seats.hold("u", 1)
    clock.now += 5
    assert seats.hold("u", 1)
    clock.now += 5
    assert seats.state(1) == "free"


def test_rule_08_seats_are_separate() -> None:
    seats, clock = make()
    seats.hold("u", 1)
    clock.now += 5
    seats.hold("v", 2)
    clock.now += 5
    assert [seats.state(1), seats.state(2)] == ["free", "held"]


@pytest.mark.parametrize("seat", [0, -1, 4])
def test_rule_09_range(seat: int) -> None:
    seats, _ = make()
    for call in [
        lambda: seats.hold("u", seat),
        lambda: seats.confirm("u", seat),
        lambda: seats.release("u", seat),
        lambda: seats.state(seat),
    ]:
        with pytest.raises(ValueError):
            call()


@pytest.mark.parametrize(("count", "hold"), [(0, 1), (1, 0), (-1, 1), (1, -1)])
def test_invalid_settings(count: int, hold: int) -> None:
    with pytest.raises(ValueError):
        Seats(count, hold, Clock())
