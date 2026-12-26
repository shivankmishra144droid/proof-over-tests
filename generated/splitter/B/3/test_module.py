import pytest
from hypothesis import given
from hypothesis import strategies as st

from module import Ledger

# A small pool makes overlaps likely; mixed case and non-ASCII exercise string order.
names = st.sampled_from(["", "a", "aa", "b", "B", "c", "Z", "é"])
amounts = st.one_of(st.integers(1, 50), st.integers(1, 10**20))
weights = st.one_of(st.integers(1, 3), st.integers(1, 10**18))
shares_maps = st.dictionaries(names, weights, min_size=1, max_size=8)
non_positive = st.one_of(st.just(0), st.integers(max_value=-1))

expenses = st.tuples(names, amounts, shares_maps)
settlements = st.tuples(names, names, amounts).filter(lambda s: s[0] != s[1])
operations = st.one_of(
    st.tuples(st.just("add_expense"), expenses),
    st.tuples(st.just("settle"), settlements),
)
histories = st.lists(operations, max_size=8)


def build(history):
    ledger = Ledger()
    for method, args in history:
        getattr(ledger, method)(*args)
    return ledger


def expected_shares(amount, shares):
    """The spec's rounding rule."""
    total = sum(shares.values())
    owed = {name: amount * weight // total for name, weight in shares.items()}
    for name in sorted(shares)[: amount - sum(owed.values())]:
        owed[name] += 1
    return owed


def shares_charged(payer, amount, shares):
    """Each person's share, read back from a fresh ledger."""
    ledger = Ledger()
    ledger.add_expense(payer, amount, shares)
    balances = ledger.balances()
    return {
        name: (amount if name == payer else 0) - balances[name] for name in shares
    }


def settle_all(ledger):
    for payment in ledger.simplify():
        ledger.settle(*payment)


@given(histories)
def test_rule_01_balances_sum_to_zero(history):
    ledger = Ledger()
    for method, args in history:
        getattr(ledger, method)(*args)
        assert sum(ledger.balances().values()) == 0


@given(expenses)
def test_rule_02_shares_add_up_to_amount(expense):
    payer, amount, shares = expense
    assert sum(shares_charged(payer, amount, shares).values()) == amount


@given(
    names,
    amounts,
    st.dictionaries(names, st.integers(1, 3), min_size=2, max_size=8),
)
def test_rule_03_equal_weights_differ_by_at_most_one(payer, amount, shares):
    charged = shares_charged(payer, amount, shares)
    for weight in set(shares.values()):
        group = [charged[name] for name in shares if shares[name] == weight]
        assert max(group) - min(group) <= 1


@given(expenses, st.data())
def test_rule_04_leftover_follows_name_order(expense, data):
    payer, amount, shares = expense
    reordered = dict(data.draw(st.permutations(list(shares.items()))))
    expected = expected_shares(amount, shares)
    assert shares_charged(payer, amount, shares) == expected
    assert shares_charged(payer, amount, reordered) == expected


@given(histories, expenses)
def test_rule_05_payer_rises_by_amount_minus_own_share(history, expense):
    payer, amount, shares = expense
    ledger = build(history)
    before = ledger.balances().get(payer, 0)
    ledger.add_expense(payer, amount, shares)
    own = expected_shares(amount, shares).get(payer, 0)
    assert ledger.balances()[payer] - before == amount - own


@given(histories, expenses)
def test_rule_06_bystanders_are_unaffected(history, expense):
    payer, amount, shares = expense
    ledger = build(history)
    before = ledger.balances()
    ledger.add_expense(payer, amount, shares)
    after = ledger.balances()
    involved = {payer, *shares}
    assert {n: v for n, v in after.items() if n not in involved} == {
        n: v for n, v in before.items() if n not in involved
    }


@given(st.lists(expenses, max_size=8), st.data())
def test_rule_07_expense_order_does_not_change_balances(added, data):
    reordered = data.draw(st.permutations(added))
    first = build([("add_expense", e) for e in added])
    second = build([("add_expense", e) for e in reordered])
    assert first.balances() == second.balances()


@st.composite
def bad_expenses(draw):
    payer, amount, shares = draw(expenses)
    fault = draw(st.sampled_from(["amount", "weight", "empty"]))
    if fault == "amount":
        amount = draw(non_positive)
    elif fault == "weight":
        shares = {**shares, draw(names): draw(non_positive)}
    else:
        shares = {}
    return payer, amount, shares


@given(histories, bad_expenses())
def test_rule_08_bad_expense_is_rejected_and_changes_nothing(history, expense):
    ledger = build(history)
    balances, payments = ledger.balances(), ledger.simplify()
    with pytest.raises(ValueError):
        ledger.add_expense(*expense)
    assert ledger.balances() == balances
    assert ledger.simplify() == payments


@given(histories, settlements, names, amounts, non_positive)
def test_rule_09_settlement(history, settlement, self_name, self_amount, bad_amount):
    from_, to, amount = settlement
    ledger = build(history)
    before = ledger.balances()
    ledger.settle(from_, to, amount)
    expected = dict(before)
    expected[from_] = expected.get(from_, 0) + amount
    expected[to] = expected.get(to, 0) - amount
    assert ledger.balances() == expected

    for bad in [
        (self_name, self_name, self_amount),
        (from_, to, bad_amount),
    ]:
        with pytest.raises(ValueError):
            ledger.settle(*bad)
        assert ledger.balances() == expected


@given(histories)
def test_rule_10_simplify_payments_clear_all_balances(history):
    ledger = build(history)
    for from_, to, amount in ledger.simplify():
        assert amount > 0
        assert from_ != to
        ledger.settle(from_, to, amount)
    assert all(value == 0 for value in ledger.balances().values())


@given(histories, st.booleans())
def test_rule_11_simplify_payment_count(history, clear_first):
    ledger = build(history)
    if clear_first:
        settle_all(ledger)
    non_zero = sum(1 for value in ledger.balances().values() if value)
    payments = ledger.simplify()
    if non_zero == 0:
        assert payments == []
    else:
        assert len(payments) <= non_zero - 1


@given(histories, names, st.integers())
def test_rule_12_reads_and_edits_of_results_change_nothing(history, name, value):
    ledger = build(history)
    balances = ledger.balances()
    payments = ledger.simplify()
    original_balances = dict(balances)
    original_payments = list(payments)

    balances[name] = value
    balances.clear()
    payments.append((name, name, value))
    payments.clear()

    assert ledger.balances() == original_balances
    assert ledger.simplify() == original_payments
