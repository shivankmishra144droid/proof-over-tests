"""One property test per numbered rule in spec.md."""

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from module import Seats

USERS = ["ann", "bob", "cat"]
STATES = ["free", "held", "confirmed"]

users = st.sampled_from(USERS)
counts_ = st.integers(1, 4)
durations = st.integers(1, 5)
starts = st.integers(-(10**9), 10**9)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@st.composite
def worlds(draw, min_count=1):
    """(count, hold_seconds, start, history); history only uses valid seats."""
    count = draw(st.integers(min_count, 4))
    hold_seconds = draw(durations)
    start = draw(starts)
    history = draw(histories(count, hold_seconds))
    return count, hold_seconds, start, history


def histories(count, hold_seconds, max_size=30):
    action = st.tuples(
        st.sampled_from(["hold", "confirm", "release"]),
        users,
        st.integers(1, count),
    )
    advance = st.tuples(st.just("advance"), st.integers(0, hold_seconds + 1))
    return st.lists(st.one_of(action, advance), max_size=max_size)


def apply(seats, clock, step):
    if step[0] == "advance":
        clock.now += step[1]
        return None
    name, user, seat = step
    return getattr(seats, name)(user, seat)


def build(count, hold_seconds, start, history=()):
    clock = Clock(start)
    seats = Seats(count, hold_seconds, clock)
    for step in history:
        apply(seats, clock, step)
    return seats, clock


def fingerprint(seats, clock, numbers, hold_seconds):
    """Everything observable about these seats, now and until all holds expire.

    Destructive to the clock, so only use it on an instance about to be dropped.
    Asking hold() on a held seat reveals the holder without changing anything.
    """
    owners = [
        [seats.hold(u, n) for u in USERS] if seats.state(n) == "held" else None
        for n in numbers
    ]
    timeline = []
    for _ in range(hold_seconds + 2):
        timeline.append([seats.state(n) for n in numbers])
        clock.now += 1
    return owners, timeline


class Model:
    """Who holds what, worked out from the spec alone."""

    def __init__(self, hold_seconds, start):
        self.hold_seconds = hold_seconds
        self.now = start
        self.holds = {}
        self.confirmed = set()

    def holder(self, seat):
        user, expires = self.holds.get(seat, (None, self.now))
        return user if self.now < expires else None

    def apply(self, step):
        if step[0] == "advance":
            self.now += step[1]
            return
        name, user, seat = step
        if seat in self.confirmed:
            return
        if name == "hold":
            if self.holder(seat) is None:
                self.holds[seat] = (user, self.now + self.hold_seconds)
        elif self.holder(seat) == user:
            del self.holds[seat]
            if name == "confirm":
                self.confirmed.add(seat)


def free_up(seats, clock, hold_seconds, seat):
    """Let every hold lapse, then require that the seat is not confirmed."""
    clock.now += hold_seconds
    assume(seats.state(seat) != "confirmed")


@given(worlds())
def test_rule_01_seat_is_exactly_one_of_three_states(world):
    count, hold_seconds, start, history = world
    seats, clock = build(count, hold_seconds, start)
    for i, step in enumerate(history):
        apply(seats, clock, step)
        for seat in range(1, count + 1):
            state = seats.state(seat)
            assert state in STATES
            # The seat must also behave as that one state and no other.
            probe, _ = build(count, hold_seconds, start, history[: i + 1])
            stranger_got_it = probe.hold("stranger", seat)
            assert stranger_got_it == (state == "free")
            assert probe.state(seat) == ("held" if state == "free" else state)


@given(worlds(), users, users, st.data())
def test_rule_02_held_seat_cannot_be_taken(world, holder, other, data):
    assume(holder != other)
    count, hold_seconds, start, history = world
    seat = data.draw(st.integers(1, count))
    seats, clock = build(count, hold_seconds, start, history)
    free_up(seats, clock, hold_seconds, seat)
    assert seats.hold(holder, seat) is True
    end = clock.now + hold_seconds

    attempts = data.draw(
        st.lists(
            st.tuples(
                st.sampled_from(["hold", "confirm", "release"]),
                st.integers(0, hold_seconds - 1),
            ),
            max_size=8,
        )
    )
    for name, left in sorted(attempts, key=lambda a: -a[1]):
        clock.now = max(clock.now, end - 1 - left)
        assert getattr(seats, name)(other, seat) is False
        assert seats.state(seat) == "held"
    assert seats.hold(other, seat) is False
    assert seats.hold(holder, seat) is True


@given(worlds(), users, users, st.integers(1, 10**9), st.data())
def test_rule_03_hold_expires_exactly_on_time(world, holder, other, long_hold, data):
    assume(holder != other)
    count, short_hold, start, history = world
    hold_seconds = data.draw(st.sampled_from([short_hold, long_hold]))
    seat = data.draw(st.integers(1, count))
    seats, clock = build(count, hold_seconds, start, history)
    free_up(seats, clock, hold_seconds, seat)
    t = clock.now
    assert seats.hold(holder, seat) is True

    clock.now = t + hold_seconds - 1
    assert seats.state(seat) == "held"
    assert seats.hold(other, seat) is False

    clock.now = t + hold_seconds
    assert seats.state(seat) == "free"
    assert seats.hold(other, seat) is True


