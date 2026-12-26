"""One Hypothesis property test for each numbered rule in spec.md."""

import copy
from collections import Counter

import pytest
from hypothesis import given
from hypothesis import strategies as st

from module import Seats

STATES = ("free", "held", "confirmed")
USERS = ("ann", "bob", "")
ACTIONS = ("hold", "confirm", "release")


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


counts_ = st.integers(1, 4)
durations = st.integers(1, 8)
starts = st.integers(-1000, 10**9)
users = st.sampled_from(USERS)
two_users = st.permutations(USERS).map(lambda p: (p[0], p[1]))
# Each step: (seconds to advance first, action, user, seat picker)
steps = st.lists(
    st.tuples(
        st.integers(0, 9),
        st.sampled_from(ACTIONS),
        users,
        st.integers(0, 3),
    ),
    max_size=20,
)


def make(count, hold_seconds, start):
    clock = Clock(start)
    return Seats(count, hold_seconds, clock), clock


def apply(seats, clock, count, step):
    """Run one step and return (seat, result)."""
    delta, action, user, pick = step
    seat = pick % count + 1
    clock.now += delta
    return seat, getattr(seats, action)(user, seat)


def run(seats, clock, count, history):
    for step in history:
        apply(seats, clock, count, step)


def fingerprint(seats, count, hold_seconds):
    """Everything observable now and until every current hold has expired.

    Probes work on deep copies, so the object itself is not touched. A release
    probe reveals who holds each seat.
    """
    result = []
    for later in range(hold_seconds + 1):
        probe = copy.deepcopy(seats)
        probe._clock.now += later
        result.append(tuple(probe.state(s) for s in range(1, count + 1)))
        result.append(tuple(sorted(probe.counts().items())))
        for seat in range(1, count + 1):
            for user in USERS:
                clone = copy.deepcopy(probe)
                result.append(clone.release(user, seat))
    return result


@given(counts_, durations, starts, steps)
def test_rule_01_seat_is_exactly_one_state(count, hold_seconds, start, history):
    seats, clock = make(count, hold_seconds, start)
    for step in [None, *history]:
        if step is not None:
            apply(seats, clock, count, step)
        for seat in range(1, count + 1):
            state = seats.state(seat)
            assert state in STATES
            assert seats.state(seat) == state


@given(counts_, durations, starts, steps, two_users, st.data())
def test_rule_02_held_seat_cannot_be_taken_before_expiry(
    count, hold_seconds, start, history, pair, data
):
    owner, other = pair
    seats, clock = make(count, hold_seconds, start)
    run(seats, clock, count, history)
    clock.now += hold_seconds  # every earlier hold has expired
    seat = data.draw(st.integers(1, count))
    confirmed = seats.state(seat) == "confirmed"
    if confirmed:
        seats, clock = make(count, hold_seconds, start)
    assert seats.hold(owner, seat) is True
    taken_at = clock.now
    offsets = data.draw(st.lists(st.integers(0, hold_seconds - 1), max_size=6))
    for offset in sorted(offsets):
        clock.now = taken_at + offset
        assert seats.hold(other, seat) is False
        assert seats.state(seat) == "held"
    clock.now = taken_at + hold_seconds
    assert seats.hold(other, seat) is True


@given(counts_, st.integers(1, 10**6), starts, users, users, st.data())
def test_rule_03_hold_expires_exactly_on_time(
    count, hold_seconds, start, user, other, data
):
    seats, clock = make(count, hold_seconds, start)
    seat = data.draw(st.integers(1, count))
    assert seats.hold(user, seat) is True
    clock.now = start + hold_seconds - 1
    assert seats.state(seat) == "held"
    assert seats.counts() == {"free": count - 1, "held": 1, "confirmed": 0}
    clock.now = start + hold_seconds
    assert seats.state(seat) == "free"
    assert seats.counts() == {"free": count, "held": 0, "confirmed": 0}
    assert seats.hold(other, seat) is True


@given(counts_, durations, starts, two_users, st.data())
def test_rule_04_only_holder_confirms_and_only_before_expiry(
    count, hold_seconds, start, pair, data
):
    owner, other = pair
    seats, clock = make(count, hold_seconds, start)
    seat = data.draw(st.integers(1, count))
    assert seats.confirm(owner, seat) is False  # nobody holds it yet
    assert seats.state(seat) == "free"
    assert seats.hold(owner, seat) is True
    clock.now += data.draw(st.integers(0, 2 * hold_seconds))
    live = clock.now < start + hold_seconds
    assert seats.confirm(other, seat) is False
    assert seats.state(seat) == ("held" if live else "free")
    assert seats.confirm(owner, seat) is live
    assert seats.state(seat) == ("confirmed" if live else "free")


