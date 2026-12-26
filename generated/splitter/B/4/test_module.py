"""One property test per numbered rule in spec.md."""

from types import MappingProxyType

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from module import Ledger

# A small pool forces collisions; free text covers unusual names.
names = st.one_of(
    st.sampled_from(["a", "b", "c", "d", "A", "B", "aa", "z", "Z", "é", "10", "9", ""]),
    st.text(max_size=3),
)
positive = st.one_of(st.integers(1, 20), st.integers(1, 10**30))
not_positive = st.one_of(st.just(0), st.integers(-(10**30), -1))
share_maps = st.dictionaries(names, positive, min_size=1, max_size=8)
expenses = st.tuples(names, positive, share_maps)
settlements = st.tuples(names, names, positive).filter(lambda s: s[0] != s[1])
operations = st.one_of(
    st.tuples(st.just("add_expense"), expenses),
    st.tuples(st.just("settle"), settlements),
)
histories = st.lists(operations, max_size=10)


def build(history):
    ledger = Ledger()
    for method, args in history:
        getattr(ledger, method)(*args)
    return ledger


def expected_shares(amount, shares):
    """The rounding rule, taken from the spec."""
    total = sum(shares.values())
    result = {name: amount * weight // total for name, weight in shares.items()}
    for name in sorted(shares)[: amount - sum(result.values())]:
        result[name] += 1
    return result


def deltas(before, after):
    return {n: after.get(n, 0) - before.get(n, 0) for n in before.keys() | after.keys()}


def shares_charged(amount, shares):
    """Each person's share as the module charges it, read through a payer outside the split."""
    payer = "".join(shares) + "payer"
    ledger = Ledger()
    ledger.add_expense(payer, amount, shares)
    balances = ledger.balances()
    assert balances[payer] == amount
    return {name: -balances[name] for name in shares}


@settings(max_examples=300)
@given(histories)
def test_rule_01_balances_add_to_zero(history):
    ledger = Ledger()
    for method, args in history:
        getattr(ledger, method)(*args)
        assert sum(ledger.balances().values()) == 0


@settings(max_examples=300)
@given(positive, share_maps)
def test_rule_02_shares_add_to_amount(amount, shares):
    charged = shares_charged(amount, shares)
    assert sum(charged.values()) == amount


@settings(max_examples=300)
@given(positive, st.lists(names, min_size=2, max_size=8, unique=True), positive, share_maps)
def test_rule_03_equal_weights_differ_by_at_most_one(amount, equal, weight, others):
    shares = {**others, **{name: weight for name in equal}}
    charged = shares_charged(amount, shares)
    values = [charged[name] for name in equal]
    assert max(values) - min(values) <= 1


@settings(max_examples=300)
@given(positive, share_maps, st.data())
def test_rule_04_leftover_follows_name_order(amount, shares, data):
    reordered = dict(data.draw(st.permutations(list(shares.items()))))
    expected = expected_shares(amount, shares)
    assert shares_charged(amount, shares) == expected
    assert shares_charged(amount, reordered) == expected
    assert shares_charged(amount, MappingProxyType(reordered)) == expected


@settings(max_examples=300)
@given(histories, expenses, st.booleans(), positive)
def test_rule_05_payer_gains_amount_minus_own_share(history, expense, include_payer, weight):
    payer, amount, shares = expense
    shares = dict(shares)
    if include_payer:
        shares[payer] = weight
    ledger = build(history)
    before = ledger.balances()
    ledger.add_expense(payer, amount, shares)
    own = expected_shares(amount, shares).get(payer, 0)
    assert deltas(before, ledger.balances())[payer] == amount - own


@settings(max_examples=300)
@given(histories, expenses)
def test_rule_06_outsiders_are_unaffected(history, expense):
    payer, amount, shares = expense
    ledger = build(history)
    before = ledger.balances()
    ledger.add_expense(payer, amount, shares)
    after = ledger.balances()
    involved = {payer, *shares}
    assert {n: v for n, v in after.items() if n not in involved} == {
        n: v for n, v in before.items() if n not in involved
    }
    assert after.keys() == before.keys() | involved


@settings(max_examples=300)
@given(st.lists(expenses, max_size=8), st.data())
def test_rule_07_expense_order_does_not_matter(items, data):
    reordered = data.draw(st.permutations(items))
    first = build([("add_expense", e) for e in items])
    second = build([("add_expense", e) for e in reordered])
    assert first.balances() == second.balances()


@settings(max_examples=300)
@given(histories, expenses, not_positive, names, st.sampled_from(["amount", "weight", "empty"]))
def test_rule_08_bad_expenses_are_rejected(history, expense, bad, bad_name, fault):
    payer, amount, shares = expense
    shares = dict(shares)
    if fault == "amount":
        amount = bad
    elif fault == "weight":
        shares[bad_name] = bad
    else:
        shares = {}
    ledger = build(history)
    before = ledger.balances()
    payments = ledger.simplify()
    with pytest.raises(ValueError):
        ledger.add_expense(payer, amount, shares)
    assert ledger.balances() == before
    assert ledger.simplify() == payments


@settings(max_examples=300)
@given(histories, settlements, not_positive, names)
def test_rule_09_settlement(history, settlement, bad, other):
    from_, to, amount = settlement
    ledger = build(history)
    before = ledger.balances()

    for args in [(from_, to, bad), (other, other, amount), (other, other, bad)]:
        with pytest.raises(ValueError):
            ledger.settle(*args)
        assert ledger.balances() == before

    ledger.settle(from_, to, amount)
    after = ledger.balances()
    assert after.keys() == before.keys() | {from_, to}
    changed = {n: d for n, d in deltas(before, after).items() if d}
    assert changed == {from_: amount, to: -amount}


@settings(max_examples=500)
@given(histories)
def test_rule_10_simplify_payments_settle_everything(history):
    ledger = build(history)
    for from_, to, amount in ledger.simplify():
        assert from_ != to
        assert amount > 0
        ledger.settle(from_, to, amount)
    assert all(value == 0 for value in ledger.balances().values())


@settings(max_examples=500)
@given(histories, st.booleans())
def test_rule_11_payment_count_is_bounded(history, zero_out):
    ledger = build(history)
    if zero_out:
        # Reach the all-zero state without relying on simplify().
        for name, value in ledger.balances().items():
            if name != "bank" and value < 0:
                ledger.settle(name, "bank", -value)
            elif name != "bank" and value > 0:
                ledger.settle("bank", name, value)
    nonzero = sum(1 for value in ledger.balances().values() if value)
    payments = ledger.simplify()
    if nonzero == 0:
        assert payments == []
    else:
        assert len(payments) <= nonzero - 1


@settings(max_examples=300)
@given(histories, names, st.integers())
def test_rule_12_reads_do_not_change_ledger(history, name, value):
    ledger = build(history)
    untouched = build(history)

    balances = ledger.balances()
    payments = ledger.simplify()
    assert ledger.balances() == untouched.balances()

    balances[name] = value
    balances.clear()
    payments.append((name, name, value))
    payments.clear()
    assert ledger.balances() == untouched.balances()
    assert ledger.simplify() == untouched.simplify()
