import itertools
import random
from collections.abc import Mapping
from types import MappingProxyType

import pytest

from module import Ledger


class ReadOnlyMapping(Mapping):
    def __init__(self, data):
        self._data = dict(data)

    def __getitem__(self, key):
        return self._data[key]

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)


def seeded_ledger():
    ledger = Ledger()
    ledger.add_expense("asha", 1000, {"asha": 1, "bela": 1, "chit": 1})
    ledger.settle("bela", "asha", 100)
    return ledger


def apply(ledger, payments):
    for from_, to, amount in payments:
        ledger.settle(from_, to, amount)


def check_simplify(ledger):
    before = ledger.balances()
    payments = ledger.simplify()
    assert ledger.balances() == before
    non_zero = sum(1 for value in before.values() if value)
    if non_zero == 0:
        assert payments == []
    else:
        assert len(payments) <= non_zero - 1
    for from_, to, amount in payments:
        assert from_ != to
        assert amount > 0
    apply(ledger, payments)
    after = ledger.balances()
    assert set(after) == set(before)
    assert all(value == 0 for value in after.values())


def test_empty_ledger():
    ledger = Ledger()
    assert ledger.balances() == {}
    assert ledger.simplify() == []


def test_ledgers_are_independent():
    first, second = Ledger(), Ledger()
    first.settle("a", "b", 5)
    assert second.balances() == {}


def test_return_values_of_mutators():
    ledger = Ledger()
    assert ledger.add_expense("a", 10, {"b": 1}) is None
    assert ledger.settle("b", "a", 10) is None


def test_equal_split_with_leftover():
    ledger = Ledger()
    ledger.add_expense("asha", 1000, {"asha": 1, "bela": 1, "chit": 1})
    assert ledger.balances() == {"asha": 666, "bela": -333, "chit": -333}


def test_two_leftover_paise():
    ledger = Ledger()
    ledger.add_expense("p", 11, {"c": 1, "b": 1, "a": 1})
    assert ledger.balances() == {"p": 11, "a": -4, "b": -4, "c": -3}


def test_weighted_split():
    ledger = Ledger()
    ledger.add_expense("p", 100, {"a": 1, "b": 2, "c": 3})
    # floors 16, 33, 50; one paisa left goes to "a"
    assert ledger.balances() == {"p": 100, "a": -17, "b": -33, "c": -50}


def test_leftover_goes_by_name_not_weight_or_remainder():
    ledger = Ledger()
    ledger.add_expense("p", 10, {"z": 5, "a": 1})
    # floors: z 8, a 1; the leftover goes to "a"
    assert ledger.balances() == {"p": 10, "a": -2, "z": -8}


@pytest.mark.parametrize(
    "names",
    [
        ("B", "a"),
        ("a10", "a9"),
        ("z", "é"),
        ("", "a"),
        ("Zed", "amy"),
        ("ab", "abc"),
    ],
)
def test_leftover_follows_python_string_order(names):
    first, second = names
    assert first < second
    ledger = Ledger()
    ledger.add_expense("payer", 1, {second: 1, first: 1})
    assert ledger.balances() == {"payer": 1, first: -1, second: 0}


def test_order_of_shares_never_matters():
    items = [("d", 3), ("a", 1), ("c", 2), ("b", 5)]
    results = []
    for order in itertools.permutations(items):
        ledger = Ledger()
        ledger.add_expense("a", 1003, dict(order))
        results.append(ledger.balances())
    assert all(result == results[0] for result in results)


def test_amount_smaller_than_number_of_people_keeps_zeros():
    ledger = Ledger()
    ledger.add_expense("p", 2, {"a": 1, "b": 1, "c": 1, "d": 1})
    assert ledger.balances() == {"p": 2, "a": -1, "b": -1, "c": 0, "d": 0}


def test_payer_only_share_is_listed_with_zero():
    ledger = Ledger()
    ledger.add_expense("a", 500, {"a": 7})
    assert ledger.balances() == {"a": 0}
    assert ledger.simplify() == []


def test_bystanders_unaffected():
    ledger = seeded_ledger()
    before = ledger.balances()
    ledger.add_expense("x", 99, {"y": 1})
    after = ledger.balances()
    assert after == {**before, "x": 99, "y": -99}


def test_huge_amounts_stay_exact():
    ledger = Ledger()
    amount = 10**30 + 1
    ledger.add_expense("p", amount, {"a": 10**20, "b": 10**20})
    half = amount // 2
    assert ledger.balances() == {"p": amount, "a": -(half + 1), "b": -half}


@pytest.mark.parametrize("make", [MappingProxyType, ReadOnlyMapping])
def test_any_mapping_is_accepted(make):
    ledger = Ledger()
    ledger.add_expense("p", 3, make({"b": 1, "a": 1}))
    assert ledger.balances() == {"p": 3, "a": -2, "b": -1}


