"""One property test per numbered rule of specs/splitter.md.

Written by the AI agent that built this project, after it had seen the bugs and the results.
It is not blind and not a person's work, so it is reported apart from every other score.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from module import Ledger

names = st.sampled_from(["Asha", "Bo", "asha", "Zed", "é"])
amounts = st.integers(1, 12) | st.integers(1, 10**18)
weights = st.integers(1, 4) | st.integers(1, 10**12)
not_positive = st.integers(-5, 0)
shares = st.dictionaries(names, weights, min_size=1)
expenses = st.tuples(st.just("add"), names, amounts, shares)
settlements = st.tuples(st.just("settle"), names, names, amounts).filter(lambda s: s[1] != s[2])
looks = st.just(("simplify",))
histories = st.lists(expenses | settlements | looks, max_size=10)


def play(ledger, history):
    for kind, *args in history:
        if kind == "add":
            ledger.add_expense(*args)
        elif kind == "settle":
            ledger.settle(*args)
        else:
            ledger.simplify()
    return ledger


def split(amount, weights_by_name):
    """The spec's rounding paragraph."""
    total = sum(weights_by_name.values())
    parts = {n: amount * w // total for n, w in weights_by_name.items()}
    for name in sorted(parts)[: amount - sum(parts.values())]:
        parts[name] += 1
    return parts


def changes(before, after):
    everyone = before.keys() | after.keys()
    moved = {n: after.get(n, 0) - before.get(n, 0) for n in everyone}
    return {n: amount for n, amount in moved.items() if amount}


def charged(ledger, amount, weights_by_name):
    """What each person is charged when somebody outside the split pays."""
    before = ledger.balances()
    ledger.add_expense("outsider", amount, weights_by_name)
    after = ledger.balances()
    return {n: before.get(n, 0) - after[n] for n in weights_by_name}


@given(histories)
def test_rule_01_balances_add_up_to_zero(history):
    ledger = Ledger()
    for step in history:
        play(ledger, [step])
        assert sum(ledger.balances().values()) == 0


@given(histories, amounts, shares)
def test_rule_02_shares_add_up_to_the_amount(history, amount, people):
    assert sum(charged(play(Ledger(), history), amount, people).values()) == amount


@given(histories, amounts, shares)
def test_rule_03_equal_weights_differ_by_at_most_one(history, amount, people):
    parts = charged(play(Ledger(), history), amount, people)
    for one in people:
        for other in people:
            if people[one] == people[other]:
                assert abs(parts[one] - parts[other]) <= 1


@given(histories, amounts, shares, st.randoms())
def test_rule_04_leftover_follows_names_not_order_given(history, amount, people, rng):
    shuffled = list(people.items())
    rng.shuffle(shuffled)
    expected = split(amount, people)
    assert charged(play(Ledger(), history), amount, people) == expected
    assert charged(play(Ledger(), history), amount, dict(shuffled)) == expected


@given(histories, names, amounts, shares)
def test_rule_05_payer_gains_amount_less_own_share(history, payer, amount, people):
    ledger = play(Ledger(), history)
    before = ledger.balances().get(payer, 0)
    ledger.add_expense(payer, amount, people)
    assert ledger.balances()[payer] - before == amount - split(amount, people).get(payer, 0)


@given(histories, names, amounts, shares)
def test_rule_06_others_are_unaffected(history, payer, amount, people):
    ledger = play(Ledger(), history)
    before = ledger.balances()
    ledger.add_expense(payer, amount, people)
    after = ledger.balances()
    for name in before.keys() - people.keys() - {payer}:
        assert after[name] == before[name]


@given(st.lists(expenses, max_size=8), st.randoms())
def test_rule_07_order_of_expenses_does_not_matter(items, rng):
    shuffled = list(items)
    rng.shuffle(shuffled)
    assert play(Ledger(), items).balances() == play(Ledger(), shuffled).balances()


@given(histories, names, amounts, shares, names, not_positive)
def test_rule_08_bad_expenses_are_rejected(history, payer, amount, people, name, bad):
    ledger = play(Ledger(), history)
    ledger.add_expense(payer, amount, {**people, name: 1})
    before = ledger.balances()
    for args in ((payer, bad, people), (payer, amount, {**people, name: bad}), (payer, amount, {})):
        with pytest.raises(ValueError):
            ledger.add_expense(*args)
        assert ledger.balances() == before


@given(histories, settlements, st.integers(1, 3), not_positive)
def test_rule_09_settling_moves_exactly_the_amount(history, settlement, times, bad):
    _, giver, taker, amount = settlement
    ledger = play(Ledger(), history)
    for _ in range(times):
        before = ledger.balances()
        ledger.settle(giver, taker, amount)
        assert changes(before, ledger.balances()) == {giver: amount, taker: -amount}
    before = ledger.balances()
    ledger.settle(taker, giver, amount)
    assert changes(before, ledger.balances()) == {giver: -amount, taker: amount}
    before = ledger.balances()
    for args in ((giver, giver, amount), (giver, taker, bad)):
        with pytest.raises(ValueError):
            ledger.settle(*args)
        assert ledger.balances() == before


@given(histories)
def test_rule_10_simplify_payments_clear_everything(history):
    ledger = play(Ledger(), history)
    for giver, taker, amount in ledger.simplify():
        assert amount > 0 and giver != taker
        ledger.settle(giver, taker, amount)
    assert not any(ledger.balances().values())


@given(histories, st.booleans())
def test_rule_11_simplify_is_short(history, square_up):
    ledger = play(Ledger(), history)
    if square_up:
        for name, balance in ledger.balances().items():
            if balance > 0:
                ledger.settle("hub", name, balance)
            elif balance < 0:
                ledger.settle(name, "hub", -balance)
    open_balances = sum(1 for b in ledger.balances().values() if b)
    assert len(ledger.simplify()) <= max(open_balances - 1, 0)


@given(histories)
def test_rule_12_reading_changes_nothing(history):
    unread = play(Ledger(), [step for step in history if step[0] != "simplify"])
    ledger = Ledger()
    for step in history:
        play(ledger, [step])
        ledger.balances()["intruder"] = 1
        ledger.simplify().append(("x", "y", 1))
    assert ledger.balances() == unread.balances()
    assert ("x", "y", 1) not in ledger.simplify()
