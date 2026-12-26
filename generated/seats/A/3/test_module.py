"""Tests for `seats` against spec.md."""

import random

import pytest

from module import Seats


class Clock:
    def __init__(self, t=1000):
        self.t = t

    def __call__(self):
        return self.t


def make(count=3, hold_seconds=10, t=1000):
    clock = Clock(t)
    return Seats(count, hold_seconds, clock), clock


def snapshot(seats, count):
    return [seats.state(n) for n in range(1, count + 1)], seats.counts()


# Construction

def test_all_seats_start_free():
    seats, _ = make(count=4)
    assert snapshot(seats, 4) == (["free"] * 4, {"free": 4, "held": 0, "confirmed": 0})


@pytest.mark.parametrize("count,hold", [(0, 10), (-1, 10), (3, 0), (3, -5), (0, 0)])
def test_non_positive_arguments_rejected(count, hold):
    with pytest.raises(ValueError):
        Seats(count, hold, Clock())


def test_smallest_valid_arguments():
    seats, clock = make(count=1, hold_seconds=1)
    assert seats.hold("a", 1) is True
    assert seats.state(1) == "held"
    clock.t += 1
    assert seats.state(1) == "free"


# Seat numbers

@pytest.mark.parametrize("seat", [0, -1, 4, 100])
@pytest.mark.parametrize("call", ["hold", "confirm", "release", "state"])
def test_bad_seat_rejected_and_changes_nothing(call, seat):
    seats, _ = make()
    seats.hold("a", 1)
    seats.hold("a", 3)
    seats.confirm("a", 3)
    before = snapshot(seats, 3)
    with pytest.raises(ValueError):
        if call == "state":
            seats.state(seat)
        else:
            getattr(seats, call)("a", seat)
    assert snapshot(seats, 3) == before


def test_first_and_last_seat_valid():
    seats, _ = make()
    assert seats.hold("a", 1) is True
    assert seats.hold("a", 3) is True


# Holding and expiry

def test_hold_blocks_others():
    seats, clock = make()
    assert seats.hold("a", 1) is True
    assert seats.hold("b", 1) is False
    clock.t += 9
    assert seats.hold("b", 1) is False
    assert seats.confirm("a", 1) is True


@pytest.mark.parametrize("start", [0, 1000, -50])
def test_expiry_boundary(start):
    seats, clock = make(t=start)
    seats.hold("a", 1)
    clock.t = start + 9
    assert seats.state(1) == "held"
    assert seats.counts() == {"free": 2, "held": 1, "confirmed": 0}
    clock.t = start + 10
    assert seats.state(1) == "free"
    assert seats.counts() == {"free": 3, "held": 0, "confirmed": 0}


def test_other_user_can_hold_at_expiry():
    seats, clock = make()
    seats.hold("a", 1)
    clock.t += 10
    assert seats.hold("b", 1) is True
    assert seats.confirm("a", 1) is False
    assert seats.release("a", 1) is False
    assert seats.confirm("b", 1) is True


def test_rehold_returns_true_without_extending():
    seats, clock = make()
    seats.hold("a", 1)
    clock.t += 9
    assert seats.hold("a", 1) is True
    clock.t += 1
    assert seats.state(1) == "free"


def test_same_user_gets_fresh_hold_after_expiry():
    seats, clock = make()
    seats.hold("a", 1)
    clock.t += 10
    assert seats.hold("a", 1) is True
    clock.t += 9
    assert seats.state(1) == "held"
    clock.t += 1
    assert seats.state(1) == "free"


def test_refused_hold_does_not_change_expiry():
    seats, clock = make()
    seats.hold("a", 1)
    clock.t += 5
    assert seats.hold("b", 1) is False
    clock.t += 5
    assert seats.state(1) == "free"


# Confirm

def test_confirm_just_before_expiry():
    seats, clock = make()
    seats.hold("a", 1)
    clock.t += 9
    assert seats.confirm("a", 1) is True
    assert seats.state(1) == "confirmed"


def test_confirm_at_expiry_refused():
    seats, clock = make()
    seats.hold("a", 1)
    clock.t += 10
    assert seats.confirm("a", 1) is False
    assert seats.state(1) == "free"


