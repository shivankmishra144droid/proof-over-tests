"""One Hypothesis property test per numbered rule in spec.md."""

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from module import Payments

IDS = ["a", "b", "c", ""]
KEYS = ["k1", "k2", "k3", "k4", ""]
FRESH = "fresh"  # never drawn by the history strategy
UNKNOWN = "nope"  # never captured

ids = st.sampled_from(IDS)
keys = st.sampled_from(KEYS)
positive = st.one_of(st.integers(1, 20), st.integers(1, 10**18))
non_positive = st.one_of(st.integers(-3, 0), st.integers(-(10**18), 0))
amounts = st.one_of(st.integers(-3, 25), st.integers(-(10**18), 10**18))

capture_ops = st.tuples(st.just("capture"), ids, st.integers(-2, 20))
refund_ops = st.tuples(st.just("refund"), ids, st.integers(-2, 12), keys)
histories = st.lists(st.one_of(capture_ops, refund_ops), max_size=30)


class Run:
    """A real ledger plus what the accepted calls alone say it should hold."""

    def __init__(self, history=()):
        self.p = Payments()
        self.captured = {}  # id -> amount
        self.accepted = {}  # key -> ((id, amount), first result)
        for op in history:
            self.apply(op)

    def apply(self, op):
        try:
            if op[0] == "capture":
                _, pid, amount = op
                self.p.capture(pid, amount)
                self.captured[pid] = amount
            else:
                _, pid, amount, key = op
                result = self.p.refund(pid, amount, key)
                self.accepted.setdefault(key, ((pid, amount), result))
        except (ValueError, KeyError):
            pass

    def ensure(self, pid, amount):
        if pid not in self.captured:
            self.apply(("capture", pid, amount))

    def refunded(self, pid):
        """Each accepted key counts once, however often it was repeated."""
        return sum(a for (i, a), _ in self.accepted.values() if i == pid)

    def snapshot(self):
        return {
            i: (self.p.status(i), self.p.refundable(i)) for i in self.captured
        }


@given(histories)
def test_rule_01_total_refunds_never_exceed_captured(history):
    run = Run()
    for op in history:
        run.apply(op)
        for pid, amount in run.captured.items():
            assert run.refunded(pid) <= amount
            assert 0 <= run.p.refundable(pid) <= amount


@given(histories)
def test_rule_02_refundable_equals_captured_minus_refunded(history):
    run = Run()
    for op in history:
        before = set(run.accepted)
        run.apply(op)
        for pid, amount in run.captured.items():
            assert run.p.refundable(pid) == amount - run.refunded(pid)
        for key in set(run.accepted) - before:
            (pid, _), result = run.accepted[key]
            assert result == run.p.refundable(pid)


@given(histories, ids, positive, st.data(), histories, st.booleans())
def test_rule_03_repeat_refunds_once_and_returns_first_result(
    history, pid, capture_amount, data, later, drain
):
    run = Run(history)
    run.ensure(pid, capture_amount)
    assume(run.p.refundable(pid) > 0)
    amount = data.draw(st.integers(1, run.p.refundable(pid)))
    first = run.p.refund(pid, amount, FRESH)
    for op in later:
        run.apply(op)
    if drain and run.p.refundable(pid):
        run.p.refund(pid, run.p.refundable(pid), "drain")
    before = run.snapshot()
    for _ in range(2):
        assert run.p.refund(pid, amount, FRESH) == first
        assert run.snapshot() == before


@given(histories, ids, positive, keys, ids, amounts)
def test_rule_04_used_key_with_different_request_is_rejected(
    history, pid, capture_amount, key, other_id, other_amount
):
    run = Run(history)
    run.ensure(pid, capture_amount)
    run.ensure(other_id, capture_amount)
    if key not in run.accepted:
        assume(run.p.refundable(pid) > 0)
        run.apply(("refund", pid, 1, key))
    request, first = run.accepted[key]
    assume((other_id, other_amount) != request)
    before = run.snapshot()
    with pytest.raises(ValueError):
        run.p.refund(other_id, other_amount, key)
    assert run.snapshot() == before
    assert run.p.refund(*request, key) == first


