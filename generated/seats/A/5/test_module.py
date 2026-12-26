"""Tests for the `seats` module, written against spec.md."""

import random

import pytest

from module import Seats


class Clock:
    def __init__(self, t=1000):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def seats(clock):
    return Seats(3, 10, clock)


def snapshot(s, count=3):
    return [s.state(n) for n in range(1, count + 1)], s.counts()


def tally(free, held, confirmed):
    return {"free": free, "held": held, "confirmed": confirmed}


# Construction

@pytest.mark.parametrize("count, hold_seconds", [(0, 10), (-1, 10), (3, 0), (3, -1), (0, 0)])
def test_constructor_rejects_zero_or_less(count, hold_seconds, clock):
    with pytest.raises(ValueError):
        Seats(count, hold_seconds, clock)


def test_all_seats_start_free(seats):
    assert snapshot(seats) == (["free"] * 3, tally(3, 0, 0))


def test_smallest_valid_configuration(clock):
    s = Seats(1, 1, clock)
    assert s.hold("a", 1) is True
    assert s.state(1) == "held"
    clock.t += 1
    assert s.state(1) == "free"


# Seat numbers

@pytest.mark.parametrize("seat", [0, -1, -3, 4, 100])
@pytest.mark.parametrize("method", ["hold", "confirm", "release", "state"])
def test_bad_seat_number_rejected_and_changes_nothing(seats, method, seat):
    seats.hold("a", 1)
    seats.hold("a", 3)
    seats.confirm("a", 3)
    before = snapshot(seats)
    args = (seat,) if method == "state" else ("a", seat)
    with pytest.raises(ValueError):
        getattr(seats, method)(*args)
    assert snapshot(seats) == before


@pytest.mark.parametrize("seat", [1, 3])
def test_first_and_last_seat_are_valid(seats, seat):
    assert seats.state(seat) == "free"
    assert seats.hold("a", seat) is True
    assert seats.confirm("a", seat) is True
    assert seats.state(seat) == "confirmed"


# Holding and expiry

def test_hold_free_seat(seats):
    assert seats.hold("a", 1) is True
    assert snapshot(seats) == (["held", "free", "free"], tally(2, 1, 0))


def test_other_user_cannot_take_live_hold(seats, clock):
    seats.hold("a", 1)
    clock.t += 9
    assert seats.hold("b", 1) is False
    assert seats.confirm("a", 1) is True


def test_expiry_boundary(seats, clock):
    seats.hold("a", 1)
    clock.t += 9
    assert seats.state(1) == "held"
    assert seats.counts() == tally(2, 1, 0)
    clock.t += 1
    assert seats.state(1) == "free"
    assert seats.counts() == tally(3, 0, 0)


@pytest.mark.parametrize("user", ["a", "b"])
def test_anyone_can_hold_at_expiry_with_a_full_new_term(seats, clock, user):
    seats.hold("a", 1)
    clock.t += 10
    assert seats.hold(user, 1) is True
    clock.t += 9
    assert seats.state(1) == "held"
    clock.t += 1
    assert seats.state(1) == "free"


def test_rehold_returns_true_without_extending(seats, clock):
    seats.hold("a", 1)
    clock.t += 9
    assert seats.hold("a", 1) is True
    clock.t += 1
    assert seats.state(1) == "free"


def test_refused_hold_does_not_extend(seats, clock):
    seats.hold("a", 1)
    clock.t += 5
    assert seats.hold("b", 1) is False
    clock.t += 5
    assert seats.state(1) == "free"


def test_one_user_can_hold_several_seats(seats):
    assert seats.hold("a", 1) is True
    assert seats.hold("a", 2) is True
    assert seats.counts() == tally(1, 2, 0)


def test_empty_string_is_an_ordinary_user(seats):
    assert seats.hold("", 1) is True
    assert seats.hold("b", 1) is False
    assert seats.confirm("", 1) is True


# Confirm

def test_holder_confirms_just_before_expiry(seats, clock):
    seats.hold("a", 1)
    clock.t += 9
    assert seats.confirm("a", 1) is True
    assert snapshot(seats) == (["confirmed", "free", "free"], tally(2, 0, 1))


@pytest.mark.parametrize("elapsed", [10, 11, 1000])
def test_confirm_after_expiry_refused(seats, clock, elapsed):
    seats.hold("a", 1)
    clock.t += elapsed
    assert seats.confirm("a", 1) is False
    assert snapshot(seats) == (["free"] * 3, tally(3, 0, 0))


