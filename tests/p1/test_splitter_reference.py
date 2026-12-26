"""Checks the splitter reference. Keep closed until your own rule tests are frozen."""

from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from proof.loader import load_path

Ledger: Any = load_path(Path(__file__).resolve().parents[2] / "reference/splitter/module.py").Ledger

names = st.sampled_from(["a", "b", "B", "c", "d"])
amounts = st.integers(min_value=1, max_value=10**18)
weights = st.integers(min_value=1, max_value=50)
shares = st.dictionaries(names, weights, min_size=1)
expenses = st.lists(st.tuples(names, amounts, shares), max_size=6)


def build(items: list[tuple[str, int, dict[str, int]]]) -> Any:
    ledger = Ledger()
    for payer, amount, split in items:
        ledger.add_expense(payer, amount, split)
    return ledger


def owed(amount: int, split: dict[str, int]) -> dict[str, int]:
    ledger = build([("zz", amount, split)])
    return {p: -b for p, b in ledger.balances().items() if p != "zz"}


@settings(max_examples=50, deadline=None)
@given(expenses)
def test_rule_01_balances_sum_to_zero(items: Any) -> None:
    assert sum(build(items).balances().values()) == 0


@given(amounts, shares)
def test_rule_02_shares_add_up(amount: int, split: dict[str, int]) -> None:
    assert sum(owed(amount, split).values()) == amount


@given(amounts, st.sets(names, min_size=2), weights)
def test_rule_03_equal_weights(amount: int, people: set[str], weight: int) -> None:
    result = owed(amount, {p: weight for p in people}).values()
    assert max(result) - min(result) <= 1


def test_rule_04_leftover_follows_name_order() -> None:
    assert owed(5, {"c": 1, "a": 1, "B": 1}) == {"B": 2, "a": 2, "c": 1}


def test_rule_05_payer_balance() -> None:
    assert build([("a", 100, {"a": 1, "b": 3})]).balances() == {"a": 75, "b": -75}


def test_rule_06_bystanders_unchanged() -> None:
    ledger = build([("a", 9, {"b": 1})])
    ledger.add_expense("c", 10, {"d": 1})
    assert ledger.balances() == {"a": 9, "b": -9, "c": 10, "d": -10}


@given(expenses, st.randoms())
def test_rule_07_order_of_expenses(items: Any, random: Any) -> None:
    mixed = list(items)
    random.shuffle(mixed)
    assert build(items).balances() == build(mixed).balances()


@pytest.mark.parametrize(
    ("amount", "split"), [(0, {"b": 1}), (-1, {"b": 1}), (5, {}), (5, {"b": 0}), (5, {"b": -1})]
)
def test_rule_08_rejects(amount: int, split: dict[str, int]) -> None:
    ledger = Ledger()
    with pytest.raises(ValueError):
        ledger.add_expense("a", amount, split)
    assert ledger.balances() == {}


def test_rule_09_settlement() -> None:
    ledger = Ledger()
    ledger.settle("a", "b", 7)
    assert ledger.balances() == {"a": 7, "b": -7}
    for bad in [("a", "a", 1), ("a", "b", 0), ("a", "b", -1)]:
        with pytest.raises(ValueError):
            ledger.settle(*bad)
    assert ledger.balances() == {"a": 7, "b": -7}


@given(expenses)
def test_rule_10_and_11_simplify(items: Any) -> None:
    ledger = build(items)
    payments = ledger.simplify()
    nonzero = sum(1 for b in ledger.balances().values() if b)
    assert len(payments) <= max(nonzero - 1, 0)
    for giver, taker, amount in payments:
        assert giver != taker and amount > 0
        ledger.settle(giver, taker, amount)
    assert not any(ledger.balances().values())


def test_rule_12_reading_changes_nothing() -> None:
    ledger = build([("a", 10, {"b": 1})])
    ledger.balances().clear()
    ledger.simplify().clear()
    assert ledger.balances() == {"a": 10, "b": -10}
    assert ledger.simplify() == [("b", "a", 10)]
