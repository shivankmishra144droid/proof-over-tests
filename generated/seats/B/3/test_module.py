"""One property test per numbered rule in spec.md."""

from copy import deepcopy

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from module import Seats

USERS = ["a", "b", "c"]
STATES = ["free", "held", "confirmed"]
MAX_SEATS = 4
MAX_HOLD = 6

users = st.sampled_from(USERS)
counts_ = st.integers(1, MAX_SEATS)
holds_ = st.integers(1, MAX_HOLD)
seat_picks = st.integers(0, MAX_SEATS - 1)  # reduced modulo count

actions = st.tuples(st.sampled_from(["hold", "confirm", "release"]), users, seat_picks)
advances = st.tuples(st.just("advance"), st.integers(0, MAX_HOLD + 2))
steps = st.one_of(actions, advances)
histories = st.lists(steps, max_size=30)


class Clock:
    def __init__(self, now=0):
        self.now = now

    def __call__(self):
        return self.now


def make(count, hold_seconds, start=0):
    clock = Clock(start)
    return Seats(count, hold_seconds, clock), clock


def apply(seats, clock, count, step):
    if step[0] == "advance":
        clock.now += step[1]
        return None
    name, user, pick = step
    return getattr(seats, name)(user, pick % count + 1)


def run(seats, clock, count, history):
    for step in history:
        apply(seats, clock, count, step)


def fingerprint(seats, count, hold_seconds, only=None):
    """Everything observable from here on: who may release, and states over time."""
    wanted = range(1, count + 1) if only is None else only
    releasable = [
        deepcopy(seats).release(user, seat) for seat in wanted for user in USERS
    ]
    probe = deepcopy(seats)
    timeline = []
    for _ in range(hold_seconds + 1):
        timeline.append([probe.state(seat) for seat in wanted])
        probe._clock.now += 1
    return releasable, timeline


def fresh_hold(seats, clock, hold_seconds, user, seat):
    """Have user take a new hold on seat now, letting any older hold expire first."""
    clock.now += hold_seconds
    assume(seats.state(seat) != "confirmed")
    assert seats.hold(user, seat) is True


@given(counts_, holds_, histories)
def test_rule_01_seat_is_always_exactly_one_state(count, hold_seconds, history):
    seats, clock = make(count, hold_seconds)
    for step in [("advance", 0)] + history:
        apply(seats, clock, count, step)
        for seat in range(1, count + 1):
            assert STATES.count(seats.state(seat)) == 1


@given(counts_, holds_, histories, seat_picks, st.permutations(USERS), st.data())
def test_rule_02_held_seat_cannot_be_held_by_another(
    count, hold_seconds, history, pick, people, data
):
    seats, clock = make(count, hold_seconds)
    run(seats, clock, count, history)
    seat = pick % count + 1
    owner, other = people[0], people[1]
    fresh_hold(seats, clock, hold_seconds, owner, seat)
    taken_at = clock.now
    offsets = data.draw(st.lists(st.integers(0, hold_seconds - 1), max_size=5))
    for offset in sorted(offsets) + [hold_seconds - 1]:
        clock.now = taken_at + offset
        assert seats.hold(other, seat) is False
        assert seats.state(seat) == "held"
        assert deepcopy(seats).release(owner, seat) is True
        assert deepcopy(seats).release(other, seat) is False
    clock.now = taken_at + hold_seconds
    assert seats.hold(other, seat) is True


@given(st.integers(0, 10**12), st.integers(1, 10**9), counts_, seat_picks, users)
def test_rule_03_hold_lasts_exactly_hold_seconds(
    start, hold_seconds, count, pick, user
):
    seats, clock = make(count, hold_seconds, start)
    seat = pick % count + 1
    assert seats.hold(user, seat) is True
    clock.now = start + hold_seconds - 1
    assert seats.state(seat) == "held"
    clock.now = start + hold_seconds
    assert seats.state(seat) == "free"


@given(
    counts_,
    holds_,
    histories,
    seat_picks,
    st.permutations(USERS),
    st.integers(0, 2 * MAX_HOLD),
)
def test_rule_04_only_holder_confirms_and_only_before_expiry(
    count, hold_seconds, history, pick, people, offset
):
    seats, clock = make(count, hold_seconds)
    run(seats, clock, count, history)
    seat = pick % count + 1
    owner, other = people[0], people[1]
    fresh_hold(seats, clock, hold_seconds, owner, seat)
    clock.now += offset
    before = fingerprint(seats, count, hold_seconds)
    assert seats.confirm(other, seat) is False
    assert fingerprint(seats, count, hold_seconds) == before
    live = offset < hold_seconds
    assert seats.confirm(owner, seat) is live
    assert seats.state(seat) == ("confirmed" if live else "free")