def test_confirm_free_or_others_seat_refused():
    seats, _ = make()
    assert seats.confirm("a", 1) is False
    assert seats.state(1) == "free"
    seats.hold("a", 1)
    assert seats.confirm("b", 1) is False
    assert seats.state(1) == "held"
    assert seats.confirm("a", 1) is True


@pytest.mark.parametrize("user", ["a", "b"])
def test_confirmed_seat_never_changes(user):
    seats, clock = make()
    seats.hold("a", 1)
    seats.confirm("a", 1)
    for later in (0, 9, 10, 10_000):
        clock.t = 1000 + later
        assert seats.hold(user, 1) is False
        assert seats.confirm(user, 1) is False
        assert seats.release(user, 1) is False
        assert seats.state(1) == "confirmed"
        assert seats.counts() == {"free": 2, "held": 0, "confirmed": 1}


# Release

def test_release_own_hold():
    seats, _ = make()
    seats.hold("a", 1)
    assert seats.release("a", 1) is True
    assert seats.state(1) == "free"
    assert seats.release("a", 1) is False
    assert seats.confirm("a", 1) is False
    assert seats.hold("b", 1) is True


def test_release_free_or_others_seat_refused():
    seats, clock = make()
    assert seats.release("a", 1) is False
    seats.hold("a", 1)
    assert seats.release("b", 1) is False
    assert seats.state(1) == "held"
    clock.t += 10
    assert seats.release("a", 1) is False
    assert seats.state(1) == "free"


def test_hold_after_release_gets_full_time():
    seats, clock = make()
    seats.hold("a", 1)
    clock.t += 7
    seats.release("a", 1)
    seats.hold("a", 1)
    clock.t += 9
    assert seats.state(1) == "held"
    clock.t += 1
    assert seats.state(1) == "free"


# Independence and users

def test_seats_and_expiries_are_independent():
    seats, clock = make()
    seats.hold("a", 1)
    clock.t += 5
    seats.hold("a", 2)
    clock.t += 5
    assert snapshot(seats, 3)[0] == ["free", "held", "free"]
    assert seats.confirm("a", 2) is True
    assert snapshot(seats, 3)[0] == ["free", "confirmed", "free"]


@pytest.mark.parametrize("user", ["", "A", "a "])
def test_users_compared_exactly(user):
    seats, _ = make()
    assert seats.hold(user, 1) is True
    assert seats.confirm("a", 1) is False
    assert seats.release("a", 1) is False
    assert seats.hold("a", 1) is False
    assert seats.confirm(user, 1) is True


def test_equal_but_distinct_string_objects_are_same_user():
    seats, _ = make()
    seats.hold("".join(["al", "ice"]), 1)
    assert seats.confirm("".join(["ali", "ce"]), 1) is True


def test_instances_do_not_share_state():
    first, _ = make()
    second, _ = make()
    first.hold("a", 1)
    first.hold("a", 2)
    first.confirm("a", 2)
    assert snapshot(second, 3)[0] == ["free"] * 3


# Randomised comparison against a reference model

@pytest.mark.parametrize("seed", range(300))
def test_random_operations_match_model(seed):
    rng = random.Random(seed)
    count = rng.randint(1, 4)
    hold_seconds = rng.randint(1, 5)
    seats, clock = make(count, hold_seconds, t=0)
    holds, confirmed = {}, set()

    for _ in range(150):
        clock.t += rng.choice([0, 0, 1, 1, 2, hold_seconds - 1, hold_seconds])
        user = rng.choice("abc")
        seat = rng.randint(1, count)
        live = seat in holds and clock.t < holds[seat][1]
        mine = live and holds[seat][0] == user
        op = rng.choice(["hold", "confirm", "release"])

        if op == "hold":
            expected = seat not in confirmed and (mine or not live)
            if expected and not live:
                holds[seat] = (user, clock.t + hold_seconds)
        else:
            expected = mine
            if mine:
                del holds[seat]
                if op == "confirm":
                    confirmed.add(seat)

        assert getattr(seats, op)(user, seat) is expected

        states = [
            "confirmed" if n in confirmed
            else "held" if n in holds and clock.t < holds[n][1]
            else "free"
            for n in range(1, count + 1)
        ]
        tally = {k: states.count(k) for k in ("free", "held", "confirmed")}
        assert snapshot(seats, count) == (states, tally)
