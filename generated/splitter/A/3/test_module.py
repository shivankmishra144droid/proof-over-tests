import random
from types import MappingProxyType

import pytest

from module import Ledger

# Mixed case and non-ASCII names, so that string order differs from "natural" order.
NAMES = ["Zed", "amy", "Bob", "bob", "cat", "Émile", "a", "aa", "", "10", "9"]


def shares_of(amount, shares):
    """What each person owes for one expense, observed through the public API."""
    ledger = Ledger()
    ledger.add_expense("#payer", amount, shares)
    balances = ledger.balances()
    assert balances.pop("#payer") == amount
    return {name: -value for name, value in balances.items()}


def expected_shares(amount, shares):
    total = sum(shares.values())
    owed = {n: amount * w // total for n, w in shares.items()}
    for name in sorted(shares)[: amount - sum(owed.values())]:
        owed[name] += 1
    return owed


def random_expense(rng):
    people = rng.sample(NAMES, rng.randint(1, len(NAMES)))
    shares = {p: rng.choice([1, 1, 2, 3, 7, 100]) for p in people}
    amount = rng.choice([rng.randint(1, 20), rng.randint(1, 10**7)])
    return rng.choice(NAMES), amount, shares


def random_ledger(rng):
    ledger = Ledger()
    for _ in range(rng.randint(1, 12)):
        if rng.random() < 0.75:
            ledger.add_expense(*random_expense(rng))
        else:
            from_, to = rng.sample(NAMES, 2)
            ledger.settle(from_, to, rng.randint(1, 10**6))
    return ledger


def check_simplify(ledger):
    before = ledger.balances()
    payments = ledger.simplify()
    assert ledger.balances() == before
    non_zero = sum(1 for v in before.values() if v)
    if non_zero == 0:
        assert payments == []
    else:
        assert len(payments) <= non_zero - 1
    for from_, to, amount in payments:
        assert type(amount) is int and amount > 0
        assert from_ != to
        ledger.settle(from_, to, amount)
    assert ledger.balances() == {name: 0 for name in before}


# --- empty ledger ---


def test_empty_ledger():
    ledger = Ledger()
    assert ledger.balances() == {}
    assert ledger.simplify() == []


def test_ledgers_are_independent():
    first, second = Ledger(), Ledger()
    first.settle("a", "b", 5)
    assert second.balances() == {}


# --- add_expense ---


def test_returns_none():
    ledger = Ledger()
    assert ledger.add_expense("a", 10, {"b": 1}) is None
    assert ledger.settle("b", "a", 10) is None


def test_even_split_with_payer_included():
    ledger = Ledger()
    ledger.add_expense("a", 300, {"a": 1, "b": 1, "c": 1})
    assert ledger.balances() == {"a": 200, "b": -100, "c": -100}


def test_payer_left_out_gets_no_share_and_no_leftover():
    ledger = Ledger()
    ledger.add_expense("a", 101, {"b": 1, "c": 1})
    assert ledger.balances() == {"a": 101, "b": -51, "c": -50}


def test_weighted_split():
    assert shares_of(100, {"a": 1, "b": 3}) == {"a": 25, "b": 75}


def test_leftover_goes_by_name_not_by_weight_or_remainder():
    # floors are 3 and 7; b has the larger remainder, but a comes first
    assert shares_of(11, {"b": 2, "a": 1}) == {"a": 4, "b": 7}


def test_leftover_uses_python_string_order():
    assert shares_of(1, {"a": 1, "Z": 1}) == {"Z": 1, "a": 0}
    assert shares_of(1, {"9": 1, "10": 1}) == {"10": 1, "9": 0}
    assert shares_of(1, {"é": 1, "z": 1}) == {"z": 1, "é": 0}


def test_amount_smaller_than_number_of_people_keeps_zeros():
    ledger = Ledger()
    ledger.add_expense("c", 2, {"c": 1, "b": 1, "a": 1})
    assert ledger.balances() == {"a": -1, "b": -1, "c": 2}


def test_zero_balance_people_are_listed():
    ledger = Ledger()
    ledger.add_expense("a", 50, {"a": 1})
    assert ledger.balances() == {"a": 0}
    assert ledger.simplify() == []


def test_huge_values_are_exact():
    amount = 10**30 + 1
    shares = {"a": 10**20, "b": 10**20 + 1, "c": 3}
    assert shares_of(amount, shares) == expected_shares(amount, shares)


@pytest.mark.parametrize("seed", range(500))
def test_random_expense_matches_rounding_rule(seed):
    _, amount, shares = random_expense(random.Random(seed))
    got = shares_of(amount, shares)
    assert got == expected_shares(amount, shares)
    assert sum(got.values()) == amount
    assert shares_of(amount, dict(reversed(list(shares.items())))) == got


def test_unrelated_people_are_unaffected():
    ledger = Ledger()
    ledger.settle("x", "y", 7)
    ledger.add_expense("a", 10, {"b": 1})
    assert ledger.balances() == {"x": 7, "y": -7, "a": 10, "b": -10}


@pytest.mark.parametrize("seed", range(100))
def test_expense_order_does_not_matter(seed):
    rng = random.Random(seed)
    expenses = [random_expense(rng) for _ in range(8)]
    first, second = Ledger(), Ledger()
    for expense in expenses:
        first.add_expense(*expense)
    rng.shuffle(expenses)
    for expense in expenses:
        second.add_expense(*expense)
    assert first.balances() == second.balances()
    assert sum(first.balances().values()) == 0


def test_accepts_any_mapping_and_does_not_edit_it():
    source = {"b": 1, "a": 2}
    ledger = Ledger()
    ledger.add_expense("a", 10, MappingProxyType(source))
    assert source == {"b": 1, "a": 2}
    source["c"] = 5
    assert ledger.balances() == {"a": 3, "b": -3}


# --- rejection ---


@pytest.mark.parametrize(
    "amount, shares",
    [
        (0, {"new": 1}),
        (-1, {"new": 1}),
        (10, {}),
        (10, {"new": 0}),
        (10, {"new": -1}),
        (10, {"new": 1, "other": 0}),
        (10, {"new": 2, "other": -1}),
        (10, {"new": 1, "other": -1}),  # weights total zero
        (0, {}),
    ],
)
def test_rejected_expense_changes_nothing(amount, shares):
    ledger = Ledger()
    ledger.settle("a", "b", 5)
    with pytest.raises(ValueError):
        ledger.add_expense("payer", amount, shares)
    assert ledger.balances() == {"a": 5, "b": -5}


@pytest.mark.parametrize(
    "from_, to, amount",
    [("a", "a", 5), ("new", "new", 5), ("new", "b", 0), ("a", "new", -3), ("a", "a", 0)],
)
def test_rejected_settlement_changes_nothing(from_, to, amount):
    ledger = Ledger()
    ledger.settle("a", "b", 5)
    with pytest.raises(ValueError):
        ledger.settle(from_, to, amount)
    assert ledger.balances() == {"a": 5, "b": -5}


# --- settle ---


def test_settle_moves_exact_amount_and_allows_overpaying():
    ledger = Ledger()
    ledger.add_expense("a", 100, {"b": 1, "c": 1})
    ledger.settle("b", "a", 80)
    assert ledger.balances() == {"a": 20, "b": 30, "c": -50}


def test_settle_adds_new_people():
    ledger = Ledger()
    ledger.settle("a", "b", 1)
    ledger.settle("b", "a", 1)
    assert ledger.balances() == {"a": 0, "b": 0}
    assert ledger.simplify() == []


# --- simplify and read-only behaviour ---


def test_simplify_single_debt_direction():
    ledger = Ledger()
    ledger.add_expense("a", 100, {"b": 1})
    assert ledger.simplify() == [("b", "a", 100)]


@pytest.mark.parametrize("seed", range(500))
def test_simplify_random_ledger(seed):
    ledger = random_ledger(random.Random(seed))
    assert sum(ledger.balances().values()) == 0
    check_simplify(ledger)


def test_simplify_many_people():
    ledger = Ledger()
    rng = random.Random(1)
    for i in range(300):
        ledger.settle(f"p{i}", f"p{rng.randrange(i + 1, 400)}", rng.randint(1, 1000))
    check_simplify(ledger)


def test_editing_results_does_not_change_ledger():
    ledger = Ledger()
    ledger.add_expense("a", 100, {"b": 1, "c": 1})
    balances = ledger.balances()
    payments = ledger.simplify()
    original_balances, original_payments = dict(balances), list(payments)
    balances["a"] = 999
    balances.clear()
    payments.clear()
    assert ledger.balances() == original_balances
    assert ledger.simplify() == original_payments
    assert ledger.balances() is not ledger.balances()
