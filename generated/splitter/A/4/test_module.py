import itertools
import random
from collections.abc import Mapping
from types import MappingProxyType

import pytest

from module import Ledger

NAMES = ["Zed", "amy", "bob", "Bob", "cat", "é", "a", "aa", ""]


def settle_all(ledger):
    for f, t, a in ledger.simplify():
        ledger.settle(f, t, a)


def check_simplify(ledger):
    before = ledger.balances()
    payments = ledger.simplify()
    assert ledger.balances() == before
    nonzero = sum(1 for v in before.values() if v)
    assert len(payments) <= max(nonzero - 1, 0)
    after = dict(before)
    for f, t, a in payments:
        assert f != t
        assert type(a) is int and a > 0
        after[f] += a
        after[t] -= a
    assert all(v == 0 for v in after.values())


def test_empty_ledger():
    ledger = Ledger()
    assert ledger.balances() == {}
    assert ledger.simplify() == []


def test_ledgers_are_independent():
    a, b = Ledger(), Ledger()
    a.settle("x", "y", 5)
    assert b.balances() == {}


def test_return_values_are_none():
    ledger = Ledger()
    assert ledger.add_expense("a", 10, {"b": 1}) is None
    assert ledger.settle("b", "a", 10) is None


@pytest.mark.parametrize("amount, shares, expected", [
    (100, {"c": 1, "b": 1, "a": 1}, {"a": 34, "b": 33, "c": 33}),
    (101, {"c": 1, "b": 1, "a": 1}, {"a": 34, "b": 34, "c": 33}),
    (10, {"b": 2, "a": 1}, {"a": 4, "b": 6}),
    (1, {"b": 1000, "a": 1}, {"a": 1, "b": 0}),
    (2, {"c": 1, "b": 1, "a": 1}, {"a": 1, "b": 1, "c": 0}),
    (3, {"a": 1, "Z": 1}, {"Z": 2, "a": 1}),
    (100, {"a": 7}, {"a": 100}),
    (10**30 + 1, {"a": 1, "b": 1}, {"a": 5 * 10**29 + 1, "b": 5 * 10**29}),
    (7, {"a": 10**20, "b": 10**20}, {"a": 4, "b": 3}),
])
def test_rounding(amount, shares, expected):
    ledger = Ledger()
    ledger.add_expense("payer", amount, shares)
    assert ledger.balances() == {"payer": amount, **{k: -v for k, v in expected.items()}}


def test_payer_in_shares():
    ledger = Ledger()
    ledger.add_expense("a", 100, {"a": 1, "b": 1, "c": 1})
    assert ledger.balances() == {"a": 66, "b": -33, "c": -33}


def test_payer_only_share_is_kept_as_zero():
    ledger = Ledger()
    ledger.add_expense("a", 100, {"a": 3})
    assert ledger.balances() == {"a": 0}
    assert ledger.simplify() == []


def test_zero_share_person_is_listed():
    ledger = Ledger()
    ledger.add_expense("p", 1, {"a": 1, "b": 1})
    assert ledger.balances() == {"p": 1, "a": -1, "b": 0}


def test_unrelated_people_unaffected():
    ledger = Ledger()
    ledger.add_expense("x", 50, {"y": 1})
    ledger.add_expense("a", 9, {"b": 1})
    assert ledger.balances() == {"x": 50, "y": -50, "a": 9, "b": -9}


def test_non_dict_mapping_and_input_not_mutated():
    ledger = Ledger()
    shares = {"b": 1, "a": 1}
    ledger.add_expense("p", 3, MappingProxyType(shares))
    assert shares == {"b": 1, "a": 1}
    shares["a"] = 100
    assert ledger.balances() == {"p": 3, "a": -2, "b": -1}


def test_custom_mapping():
    class M(Mapping):
        def __getitem__(self, k):
            return {"a": 1, "b": 3}[k]

        def __iter__(self):
            return iter(["b", "a"])

        def __len__(self):
            return 2

    ledger = Ledger()
    ledger.add_expense("p", 8, M())
    assert ledger.balances() == {"p": 8, "a": -2, "b": -6}


