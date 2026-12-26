"""Tests for seats, written from spec.md. Rule numbers refer to the spec."""

import random

import pytest

from module import Seats


class Clock:
    def __init__(self, now=1000):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def seats(clock):
    return Seats(3, 10, clock)


def assert_seats(seats, *expected):
    """Check every seat's state and that counts() agrees (rule 10)."""
    assert [seats.state(n) for n in range(1, len(expected) + 1)] == list(expected)
    assert seats.counts() == {
        name: expected.count(name) for name in ("free", "held", "confirmed")
    }


# Construction and seat numbers

@pytest.mark.parametrize("count, hold_seconds", [(0, 10), (-1, 10), (3, 0), (3, -1)])
def test_rejects_non_positive_arguments(clock, count, hold_seconds):
    with pytest.raises(ValueError):
        Seats(count, hold_seconds, clock)


def test_starts_all_free(seats):
    assert_seats(seats, "free", "free", "free")


def test_smallest_sizes(clock):
    s = Seats(1, 1, clock)
    assert s.hold("a", 1) is True
    assert s.state(1) == "held"
    clock.now += 1
    assert_seats(s, "free")


@pytest.mark.parametrize("seat", [0, -1, 4, 100])
@pytest.mark.parametrize("method", ["hold", "confirm", "release", "state"])
def test_rejects_bad_seat_and_changes_nothing(seats, method, seat):
    seats.hold("a", 1)
    seats.hold("a", 3)
    seats.confirm("a", 3)
    args = (seat,) if method == "state" else ("a", seat)
    with pytest.raises(ValueError):
        getattr(seats, method)(*args)
    assert_seats(seats, "held", "free", "confirmed")


def test_first_and_last_seat_are_valid(seats):
    assert seats.hold("a", 1) is True
    assert seats.hold("a", 3) is True
    assert_seats(seats, "held", "free", "held")


# Holding and expiry

def test_held_seat_cannot_be_taken(seats, clock):
    assert seats.hold("a", 1) is True
    assert seats.hold("b", 1) is False
    clock.now += 9
    assert seats.hold("b", 1) is False
    assert seats.confirm("a", 1) is True


def test_expiry_boundary(seats, clock):
    seats.hold("a", 1)
    clock.now += 9
    assert_seats(seats, "held", "free", "free")
    clock.now += 1
    assert_seats(seats, "free", "free", "free")


def test_other_user_can_hold_at_expiry_and_gets_full_time(seats, clock):
    seats.hold("a", 1)
    clock.now += 10
    assert seats.hold("b", 1) is True
    assert seats.confirm("a", 1) is False
    assert seats.release("a", 1) is False
    clock.now += 9
    assert seats.state(1) == "held"
    clock.now += 1
    assert seats.state(1) == "free"


@pytest.mark.parametrize("later", [0, 5, 9])
def test_rehold_does_not_extend(seats, clock, later):
    seats.hold("a", 1)
    clock.now += later
    assert seats.hold("a", 1) is True
    clock.now += 10 - later
    assert seats.state(1) == "free"


def test_rehold_after_expiry_starts_a_new_hold(seats, clock):
    seats.hold("a", 1)
    clock.now += 25
    assert seats.hold("a", 1) is True
    clock.now += 9
    assert seats.state(1) == "held"
    clock.now += 1
    assert seats.state(1) == "free"


def test_refused_hold_does_not_extend_or_transfer(seats, clock):
    seats.hold("a", 1)
    clock.now += 5
    assert seats.hold("b", 1) is False
    assert seats.confirm("b", 1) is False
    clock.now += 5
    assert seats.state(1) == "free"


def test_clock_starting_at_zero():
    clock = Clock(0)
    s = Seats(1, 5, clock)
    assert s.hold("a", 1) is True
    clock.now = 4
    assert s.state(1) == "held"
    clock.now = 5
    assert s.state(1) == "free"


# Confirm

def test_holder_confirms_once(seats):
    seats.hold("a", 1)
    assert seats.confirm("a", 1) is True
    assert seats.confirm("a", 1) is False
    assert_seats(seats, "confirmed", "free", "free")