@given(counts_, durations, starts, steps, users, steps, st.data())
def test_rule_05_confirmed_seat_never_changes(
    count, hold_seconds, start, history, owner, later_history, data
):
    seats, clock = make(count, hold_seconds, start)
    run(seats, clock, count, history)
    clock.now += hold_seconds
    seat = data.draw(st.integers(1, count))
    if seats.state(seat) != "confirmed":
        assert seats.hold(owner, seat) is True
        assert seats.confirm(owner, seat) is True
    for step in later_history:
        apply(seats, clock, count, step)
        assert seats.state(seat) == "confirmed"
        for user in USERS:
            assert seats.hold(user, seat) is False
            assert seats.confirm(user, seat) is False
            assert seats.release(user, seat) is False
        assert seats.state(seat) == "confirmed"


@given(counts_, durations, starts, steps, users, st.integers(0, 9), st.data())
def test_rule_06_releasing_unheld_seat_changes_nothing(
    count, hold_seconds, start, history, user, delta, data
):
    seats, clock = make(count, hold_seconds, start)
    run(seats, clock, count, history)
    clock.now += delta
    seat = data.draw(st.integers(1, count))
    holds_it = copy.deepcopy(seats).confirm(user, seat)
    before = fingerprint(seats, count, hold_seconds)
    assert seats.release(user, seat) is holds_it
    if not holds_it:
        assert fingerprint(seats, count, hold_seconds) == before
    else:
        assert seats.state(seat) == "free"
        assert seats.release(user, seat) is False


@given(counts_, durations, starts, users, st.data())
def test_rule_07_rehold_does_not_extend(count, hold_seconds, start, user, data):
    seats, clock = make(count, hold_seconds, start)
    seat = data.draw(st.integers(1, count))
    assert seats.hold(user, seat) is True
    offsets = data.draw(
        st.lists(st.integers(0, hold_seconds - 1), min_size=1, max_size=6)
    )
    for offset in sorted(offsets):
        clock.now = start + offset
        assert seats.hold(user, seat) is True
        assert seats.state(seat) == "held"
    clock.now = start + hold_seconds
    assert seats.state(seat) == "free"


@given(counts_, durations, starts, steps, st.data())
def test_rule_08_seats_are_independent(count, hold_seconds, start, history, data):
    seat = data.draw(st.integers(1, count))
    full, full_clock = make(count, hold_seconds, start)
    alone, alone_clock = make(count, hold_seconds, start)
    for step in history:
        delta = step[0]
        target = step[3] % count + 1
        if target == seat:
            expected = apply(alone, alone_clock, count, step)
            assert apply(full, full_clock, count, step) == expected
        else:
            alone_clock.now += delta
            apply(full, full_clock, count, step)
        assert full.state(seat) == alone.state(seat)
    for _ in range(hold_seconds + 1):
        assert full.state(seat) == alone.state(seat)
        full_clock.now += 1
        alone_clock.now += 1


@given(
    counts_,
    durations,
    starts,
    steps,
    users,
    st.one_of(st.integers(max_value=0), st.integers(min_value=1)),
)
def test_rule_09_out_of_range_seats_are_rejected(
    count, hold_seconds, start, history, user, number
):
    seats, clock = make(count, hold_seconds, start)
    run(seats, clock, count, history)
    # Map positive draws above count so the number is always out of range.
    bad = number if number <= 0 else count + number
    before = fingerprint(seats, count, hold_seconds)
    for action in ACTIONS:
        with pytest.raises(ValueError):
            getattr(seats, action)(user, bad)
    with pytest.raises(ValueError):
        seats.state(bad)
    assert fingerprint(seats, count, hold_seconds) == before


@given(counts_, durations, starts, steps, st.lists(st.integers(0, 9), max_size=4))
def test_rule_10_counts_match_states(count, hold_seconds, start, history, waits):
    seats, clock = make(count, hold_seconds, start)

    def check():
        result = seats.counts()
        seen = Counter(seats.state(s) for s in range(1, count + 1))
        assert result == {name: seen[name] for name in STATES}
        assert sum(result.values()) == count

    check()
    for step in history:
        apply(seats, clock, count, step)
        check()
    for wait in waits:
        clock.now += wait
        check()
