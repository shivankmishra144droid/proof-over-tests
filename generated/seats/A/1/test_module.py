import random

import pytest

from module import Seats


class Clock:
    def __init__(self, now=1000):
        self.now = now

    def __call__(self):
        return self.now


def make(count=3, hold=10, now=1000):
    clock = Clock(now)
    return Seats(count, hold, clock), clock


def snapshot(s, count=3):
    return [s.state(n) for n in range(1, count + 1)], s.counts()


@pytest.mark.parametrize("count, hold", [(0, 10), (-1, 10), (3, 0), (3, -5), (0, 0)])
def test_constructor_rejects_non_positive(count, hold):
    with pytest.raises(ValueError):
        Seats(count, hold, Clock())


def test_smallest_valid_configuration():
    s, clock = make(count=1, hold=1)
    assert s.hold("a", 1) is True
    assert s.state(1) == "held"
    clock.now += 1
    assert s.state(1) == "free"


def test_new_seats_are_free():
    s, _ = make()
    assert snapshot(s) == (["free"] * 3, {"free": 3, "held": 0, "confirmed": 0})


def test_hold_and_hold_by_other():
    s, _ = make()
    assert s.hold("a", 1) is True
    assert s.hold("b", 1) is False
    assert s.state(1) == "held"
    assert s.confirm("b", 1) is False
    assert s.release("b", 1) is False
    assert s.confirm("a", 1) is True


@pytest.mark.parametrize("start", [0, 1000, -50])
def test_expiry_boundary(start):
    s, clock = make(now=start)
    s.hold("a", 1)
    clock.now = start + 9
    assert s.state(1) == "held"
    assert s.counts() == {"free": 2, "held": 1, "confirmed": 0}
    assert s.hold("b", 1) is False
    clock.now = start + 10
    assert s.state(1) == "free"
    assert s.counts() == {"free": 3, "held": 0, "confirmed": 0}
    assert s.hold("b", 1) is True
    assert s.confirm("a", 1) is False
    assert s.release("a", 1) is False
    assert s.confirm("b", 1) is True


@pytest.mark.parametrize("action", ["confirm", "release"])
def test_owner_can_act_at_last_second(action):
    s, clock = make()
    s.hold("a", 1)
    clock.now += 9
    assert getattr(s, action)("a", 1) is True


@pytest.mark.parametrize("action", ["confirm", "release"])
def test_owner_cannot_act_once_expired(action):
    s, clock = make()
    s.hold("a", 1)
    clock.now += 10
    assert getattr(s, action)("a", 1) is False
    assert s.state(1) == "free"


def test_rehold_does_not_extend():
    s, clock = make()
    s.hold("a", 1)
    clock.now += 9
    assert s.hold("a", 1) is True
    clock.now += 1
    assert s.state(1) == "free"


def test_hold_again_after_expiry_starts_new_window():
    s, clock = make()
    s.hold("a", 1)
    clock.now += 25
    assert s.hold("a", 1) is True
    clock.now += 9
    assert s.state(1) == "held"
    clock.now += 1
    assert s.state(1) == "free"


def test_refused_hold_does_not_change_expiry_or_owner():
    s, clock = make()
    s.hold("a", 1)
    clock.now += 5
    assert s.hold("b", 1) is False
    assert s.release("b", 1) is False
    assert s.confirm("b", 1) is False
    clock.now += 4
    assert s.state(1) == "held"
    clock.now += 1
    assert s.state(1) == "free"


def test_release_frees_and_next_hold_gets_full_window():
    s, clock = make()
    s.hold("a", 1)
    clock.now += 5
    assert s.release("a", 1) is True
    assert s.state(1) == "free"
    assert s.release("a", 1) is False
    assert s.confirm("a", 1) is False
    assert s.hold("b", 1) is True
    clock.now += 9
    assert s.state(1) == "held"
    clock.now += 1
    assert s.state(1) == "free"


@pytest.mark.parametrize("action", ["confirm", "release"])
def test_actions_on_free_seat_refused(action):
    s, _ = make()
    assert getattr(s, action)("a", 1) is False
    assert snapshot(s) == (["free"] * 3, {"free": 3, "held": 0, "confirmed": 0})


def test_confirmed_is_final():
    s, clock = make()
    s.hold("a", 1)
    assert s.confirm("a", 1) is True
    for _ in range(2):
        for user in ("a", "b"):
            assert s.hold(user, 1) is False
            assert s.confirm(user, 1) is False
            assert s.release(user, 1) is False
        assert s.state(1) == "confirmed"
        assert s.counts() == {"free": 2, "held": 0, "confirmed": 1}
        clock.now += 1000


def test_seats_are_independent():
    s, clock = make()
    s.hold("a", 1)
    clock.now += 5
    s.hold("a", 2)
    s.hold("b", 3)
    assert s.confirm("b", 3) is True
    clock.now += 5
    assert snapshot(s) == (
        ["free", "held", "confirmed"],
        {"free": 1, "held": 1, "confirmed": 1},
    )
    assert s.release("a", 2) is True
    assert snapshot(s)[0] == ["free", "free", "confirmed"]


@pytest.mark.parametrize("seat", [0, -1, 4, 100])
@pytest.mark.parametrize("call", ["hold", "confirm", "release", "state"])
def test_bad_seat_rejected_and_changes_nothing(seat, call):
    s, _ = make()
    s.hold("a", 1)
    s.hold("a", 3)
    s.confirm("a", 3)
    before = snapshot(s)
    with pytest.raises(ValueError):
        if call == "state":
            s.state(seat)
        else:
            getattr(s, call)("a", seat)
    assert snapshot(s) == before


def test_first_and_last_seat_accepted():
    s, _ = make()
    assert s.hold("a", 1) is True
    assert s.hold("a", 3) is True


def test_counts_returns_fresh_dict():
    s, _ = make()
    s.counts()["free"] = 99
    assert s.counts() == {"free": 3, "held": 0, "confirmed": 0}


@pytest.mark.parametrize("seed", range(200))
def test_random_operations_match_model(seed):
    rng = random.Random(seed)
    count, hold = rng.randint(1, 4), rng.randint(1, 5)
    s, clock = make(count, hold)
    holds, confirmed = {}, set()  # seat -> (user, hold start)

    def holder(seat):
        entry = holds.get(seat)
        if entry and clock.now - entry[1] < hold:
            return entry[0]
        return None

    for _ in range(200):
        clock.now += rng.choice([0, 0, 1, 1, 2, hold - 1, hold])
        action = rng.choice(["hold", "confirm", "release"])
        user, seat = rng.choice("abc"), rng.randint(1, count)
        current = holder(seat)
        if action == "hold":
            expected = seat not in confirmed and current in (None, user)
            if expected and current is None:
                holds[seat] = (user, clock.now)
        else:
            expected = current == user
            if expected:
                del holds[seat]
                if action == "confirm":
                    confirmed.add(seat)
        assert getattr(s, action)(user, seat) is expected

        states = [
            "confirmed" if n in confirmed else "held" if holder(n) else "free"
            for n in range(1, count + 1)
        ]
        assert snapshot(s, count) == (
            states,
            {k: states.count(k) for k in ("free", "held", "confirmed")},
        )