def test_confirm_at_last_second(seats, clock):
    seats.hold("a", 1)
    clock.now += 9
    assert seats.confirm("a", 1) is True


@pytest.mark.parametrize("later", [10, 11, 1000])
def test_confirm_after_expiry_refused(seats, clock, later):
    seats.hold("a", 1)
    clock.now += later
    assert seats.confirm("a", 1) is False
    assert_seats(seats, "free", "free", "free")


def test_confirm_without_holding_refused(seats):
    assert seats.confirm("a", 1) is False
    seats.hold("a", 1)
    assert seats.confirm("b", 1) is False
    assert seats.confirm("a", 2) is False
    assert_seats(seats, "held", "free", "free")


@pytest.mark.parametrize("user", ["a", "b"])
def test_confirmed_seat_never_changes(seats, clock, user):
    seats.hold("a", 1)
    seats.confirm("a", 1)
    for later in (0, 10, 10_000):
        clock.now += later
        assert seats.hold(user, 1) is False
        assert seats.confirm(user, 1) is False
        assert seats.release(user, 1) is False
        assert_seats(seats, "confirmed", "free", "free")


# Release

def test_release_frees_and_allows_new_hold(seats, clock):
    seats.hold("a", 1)
    clock.now += 5
    assert seats.release("a", 1) is True
    assert_seats(seats, "free", "free", "free")
    assert seats.release("a", 1) is False
    assert seats.confirm("a", 1) is False
    assert seats.hold("b", 1) is True
    clock.now += 9
    assert seats.state(1) == "held"
    clock.now += 1
    assert seats.state(1) == "free"


def test_release_without_holding_refused(seats, clock):
    assert seats.release("a", 1) is False
    seats.hold("a", 1)
    assert seats.release("b", 1) is False
    assert_seats(seats, "held", "free", "free")
    clock.now += 10
    assert seats.release("a", 1) is False
    assert_seats(seats, "free", "free", "free")


def test_release_at_last_second(seats, clock):
    seats.hold("a", 1)
    clock.now += 9
    assert seats.release("a", 1) is True


# Independence and counts

def test_seats_are_independent(seats, clock):
    seats.hold("a", 1)
    clock.now += 5
    seats.hold("a", 2)
    seats.hold("b", 3)
    clock.now += 5
    assert_seats(seats, "free", "held", "held")
    assert seats.confirm("a", 2) is True
    assert_seats(seats, "free", "confirmed", "held")
    assert seats.release("b", 3) is True
    assert_seats(seats, "free", "confirmed", "free")


def test_counts_first_call_after_expiry(seats, clock):
    seats.hold("a", 1)
    seats.hold("b", 2)
    clock.now += 10
    assert seats.counts() == {"free": 3, "held": 0, "confirmed": 0}


def test_instances_do_not_share_state(clock):
    first, second = Seats(1, 10, clock), Seats(1, 10, clock)
    first.hold("a", 1)
    assert second.state(1) == "free"


@pytest.mark.parametrize("seed", range(200))
def test_random_operations_match_model(seed):
    rng = random.Random(seed)
    clock = Clock()
    count, length = rng.randint(1, 4), rng.randint(1, 6)
    seats = Seats(count, length, clock)
    # seat -> None (free), (user, expiry) or "confirmed"
    model = dict.fromkeys(range(1, count + 1))

    for _ in range(150):
        clock.now += rng.choice([0, 0, 1, 1, 2, length])
        for n, v in model.items():
            if isinstance(v, tuple) and clock.now >= v[1]:
                model[n] = None

        op = rng.choice(["hold", "confirm", "release"])
        user, seat = rng.choice("abc"), rng.randint(1, count)
        current = model[seat]
        mine = isinstance(current, tuple) and current[0] == user
        if op == "hold":
            expected = current is None or mine
            if current is None:
                model[seat] = (user, clock.now + length)
        else:
            expected = mine
            if mine:
                model[seat] = "confirmed" if op == "confirm" else None

        assert getattr(seats, op)(user, seat) is expected
        assert_seats(
            seats,
            *[
                "free" if v is None else "confirmed" if v == "confirmed" else "held"
                for v in model.values()
            ],
        )