def test_non_holder_cannot_confirm(seats):
    seats.hold("a", 1)
    assert seats.confirm("b", 1) is False
    assert seats.state(1) == "held"
    assert seats.confirm("a", 1) is True


def test_confirm_free_seat_refused(seats):
    assert seats.confirm("a", 1) is False
    assert seats.state(1) == "free"


def test_previous_holder_cannot_act_on_new_hold(seats, clock):
    seats.hold("a", 1)
    clock.t += 10
    seats.hold("b", 1)
    assert seats.confirm("a", 1) is False
    assert seats.release("a", 1) is False
    assert seats.state(1) == "held"
    assert seats.confirm("b", 1) is True


@pytest.mark.parametrize("user", ["a", "b"])
def test_confirmed_seat_never_changes(seats, clock, user):
    seats.hold("a", 1)
    seats.confirm("a", 1)
    for elapsed in (0, 10, 10_000):
        clock.t += elapsed
        assert seats.hold(user, 1) is False
        assert seats.confirm(user, 1) is False
        assert seats.release(user, 1) is False
        assert snapshot(seats) == (["confirmed", "free", "free"], tally(2, 0, 1))


# Release

def test_holder_releases_and_seat_can_be_held_again(seats, clock):
    seats.hold("a", 1)
    clock.t += 9
    assert seats.release("a", 1) is True
    assert snapshot(seats) == (["free"] * 3, tally(3, 0, 0))
    assert seats.hold("b", 1) is True
    clock.t += 9
    assert seats.state(1) == "held"
    clock.t += 1
    assert seats.state(1) == "free"


def test_release_twice(seats):
    seats.hold("a", 1)
    assert seats.release("a", 1) is True
    assert seats.release("a", 1) is False


def test_release_by_non_holder_refused(seats):
    seats.hold("a", 1)
    assert seats.release("b", 1) is False
    assert seats.state(1) == "held"
    assert seats.release("a", 1) is True


def test_release_free_or_expired_seat_refused(seats, clock):
    assert seats.release("a", 1) is False
    seats.hold("a", 1)
    clock.t += 10
    assert seats.release("a", 1) is False
    assert snapshot(seats) == (["free"] * 3, tally(3, 0, 0))


# Independence

def test_seats_expire_independently(seats, clock):
    seats.hold("a", 1)
    clock.t += 5
    seats.hold("b", 2)
    seats.hold("c", 3)
    seats.confirm("c", 3)
    clock.t += 5
    assert snapshot(seats) == (["free", "held", "confirmed"], tally(1, 1, 1))
    clock.t += 5
    assert snapshot(seats) == (["free", "free", "confirmed"], tally(2, 0, 1))


def test_counts_returns_a_fresh_result(seats):
    first = seats.counts()
    first["free"] = 99
    assert seats.counts() == tally(3, 0, 0)


def test_instances_do_not_share_seats(clock):
    one, two = Seats(2, 10, clock), Seats(2, 10, clock)
    one.hold("a", 1)
    one.confirm("a", 1)
    one.hold("a", 2)
    assert two.counts() == tally(2, 0, 0)


# Random operations compared with a simple model of the spec

@pytest.mark.parametrize("seed", range(200))
def test_random_operations_match_model(seed):
    rng = random.Random(seed)
    count, term = rng.randint(1, 4), rng.randint(1, 5)
    clock = Clock(rng.randint(-20, 20))
    s = Seats(count, term, clock)
    # seat -> None (free), (user, expires_at), or "confirmed"
    model = dict.fromkeys(range(1, count + 1))

    for step in range(150):
        clock.t += rng.choice([0, 0, 1, 1, 2, term - 1, term])
        for n, v in model.items():
            if isinstance(v, tuple) and clock.t >= v[1]:
                model[n] = None

        op = rng.choice(["hold", "confirm", "release"])
        user = rng.choice(["a", "b", "c"])
        seat = rng.randint(1, count)
        v = model[seat]
        mine = isinstance(v, tuple) and v[0] == user

        if op == "hold":
            expected = v is None or mine
            if v is None:
                model[seat] = (user, clock.t + term)
        elif op == "confirm":
            expected = mine
            if mine:
                model[seat] = "confirmed"
        else:
            expected = mine
            if mine:
                model[seat] = None

        where = f"seed={seed} step={step} {op}({user!r}, {seat}) t={clock.t}"
        assert getattr(s, op)(user, seat) is expected, where

        states = [
            "free" if v is None else "confirmed" if v == "confirmed" else "held"
            for v in model.values()
        ]
        assert snapshot(s, count) == (
            states,
            tally(*(states.count(k) for k in ("free", "held", "confirmed"))),
        ), where
