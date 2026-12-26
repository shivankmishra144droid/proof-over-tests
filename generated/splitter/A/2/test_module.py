"""Tests for splitter.Ledger, written against spec.md."""

from types import MappingProxyType

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from module import Ledger

# Case and non-ASCII variety so "ascending Python string order" is really checked.
NAMES = ["", "A", "B", "Zed", "a", "amy", "bob", "é", "10", "9"]

names = st.sampled_from(NAMES)
amounts = st.one_of(st.integers(1, 200), st.integers(1, 10**30))
weights = st.one_of(st.integers(1, 6), st.integers(1, 10**20))
share_maps = st.dictionaries(names, weights, min_size=1, max_size=len(NAMES))
expenses = st.tuples(names, amounts, share_maps)
settlements = st.tuples(names, names, amounts).filter(lambda s: s[0] != s[1])
operations = st.lists(
    st.one_of(
        st.tuples(st.just("expense"), expenses),
        st.tuples(st.just("settle"), settlements),
    ),
    max_size=15,
)


def expected_shares(amount, shares):
    """The spec's rounding rule, stated directly."""
    total = sum(shares.values())
    out = {n: amount * w // total for n, w in shares.items()}
    for n in sorted(shares)[: amount - sum(out.values())]:
        out[n] += 1
    return out


def build(ops):
    """Run the operations, returning the ledger and an independent model."""
    ledger, model = Ledger(), {}
    for kind, args in ops:
        if kind == "expense":
            payer, amount, shares = args
            ledger.add_expense(payer, amount, shares)
            model[payer] = model.get(payer, 0) + amount
            for n, share in expected_shares(amount, shares).items():
                model[n] = model.get(n, 0) - share
        else:
            from_, to, amount = args
            ledger.settle(from_, to, amount)
            model[from_] = model.get(from_, 0) + amount
            model[to] = model.get(to, 0) - amount
    return ledger, model


def check_simplify(ledger):
    """Rules 10 and 11. Settles the ledger as a side effect."""
    before = ledger.balances()
    payments = ledger.simplify()
    nonzero = sum(1 for v in before.values() if v)
    assert isinstance(payments, list)
    assert len(payments) <= max(nonzero - 1, 0)
    for payment in payments:
        assert isinstance(payment, tuple) and len(payment) == 3
        from_, to, amount = payment
        assert from_ != to
        assert type(amount) is int and amount > 0
        ledger.settle(from_, to, amount)
    assert ledger.balances() == dict.fromkeys(before, 0)
    assert ledger.simplify() == []


# --- examples -----------------------------------------------------------------

def test_empty_ledger():
    ledger = Ledger()
    assert ledger.balances() == {}
    assert ledger.simplify() == []


def test_ledgers_are_independent():
    first, second = Ledger(), Ledger()
    first.settle("a", "b", 1)
    assert second.balances() == {}


def test_return_values_are_none():
    ledger = Ledger()
    assert ledger.add_expense("a", 10, {"b": 1}) is None
    assert ledger.settle("b", "a", 10) is None


@pytest.mark.parametrize(
    "amount, shares, expected",
    [
        (100, {"a": 1, "b": 1, "c": 1}, {"a": 34, "b": 33, "c": 33}),
        (101, {"c": 1, "b": 1, "a": 1}, {"a": 34, "b": 34, "c": 33}),
        (1, {"b": 1, "a": 1}, {"a": 1, "b": 0}),
        (1, {"a": 1, "B": 1}, {"B": 1, "a": 0}),
        (10, {"a": 1, "b": 2}, {"a": 4, "b": 6}),
        (5, {"a": 1, "b": 1000}, {"a": 1, "b": 4}),
        (10**30 + 1, {"a": 1, "b": 1}, {"a": 5 * 10**29 + 1, "b": 5 * 10**29}),
    ],
)
def test_rounding(amount, shares, expected):
    ledger = Ledger()
    ledger.add_expense("payer", amount, shares)
    assert ledger.balances() == {"payer": amount, **{n: -s for n, s in expected.items()}}


def test_payer_in_shares():
    ledger = Ledger()
    ledger.add_expense("a", 90, {"a": 1, "b": 1, "c": 1})
    assert ledger.balances() == {"a": 60, "b": -30, "c": -30}


def test_zero_balances_are_listed():
    ledger = Ledger()
    ledger.add_expense("solo", 50, {"solo": 3})
    ledger.add_expense("p", 1, {"a": 1, "b": 1})
    assert ledger.balances() == {"solo": 0, "p": 1, "a": -1, "b": 0}


def test_accepts_non_dict_mapping_and_does_not_keep_or_edit_it():
    shares = {"b": 1, "a": 1}
    ledger = Ledger()
    ledger.add_expense("p", 3, MappingProxyType(shares))
    assert shares == {"b": 1, "a": 1}
    shares["a"] = 100
    assert ledger.balances() == {"p": 3, "a": -2, "b": -1}


def test_overpaying_is_allowed():
    ledger = Ledger()
    ledger.add_expense("a", 10, {"b": 1})
    ledger.settle("b", "a", 25)
    assert ledger.balances() == {"a": -15, "b": 15}
    assert ledger.simplify() == [("a", "b", 15)]


# --- rejection ----------------------------------------------------------------

BAD_CALLS = [
    ("add_expense", ("new", 0, {"x": 1})),
    ("add_expense", ("new", -1, {"x": 1})),
    ("add_expense", ("new", 10, {})),
    ("add_expense", ("new", 10, {"x": 0})),
    ("add_expense", ("new", 10, {"x": -1})),
    ("add_expense", ("new", 10, {"x": 2, "y": 0})),
    ("add_expense", ("new", 10, {"x": 2, "y": -2})),
    ("add_expense", ("new", 10, {"x": 5, "y": -1})),
    ("settle", ("new", "new", 5)),
    ("settle", ("a", "a", 5)),
    ("settle", ("new", "other", 0)),
    ("settle", ("new", "other", -5)),
]


@pytest.mark.parametrize("method, args", BAD_CALLS)
def test_rejected_call_changes_nothing(method, args):
    ledger = Ledger()
    ledger.add_expense("a", 10, {"b": 1})
    with pytest.raises(ValueError):
        getattr(ledger, method)(*args)
    assert ledger.balances() == {"a": 10, "b": -10}
    assert ledger.simplify() == [("b", "a", 10)]


# --- properties ---------------------------------------------------------------

@settings(max_examples=1000, deadline=None)
@given(operations)
def test_balances_match_model_and_sum_to_zero(ops):
    ledger, model = build(ops)
    assert ledger.balances() == model
    assert sum(ledger.balances().values()) == 0


@settings(max_examples=2000, deadline=None)
@given(operations)
def test_simplify_settles_everything(ops):
    ledger, _ = build(ops)
    check_simplify(ledger)


@settings(max_examples=500, deadline=None)
@given(st.lists(st.integers(-20, 20), min_size=1, max_size=30))
def test_simplify_many_people(values):
    ledger = Ledger()
    for i, v in enumerate(values):
        if v > 0:
            ledger.settle(f"p{i}", "bank", v)
        elif v < 0:
            ledger.settle("bank", f"p{i}", -v)
    check_simplify(ledger)


@settings(max_examples=500, deadline=None)
@given(expenses)
def test_share_properties(expense):
    payer, amount, shares = expense
    ledger = Ledger()
    ledger.add_expense(payer, amount, shares)
    balances = ledger.balances()
    assert set(balances) == set(shares) | {payer}
    owed = {n: (amount if n == payer else 0) - balances[n] for n in shares}
    assert sum(owed.values()) == amount
    for a in shares:
        for b in shares:
            if shares[a] == shares[b]:
                assert abs(owed[a] - owed[b]) <= 1


@settings(max_examples=300, deadline=None)
@given(st.lists(expenses, max_size=8), st.data())
def test_order_of_expenses_and_shares_is_irrelevant(items, data):
    shuffled = [
        (p, a, dict(data.draw(st.permutations(list(s.items())))))
        for p, a, s in data.draw(st.permutations(items))
    ]
    first, _ = build([("expense", e) for e in items])
    second, _ = build([("expense", e) for e in shuffled])
    assert first.balances() == second.balances()


@settings(max_examples=300, deadline=None)
@given(operations)
def test_reading_never_changes_ledger(ops):
    ledger, model = build(ops)
    balances = ledger.balances()
    balances["intruder"] = 5
    balances.clear()
    payments = ledger.simplify()
    original = list(payments)
    payments.append(("x", "y", 1))
    payments.clear()
    assert ledger.balances() == model
    assert ledger.balances() is not ledger.balances()
    assert ledger.simplify() == original