@given(worlds(), users, users, st.data())
def test_rule_04_only_holder_confirms_before_expiry(world, holder, confirmer, data):
    count, hold_seconds, start, history = world
    seat = data.draw(st.integers(1, count))
    seats, clock = build(count, hold_seconds, start, history)
    free_up(seats, clock, hold_seconds, seat)
    assert seats.confirm(confirmer, seat) is False  # nobody holds it
    assert seats.hold(holder, seat) is True
    elapsed = data.draw(st.integers(0, 2 * hold_seconds))
    clock.now += elapsed

    in_time = elapsed < hold_seconds
    allowed = in_time and confirmer == holder
    assert seats.confirm(confirmer, seat) is allowed
    expected = "confirmed" if allowed else "held" if in_time else "free"
    assert seats.state(seat) == expected


@given(worlds(), users, st.data())
def test_rule_05_confirmed_seat_never_changes(world, owner, data):
    count, hold_seconds, start, history = world
    seat = data.draw(st.integers(1, count))
    seats, clock = build(count, hold_seconds, start, history)
    free_up(seats, clock, hold_seconds, seat)
    assert seats.hold(owner, seat) is True
    assert seats.confirm(owner, seat) is True

    for step in data.draw(histories(count, hold_seconds)):
        result = apply(seats, clock, step)
        if step[0] != "advance" and step[2] == seat:
            assert result is False
        assert seats.state(seat) == "confirmed"
    clock.now += data.draw(st.integers(0, 10**12))
    for user in USERS:
        assert seats.hold(user, seat) is False
        assert seats.confirm(user, seat) is False
        assert seats.release(user, seat) is False
    assert seats.state(seat) == "confirmed"


@given(worlds(), users, st.data())
def test_rule_06_release_without_holding_does_nothing(world, user, data):
    count, hold_seconds, start, history = world
    seat = data.draw(st.integers(1, count))
    model = Model(hold_seconds, start)
    for step in history:
        model.apply(step)
    assume(model.holder(seat) != user)
    numbers = range(1, count + 1)

    seats, clock = build(count, hold_seconds, start, history)
    untouched, untouched_clock = build(count, hold_seconds, start, history)
    assert seats.release(user, seat) is False
    assert seats.counts() == untouched.counts()
    assert fingerprint(seats, clock, numbers, hold_seconds) == fingerprint(
        untouched, untouched_clock, numbers, hold_seconds
    )


@given(worlds(), users, users, st.data())
def test_rule_07_rehold_returns_true_without_extending(world, holder, other, data):
    assume(holder != other)
    count, hold_seconds, start, history = world
    seat = data.draw(st.integers(1, count))
    seats, clock = build(count, hold_seconds, start, history)
    free_up(seats, clock, hold_seconds, seat)
    t = clock.now
    assert seats.hold(holder, seat) is True

    offsets = data.draw(st.lists(st.integers(0, hold_seconds - 1), min_size=1))
    for offset in sorted(offsets):
        clock.now = t + offset
        assert seats.hold(holder, seat) is True
    clock.now = t + hold_seconds - 1
    assert seats.state(seat) == "held"
    clock.now = t + hold_seconds
    assert seats.state(seat) == "free"
    assert seats.hold(other, seat) is True


@given(worlds(min_count=2), st.data())
def test_rule_08_seats_are_independent(world, data):
    count, hold_seconds, start, history = world
    target = data.draw(st.integers(1, count))
    others = [n for n in range(1, count + 1) if n != target]
    full, full_clock = build(count, hold_seconds, start)
    without, without_clock = build(count, hold_seconds, start)
    for step in history:
        if step[0] != "advance" and step[2] == target:
            apply(full, full_clock, step)
        else:
            assert apply(full, full_clock, step) == apply(without, without_clock, step)
        assert [full.state(n) for n in others] == [without.state(n) for n in others]
    assert fingerprint(full, full_clock, others, hold_seconds) == fingerprint(
        without, without_clock, others, hold_seconds
    )


@given(worlds(), users, st.data())
def test_rule_09_out_of_range_seat_is_rejected(world, user, data):
    count, hold_seconds, start, history = world
    bad = data.draw(
        st.one_of(
            st.sampled_from([0, -1, count + 1]),
            st.integers(max_value=0),
            st.integers(min_value=count + 1),
        )
    )
    numbers = range(1, count + 1)
    seats, clock = build(count, hold_seconds, start, history)
    untouched, untouched_clock = build(count, hold_seconds, start, history)

    for name in ["hold", "confirm", "release"]:
        with pytest.raises(ValueError):
            getattr(seats, name)(user, bad)
    with pytest.raises(ValueError):
        seats.state(bad)
    assert seats.counts() == untouched.counts()
    assert fingerprint(seats, clock, numbers, hold_seconds) == fingerprint(
        untouched, untouched_clock, numbers, hold_seconds
    )


@settings(max_examples=200)
@given(worlds())
def test_rule_10_counts_add_up_and_match_states(world):
    count, hold_seconds, start, history = world
    seats, clock = build(count, hold_seconds, start)
    for step in [("advance", 0), *history, ("advance", hold_seconds)]:
        apply(seats, clock, step)
        tally = seats.counts()
        states = [seats.state(n) for n in range(1, count + 1)]
        assert tally == {name: states.count(name) for name in STATES}
        assert sum(tally.values()) == count
