"""One property test for each numbered rule in spec.md."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from module import Seats

USERS = ["ann", "bob", "cat"]
STATES = ["free", "held", "confirmed"]

users = st.sampled_from(USERS)
counts_ = st.integers(1, 4)
holds = st.integers(1, 8)
starts = st.integers(-(10**12), 10**12)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@st.composite
def scenarios(draw, min_count=1):
    """A seat count, a hold length, a start time and a history of steps."""
    count = draw(st.integers(min_count, 4))
    hold = draw(holds)
    step = st.tuples(
        st.integers(0, hold + 1),  # seconds passing before the call
        st.sampled_from(["hold", "confirm", "release"]),
        users,
        st.integers(1, count),
    )
    return count, hold, draw(starts), draw(st.lists(step, max_size=30))


def play(seats, clock, steps):
    for wait, action, user, seat in steps:
        clock.now += wait
        getattr(seats, action)(user, seat)


def snapshot(seats, count):
    return [seats.state(s) for s in range(1, count + 1)], seats.counts()


class Model:
    """The spec, written out independently of the module."""

    def __init__(self, hold, clock):
        self.hold_seconds, self.clock = hold, clock
        self.holds = {}
        self.confirmed = set()

    def holder(self, seat):
        user, end = self.holds.get(seat, (None, 0))
        return user if user is not None and self.clock.now < end else None

    def apply(self, action, user, seat):
        if seat in self.confirmed:
            return False
        holder = self.holder(seat)
        if action == "hold":
            if holder is None:
                self.holds[seat] = (user, self.clock.now + self.hold_seconds)
                return True
            return holder == user
        if holder != user:
            return False
        del self.holds[seat]
        if action == "confirm":
            self.confirmed.add(seat)
        return True


@given(scenarios())
def test_rule_01_seat_is_exactly_one_of_three_states(scenario):
    count, hold, start, steps = scenario
    clock = Clock(start)
    seats = Seats(count, hold, clock)
    for step in [(0, "release", "ann", 1), *steps]:
        play(seats, clock, [step])
        for seat in range(1, count + 1):
            assert seats.state(seat) in STATES
        assert sum(seats.counts().values()) == count


@given(holds, starts, st.permutations(USERS), st.data())
def test_rule_02_held_seat_cannot_be_taken_before_expiry(hold, start, people, data):
    owner, other, _ = people
    clock = Clock(start)
    seats = Seats(1, hold, clock)
    assert seats.hold(owner, 1) is True
    for offset in sorted(data.draw(st.lists(st.integers(0, hold - 1), min_size=1))):
        clock.now = start + offset
        assert seats.hold(other, 1) is False
        assert seats.state(1) == "held"
    assert seats.confirm(owner, 1) is True


@given(st.integers(1, 10**9), starts, users, users)
def test_rule_03_hold_expires_exactly_on_time(hold, start, owner, other):
    clock = Clock(start)
    seats = Seats(1, hold, clock)
    assert seats.hold(owner, 1) is True
    clock.now = start + hold - 1
    assert seats.state(1) == "held"
    assert seats.counts() == {"free": 0, "held": 1, "confirmed": 0}
    clock.now = start + hold
    assert seats.state(1) == "free"
    assert seats.counts() == {"free": 1, "held": 0, "confirmed": 0}
    assert seats.hold(other, 1) is True


@given(holds, starts, users, users, st.integers(0, 20))
def test_rule_04_only_the_holder_confirms_and_only_in_time(
    hold, start, owner, claimant, wait
):
    clock = Clock(start)
    seats = Seats(1, hold, clock)
    seats.hold(owner, 1)
    clock.now += wait
    allowed = claimant == owner and wait < hold
    assert seats.confirm(claimant, 1) is allowed
    if allowed:
        assert seats.state(1) == "confirmed"
    else:
        assert seats.state(1) == ("held" if wait < hold else "free")


@given(scenarios(), users, st.data())
def test_rule_05_confirmed_seat_never_changes(scenario, owner, data):
    count, hold, start, steps = scenario
    seat = data.draw(st.integers(1, count))
    clock = Clock(start)
    seats = Seats(count, hold, clock)
    assert seats.hold(owner, seat) is True
    assert seats.confirm(owner, seat) is True
    for wait, action, user, target in steps:
        clock.now += wait
        getattr(seats, action)(user, target)
        for name in ["hold", "confirm", "release"]:
            assert getattr(seats, name)(user, seat) is False
        assert seats.state(seat) == "confirmed"


@settings(max_examples=300)
@given(scenarios(), users, st.integers(0, 10), st.data())
def test_rule_06_release_by_non_holder_changes_nothing(scenario, user, wait, data):
    count, hold, start, steps = scenario
    seat = data.draw(st.integers(1, count))
    clock = Clock(start)
    seats, twin = Seats(count, hold, clock), Seats(count, hold, clock)
    model = Model(hold, clock)
    for step in steps:
        clock.now += step[0]
        for target in (seats, twin):
            getattr(target, step[1])(step[2], step[3])
        model.apply(*step[1:])
    clock.now += wait
    if model.holder(seat) == user:
        user = "stranger"
    before = snapshot(seats, count)
    assert seats.release(user, seat) is False
    assert snapshot(seats, count) == before
    # Holder and deadline are unchanged too: compare with the untouched twin.
    later = data.draw(st.integers(0, hold))
    clock.now += later
    assert snapshot(seats, count) == snapshot(twin, count)
    for name in USERS:
        assert seats.confirm(name, seat) is twin.confirm(name, seat)


@given(holds, starts, users, st.data())
def test_rule_07_holding_again_returns_true_without_extending(hold, start, owner, data):
    clock = Clock(start)
    seats = Seats(1, hold, clock)
    assert seats.hold(owner, 1) is True
    for offset in sorted(data.draw(st.lists(st.integers(0, hold - 1), min_size=1))):
        clock.now = start + offset
        assert seats.hold(owner, 1) is True
    clock.now = start + hold - 1
    assert seats.state(1) == "held"
    clock.now = start + hold
    assert seats.state(1) == "free"


@settings(max_examples=300)
@given(scenarios(min_count=2), st.data())
def test_rule_08_seats_are_independent(scenario, data):
    count, hold, start, steps = scenario
    seat = data.draw(st.integers(1, count))
    clock = Clock(start)
    busy, alone = Seats(count, hold, clock), Seats(count, hold, clock)
    for wait, action, user, target in steps:
        clock.now += wait
        result = getattr(busy, action)(user, target)
        if target == seat:
            assert getattr(alone, action)(user, seat) is result
        assert busy.state(seat) == alone.state(seat)
        for other in range(1, count + 1):
            if other != seat:
                assert alone.state(other) == "free"
    clock.now += data.draw(st.integers(0, hold))
    for user in USERS:
        assert busy.confirm(user, seat) is alone.confirm(user, seat)


@given(
    scenarios(),
    users,
    st.integers(),
    st.booleans(),
)
def test_rule_09_seat_numbers_out_of_range_are_rejected(scenario, user, raw, below):
    count, hold, start, steps = scenario
    # Map any integer to one just outside, or far outside, the valid range.
    bad = -abs(raw) if below or raw <= 0 else count + raw
    clock = Clock(start)
    seats = Seats(count, hold, clock)
    play(seats, clock, steps)
    before = snapshot(seats, count)
    for call in (
        lambda: seats.hold(user, bad),
        lambda: seats.confirm(user, bad),
        lambda: seats.release(user, bad),
        lambda: seats.state(bad),
    ):
        with pytest.raises(ValueError):
            call()
    assert snapshot(seats, count) == before


@settings(max_examples=300)
@given(scenarios(), st.integers(0, 10))
def test_rule_10_counts_match_states(scenario, final_wait):
    count, hold, start, steps = scenario
    clock = Clock(start)
    seats = Seats(count, hold, clock)

    def check():
        states, totals = snapshot(seats, count)
        assert totals == {name: states.count(name) for name in STATES}
        assert sum(totals.values()) == count

    check()
    for step in steps:
        play(seats, clock, [step])
        check()
    clock.now += final_wait
    check()
