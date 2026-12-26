"""Property tests for spec.md: exactly one per numbered rule."""

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from module import Payments

IDS = ["a", "b", "c"]
ids = st.sampled_from(IDS)
keys = st.sampled_from(["k1", "k2", "k3", "k4"])
# Narrow ranges so that duplicates, exact full refunds and over-refunds are common.
amounts = st.integers(-3, 12)
positive = st.integers(1, 10**12)
non_positive = st.integers(-(10**12), 0)

op = st.one_of(
    st.tuples(st.just("capture"), ids, amounts),
    st.tuples(st.just("refund"), ids, amounts, keys),
)
ops = st.lists(op, max_size=30)


def apply(p, step):
    """Run one call and return its outcome, so that two ledgers can be compared."""
    name, *args = step
    try:
        return ("ok", getattr(p, name)(*args))
    except (ValueError, KeyError) as error:
        return ("error", type(error))


def build(history):
    p = Payments()
    for step in history:
        apply(p, step)
    return p


def snapshot(p):
    """Everything a caller can read, for every id the tests use."""
    return {
        i: (apply(p, ("refundable", i)), apply(p, ("status", i))) for i in IDS
    }


def run_tracked(history):
    """Replay a history, totalling captures and accepted refunds independently.

    Yields (ledger, captured, refunded) after every step.
    """
    p = Payments()
    captured, refunded, used = {}, {}, set()
    for step in history:
        outcome = apply(p, step)
        if outcome[0] == "ok":
            if step[0] == "capture":
                captured[step[1]] = step[2]
                refunded[step[1]] = 0
            else:
                _, i, amount, key = step
                if key not in used:  # a repeat refunds nothing more
                    used.add(key)
                    refunded[i] += amount
        yield p, captured, refunded


@given(ops)
def test_rule_01_total_refunds_never_exceed_captured(history):
    for p, captured, refunded in run_tracked(history):
        for i in captured:
            assert refunded[i] <= captured[i]
            assert p.refundable(i) >= 0


@given(ops)
def test_rule_02_refundable_is_captured_minus_refunded(history):
    for p, captured, refunded in run_tracked(history):
        for i in captured:
            assert p.refundable(i) == captured[i] - refunded[i]


@given(positive, st.data(), keys, ops)
def test_rule_03_repeat_refunds_once_and_returns_first_result(
    total, data, key, later
):
    amount = data.draw(st.one_of(st.just(total), st.integers(1, total)))
    p = Payments()
    p.capture("a", total)
    first = p.refund("a", amount, key)
    assert first == total - amount
    for step in later:
        apply(p, step)
    if data.draw(st.booleans()) and p.refundable("a"):
        other_key = data.draw(st.text(min_size=5))
        p.refund("a", p.refundable("a"), other_key)  # now fully refunded
    before = snapshot(p)
    assert p.refund("a", amount, key) == first
    assert p.refund("a", amount, key) == first
    assert snapshot(p) == before


@given(ops, ids, st.integers(1, 12), keys, ids, amounts)
def test_rule_04_used_key_with_different_request_is_rejected(
    history, i, amount, key, other_id, other_amount
):
    assume((i, amount) != (other_id, other_amount))
    p = Payments()
    for name in IDS:
        p.capture(name, 100)
    first = p.refund(i, amount, key)
    for step in history:
        apply(p, step)
    before = snapshot(p)
    with pytest.raises(ValueError):
        p.refund(other_id, other_amount, key)
    assert snapshot(p) == before
    assert p.refund(i, amount, key) == first


@given(ops)
def test_rule_05_status_matches_amount_refunded(history):
    for p, captured, refunded in run_tracked(history):
        for i in captured:
            if refunded[i] == 0:
                expected = "captured"
            elif refunded[i] == captured[i]:
                expected = "refunded"
            else:
                expected = "partially_refunded"
            assert p.status(i) == expected


@given(positive, st.data(), ops, st.integers(-(10**12), 10**12), st.text(min_size=5))
def test_rule_06_fully_refunded_accepts_no_new_refunds(
    total, data, later, new_amount, new_key
):
    part = data.draw(st.integers(1, total))
    p = Payments()
    p.capture("a", total)
    requests = [(part, "first")]
    if total - part:
        requests.append((total - part, "second"))
    results = [p.refund("a", amount, key) for amount, key in requests]
    for step in later:
        apply(p, step)
    before = snapshot(p)
    with pytest.raises(ValueError):
        p.refund("a", new_amount, new_key)
    assert snapshot(p) == before
    for (amount, key), result in zip(requests, results):
        assert p.refund("a", amount, key) == result
    assert p.refundable("a") == 0


@given(ops, op, ids, keys, ops)
def test_rule_07_rejected_request_changes_nothing(history, bad, fallback, key, later):
    p, clean = build(history), build(history)
    before = snapshot(p)
    assume(apply(p, bad)[0] == "error")
    assert snapshot(p) == before
    # Later calls cannot tell that the rejected one ever happened.
    for step in later:
        assert apply(p, step) == apply(clean, step)
    assert snapshot(p) == snapshot(clean)

    # A rejected refund does not use up its key, on the same payment if possible.
    p = build(history)
    rejected = ("refund", fallback, 10**6, key) if bad[0] == "capture" else bad
    _, i, _, key = rejected
    used, replay = set(), Payments()
    for step in history:
        if apply(replay, step)[0] == "ok" and step[0] == "refund":
            used.add(step[3])
    assume(key not in used)
    assert apply(p, rejected)[0] == "error"
    if apply(p, ("refundable", i))[0] == "error":
        p.capture(i, 5)
    elif p.refundable(i) == 0:
        i = "fresh"
        p.capture(i, 5)
    left = p.refundable(i)
    assert p.refund(i, 1, key) == left - 1
    assert p.refundable(i) == left - 1


@given(ops, st.text().filter(lambda s: s not in IDS), st.integers(), keys)
def test_rule_08_unknown_payment_raises_key_error(history, unknown, amount, key):
    p = build(history)
    before = snapshot(p)
    # The key may already be used: unknown payment is checked first.
    with pytest.raises(KeyError):
        p.refund(unknown, amount, key)
    with pytest.raises(KeyError):
        p.status(unknown)
    with pytest.raises(KeyError):
        p.refundable(unknown)
    assert snapshot(p) == before


@given(ops, ids, non_positive, keys)
def test_rule_09_zero_or_negative_amounts_are_rejected(history, i, amount, key):
    p = build(history)
    p_known = apply(p, ("refundable", i))[0] == "ok"
    if not p_known:
        p.capture(i, 10)
    before = snapshot(p)
    with pytest.raises(ValueError):
        p.refund(i, amount, key)
    with pytest.raises(ValueError):
        p.refund(i, amount, "never used")
    with pytest.raises(ValueError):
        p.capture("new", amount)
    with pytest.raises(KeyError):
        p.refundable("new")
    assert snapshot(p) == before


@given(ops, ids, amounts, keys)
def test_rule_10_refund_never_changes_other_payments(history, i, amount, key):
    p = Payments()
    for name in IDS:
        p.capture(name, 12)
    for step in history:
        apply(p, step)
    before = snapshot(p)
    apply(p, ("refund", i, amount, key))
    after = snapshot(p)
    for other in IDS:
        if other != i:
            assert after[other] == before[other]
