"""One Hypothesis property test per numbered rule in spec.md."""

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from module import Seats

STATES = ("free", "held", "confirmed")
USERS = ("ann", "bob", "cat")
MAX_COUNT = 4
MAX_HOLD = 8

users = st.sampled_from(USERS)
counts_ = st.integers(1, MAX_COUNT)
hold_lengths = st.integers(1, MAX_HOLD)
starts = st.integers(-1000, 1000)
waits = st.integers(0, MAX_HOLD + 2)


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@st.composite
def scenarios(draw):
    """(count, hold_seconds, start, ops); each op is (wait, kind, user, seat)."""
    count = draw(counts_)
    op = st.tuples(
        waits,
        st.sampled_from(("hold", "hold", "confirm", "release")),
        users,
        st.integers(1, count),
    )
    return count, draw(hold_lengths), draw(starts), draw(st.lists(op, max_size=30))


def build(count, hold_seconds, start):
    clock = Clock(start)
    return Seats(count, hold_seconds, clock), clock


def play(seats, clock, ops):
    for wait, kind, user, seat in ops:
        clock.now += wait
        getattr(seats, kind)(user, seat)


def states(seats, count):
    return [seats.state(s) for s in range(1, count + 1)]


def future(seats, clock, count, hold_seconds):
    """Everything observable from now until every hold has expired.

    Includes who holds each held seat, found by asking who may re-hold it.
    Holding a free seat would change it, so only held seats are probed.
    """
    now = clock.now
    seen = []
    for later in range(hold_seconds + 1):
        clock.now = now + later
        row = []
        for s in range(1, count + 1):
            state = seats.state(s)
            owners = [u for u in USERS if seats.hold(u, s)] if state == "held" else []
            row.append((state, owners))
        seen.append((row, seats.counts()))
    clock.now = now
    return seen


@given(scenarios())
def test_rule_01_seat_is_exactly_one_state(scenario):
    count, hold_seconds, start, ops = scenario
    seats, clock = build(count, hold_seconds, start)
    for op in [None, *ops]:
        if op:
            play(seats, clock, [op])
        for state in states(seats, count):
            assert state in STATES
        tally = seats.counts()
        assert sum(tally.values()) == count
        assert all(n >= 0 for n in tally.values())


@given(scenarios(), st.data())
def test_rule_02_held_seat_not_takeable_until_expiry(scenario, data):
    count, hold_seconds, start, ops = scenario
    seats, clock = build(count, hold_seconds, start)
    play(seats, clock, ops)
    clock.now += hold_seconds  # let every old hold lapse
    seat = data.draw(st.integers(1, count))
    assume(seats.state(seat) == "free")
    owner, other = data.draw(st.permutations(USERS))[:2]
    assert seats.hold(owner, seat) is True
    made = clock.now

    clock.now = made + data.draw(st.integers(0, hold_seconds - 1))
    assert seats.hold(other, seat) is False
    assert seats.state(seat) == "held"
    assert seats.hold(owner, seat) is True

    clock.now = made + hold_seconds + data.draw(waits)
    assert seats.hold(other, seat) is True
    assert seats.hold(owner, seat) is False


@given(scenarios(), st.data())
def test_rule_03_expiry_boundary(scenario, data):
    count, hold_seconds, start, ops = scenario
    seats, clock = build(count, hold_seconds, start)
    play(seats, clock, ops)
    clock.now += data.draw(waits)
    seat = data.draw(st.integers(1, count))
    assume(seats.state(seat) == "free")
    assert seats.hold(data.draw(users), seat) is True
    made = clock.now

    clock.now = made + hold_seconds - 1
    assert seats.state(seat) == "held"
    clock.now = made + hold_seconds
    assert seats.state(seat) == "free"


@given(counts_, hold_lengths, starts, st.permutations(USERS), waits, st.data())
def test_rule_04_only_holder_confirms_before_expiry(
    count, hold_seconds, start, people, wait, data
):
    seats, clock = build(count, hold_seconds, start)
    seat = data.draw(st.integers(1, count))
    owner, other = people[:2]
    assert seats.confirm(owner, seat) is False  # nobody holds it yet
    assert seats.state(seat) == "free"
    assert seats.hold(owner, seat) is True
    clock.now += wait
    before = seats.state(seat)

    assert seats.confirm(other, seat) is False
    assert seats.state(seat) == before

    live = wait < hold_seconds
    assert seats.confirm(owner, seat) is live
    assert seats.state(seat) == ("confirmed" if live else "free")


