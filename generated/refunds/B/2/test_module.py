"""One Hypothesis property test per numbered rule in spec.md."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from module import Payments

# Small pools so duplicate ids and reused keys happen often.
IDS = ["a", "b", "c"]
KEYS = ["k1", "k2", "k3", "k4"]
FRESH = "fresh-key"  # never drawn by the history strategy
FRESH2 = "fresh-key-2"
UNKNOWN = "zz"  # never captured

ids = st.sampled_from(IDS)
keys = st.sampled_from(KEYS)
positive = st.one_of(st.integers(1, 10), st.integers(1, 10**18))
non_positive = st.one_of(st.integers(-3, 0), st.integers(-(10**18), 0))
amounts = st.one_of(st.integers(-3, 12), positive, non_positive)

operations = st.lists(
    st.one_of(
        st.tuples(st.just("capture"), ids, amounts),
        st.tuples(st.just("refund"), ids, amounts, keys),
    ),
    max_size=30,
)


def apply(ledger, op):
    """Run one operation. Return (accepted, result)."""
    try:
        return True, getattr(ledger, op[0])(*op[1:])
    except (ValueError, KeyError):
        return False, None


def build(ops):
    ledger = Payments()
    for op in ops:
        apply(ledger, op)
    return ledger


def view(ledger, id):
    try:
        return ledger.status(id), ledger.refundable(id)
    except KeyError:
        return None


def snapshot(ledger):
    return {id: view(ledger, id) for id in IDS + [UNKNOWN]}


@st.composite
def histories(draw):
    """A ledger built from a mix of free operations and likely-valid refunds."""
    ledger = Payments()
    captured, refunded, accepted = {}, {}, {}
    for id in draw(st.lists(ids, unique=True)):
        amount = draw(positive)
        ledger.capture(id, amount)
        captured[id], refunded[id] = amount, 0
    for _ in range(draw(st.integers(0, 15))):
        id, key = draw(ids), draw(keys)
        left = captured.get(id, 0) - refunded.get(id, 0)
        if left and draw(st.booleans()):
            amount = draw(st.one_of(st.just(left), st.integers(1, left)))
        else:
            amount = draw(amounts)
        ok, result = apply(ledger, ("refund", id, amount, key))
        if ok and key not in accepted:
            accepted[key] = (id, amount, result)
            refunded[id] += amount
    return ledger


@settings(max_examples=500)
@given(captured=positive, requests=st.lists(st.tuples(positive, keys), max_size=20))
def test_rule_01_total_refunds_never_exceed_captured(captured, requests):
    ledger = Payments()
    ledger.capture("a", captured)
    refunds = {}  # key -> amount, counted once per key
    for amount, key in requests:
        ok, _ = apply(ledger, ("refund", "a", amount, key))
        if ok:
            refunds.setdefault(key, amount)
        assert sum(refunds.values()) <= captured
        assert 0 <= ledger.refundable("a") <= captured


@settings(max_examples=500)
@given(ops=operations)
def test_rule_02_refundable_equals_captured_minus_refunded(ops):
    ledger = Payments()
    captured, refunded, used = {}, {}, set()
    for op in ops:
        ok, result = apply(ledger, op)
        if ok and op[0] == "capture":
            captured[op[1]], refunded[op[1]] = op[2], 0
        elif ok and op[3] not in used:
            used.add(op[3])
            refunded[op[1]] += op[2]
            assert result == captured[op[1]] - refunded[op[1]]
        for id in captured:
            assert ledger.refundable(id) == captured[id] - refunded[id]


@settings(max_examples=500)
@given(data=st.data(), ops=operations, captured=positive, later=operations)
def test_rule_03_repeated_request_refunds_once(data, ops, captured, later):
    ledger = Payments()
    ledger.capture("a", captured)
    amount = data.draw(st.one_of(st.just(captured), st.integers(1, captured)))
    first = ledger.refund("a", amount, FRESH)
    assert first == captured - amount
    for op in ops + later:
        apply(ledger, op)
    if data.draw(st.booleans()) and ledger.refundable("a"):
        ledger.refund("a", ledger.refundable("a"), FRESH2)
    before = snapshot(ledger)
    for _ in range(data.draw(st.integers(1, 3))):
        assert ledger.refund("a", amount, FRESH) == first
        assert snapshot(ledger) == before


@settings(max_examples=500)
@given(
    data=st.data(),
    cap_a=positive,
    cap_b=positive,
    other_id=st.sampled_from(["a", "b"]),
    other_amount=amounts,
)
def test_rule_04_used_key_with_different_request_is_rejected(
    data, cap_a, cap_b, other_id, other_amount
):
    ledger = Payments()
    ledger.capture("a", cap_a)
    ledger.capture("b", cap_b)
    amount = data.draw(st.one_of(st.just(cap_a), st.integers(1, cap_a)))
    first = ledger.refund("a", amount, FRESH)
    if (other_id, other_amount) == ("a", amount):
        other_amount += 1
    before = snapshot(ledger)
    with pytest.raises(ValueError):
        ledger.refund(other_id, other_amount, FRESH)
    assert snapshot(ledger) == before
    assert ledger.refund("a", amount, FRESH) == first


@settings(max_examples=500)
@given(data=st.data(), captured=positive)
def test_rule_05_status_follows_refunded_total(data, captured):
    ledger = Payments()
    ledger.capture("a", captured)
    total = 0
    assert ledger.status("a") == "captured"
    for n in range(data.draw(st.integers(0, 8))):
        left = captured - total
        if not left:
            break
        amount = data.draw(st.one_of(st.just(left), st.integers(1, left)))
        ledger.refund("a", amount, f"key-{n}")
        total += amount
        expected = "refunded" if total == captured else "partially_refunded"
        assert ledger.status("a") == expected


@settings(max_examples=500)
@given(
    data=st.data(),
    captured=positive,
    amount=amounts,
    key=st.one_of(keys, st.just(FRESH2)),
)
def test_rule_06_fully_refunded_accepts_no_new_refunds(data, captured, amount, key):
    ledger = Payments()
    ledger.capture("a", captured)
    part = data.draw(st.integers(1, captured))
    first = ledger.refund("a", part, FRESH)
    if first:
        ledger.refund("a", first, "closing-key")
    # key is either unused (new request) or one of the two used ones.
    used = data.draw(st.sampled_from([key, FRESH, "closing-key"]))
    if (used, amount) == (FRESH, part):
        assert ledger.refund("a", amount, used) == first
    elif used == "closing-key" and first and amount == first:
        assert ledger.refund("a", amount, used) == 0
    else:
        with pytest.raises(ValueError):
            ledger.refund("a", amount, used)
    assert view(ledger, "a") == ("refunded", 0)


@settings(max_examples=500)
@given(
    data=st.data(),
    ledger=histories(),
    id=st.sampled_from(IDS + [UNKNOWN]),
    amount=amounts,
    key=keys,
)
def test_rule_07_rejected_request_changes_nothing_and_frees_key(
    data, ledger, id, amount, key
):
    # A fresh key lets us check afterwards that rejection did not use it up.
    if data.draw(st.booleans()):
        key = FRESH
    before = snapshot(ledger)
    ok, _ = apply(ledger, ("refund", id, amount, key))
    if ok:
        return  # only rejected requests are under test
    assert snapshot(ledger) == before
    if key != FRESH:
        return
    target = data.draw(ids)
    if view(ledger, target) is None:
        ledger.capture(target, data.draw(positive))
    left = ledger.refundable(target)
    if left:
        part = data.draw(st.integers(1, left))
        assert ledger.refund(target, part, key) == left - part
        assert ledger.refundable(target) == left - part


@settings(max_examples=500)
@given(
    ledger=histories(),
    unknown=st.one_of(st.just(UNKNOWN), st.text()),
    amount=amounts,
    key=keys,
)
def test_rule_08_unknown_payment_raises_key_error(ledger, unknown, amount, key):
    if view(ledger, unknown) is not None:
        unknown = UNKNOWN
    before = snapshot(ledger)
    with pytest.raises(KeyError):
        ledger.refund(unknown, amount, key)
    with pytest.raises(KeyError):
        ledger.status(unknown)
    with pytest.raises(KeyError):
        ledger.refundable(unknown)
    assert snapshot(ledger) == before


@settings(max_examples=500)
@given(ledger=histories(), id=ids, bad=non_positive, key=st.one_of(keys, st.just(FRESH)))
def test_rule_09_non_positive_amounts_are_rejected(ledger, id, bad, key):
    before = snapshot(ledger)
    new_id = "new-payment"
    with pytest.raises(ValueError):
        ledger.capture(new_id, bad)
    with pytest.raises(KeyError):
        ledger.refundable(new_id)
    if view(ledger, id) is None:
        with pytest.raises(ValueError):
            ledger.capture(id, bad)
    else:
        with pytest.raises(ValueError):
            ledger.refund(id, bad, key)
    assert snapshot(ledger) == before


@settings(max_examples=500)
@given(ledger=histories(), id=ids, amount=amounts, key=st.one_of(keys, st.just(FRESH)))
def test_rule_10_refund_leaves_other_payments_alone(ledger, id, amount, key):
    before = snapshot(ledger)
    apply(ledger, ("refund", id, amount, key))
    after = snapshot(ledger)
    for other in before:
        if other != id:
            assert after[other] == before[other]
