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


def counts(free, held, confirmed):
    return {"free": free, "held": held, "confirmed": confirmed}


def test_all_seats_start_free(seats):
    assert [seats.state(n) for n in (1, 2, 3)] == ["free"] * 3
    assert seats.counts() == counts(3, 0, 0)


@pytest.mark.parametrize("count, hold_seconds", [(0, 10), (-1, 10), (3, 0), (3, -1)])
def test_constructor_rejects_non_positive(count, hold_seconds, clock):
    with pytest.raises(ValueError):
        Seats(count, hold_seconds, clock)


def test_smallest_valid_configuration(clock):
    seats = Seats(1, 1, clock)
    assert seats.hold("a", 1) is True
    assert seats.state(1) == "held"
    clock.now += 1
    assert seats.state(1) == "free"


@pytest.mark.parametrize("seat", [0, -1, 4, 100])
@pytest.mark.parametrize("method", ["hold", "confirm", "release", "state"])
def test_out_of_range_seat_rejected_without_change(seats, method, seat):
    seats.hold("a", 1)
    args = (seat,) if method == "state" else ("a", seat)
    with pytest.raises(ValueError):
        getattr(seats, method)(*args)
    assert seats.counts() == counts(2, 1, 0)
    assert seats.state(1) == "held"


@pytest.mark.parametrize("seat", [1, 3])
def test_boundary_seats_work(seats, seat):
    assert seats.hold("a", seat) is True
    assert seats.confirm("a", seat) is True
    assert seats.state(seat) == "confirmed"


def test_hold_refused_to_others_until_expiry(seats, clock):
    assert seats.hold("a", 1) is True
    assert seats.hold("b", 1) is False
    clock.now += 9
    assert seats.hold("b", 1) is False
    assert seats.state(1) == "held"
    assert seats.counts() == counts(2, 1, 0)
    clock.now += 1
    assert seats.state(1) == "free"
    assert seats.counts() == counts(3, 0, 0)
    assert seats.hold("b", 1) is True
    assert seats.confirm("a", 1) is False
    assert seats.confirm("b", 1) is True


def test_rehold_does_not_extend(seats, clock):
    seats.hold("a", 1)
    clock.now += 9
    assert seats.hold("a", 1) is True
    clock.now += 1
    assert seats.state(1) == "free"


def test_refused_hold_does_not_change_holder_or_expiry(seats, clock):
    seats.hold("a", 1)
    clock.now += 5
    assert seats.hold("b", 1) is False
    assert seats.release("b", 1) is False
    assert seats.confirm("b", 1) is False
    clock.now += 4
    assert seats.state(1) == "held"
    clock.now += 1
    assert seats.state(1) == "free"


def test_hold_again_after_expiry_gets_full_time(seats, clock):
    seats.hold("a", 1)
    clock.now += 25
    assert seats.hold("a", 1) is True
    clock.now += 9
    assert seats.state(1) == "held"
    clock.now += 1
    assert seats.state(1) == "free"


def test_confirm_at_last_second(seats, clock):
    seats.hold("a", 1)
    clock.now += 9
    assert seats.confirm("a", 1) is True
    assert seats.state(1) == "confirmed"


def test_confirm_at_expiry_refused(seats, clock):
    seats.hold("a", 1)
    clock.now += 10
    assert seats.confirm("a", 1) is False
    assert seats.state(1) == "free"
    assert seats.counts() == counts(3, 0, 0)


def test_confirm_and_release_need_a_hold(seats):
    assert seats.confirm("a", 1) is False
    assert seats.release("a", 1) is False
    assert seats.counts() == counts(3, 0, 0)


def test_release(seats, clock):
    seats.hold("a", 1)
    clock.now += 9
    assert seats.release("a", 1) is True
    assert seats.state(1) == "free"
    assert seats.release("a", 1) is False
    assert seats.hold("b", 1) is True
    clock.now += 9
    assert seats.state(1) == "held"


def test_release_after_expiry_refused(seats, clock):
    seats.hold("a", 1)
    clock.now += 10
    assert seats.release("a", 1) is False
    assert seats.state(1) == "free"


def test_confirmed_seat_never_changes(seats, clock):
    seats.hold("a", 1)
    seats.confirm("a", 1)
    for later in (0, 9, 10, 10_000):
        clock.now += later
        for user in ("a", "b"):
            assert seats.hold(user, 1) is False
            assert seats.confirm(user, 1) is False
            assert seats.release(user, 1) is False
        assert seats.state(1) == "confirmed"
        assert seats.counts() == counts(2, 0, 1)


def test_seats_are_independent(seats, clock):
    seats.hold("a", 1)
    clock.now += 5
    seats.hold("a", 2)
    seats.hold("b", 3)
    seats.confirm("b", 3)
    assert seats.counts() == counts(0, 2, 1)
    clock.now += 5
    assert [seats.state(n) for n in (1, 2, 3)] == ["free", "held", "confirmed"]
    assert seats.counts() == counts(1, 1, 1)
    assert seats.release("a", 2) is True
    assert seats.state(3) == "confirmed"
    assert seats.counts() == counts(2, 0, 1)


def test_clock_starting_at_zero():
    clock = Clock(0)
    seats = Seats(1, 5, clock)
    assert seats.hold("a", 1) is True
    clock.now = 4
    assert seats.state(1) == "held"
    clock.now = 5
    assert seats.state(1) == "free"


def test_returned_counts_are_not_live_state(seats):
    seats.counts()["free"] = 99
    assert seats.counts() == counts(3, 0, 0)


@pytest.mark.parametrize("seed", range(300))
def test_random_operations_match_model(seed):
    rng = random.Random(seed)
    count, hold_seconds = rng.randint(1, 4), rng.randint(1, 5)
    clock = Clock(rng.randint(0, 3))
    seats = Seats(count, hold_seconds, clock)
    holds = {}  # seat -> (user, time the hold was made)
    confirmed = set()

    def holder(seat):
        if seat in holds and clock.now < holds[seat][1] + hold_seconds:
            return holds[seat][0]
        return None

    def state(seat):
        if seat in confirmed:
            return "confirmed"
        return "held" if holder(seat) else "free"

    for _ in range(200):
        clock.now += rng.choice([0, 0, 0, 1, 1, 2, hold_seconds])
        op = rng.choice(["hold", "confirm", "release"])
        user = rng.choice("abc")
        seat = rng.randint(1, count)
        current = holder(seat)
        if op == "hold":
            expected = seat not in confirmed and current in (None, user)
            if expected and current is None:
                holds[seat] = (user, clock.now)
        else:
            expected = current == user
            if expected:
                del holds[seat]
                if op == "confirm":
                    confirmed.add(seat)
        assert getattr(seats, op)(user, seat) is expected
        states = [state(n) for n in range(1, count + 1)]
        assert [seats.state(n) for n in range(1, count + 1)] == states
        assert seats.counts() == {
            k: states.count(k) for k in ("free", "held", "confirmed")
        }