@given(scenarios(), users, st.data())
def test_rule_05_confirmed_seat_never_changes(scenario, owner, data):
    count, hold_seconds, start, ops = scenario
    seats, clock = build(count, hold_seconds, start)
    seat = data.draw(st.integers(1, count))
    assert seats.hold(owner, seat) is True
    assert seats.confirm(owner, seat) is True
    for wait, kind, user, target in ops:
        clock.now += wait
        getattr(seats, kind)(user, target)
        assert seats.state(seat) == "confirmed"
        assert getattr(seats, kind)(user, seat) is False
        assert seats.state(seat) == "confirmed"
    clock.now += hold_seconds
    for user in USERS:
        assert seats.hold(user, seat) is False
        assert seats.confirm(user, seat) is False
        assert seats.release(user, seat) is False
    assert seats.state(seat) == "confirmed"


@given(scenarios(), users, waits, st.data())
def test_rule_06_release_without_holding_changes_nothing(scenario, user, wait, data):
    count, hold_seconds, start, ops = scenario
    seats, clock = build(count, hold_seconds, start)
    twin, twin_clock = build(count, hold_seconds, start)
    seat = data.draw(st.integers(1, count))

    holds = {}  # seat -> (user, expires_at), tracked from the return values
    for op in ops:
        play(twin, twin_clock, [op])
        step, kind, who, target = op
        clock.now += step
        held_by = holds.get(target)
        mine = held_by is not None and held_by[0] == who and clock.now < held_by[1]
        live = held_by is not None and clock.now < held_by[1]
        done = getattr(seats, kind)(who, target)
        if kind == "hold" and done and not live:
            holds[target] = (who, clock.now + hold_seconds)
        elif kind != "hold" and done:
            assert mine
            del holds[target]
    clock.now += wait
    twin_clock.now += wait

    held_by = holds.get(seat)
    assume(not (held_by and held_by[0] == user and clock.now < held_by[1]))
    assert seats.release(user, seat) is False
    assert future(seats, clock, count, hold_seconds) == future(
        twin, twin_clock, count, hold_seconds
    )


@given(scenarios(), users, st.data())
def test_rule_07_rehold_does_not_extend(scenario, owner, data):
    count, hold_seconds, start, ops = scenario
    seats, clock = build(count, hold_seconds, start)
    play(seats, clock, ops)
    clock.now += hold_seconds
    seat = data.draw(st.integers(1, count))
    assume(seats.state(seat) == "free")
    assert seats.hold(owner, seat) is True
    made = clock.now

    offsets = data.draw(
        st.lists(st.integers(0, hold_seconds - 1), min_size=1, max_size=5)
    )
    for offset in sorted(offsets):
        clock.now = made + offset
        assert seats.hold(owner, seat) is True
    clock.now = made + hold_seconds - 1
    assert seats.state(seat) == "held"
    clock.now = made + hold_seconds
    assert seats.state(seat) == "free"


@given(scenarios())
def test_rule_08_seats_are_independent(scenario):
    count, hold_seconds, start, ops = scenario
    seats, clock = build(count, hold_seconds, start)
    # One extra system per seat that only ever sees that seat's actions.
    solo = {s: build(count, hold_seconds, start) for s in range(1, count + 1)}
    for wait, kind, user, target in ops:
        clock.now += wait
        for _, solo_clock in solo.values():
            solo_clock.now += wait
        alone = getattr(solo[target][0], kind)(user, target)
        assert getattr(seats, kind)(user, target) == alone
        for s, (system, _) in solo.items():
            assert seats.state(s) == system.state(s)


outside = st.one_of(
    st.integers(max_value=0).map(lambda n: ("below", n)),
    st.integers(min_value=1).map(lambda n: ("above", n)),
)


@given(scenarios(), outside, users)
def test_rule_09_bad_seat_number_rejected(scenario, bad, user):
    count, hold_seconds, start, ops = scenario
    seats, clock = build(count, hold_seconds, start)
    twin, twin_clock = build(count, hold_seconds, start)
    play(seats, clock, ops)
    play(twin, twin_clock, ops)
    side, n = bad
    seat = n if side == "below" else count + n

    for call in (seats.hold, seats.confirm, seats.release):
        with pytest.raises(ValueError):
            call(user, seat)
    with pytest.raises(ValueError):
        seats.state(seat)
    assert future(seats, clock, count, hold_seconds) == future(
        twin, twin_clock, count, hold_seconds
    )


@given(scenarios(), waits)
def test_rule_10_counts_match_states(scenario, final_wait):
    count, hold_seconds, start, ops = scenario
    seats, clock = build(count, hold_seconds, start)

    def check():
        tally = seats.counts()
        actual = states(seats, count)
        assert tally == {name: actual.count(name) for name in STATES}
        assert sum(tally.values()) == count

    check()
    for op in ops:
        play(seats, clock, [op])
        check()
    clock.now += final_wait  # expiry alone, with no action in between
    check()
