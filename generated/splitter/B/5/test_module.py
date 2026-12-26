"""One Hypothesis property test per numbered rule in spec.md."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from module import Ledger

# A small pool, so that people overlap often. Mixed case and non-ASCII names
# make Python string order differ from alphabetical or locale order.
NAMES = ["a", "A", "b", "B", "aa", "Z", "z", "é", "10", "9", "", "\uffff", "\U0001f600"]
# Never part of NAMES, so it can pay without having a share.
OUTSIDER = "outsider"

names = st.sampled_from(NAMES)
positive = st.one_of(st.integers(1, 20), st.integers(1, 10**30))
not_positive = st.one_of(st.just(0), st.integers(-(10**30), -1))
share_maps = st.dictionaries(names, positive, min_size=1, max_size=8)
expenses = st.tuples(names, positive, share_maps)
settlements = st.tuples(
    st.lists(names, min_size=2, max_size=2, unique=True), positive
)
operations = st.lists(
    st.one_of(
        st.tuples(st.just("expense"), expenses),
        st.tuples(st.just("settle"), settlements),
    ),
    max_size=10,
)


def apply(ledger, operation):
    kind, args = operation
    if kind == "expense":
        ledger.add_expense(*args)
    else:
        (from_, to), amount = args
        ledger.settle(from_, to, amount)


def build(history):
    ledger = Ledger()
    for operation in history:
        apply(ledger, operation)
    return ledger


def spec_shares(amount, shares):
    """The rounding paragraph of the spec."""
    total = sum(shares.values())
    owed = {name: amount * weight // total for name, weight in shares.items()}
    for name in sorted(shares)[: amount - sum(owed.values())]:
        owed[name] += 1
    return owed


def observed_shares(amount, shares):
    """Shares as seen through balances(), using a payer who has no share."""
    ledger = Ledger()
    ledger.add_expense(OUTSIDER, amount, shares)
    balances = ledger.balances()
    return {name: -balances[name] for name in shares}


@given(operations)
def test_rule_01_balances_sum_to_zero(history):
    ledger = Ledger()
    assert sum(ledger.balances().values()) == 0
    for operation in history:
        apply(ledger, operation)
        assert sum(ledger.balances().values()) == 0


@given(positive, share_maps)
def test_rule_02_shares_add_up_to_amount(amount, shares):
    owed = observed_shares(amount, shares)
    assert sum(owed.values()) == amount
    assert all(share >= 0 for share in owed.values())


@given(positive, st.lists(names, min_size=2, max_size=8, unique=True), positive, share_maps)
def test_rule_03_equal_weights_differ_by_at_most_one(amount, equals, weight, others):
    shares = {**others, **dict.fromkeys(equals, weight)}
    owed = observed_shares(amount, shares)
    for value in set(shares.values()):
        group = [owed[name] for name, w in shares.items() if w == value]
        assert max(group) - min(group) <= 1


@given(positive, share_maps, st.data())
def test_rule_04_leftover_follows_name_order(amount, shares, data):
    order = data.draw(st.permutations(list(shares)))
    reordered = {name: shares[name] for name in order}
    expected = spec_shares(amount, shares)
    assert observed_shares(amount, shares) == expected
    assert observed_shares(amount, reordered) == expected


@given(operations, expenses)
def test_rule_05_payer_rises_by_amount_minus_own_share(history, expense):
    payer, amount, shares = expense
    ledger = build(history)
    before = ledger.balances().get(payer, 0)
    ledger.add_expense(payer, amount, shares)
    own = spec_shares(amount, shares).get(payer, 0)
    assert ledger.balances()[payer] - before == amount - own


@given(operations, expenses)
def test_rule_06_bystanders_are_unaffected(history, expense):
    payer, amount, shares = expense
    ledger = build(history)
    before = ledger.balances()
    ledger.add_expense(payer, amount, shares)
    after = ledger.balances()
    involved = {payer, *shares}
    assert set(after) == set(before) | involved
    for name in set(before) - involved:
        assert after[name] == before[name]


@given(st.lists(expenses, max_size=8), st.data())
def test_rule_07_expense_order_does_not_matter(added, data):
    reordered = data.draw(st.permutations(added))
    first = build([("expense", e) for e in added])
    second = build([("expense", e) for e in reordered])
    assert first.balances() == second.balances()


@given(operations, expenses, not_positive, names, st.data())
def test_rule_08_bad_expenses_are_rejected(history, expense, bad, bad_name, data):
    payer, amount, shares = expense
    ledger = build(history)
    before = ledger.balances()
    bad_shares = {**shares, bad_name: bad}
    order = data.draw(st.permutations(list(bad_shares)))
    calls = [
        (payer, bad, shares),
        (payer, amount, {name: bad_shares[name] for name in order}),
        (payer, amount, {}),
    ]
    for call in calls:
        with pytest.raises(ValueError):
            ledger.add_expense(*call)
        assert ledger.balances() == before


@given(operations, settlements, names, positive, not_positive)
def test_rule_09_settlement_moves_exactly_the_amount(
    history, settlement, loner, amount, bad
):
    (from_, to), paid = settlement
    ledger = build(history)
    before = ledger.balances()
    ledger.settle(from_, to, paid)
    expected = dict(before)
    expected[from_] = expected.get(from_, 0) + paid
    expected[to] = expected.get(to, 0) - paid
    assert ledger.balances() == expected

    for call in [(loner, loner, amount), (from_, to, bad), (loner, loner, bad)]:
        with pytest.raises(ValueError):
            ledger.settle(*call)
        assert ledger.balances() == expected


@given(operations)
def test_rule_10_recording_simplify_payments_clears_everyone(history):
    ledger = build(history)
    for from_, to, amount in ledger.simplify():
        assert amount > 0
        assert from_ != to
        ledger.settle(from_, to, amount)
    assert all(balance == 0 for balance in ledger.balances().values())


@given(operations)
def test_rule_11_simplify_uses_few_payments(history):
    ledger = build(history)
    nonzero = sum(1 for balance in ledger.balances().values() if balance)
    assert len(ledger.simplify()) <= max(nonzero - 1, 0)

    # Clear every balance through one hub, without relying on simplify().
    for name, balance in ledger.balances().items():
        if balance < 0:
            ledger.settle(name, OUTSIDER, -balance)
        elif balance > 0:
            ledger.settle(OUTSIDER, name, balance)
    assert not any(ledger.balances().values())
    assert ledger.simplify() == []


@given(operations, positive, st.booleans())
def test_rule_12_reading_and_editing_results_changes_nothing(history, junk, clear):
    ledger = build(history)
    untouched = build(history)

    balances = ledger.balances()
    payments = ledger.simplify()
    if clear:
        balances.clear()
        payments.clear()
    else:
        for name in balances:
            balances[name] += junk
        balances[OUTSIDER] = junk
        payments.reverse()
        payments.append((OUTSIDER, "a", junk))

    assert ledger.balances() == untouched.balances()
    assert ledger.simplify() == untouched.simplify()
    assert ledger.balances() == untouched.balances()