@pytest.mark.parametrize("amount, shares", [
    (0, {"new": 1}),
    (-1, {"new": 1}),
    (10, {}),
    (10, {"new": 0}),
    (10, {"new": -1}),
    (10, {"a": 5, "new": 0}),
    (10, {"a": 5, "new": -5}),
    (10, {"a": 1, "new": -3}),
])
def test_rejected_expense_changes_nothing(amount, shares):
    ledger = Ledger()
    ledger.add_expense("a", 10, {"b": 1})
    with pytest.raises(ValueError):
        ledger.add_expense("newpayer", amount, shares)
    assert ledger.balances() == {"a": 10, "b": -10}


@pytest.mark.parametrize("f, t, amount", [
    ("a", "a", 5),
    ("new", "new", 5),
    ("new", "other", 0),
    ("new", "other", -5),
    ("a", "b", 0),
])
def test_rejected_settlement_changes_nothing(f, t, amount):
    ledger = Ledger()
    ledger.add_expense("a", 10, {"b": 1})
    with pytest.raises(ValueError):
        ledger.settle(f, t, amount)
    assert ledger.balances() == {"a": 10, "b": -10}


def test_settle_exact_and_overpay():
    ledger = Ledger()
    ledger.add_expense("a", 10, {"b": 1, "c": 1})
    ledger.settle("b", "a", 5)
    assert ledger.balances() == {"a": 5, "b": 0, "c": -5}
    ledger.settle("c", "a", 100)
    assert ledger.balances() == {"a": -95, "b": 0, "c": 95}
    assert ledger.simplify() == [("a", "c", 95)]


def test_settle_adds_new_people():
    ledger = Ledger()
    ledger.settle("x", "y", 3)
    assert ledger.balances() == {"x": 3, "y": -3}


def test_editing_results_does_not_change_ledger():
    ledger = Ledger()
    ledger.add_expense("a", 10, {"b": 1, "c": 1})
    balances = ledger.balances()
    payments = ledger.simplify()
    expected = sorted(payments)
    balances["a"] = 999
    balances.clear()
    payments.clear()
    assert ledger.balances() == {"a": 10, "b": -5, "c": -5}
    assert sorted(ledger.simplify()) == expected
    assert ledger.balances() is not ledger.balances()


def test_settle_all_payments():
    ledger = Ledger()
    ledger.add_expense("a", 1000, {"b": 1, "c": 2, "d": 3})
    ledger.add_expense("b", 77, {"a": 1, "c": 1})
    check_simplify(ledger)
    settle_all(ledger)
    assert set(ledger.balances().values()) == {0}
    assert set(ledger.balances()) == {"a", "b", "c", "d"}
    assert ledger.simplify() == []


def test_expense_order_does_not_matter():
    expenses = [
        ("a", 100, {"a": 1, "b": 1, "c": 1}),
        ("b", 7, {"c": 2, "d": 3}),
        ("c", 1, {"d": 1, "a": 1}),
        ("e", 999, {"a": 5, "b": 7, "e": 11}),
    ]
    results = []
    for perm in itertools.permutations(expenses):
        ledger = Ledger()
        for e in perm:
            ledger.add_expense(*e)
        results.append(ledger.balances())
    assert all(r == results[0] for r in results)


def test_random_properties():
    rng = random.Random(1)
    for _ in range(3000):
        ledger = Ledger()
        model = {}
        for _ in range(rng.randint(1, 12)):
            if rng.random() < 0.75:
                payer = rng.choice(NAMES)
                people = rng.sample(NAMES, rng.randint(1, len(NAMES)))
                shares = {p: rng.choice([1, 2, 3, 7, 100]) for p in people}
                amount = rng.choice([rng.randint(1, 20), rng.randint(1, 10**9)])
                total = sum(shares.values())
                owed = {p: amount * w // total for p, w in shares.items()}
                for p in sorted(shares)[: amount - sum(owed.values())]:
                    owed[p] += 1
                assert sum(owed.values()) == amount
                ledger.add_expense(payer, amount, shares)
                model[payer] = model.get(payer, 0) + amount
                for p, v in owed.items():
                    model[p] = model.get(p, 0) - v
            else:
                f, t = rng.sample(NAMES, 2)
                amount = rng.randint(1, 1000)
                ledger.settle(f, t, amount)
                model[f] = model.get(f, 0) + amount
                model[t] = model.get(t, 0) - amount
            assert ledger.balances() == model
            assert sum(ledger.balances().values()) == 0
        check_simplify(ledger)
        settle_all(ledger)
        assert all(v == 0 for v in ledger.balances().values())
