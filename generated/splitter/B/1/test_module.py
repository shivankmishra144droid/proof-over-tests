"""One Hypothesis property test per numbered rule in spec.md."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from module import Ledger

# A small pool makes people recur across calls; free text covers odd strings.
names = st.one_of(st.sampled_from(["a", "b", "c", "d", "B", "aa", "é", ""]), st.text(max_size=4))
amounts = st.one_of(st.integers(1, 20), st.integers(1, 10**30))
weights = st.one_of(st.integers(1, 4), st.integers(1, 10**30))
non_positive = st.one_of(st.just(0), st.integers(max_value=0))
share_maps = st.dictionaries(names, weights, min_size=1, max_size=6)

expenses = st.tuples(names, amounts, share_maps)
settlements = st.tuples(names, names, amounts).filter(lambda s: s[0] != s[1])
operations = st.lists(
    st.one_of(
        st.tuples(st.just("add_expense"), expenses),
        st.tuples(st.just("settle"), settlements),
    ),
    max_size=8,
)


def build(ops):
    ledger = Ledger()
    for method, args in ops:
        getattr(ledger, method)(*args)
    return ledger


def outsider(shares):
    """A name that is not in shares."""
    name = "payer"
    while name in shares:
        name += "!"
    return name


def shares_of(amount, shares):
    """Each person's share as charged by the module, seen through an outside payer."""
    ledger = Ledger()
    ledger.add_expense(outsider(shares), amount, shares)
    balances = ledger.balances()
    return {name: -balances[name] for name in shares}


def rounded(amount, shares):
    """The rounding paragraph of the spec."""
    total = sum(shares.values())
    owed = {name: amount * weight // total for name, weight in shares.items()}
    for name in sorted(shares)[: amount - sum(owed.values())]:
        owed[name] += 1
    return owed


def changes(before, after):
    return {name: after.get(name, 0) - before.get(name, 0) for name in before.keys() | after.keys()}


@given(operations)
def test_rule_01_balances_sum_to_zero(ops):
    ledger = Ledger()
    for method, args in ops:
        getattr(ledger, method)(*args)
        assert sum(ledger.balances().values()) == 0


@given(amounts, share_maps)
def test_rule_02_shares_sum_to_amount(amount, shares):
    charged = shares_of(amount, shares)
    assert sum(charged.values()) == amount
    assert all(share >= 0 for share in charged.values())


@given(amounts, st.dictionaries(names, st.integers(1, 3), min_size=2, max_size=8))
def test_rule_03_equal_weights_differ_by_at_most_one(amount, shares):
    charged = shares_of(amount, shares)
    for weight in set(shares.values()):
        group = [charged[name] for name, w in shares.items() if w == weight]
        assert max(group) - min(group) <= 1


@given(amounts, share_maps, st.data())
def test_rule_04_leftover_follows_name_order(amount, shares, data):
    reordered = dict(data.draw(st.permutations(list(shares.items()))))
    assert shares_of(amount, shares) == rounded(amount, shares)
    assert shares_of(amount, reordered) == rounded(amount, shares)


@given(operations, amounts, share_maps, st.data())
def test_rule_05_payer_rises_by_amount_minus_own_share(ops, amount, shares, data):
    payer = data.draw(st.one_of(st.sampled_from(sorted(shares)), names))
    ledger = build(ops)
    before = ledger.balances()
    ledger.add_expense(payer, amount, shares)
    own = rounded(amount, shares).get(payer, 0)
    assert ledger.balances()[payer] - before.get(payer, 0) == amount - own


@given(operations, expenses)
def test_rule_06_others_are_unaffected_by_an_expense(ops, expense):
    payer, amount, shares = expense
    involved = {payer, *shares}
    ledger = build(ops)
    before = ledger.balances()
    ledger.add_expense(payer, amount, shares)
    after = ledger.balances()
    assert after.keys() == before.keys() | involved
    for name in after.keys() - involved:
        assert after[name] == before[name]


@given(st.lists(expenses, max_size=8), st.data())
def test_rule_07_expense_order_does_not_matter(items, data):
    reordered = data.draw(st.permutations(items))
    first = build([("add_expense", e) for e in items])
    second = build([("add_expense", e) for e in reordered])
    assert first.balances() == second.balances()


@st.composite
def bad_expenses(draw):
    payer, amount, shares = draw(expenses)
    fault = draw(st.sampled_from(["amount", "weight", "empty"]))
    if fault == "amount":
        amount = draw(non_positive)
    elif fault == "weight":
        shares[draw(names)] = draw(non_positive)
    else:
        shares = {}
    return payer, amount, shares


@given(operations, bad_expenses())
def test_rule_08_bad_expense_is_rejected(ops, expense):
    ledger = build(ops)
    before = ledger.balances()
    with pytest.raises(ValueError):
        ledger.add_expense(*expense)
    assert ledger.balances() == before


@given(operations, names, names, st.one_of(amounts, non_positive))
def test_rule_09_settlement(ops, from_, to, amount):
    ledger = build(ops)
    before = ledger.balances()
    if from_ == to or amount <= 0:
        with pytest.raises(ValueError):
            ledger.settle(from_, to, amount)
        assert ledger.balances() == before
    else:
        ledger.settle(from_, to, amount)
        expected = {name: 0 for name in before.keys() | {from_, to}}
        expected[from_] = amount
        expected[to] = -amount
        assert changes(before, ledger.balances()) == expected

    # Settling with yourself is always tried, since random names rarely collide.
    unchanged = ledger.balances()
    with pytest.raises(ValueError):
        ledger.settle(from_, from_, amount)
    assert ledger.balances() == unchanged


@given(operations)
def test_rule_10_simplify_payments_clear_all_balances(ops):
    ledger = build(ops)
    for from_, to, amount in ledger.simplify():
        assert amount > 0
        assert from_ != to
        ledger.settle(from_, to, amount)
    assert all(balance == 0 for balance in ledger.balances().values())


@given(operations, st.booleans())
def test_rule_11_simplify_payment_count(ops, clear):
    ledger = build(ops)
    if clear:  # reach the all-zero case without relying on simplify()
        for name, balance in ledger.balances().items():
            hub = outsider({name: 1})
            if balance < 0:
                ledger.settle(name, hub, -balance)
            elif balance > 0:
                ledger.settle(hub, name, balance)
    nonzero = sum(1 for balance in ledger.balances().values() if balance)
    assert len(ledger.simplify()) <= max(nonzero - 1, 0)


@given(operations)
def test_rule_12_reading_never_changes_the_ledger(ops):
    ledger = build(ops)
    balances = ledger.balances()
    payments = ledger.simplify()
    expected_balances = dict(balances)
    expected_payments = list(payments)
    assert ledger.balances() == expected_balances

    for name in balances:
        balances[name] += 1
    balances["intruder"] = 5
    payments.reverse()
    payments.append(("x", "y", 1))
    assert ledger.balances() == expected_balances
    assert ledger.simplify() == expected_payments

    balances.clear()
    payments.clear()
    assert ledger.balances() == expected_balances
    assert ledger.simplify() == expected_payments
