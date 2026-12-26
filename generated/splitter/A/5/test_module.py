"""Tests for module.py, written against spec.md."""

import random
from types import MappingProxyType

import pytest

from module import Ledger


def state(ledger):
    return ledger.balances(), sorted(ledger.simplify())


def seeded():
    ledger = Ledger()
    ledger.add_expense("asha", 1000, {"asha": 1, "bela": 1, "chet": 1})
    ledger.settle("bela", "asha", 100)
    return ledger


def settle_all(ledger):
    before = ledger.balances()
    payments = ledger.simplify()
    nonzero = sum(1 for b in before.values() if b)
    assert len(payments) <= max(nonzero - 1, 0)
    for from_, to, amount in payments:
        assert amount > 0
        assert from_ != to
        ledger.settle(from_, to, amount)
    assert all(b == 0 for b in ledger.balances().values())
    assert ledger.balances().keys() == before.keys()


def test_empty_ledger():
    ledger = Ledger()
    assert ledger.balances() == {}
    assert ledger.simplify() == []


def test_ledgers_are_independent():
    first, second = seeded(), Ledger()
    assert first.balances()
    assert second.balances() == {}


def test_expense_returns_none_and_updates_balances():
    ledger = Ledger()
    assert ledger.add_expense("a", 900, {"a": 1, "b": 1, "c": 1}) is None
    assert ledger.balances() == {"a": 600, "b": -300, "c": -300}


def test_weights_are_proportional():
    ledger = Ledger()
    ledger.add_expense("p", 600, {"a": 1, "b": 2, "c": 3})
    assert ledger.balances() == {"p": 600, "a": -100, "b": -200, "c": -300}


def test_leftover_goes_in_name_order():
    ledger = Ledger()
    ledger.add_expense("p", 11, {"c": 1, "a": 1, "b": 1})
    assert ledger.balances() == {"p": 11, "a": -4, "b": -4, "c": -3}


def test_leftover_uses_python_string_order():
    ledger = Ledger()
    ledger.add_expense("p", 2, {"a": 1, "Z": 1, "é": 1, "10": 1, "9": 1})
    assert ledger.balances() == {"p": 2, "10": -1, "9": -1, "Z": 0, "a": 0, "é": 0}


def test_leftover_follows_names_not_weights_or_remainders():
    ledger = Ledger()
    # floors are 0 and 1, one paisa left over: it goes to "a"
    ledger.add_expense("p", 2, {"b": 2, "a": 1})
    assert ledger.balances() == {"p": 2, "a": -1, "b": -1}


def test_payer_left_out_has_share_zero():
    ledger = Ledger()
    ledger.add_expense("p", 101, {"a": 1, "b": 1})
    assert ledger.balances() == {"p": 101, "a": -51, "b": -50}


def test_payer_only_share_is_kept_at_zero():
    ledger = Ledger()
    ledger.add_expense("p", 50, {"p": 7})
    assert ledger.balances() == {"p": 0}
    assert ledger.simplify() == []


def test_zero_rounded_share_still_listed():
    ledger = Ledger()
    ledger.add_expense("p", 1, {"a": 1, "b": 1})
    assert ledger.balances() == {"p": 1, "a": -1, "b": 0}


def test_huge_amounts_are_exact():
    ledger = Ledger()
    amount = 10**30 + 1
    ledger.add_expense("p", amount, {"a": 10**20, "b": 10**20})
    assert ledger.balances() == {
        "p": amount,
        "a": -(5 * 10**29 + 1),
        "b": -(5 * 10**29),
    }


def test_non_dict_mapping_accepted_and_not_modified():
    shares = {"b": 1, "a": 2}
    ledger = Ledger()
    ledger.add_expense("p", 100, MappingProxyType(shares))
    assert list(shares.items()) == [("b", 1), ("a", 2)]
    shares["a"] = 50
    assert ledger.balances() == {"p": 100, "a": -67, "b": -33}


@pytest.mark.parametrize(
    "amount, shares",
    [
        (0, {"x": 1}),
        (-1, {"x": 1}),
        (100, {}),
        (100, {"x": 0}),
        (100, {"x": -1}),
        (100, {"x": 1, "y": 0}),
        (100, {"x": 2, "y": -1}),
        (100, {"x": 1, "y": -1}),
    ],
)
def test_rejected_expense_changes_nothing(amount, shares):
    ledger = seeded()
    before = state(ledger)
    with pytest.raises(ValueError):
        ledger.add_expense("newpayer", amount, shares)
    assert state(ledger) == before