def test_shares_argument_is_not_changed_or_retained():
    shares = {"b": 2, "a": 1}
    ledger = Ledger()
    ledger.add_expense("p", 100, shares)
    assert list(shares.items()) == [("b", 2), ("a", 1)]
    before = ledger.balances()
    shares["c"] = 9
    shares["a"] = 50
    assert ledger.balances() == before


@pytest.mark.parametrize(
    "amount, shares",
    [
        (0, {"new": 1}),
        (-1, {"new": 1}),
        (100, {}),
        (100, {"new": 0}),
        (100, {"new": -1}),
        (100, {"asha": 1, "new": 0}),
        (100, {"asha": 2, "new": -1}),
        (100, {"asha": 1, "new": -1}),  # weights sum to zero
        (0, {}),
    ],
)
def test_rejected_expense_changes_nothing(amount, shares):
    for ledger in (Ledger(), seeded_ledger()):
        before = ledger.balances()
        with pytest.raises(ValueError):
            ledger.add_expense("stranger", amount, shares)
        assert ledger.balances() == before


@pytest.mark.parametrize(
    "from_, to, amount",
    [
        ("asha", "asha", 10),
        ("new", "new", 10),
        ("asha", "bela", 0),
        ("asha", "bela", -5),
        ("new", "other", 0),
        ("new", "other", -1),
    ],
)
def test_rejected_settlement_changes_nothing(from_, to, amount):
    for ledger in (Ledger(), seeded_ledger()):
        before = ledger.balances()
        with pytest.raises(ValueError):
            ledger.settle(from_, to, amount)
        assert ledger.balances() == before


def test_settle_moves_exact_amount():
    ledger = seeded_ledger()
    before = ledger.balances()
    ledger.settle("chit", "asha", 1)
    assert ledger.balances() == {
        **before,
        "chit": before["chit"] + 1,
        "asha": before["asha"] - 1,
    }


def test_overpaying_and_settling_unknown_people():
    ledger = Ledger()
    ledger.settle("a", "b", 10**9)
    assert ledger.balances() == {"a": 10**9, "b": -(10**9)}
    assert ledger.simplify() == [("b", "a", 10**9)]


def test_settled_people_stay_listed():
    ledger = Ledger()
    ledger.settle("a", "b", 4)
    ledger.settle("b", "a", 4)
    assert ledger.balances() == {"a": 0, "b": 0}
    assert ledger.simplify() == []


def test_editing_returned_values_does_not_change_ledger():
    ledger = seeded_ledger()
    before = ledger.balances()
    balances = ledger.balances()
    assert type(balances) is dict
    balances["asha"] = 0
    balances["intruder"] = 1
    assert ledger.balances() == before

    payments = ledger.simplify()
    expected = sorted(payments)
    payments.clear()
    payments.append(("x", "y", 1))
    assert sorted(ledger.simplify()) == expected
    assert ledger.balances() == before


def test_simplify_returns_list_of_tuples():
    payments = seeded_ledger().simplify()
    assert type(payments) is list
    for payment in payments:
        assert type(payment) is tuple
        assert len(payment) == 3
        assert type(payment[2]) is int


def test_simplify_with_matching_pairs():
    ledger = Ledger()
    ledger.settle("a", "b", 5)
    ledger.settle("c", "d", 5)
    check_simplify(ledger)


@pytest.mark.parametrize("seed", range(300))
def test_random_operations(seed):
    rng = random.Random(seed)
    people = ["a", "b", "B", "é", "a10", "a9", "zed"]
    ledger = Ledger()
    model = {}
    expenses = []
    settlements = []
    for _ in range(rng.randint(1, 15)):
        before = ledger.balances()
        if rng.random() < 0.7:
            payer = rng.choice(people)
            amount = rng.randint(1, rng.choice([3, 20, 100000]))
            names = rng.sample(people, rng.randint(1, len(people)))
            shares = {name: rng.randint(1, rng.choice([1, 3, 1000])) for name in names}
            ledger.add_expense(payer, amount, shares)
            expenses.append((payer, amount, shares))

            total = sum(shares.values())
            owed = {name: amount * shares[name] // total for name in names}
            for name in sorted(names)[: amount - sum(owed.values())]:
                owed[name] += 1
            assert sum(owed.values()) == amount
            for x, y in itertools.combinations(names, 2):
                if shares[x] == shares[y]:
                    assert abs(owed[x] - owed[y]) <= 1
            model[payer] = model.get(payer, 0) + amount
            for name in names:
                model[name] = model.get(name, 0) - owed[name]
        else:
            from_, to = rng.sample(people, 2)
            amount = rng.randint(1, 1000)
            ledger.settle(from_, to, amount)
            settlements.append((from_, to, amount))
            model[from_] = model.get(from_, 0) + amount
            model[to] = model.get(to, 0) - amount
        assert ledger.balances() == model
        assert sum(ledger.balances().values()) == 0
        assert set(before) <= set(ledger.balances())

    shuffled = Ledger()
    rng.shuffle(expenses)
    for expense in expenses:
        shuffled.add_expense(*expense)
    for settlement in settlements:
        shuffled.settle(*settlement)
    assert shuffled.balances() == model

    check_simplify(ledger)
