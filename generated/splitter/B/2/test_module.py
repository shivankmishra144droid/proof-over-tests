"""One Hypothesis property test per numbered rule in spec.md."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from module import Ledger

# A small pool forces overlap between people; free text covers odd string orderings.
names = st.sampled_from(["a", "b", "c", "d", "A", "B", "aa", "Z", "é", ""]) | st.text(max_size=3)
amounts = st.integers(1, 30) | st.integers(1, 10**20)
weights = st.integers(1, 5) | st.integers(1, 10**20)
non_positive = st.just(0) | st.integers(-(10**20), -1)
share_maps = st.dictionaries(names, weights, min_size=1, max_size=7)

expenses = st.tuples(names, amounts, share_maps)
settlements = st.tuples(names, names, amounts).filter(lambda s: s[0] != s[1])
operations = st.lists(
    st.tuples(st.just("expense"), expenses) | st.tuples(st.just("settle"), settlements),
    max_size=8,
)


def build(ops):
    ledger = Ledger()
    for kind, args in ops:
        if kind == "expense":
            ledger.add_expense(*args)
        else:
            ledger.settle(*args)
    return ledger


def outsider(taken):
    """A name that is not in `taken`."""
    name = "outsider"
    while name in taken:
        name += "!"
    return name


def shares_of(amount, shares):
    """Each person's share of one expense, read back through the public interface."""
    payer = outsider(shares)
    ledger = Ledger()
    ledger.add_expense(payer, amount, shares)
    balances = ledger.balances()
    return {name: -balances[name] for name in shares}


def expected_shares(amount, shares):
    """The rounding rule exactly as the spec words it."""
    total = sum(shares.values())
    result = {name: amount * weight // total for name, weight in shares.items()}
    for name in sorted(shares)[: amount - sum(result.values())]:
        result[name] += 1
    return result


def deltas(before, after):
    return {
        name: after.get(name, 0) - before.get(name, 0)
        for name in before.keys() | after.keys()
    }


@given(operations)
def test_rule_01_balances_sum_to_zero(ops):
    ledger = Ledger()
    assert sum(ledger.balances().values()) == 0
    for kind, args in ops:
        if kind == "expense":
            ledger.add_expense(*args)
        else:
            ledger.settle(*args)
        assert sum(ledger.balances().values()) == 0


@given(amounts, share_maps)
def test_rule_02_shares_sum_to_amount(amount, shares):
    assert sum(shares_of(amount, shares).values()) == amount


@given(amounts, share_maps, weights, st.lists(names, min_size=2, max_size=7, unique=True))
def test_rule_03_equal_weights_differ_by_at_most_one(amount, others, weight, equals):
    shares = {**others, **dict.fromkeys(equals, weight)}
    result = shares_of(amount, shares)
    equal_shares = [result[name] for name in equals]
    assert max(equal_shares) - min(equal_shares) <= 1


@given(amounts, share_maps, st.data())
def test_rule_04_leftover_follows_name_order(amount, shares, data):
    reordered = dict(data.draw(st.permutations(list(shares.items()))))
    expected = expected_shares(amount, shares)
    assert shares_of(amount, shares) == expected
    assert shares_of(amount, reordered) == expected


@given(operations, names, amounts, share_maps, st.booleans(), weights)
def test_rule_05_payer_gains_amount_minus_own_share(
    ops, payer, amount, shares, payer_shares, payer_weight
):
    shares = {name: w for name, w in shares.items() if name != payer}
    if payer_shares or not shares:
        shares[payer] = payer_weight
    ledger = build(ops)
    before = ledger.balances()
    ledger.add_expense(payer, amount, shares)
    own = expected_shares(amount, shares).get(payer, 0)
    assert ledger.balances()[payer] - before.get(payer, 0) == amount - own


@given(operations, expenses, st.lists(names, max_size=5))
def test_rule_06_uninvolved_people_are_unaffected(ops, expense, bystanders):
    payer, amount, shares = expense
    involved = {payer, *shares}
    ledger = build(ops)
    for name in bystanders:
        if name not in involved:
            ledger.settle(name, outsider(involved | {name}), 1)
    before = ledger.balances()
    ledger.add_expense(payer, amount, shares)
    after = ledger.balances()
    assert {n: v for n, v in after.items() if n not in involved} == {
        n: v for n, v in before.items() if n not in involved
    }


@given(st.lists(expenses, max_size=8), st.data())
def test_rule_07_expense_order_does_not_matter(items, data):
    reordered = data.draw(st.permutations(items))
    first = build([("expense", e) for e in items])
    second = build([("expense", e) for e in reordered])
    assert first.balances() == second.balances()


@given(operations, expenses, non_positive, names, st.data())
def test_rule_08_bad_expenses_are_rejected(ops, expense, bad, bad_name, data):
    payer, amount, shares = expense
    bad_shares = {**shares, bad_name: bad}
    bad_shares = dict(data.draw(st.permutations(list(bad_shares.items()))))
    ledger = build(ops)
    before = ledger.balances()
    for args in [(payer, bad, shares), (payer, amount, bad_shares), (payer, amount, {})]:
        with pytest.raises(ValueError):
            ledger.add_expense(*args)
        assert ledger.balances() == before


@given(operations, settlements, non_positive)
def test_rule_09_settlement_moves_exactly_the_amount(ops, settlement, bad):
    from_, to, amount = settlement
    ledger = build(ops)
    before = ledger.balances()
    ledger.settle(from_, to, amount)
    after = ledger.balances()
    changed = {name: d for name, d in deltas(before, after).items() if d}
    assert changed == {from_: amount, to: -amount}

    for args in [(from_, from_, amount), (from_, to, bad), (from_, from_, bad)]:
        with pytest.raises(ValueError):
            ledger.settle(*args)
        assert ledger.balances() == after


@given(operations)
def test_rule_10_recording_simplify_payments_clears_balances(ops):
    ledger = build(ops)
    for from_, to, amount in ledger.simplify():
        assert amount > 0
        assert from_ != to
        ledger.settle(from_, to, amount)
    assert all(balance == 0 for balance in ledger.balances().values())


@settings(max_examples=300)
@given(operations, st.booleans())
def test_rule_11_simplify_payment_count_is_bounded(ops, clear):
    ledger = build(ops)
    if clear:
        # Zero everyone through one hub person, without relying on simplify().
        balances = ledger.balances()
        hub = outsider(balances)
        for name, balance in balances.items():
            if balance < 0:
                ledger.settle(name, hub, -balance)
            elif balance > 0:
                ledger.settle(hub, name, balance)
    nonzero = sum(1 for balance in ledger.balances().values() if balance)
    payments = ledger.simplify()
    if nonzero == 0:
        assert payments == []
    else:
        assert len(payments) <= nonzero - 1


@given(operations)
def test_rule_12_reading_never_changes_the_ledger(ops):
    ledger = build(ops)
    expected = build(ops).balances()

    first = ledger.balances()
    assert first == expected
    first.clear()
    first["intruder"] = 1
    assert ledger.balances() == expected

    payments = ledger.simplify()
    assert ledger.balances() == expected
    payments.clear()
    payments.append(("x", "y", 1))
    assert ledger.balances() == expected

    # If the edited list had leaked back in, these payments would not clear the ledger.
    for from_, to, amount in ledger.simplify():
        ledger.settle(from_, to, amount)
    assert not any(ledger.balances().values())
