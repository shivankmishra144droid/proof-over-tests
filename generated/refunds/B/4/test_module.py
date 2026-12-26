"""One Hypothesis property test per numbered rule in spec.md."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from module import Payments

# Small pools, so that ids and keys collide often.
IDS = ["a", "b", "c"]
KEYS = ["k1", "k2", "k3", "k4"]

ids = st.sampled_from(IDS)
keys = st.sampled_from(KEYS)
positive = st.one_of(st.integers(1, 20), st.integers(1, 10**15))
non_positive = st.one_of(st.integers(-20, 0), st.integers(-(10**15), 0))
amounts = st.one_of(st.integers(-3, 25), st.integers(-(10**15), 10**15))

ops = st.lists(
    st.one_of(
        st.tuples(st.just("capture"), ids, amounts),
        st.tuples(st.just("refund"), ids, amounts, keys),
    ),
    max_size=30,
)


class Ledger:
    """Drives Payments and records, from accepted calls only, what should be true."""

    def __init__(self, operations=()):
        self.p = Payments()
        self.captured = {}  # id -> captured amount
        self.refunded = {}  # id -> total refunded
        self.used = {}  # key -> ((id, amount), first result)
        for op in operations:
            self.apply(op)

    def apply(self, op):
        try:
            if op[0] == "capture":
                _, id, amount = op
                self.p.capture(id, amount)
                self.captured[id] = amount
                self.refunded[id] = 0
            else:
                _, id, amount, key = op
                result = self.p.refund(id, amount, key)
                if key not in self.used:  # a replay moves no money
                    self.refunded[id] += amount
                    self.used[key] = ((id, amount), result)
        except (ValueError, KeyError):
            pass

    def snapshot(self):
        """Everything observable about every payment in the pool."""
        state = {}
        for id in IDS:
            try:
                state[id] = (self.p.status(id), self.p.refundable(id))
            except KeyError:
                state[id] = None
        return state


def ensure_captured(ledger, id, amount):
    if id not in ledger.captured:
        ledger.apply(("capture", id, amount))


def unused_key(ledger):
    return next(k for k in KEYS + ["spare"] if k not in ledger.used)


@given(ops)
def test_rule_01_total_refunds_never_exceed_captured(operations):
    ledger = Ledger()
    for op in operations:
        ledger.apply(op)
        for id, captured in ledger.captured.items():
            assert ledger.refunded[id] <= captured
            assert 0 <= ledger.p.refundable(id) <= captured


@given(ops)
def test_rule_02_refundable_is_captured_minus_refunded(operations):
    ledger = Ledger()
    for op in operations:
        ledger.apply(op)
        for id, captured in ledger.captured.items():
            assert ledger.p.refundable(id) == captured - ledger.refunded[id]


@given(ops, ids, positive, st.data(), st.booleans(), ops)
def test_rule_03_repeated_key_refunds_once_and_returns_first_result(
    before, id, capture_amount, data, drain, after
):
    ledger = Ledger(before)
    ensure_captured(ledger, id, capture_amount)
    left = ledger.p.refundable(id)
    if left == 0:  # this one is used up, so take one outside the pool
        id = "fresh"
        ledger.apply(("capture", id, capture_amount))
        left = capture_amount
    amount = data.draw(st.integers(1, left))
    key = unused_key(ledger)

    first = ledger.p.refund(id, amount, key)
    assert first == left - amount
    ledger.refunded[id] += amount
    ledger.used[key] = ((id, amount), first)

    for op in after:
        ledger.apply(op)
    if drain and ledger.p.refundable(id):
        ledger.p.refund(id, ledger.p.refundable(id), "drain")

    state = ledger.snapshot()
    own = (ledger.p.status(id), ledger.p.refundable(id))
    for _ in range(2):
        assert ledger.p.refund(id, amount, key) == first
        assert ledger.snapshot() == state
        assert (ledger.p.status(id), ledger.p.refundable(id)) == own


@given(ops, ids, ids, positive, st.data())
def test_rule_04_used_key_with_different_request_is_rejected(
    before, id, other, capture_amount, data
):
    ledger = Ledger(before)
    ensure_captured(ledger, id, capture_amount)
    ensure_captured(ledger, other, capture_amount)
    if not ledger.used:
        payable = next((i for i in ledger.captured if ledger.p.refundable(i)))
        ledger.apply(("refund", payable, 1, "k1"))

    key = data.draw(st.sampled_from(sorted(ledger.used)))
    request, result = ledger.used[key]
    # A different amount, a different (known) payment, or both.
    new_request = data.draw(
        st.tuples(
            st.sampled_from(sorted(ledger.captured)),
            st.one_of(st.just(request[1]), amounts),
        ).filter(lambda r: r != request)
    )

    state = ledger.snapshot()
    with pytest.raises(ValueError):
        ledger.p.refund(*new_request, key)
    assert ledger.snapshot() == state
    assert ledger.p.refund(*request, key) == result  # the key still means the same


@given(ops, ids, positive, st.data())
def test_rule_05_status_matches_amount_refunded(operations, id, capture_amount, data):
    ledger = Ledger(operations)
    ensure_captured(ledger, id, capture_amount)
    left = ledger.p.refundable(id)
    if left:  # reach all three statuses often
        amount = data.draw(st.one_of(st.just(0), st.just(left), st.integers(1, left)))
        ledger.apply(("refund", id, amount, unused_key(ledger)))

    for i, captured in ledger.captured.items():
        refunded = ledger.refunded[i]
        if refunded == 0:
            expected = "captured"
        elif refunded == captured:
            expected = "refunded"
        else:
            expected = "partially_refunded"
        assert ledger.p.status(i) == expected


@given(ops, ids, positive, amounts, keys, ops)
def test_rule_06_fully_refunded_payment_accepts_no_new_refunds(
    before, id, capture_amount, amount, key, after
):
    ledger = Ledger(before)
    ensure_captured(ledger, id, capture_amount)
    left = ledger.p.refundable(id)
    if left:
        ledger.apply(("refund", id, left, unused_key(ledger)))
    assert ledger.p.refundable(id) == 0
    for op in after:
        ledger.apply(op)

    state = ledger.snapshot()
    if key in ledger.used and ledger.used[key][0] == (id, amount):
        assert ledger.p.refund(id, amount, key) == ledger.used[key][1]  # not new
    else:
        with pytest.raises(ValueError):
            ledger.p.refund(id, amount, key)
    assert ledger.snapshot() == state
    assert ledger.p.status(id) == "refunded"
    assert ledger.p.refundable(id) == 0


@given(
    ops,
    ids,
    positive,
    keys,
    non_positive,
    st.sampled_from(["too_much", "non_positive", "unknown", "used_key"]),
)
def test_rule_07_rejected_request_changes_nothing_and_key_stays_free(
    before, id, capture_amount, key, bad_amount, reason
):
    ledger = Ledger(before)
    ensure_captured(ledger, id, capture_amount)
    if ledger.p.refundable(id) == 0:
        id = "fresh"
        ledger.apply(("capture", id, capture_amount))
    left = ledger.p.refundable(id)

    if reason == "used_key":
        if key not in ledger.used:
            ledger.apply(("refund", id, 1, key))
            left = ledger.p.refundable(id)
        request, result = ledger.used[key]
        bad = (request[0], request[1] + 1)
    else:
        key = unused_key(ledger)
        bad = {
            "too_much": (id, left + 1),
            "non_positive": (id, bad_amount),
            "unknown": ("nobody", 1),
        }[reason]

    state = ledger.snapshot()
    with pytest.raises(KeyError if reason == "unknown" else ValueError):
        ledger.p.refund(*bad, key)
    with pytest.raises(ValueError):  # rejected captures change nothing either
        ledger.p.capture(id, capture_amount)
    with pytest.raises(ValueError):
        ledger.p.capture("new", bad_amount)
    assert ledger.snapshot() == state
    if id == "fresh":
        assert ledger.p.refundable(id) == left
    with pytest.raises(KeyError):
        ledger.p.refundable("new")

    if reason == "used_key":
        assert ledger.p.refund(*request, key) == result
        assert ledger.snapshot() == state
    elif left:
        assert ledger.p.refund(id, left, key) == 0
    ledger.p.capture("new", capture_amount)
    assert ledger.p.refundable("new") == capture_amount


@given(ops, st.text().filter(lambda s: s not in IDS), amounts, keys)
def test_rule_08_unknown_payment_raises_key_error(operations, unknown, amount, key):
    ledger = Ledger(operations)
    state = ledger.snapshot()
    # Every pool id not yet captured is unknown too.
    for id in [unknown] + [i for i in IDS if i not in ledger.captured]:
        with pytest.raises(KeyError):
            ledger.p.refund(id, amount, key)  # even if the key is already used
        with pytest.raises(KeyError):
            ledger.p.status(id)
        with pytest.raises(KeyError):
            ledger.p.refundable(id)
    assert ledger.snapshot() == state


@given(ops, ids, positive, non_positive, keys)
def test_rule_09_zero_or_negative_amounts_are_rejected(
    operations, id, capture_amount, bad_amount, key
):
    ledger = Ledger(operations)
    state = ledger.snapshot()
    with pytest.raises(ValueError):
        ledger.p.capture("new", bad_amount)
    with pytest.raises(KeyError):
        ledger.p.status("new")
    assert ledger.snapshot() == state

    ensure_captured(ledger, id, capture_amount)
    state = ledger.snapshot()
    with pytest.raises(ValueError):
        ledger.p.capture(id, bad_amount)
    with pytest.raises(ValueError):
        ledger.p.refund(id, bad_amount, key)
    assert ledger.snapshot() == state


@given(ops, ids, ids, positive, amounts, keys)
def test_rule_10_refund_never_changes_another_payment(
    operations, id, other, capture_amount, amount, key
):
    ledger = Ledger(operations)
    ensure_captured(ledger, id, capture_amount)
    ensure_captured(ledger, other, capture_amount)
    def others():
        return {i: s for i, s in ledger.snapshot().items() if i != id}

    before = others()
    ledger.apply(("refund", id, amount, key))  # often rejected or a replay
    assert others() == before
    if ledger.p.refundable(id):  # and one that must succeed
        ledger.p.refund(id, ledger.p.refundable(id), "spare")
        assert others() == before