@pytest.mark.parametrize(
    "from_, to, amount",
    [
        ("asha", "asha", 10),
        ("new", "new", 10),
        ("new", "other", 0),
        ("new", "other", -5),
        ("asha", "bela", 0),
        ("asha", "bela", -5),
    ],
)
def test_rejected_settlement_changes_nothing(from_, to, amount):
    ledger = seeded()
    before = state(ledger)
    with pytest.raises(ValueError):
        ledger.settle(from_, to, amount)
    assert state(ledger) == before


def test_settlement_moves_exactly_the_amount():
    ledger = seeded()
    before = ledger.balances()
    assert ledger.settle("chet", "asha", 50) is None
    after = ledger.balances()
    assert after == {**before, "chet": before["chet"] + 50, "asha": before["asha"] - 50}


def test_overpaying_and_new_people_in_settlement():
    ledger = Ledger()
    ledger.settle("a", "b", 500)
    assert ledger.balances() == {"a": 500, "b": -500}
    assert ledger.simplify() == [("b", "a", 500)]


def test_returned_values_are_copies():
    ledger = seeded()
    before = state(ledger)
    balances = ledger.balances()
    balances["asha"] = 999
    balances["zed"] = 1
    payments = ledger.simplify()
    payments.clear()
    assert state(ledger) == before
    assert ledger.balances() is not ledger.balances()


def test_simplify_returns_list_of_tuples():
    payments = seeded().simplify()
    assert isinstance(payments, list)
    for payment in payments:
        assert isinstance(payment, tuple)
        assert len(payment) == 3


@pytest.mark.parametrize("seed", range(500))
def test_random_operations(seed):
    rng = random.Random(seed)
    names = ["a", "b", "c", "d", "e", "F", "g h", ""]
    ledger = Ledger()
    model = {}
    expenses = []
    settlements = []

    for _ in range(rng.randint(1, 15)):
        before = ledger.balances()
        if rng.random() < 0.7:
            payer = rng.choice(names)
            people = rng.sample(names, rng.randint(1, len(names)))
            top = rng.choice([1, 3, 1000])
            shares = {n: rng.randint(1, top) for n in people}
            amount = rng.randint(1, rng.choice([5, 100, 10**9]))
            ledger.add_expense(payer, amount, shares)
            expenses.append((payer, amount, shares))

            after = ledger.balances()
            involved = set(people) | {payer}
            assert after.keys() == before.keys() | involved
            delta = {n: after[n] - before.get(n, 0) for n in after}
            owed = {n: -delta[n] + (amount if n == payer else 0) for n in people}
            assert sum(owed.values()) == amount
            if payer not in shares:
                assert delta[payer] == amount
            assert all(delta[n] == 0 for n in after if n not in involved)

            # expected shares, straight from the rounding rule
            total = sum(shares.values())
            expected = {n: amount * w // total for n, w in shares.items()}
            for n in sorted(people)[: amount - sum(expected.values())]:
                expected[n] += 1
            assert owed == expected
            for x in people:
                for y in people:
                    if shares[x] == shares[y]:
                        assert abs(owed[x] - owed[y]) <= 1
            model.setdefault(payer, 0)
            model[payer] += amount
            for n, share in expected.items():
                model[n] = model.get(n, 0) - share
        else:
            from_, to = rng.sample(names, 2)
            amount = rng.randint(1, 10**6)
            ledger.settle(from_, to, amount)
            settlements.append((from_, to, amount))
            model[from_] = model.get(from_, 0) + amount
            model[to] = model.get(to, 0) - amount

        assert ledger.balances() == model
        assert sum(ledger.balances().values()) == 0

    # order of expenses and of the names inside shares does not matter
    other = Ledger()
    rng.shuffle(expenses)
    for payer, amount, shares in expenses:
        items = list(shares.items())
        rng.shuffle(items)
        other.add_expense(payer, amount, dict(items))
    for settlement in settlements:
        other.settle(*settlement)
    assert other.balances() == model

    snapshot = state(ledger)
    assert state(ledger) == snapshot
    settle_all(ledger)
    assert ledger.simplify() == []