@given(counts_, holds_, histories, seat_picks, users, histories)
def test_rule_05_confirmed_seat_never_changes(
    count, hold_seconds, history, pick, owner, later
):
    seats, clock = make(count, hold_seconds)
    run(seats, clock, count, history)
    seat = pick % count + 1
    fresh_hold(seats, clock, hold_seconds, owner, seat)
    assert seats.confirm(owner, seat) is True
    for step in [("advance", 0)] + later + [("advance", hold_seconds)]:
        apply(seats, clock, count, step)
        assert seats.state(seat) == "confirmed"
        for user in USERS:
            assert seats.hold(user, seat) is False
            assert seats.confirm(user, seat) is False
            assert seats.release(user, seat) is False
            assert seats.state(seat) == "confirmed"


@given(counts_, holds_, histories, seat_picks, users)
def test_rule_06_releasing_a_seat_not_held_changes_nothing(
    count, hold_seconds, history, pick, user
):
    seats, clock = make(count, hold_seconds)
    # Model of who holds what, built from the spec rather than the module.
    holds = {}  # seat -> (holder, expires_at)
    confirmed = set()

    def holder(seat):
        entry = holds.get(seat)
        return entry[0] if entry and clock.now < entry[1] else None

    for step in history:
        apply(seats, clock, count, step)
        if step[0] == "advance":
            continue
        name, actor, seat = step[0], step[1], step[2] % count + 1
        if seat in confirmed:
            continue
        if name == "hold" and holder(seat) is None:
            holds[seat] = (actor, clock.now + hold_seconds)
        elif name == "confirm" and holder(seat) == actor:
            del holds[seat]
            confirmed.add(seat)
        elif name == "release" and holder(seat) == actor:
            del holds[seat]

    seat = pick % count + 1
    assume(holder(seat) != user)
    before = fingerprint(seats, count, hold_seconds)
    assert seats.release(user, seat) is False
    assert fingerprint(seats, count, hold_seconds) == before


@given(counts_, holds_, histories, seat_picks, users, st.data())
def test_rule_07_holding_again_does_not_extend(
    count, hold_seconds, history, pick, user, data
):
    seats, clock = make(count, hold_seconds)
    run(seats, clock, count, history)
    seat = pick % count + 1
    fresh_hold(seats, clock, hold_seconds, user, seat)
    taken_at = clock.now
    offsets = data.draw(st.lists(st.integers(0, hold_seconds - 1), max_size=5))
    for offset in sorted(offsets) + [hold_seconds - 1]:
        clock.now = taken_at + offset
        assert seats.hold(user, seat) is True
        assert seats.state(seat) == "held"
    clock.now = taken_at + hold_seconds
    assert seats.state(seat) == "free"


@given(st.integers(2, MAX_SEATS), holds_, histories, seat_picks)
def test_rule_08_seats_are_independent(count, hold_seconds, history, pick):
    target = pick % count + 1
    others = [seat for seat in range(1, count + 1) if seat != target]
    full, full_clock = make(count, hold_seconds)
    # Same history, but nothing is ever done to the target seat.
    without, without_clock = make(count, hold_seconds)
    for step in history:
        result = apply(full, full_clock, count, step)
        if step[0] == "advance" or step[2] % count + 1 != target:
            assert apply(without, without_clock, count, step) == result
        assert fingerprint(full, count, hold_seconds, others) == fingerprint(
            without, count, hold_seconds, others
        )


@given(
    counts_,
    holds_,
    histories,
    users,
    st.one_of(st.integers(max_value=0), st.integers(min_value=1)),
)
def test_rule_09_out_of_range_seat_is_rejected(
    count, hold_seconds, history, user, raw
):
    seats, clock = make(count, hold_seconds)
    run(seats, clock, count, history)
    bad = raw if raw <= 0 else count + raw
    before = fingerprint(seats, count, hold_seconds)
    for call in (
        lambda: seats.hold(user, bad),
        lambda: seats.confirm(user, bad),
        lambda: seats.release(user, bad),
        lambda: seats.state(bad),
    ):
        with pytest.raises(ValueError):
            call()
        assert fingerprint(seats, count, hold_seconds) == before


@given(counts_, holds_, histories)
def test_rule_10_counts_add_up_and_match_states(count, hold_seconds, history):
    seats, clock = make(count, hold_seconds)
    for step in [("advance", 0)] + history:
        apply(seats, clock, count, step)
        totals = seats.counts()
        states = [seats.state(seat) for seat in range(1, count + 1)]
        assert totals == {name: states.count(name) for name in STATES}
        assert sum(totals.values()) == count
