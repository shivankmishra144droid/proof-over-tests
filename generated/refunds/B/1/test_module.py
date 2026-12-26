"""One Hypothesis property test for each numbered rule in spec.md."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from module import Payments

# Small pools make duplicate ids, reused keys and exact-balance refunds common.
IDS = ["a", "b", "c"]
ids = st.sampled_from(IDS)
keys = st.sampled_from(["k1", "k2", "k3", "k4"])
positive = st.one_of(st.integers(1, 10), st.integers(1, 10**15))
non_positive = st.one_of(st.integers(-3, 0), st.integers(-(10**15), 0))
amounts = st.one_of(st.integers(-3, 12), st.integers(-(10**15), 10**15))

ops = st.lists(
    st.one_of(
        st.tuples(st.just("capture"), ids, amounts),
        st.tuples(st.just("refund"), ids, amounts, keys),
    ),
    max_size=30,
)


def call(p, op):
    """Run one operation. Return (ok, result or exception type)."""
    try:
        return True, getattr(p, op[0])(*op[1:])
    except (ValueError, KeyError) as e:
        return False, type(e)


def build(history):
    p = Payments()
    for op in history:
        call(p, op)
    return p


def snapshot(p):
    seen = {}
    for i in IDS:
        try:
            seen[i] = (p.status(i), p.refundable(i))
        except KeyError:
            seen[i] = None
    return seen


def split(amount, data):
    """Cut a positive amount into one to four positive parts."""
    cuts = data.draw(st.sets(st.integers(1, amount - 1), max_size=3)) if amount > 1 else set()
    edges = [0, *sorted(cuts), amount]
    return [hi - lo for lo, hi in zip(edges, edges[1:])]


@settings(max_examples=300)
@given(ops)
def test_rule_01_total_refunds_never_exceed_captured(history):
    p = Payments()
    captured, total, used = {}, {}, set()
    for op in history:
        ok, _ = call(p, op)
        if not ok:
            continue
        if op[0] == "capture":
            captured[op[1]], total[op[1]] = op[2], 0
        elif op[3] not in used:  # a repeated key is a replay, not a new refund
            used.add(op[3])
            total[op[1]] += op[2]
        for i in captured:
            assert total[i] <= captured[i]
            assert p.refundable(i) >= 0


@settings(max_examples=300)
@given(ops)
def test_rule_02_refundable_equals_captured_minus_refunded(history):
    p = Payments()
    model, used = {}, set()
    for op in history:
        ok, result = call(p, op)
        if ok and op[0] == "capture":
            model[op[1]] = op[2]
        elif ok and op[3] not in used:
            used.add(op[3])
            model[op[1]] -= op[2]
            assert result == model[op[1]]
        for i, left in model.items():
            assert p.refundable(i) == left


@given(positive, st.data())
def test_rule_03_repeated_request_refunds_once_and_returns_first_result(captured, data):
    p = Payments()
    p.capture("a", captured)
    first = data.draw(st.one_of(st.just(captured), st.integers(1, captured)))
    result = p.refund("a", first, "k")
    assert result == captured - first
    rest = captured - first
    if rest:  # later refunds, possibly emptying the payment, before the replay
        later = data.draw(st.one_of(st.just(rest), st.integers(1, rest)))
        p.refund("a", later, "other")
    before = p.status("a"), p.refundable("a")
    for _ in range(data.draw(st.integers(1, 3))):
        assert p.refund("a", first, "k") == result
        assert (p.status("a"), p.refundable("a")) == before


@given(positive, positive, ids, amounts)
def test_rule_04_used_key_with_different_request_is_rejected(cap_a, cap_b, other_id, other_amount):
    p = Payments()
    for i in IDS:
        p.capture(i, cap_a if i == "a" else cap_b)
    p.refund("a", 1, "k")
    if (other_id, other_amount) == ("a", 1):
        other_amount = 2
    before = snapshot(p)
    with pytest.raises(ValueError):
        p.refund(other_id, other_amount, "k")
    assert snapshot(p) == before


@given(positive, st.data())
def test_rule_05_status_follows_amount_refunded(captured, data):
    p = Payments()
    p.capture("a", captured)
    assert p.status("a") == "captured"
    done = 0
    parts = split(captured, data)
    for n, part in enumerate(parts):
        p.refund("a", part, f"k{n}")
        done += part
        assert p.status("a") == ("refunded" if done == captured else "partially_refunded")


@given(positive, positive, st.data())
def test_rule_06_fully_refunded_payment_accepts_no_new_refunds(captured, amount, data):
    p = Payments()
    p.capture("a", captured)
    done = [(part, f"k{n}") for n, part in enumerate(split(captured, data))]
    results = [p.refund("a", part, key) for part, key in done]
    for new_amount in (amount, 1, captured):
        with pytest.raises(ValueError):
            p.refund("a", new_amount, "new")
    for (part, key), result in zip(done, results):
        assert p.refund("a", part, key) == result
    assert (p.status("a"), p.refundable("a")) == ("refunded", 0)


@settings(max_examples=300)
@given(ops, ids, amounts, keys)
def test_rule_07_rejected_request_changes_nothing_and_frees_key(history, pid, amount, key):
    p, twin = build(history), build(history)
    before = snapshot(p)
    ok, _ = call(p, ("refund", pid, amount, key))
    if ok:
        return
    assert snapshot(p) == before
    # A twin that never saw the rejected request must behave identically
    # afterwards, including for every use of the same key.
    probes = [("refund", i, a, key) for i in IDS for a in (amount, 1)]
    probes += [("capture", i, 5) for i in IDS]
    probes += [("refund", i, 1, key) for i in IDS]
    for probe in probes:
        assert call(p, probe) == call(twin, probe)
        assert snapshot(p) == snapshot(twin)


@given(ops, st.text().filter(lambda s: s not in IDS), amounts, keys)
def test_rule_08_unknown_payment_raises_key_error(history, unknown, amount, key):
    p = build(history)
    before = snapshot(p)
    # `key` may already be used: the unknown-payment check comes first.
    with pytest.raises(KeyError):
        p.refund(unknown, amount, key)
    with pytest.raises(KeyError):
        p.status(unknown)
    with pytest.raises(KeyError):
        p.refundable(unknown)
    assert snapshot(p) == before


@given(positive, non_positive, keys)
def test_rule_09_non_positive_captures_and_refunds_are_rejected(captured, bad, key):
    p = Payments()
    with pytest.raises(ValueError):
        p.capture("a", bad)
    with pytest.raises(KeyError):
        p.refundable("a")
    p.capture("a", captured)
    with pytest.raises(ValueError):
        p.refund("a", bad, key)
    assert (p.status("a"), p.refundable("a")) == ("captured", captured)


@settings(max_examples=300)
@given(ops, ids, amounts, keys)
def test_rule_10_refund_never_changes_another_payment(history, pid, amount, key):
    p = build(history)
    before = snapshot(p)
    call(p, ("refund", pid, amount, key))
    after = snapshot(p)
    for i in IDS:
        if i != pid:
            assert after[i] == before[i]