@given(histories)
def test_rule_05_status_follows_amount_refunded(history):
    run = Run()
    for op in history:
        run.apply(op)
        for pid, amount in run.captured.items():
            refunded = run.refunded(pid)
            if refunded == 0:
                expected = "captured"
            elif refunded == amount:
                expected = "refunded"
            else:
                expected = "partially_refunded"
            assert run.p.status(pid) == expected


@given(histories, ids, positive, positive)
def test_rule_06_fully_refunded_accepts_no_new_refund(
    history, pid, capture_amount, new_amount
):
    run = Run(history)
    run.ensure(pid, capture_amount)
    left = run.p.refundable(pid)
    if left:
        run.apply(("refund", pid, left, FRESH))
    assert run.p.refundable(pid) == 0
    before = run.snapshot()
    for amount in (1, new_amount):
        with pytest.raises(ValueError):
            run.p.refund(pid, amount, "another")
    assert run.snapshot() == before
    # repeats of earlier requests are not new
    for key, (request, first) in run.accepted.items():
        assert run.p.refund(*request, key) == first
    assert run.snapshot() == before


@given(
    histories,
    ids,
    positive,
    st.sampled_from(["too_much", "non_positive", "unknown", "capture"]),
    st.integers(1, 10**18),
    non_positive,
)
def test_rule_07_rejected_request_changes_nothing_and_frees_key(
    history, pid, capture_amount, kind, excess, bad_amount
):
    run = Run(history)
    run.ensure(pid, capture_amount)
    before = run.snapshot()
    if kind == "too_much":
        with pytest.raises(ValueError):
            run.p.refund(pid, run.p.refundable(pid) + excess, FRESH)
    elif kind == "non_positive":
        with pytest.raises(ValueError):
            run.p.refund(pid, bad_amount, FRESH)
    elif kind == "unknown":
        with pytest.raises(KeyError):
            run.p.refund(UNKNOWN, excess, FRESH)
    else:
        with pytest.raises(ValueError):
            run.p.capture(pid, excess)  # already captured
        with pytest.raises(ValueError):
            run.p.capture(UNKNOWN, bad_amount)
        with pytest.raises(KeyError):
            run.p.refundable(UNKNOWN)
    assert run.snapshot() == before
    for key, (request, first) in run.accepted.items():
        assert run.p.refund(*request, key) == first
    # the key is still free: it can carry a different, valid request
    run.p.capture("new", 5)
    assert run.p.refund("new", 2, FRESH) == 3
    assert run.p.refundable("new") == 3


@given(
    histories,
    st.text().filter(lambda s: s not in IDS),
    amounts,
    st.one_of(keys, st.text()),
)
def test_rule_08_unknown_payment_raises_key_error(history, unknown, amount, key):
    run = Run(history)
    before = run.snapshot()
    # also with a used key or a bad amount: unknown payment is checked first
    with pytest.raises(KeyError):
        run.p.refund(unknown, amount, key)
    for used in run.accepted:
        with pytest.raises(KeyError):
            run.p.refund(unknown, amount, used)
    with pytest.raises(KeyError):
        run.p.status(unknown)
    with pytest.raises(KeyError):
        run.p.refundable(unknown)
    assert run.snapshot() == before


@given(histories, ids, positive, non_positive)
def test_rule_09_non_positive_captures_and_refunds_are_rejected(
    history, pid, capture_amount, bad_amount
):
    run = Run(history)
    with pytest.raises(ValueError):
        run.p.capture(UNKNOWN, bad_amount)
    with pytest.raises(KeyError):
        run.p.status(UNKNOWN)
    run.ensure(pid, capture_amount)
    before = run.snapshot()
    for key in [FRESH, *run.accepted]:
        with pytest.raises(ValueError):
            run.p.refund(pid, bad_amount, key)
    assert run.snapshot() == before


@given(histories, ids, ids, positive, positive, st.lists(st.tuples(amounts, keys)))
def test_rule_10_refund_never_changes_another_payment(
    history, pid, other, pid_amount, other_amount, attempts
):
    assume(pid != other)
    run = Run(history)
    run.ensure(pid, pid_amount)
    run.ensure(other, other_amount)
    before = run.snapshot()
    del before[pid]
    left = run.p.refundable(pid)
    if left:  # guarantee at least one refund that goes through
        attempts = [*attempts, (left, FRESH)]
    for amount, key in attempts:
        run.apply(("refund", pid, amount, key))
        after = run.snapshot()
        del after[pid]
        assert after == before
