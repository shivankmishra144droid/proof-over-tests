"""Tests for module.py against spec.md. Error wording is never checked."""

import random

import pytest

from module import Payments


@pytest.fixture
def ledger():
    p = Payments()
    p.capture("a", 1000)
    p.capture("b", 500)
    return p


def state(p, *ids):
    return [(p.status(i), p.refundable(i)) for i in ids]


# --- capture ---


def test_capture_returns_none_and_sets_state():
    p = Payments()
    assert p.capture("a", 1000) is None
    assert state(p, "a") == [("captured", 1000)]


@pytest.mark.parametrize("amount", [1, 1000, 999, 2000])
def test_duplicate_capture_rejected_and_changes_nothing(ledger, amount):
    ledger.refund("a", 100, "k")
    with pytest.raises(ValueError):
        ledger.capture("a", amount)
    assert state(ledger, "a") == [("partially_refunded", 900)]


def test_capture_of_fully_refunded_id_rejected(ledger):
    ledger.refund("a", 1000, "k")
    with pytest.raises(ValueError):
        ledger.capture("a", 1000)
    assert state(ledger, "a") == [("refunded", 0)]


@pytest.mark.parametrize("amount", [0, -1, -1000])
def test_non_positive_capture_rejected_and_id_stays_unknown(amount):
    p = Payments()
    with pytest.raises(ValueError):
        p.capture("a", amount)
    with pytest.raises(KeyError):
        p.status("a")
    with pytest.raises(KeyError):
        p.refundable("a")
    p.capture("a", 5)
    assert state(p, "a") == [("captured", 5)]


def test_ledgers_are_independent():
    first, second = Payments(), Payments()
    first.capture("a", 100)
    with pytest.raises(KeyError):
        second.status("a")
    second.capture("a", 200)
    assert first.refund("a", 10, "k") == 90
    assert second.refund("a", 20, "k") == 180


# --- refund and status ---


def test_partial_then_full_refund(ledger):
    assert ledger.refund("a", 1, "k1") == 999
    assert state(ledger, "a") == [("partially_refunded", 999)]
    assert ledger.refund("a", 998, "k2") == 1
    assert state(ledger, "a") == [("partially_refunded", 1)]
    assert ledger.refund("a", 1, "k3") == 0
    assert state(ledger, "a") == [("refunded", 0)]


def test_single_full_refund(ledger):
    assert ledger.refund("a", 1000, "k") == 0
    assert state(ledger, "a") == [("refunded", 0)]


def test_one_paisa_payment():
    p = Payments()
    p.capture("a", 1)
    assert p.refund("a", 1, "k") == 0
    assert p.status("a") == "refunded"


def test_large_amounts_stay_exact():
    p = Payments()
    p.capture("a", 10**30)
    assert p.refund("a", 1, "k") == 10**30 - 1
    assert p.refundable("a") == 10**30 - 1


@pytest.mark.parametrize("amount", [0, -1, -1000, 1001, 10**12])
def test_bad_refund_amount_rejected_and_key_reusable(ledger, amount):
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k")
    assert state(ledger, "a") == [("captured", 1000)]
    assert ledger.refund("a", 100, "k") == 900


def test_over_refund_after_partial_rejected(ledger):
    ledger.refund("a", 600, "k1")
    with pytest.raises(ValueError):
        ledger.refund("a", 401, "k2")
    assert state(ledger, "a") == [("partially_refunded", 400)]
    assert ledger.refund("a", 400, "k2") == 0


def test_rejected_request_can_be_retried_with_same_key_on_other_payment(ledger):
    with pytest.raises(ValueError):
        ledger.refund("b", 501, "k")
    assert ledger.refund("a", 501, "k") == 499
    assert state(ledger, "b") == [("captured", 500)]


@pytest.mark.parametrize("amount", [1, 0, -1])
def test_fully_refunded_accepts_no_new_refund(ledger, amount):
    ledger.refund("a", 1000, "k1")
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k2")
    assert state(ledger, "a") == [("refunded", 0)]
    assert ledger.refund("b", 1, "k2") == 499


# --- idempotency keys ---


def test_repeat_refunds_once_and_returns_first_result(ledger):
    assert ledger.refund("a", 100, "k1") == 900
    assert ledger.refund("a", 200, "k2") == 700
    for _ in range(3):
        assert ledger.refund("a", 100, "k1") == 900
    assert ledger.refund("a", 200, "k2") == 700
    assert state(ledger, "a") == [("partially_refunded", 700)]


def test_repeat_after_fully_refunded_returns_first_result(ledger):
    assert ledger.refund("a", 600, "k1") == 400
    assert ledger.refund("a", 400, "k2") == 0
    assert ledger.refund("a", 600, "k1") == 400
    assert ledger.refund("a", 400, "k2") == 0
    assert state(ledger, "a") == [("refunded", 0)]


def test_repeat_when_amount_exceeds_what_is_left(ledger):
    assert ledger.refund("a", 900, "k") == 100
    assert ledger.refund("a", 900, "k") == 100
    assert ledger.refundable("a") == 100


@pytest.mark.parametrize(
    "payment, amount",
    [
        ("a", 101),
        ("a", 99),
        ("a", 0),
        ("a", -100),
        ("a", 5000),
        ("b", 100),
        ("b", 50),
    ],
)
def test_used_key_with_different_request_rejected(ledger, payment, amount):
    ledger.refund("a", 100, "k")
    with pytest.raises(ValueError):
        ledger.refund(payment, amount, "k")
    assert state(ledger, "a", "b") == [("partially_refunded", 900), ("captured", 500)]
    assert ledger.refund("a", 100, "k") == 900
    assert ledger.refundable("a") == 900


def test_distinct_keys_with_same_request_each_refund(ledger):
    assert ledger.refund("a", 100, "k1") == 900
    assert ledger.refund("a", 100, "k2") == 800


@pytest.mark.parametrize("key", ["", " ", "K", "k "])
def test_keys_are_compared_exactly(ledger, key):
    ledger.refund("a", 100, "k")
    assert ledger.refund("a", 100, key) == 800
    assert ledger.refund("a", 100, key) == 800


def test_empty_id_and_key_are_ordinary_strings():
    p = Payments()
    p.capture("", 10)
    assert p.refund("", 4, "") == 6
    assert p.refund("", 4, "") == 6
    assert p.status("") == "partially_refunded"


# --- unknown payments and check order ---


@pytest.mark.parametrize("call", ["status", "refundable"])
def test_unknown_payment_raises_keyerror_in_queries(ledger, call):
    with pytest.raises(KeyError):
        getattr(ledger, call)("zz")


@pytest.mark.parametrize("amount", [1, 0, -1, 10**9])
def test_unknown_payment_raises_keyerror_in_refund(ledger, amount):
    with pytest.raises(KeyError):
        ledger.refund("zz", amount, "k")
    assert ledger.refund("a", 1, "k") == 999


def test_unknown_payment_is_checked_before_used_key(ledger):
    ledger.refund("a", 100, "k")
    with pytest.raises(KeyError):
        ledger.refund("zz", 100, "k")
    assert ledger.refund("a", 100, "k") == 900


def test_refund_on_unknown_payment_does_not_create_it(ledger):
    with pytest.raises(KeyError):
        ledger.refund("zz", 1, "k")
    with pytest.raises(KeyError):
        ledger.status("zz")
    ledger.capture("zz", 7)
    assert ledger.refund("zz", 1, "k") == 6


# --- isolation ---


def test_refund_leaves_other_payments_alone(ledger):
    ledger.refund("a", 1000, "k")
    assert state(ledger, "b") == [("captured", 500)]


# --- randomised comparison with a model written from the spec ---


@pytest.mark.parametrize("seed", range(300))
def test_random_operations_match_model(seed):
    rng = random.Random(seed)
    ledger = Payments()
    captured, refunded, used = {}, {}, {}
    ids = ["a", "b", "c"]
    keys = ["k0", "k1", "k2", "k3", "k4"]
    amounts = [-1, 0, 1, 2, 3, 5, 8]

    for _ in range(150):
        pid, amount, key = rng.choice(ids), rng.choice(amounts), rng.choice(keys)
        if rng.random() < 0.15:
            if pid in captured or amount <= 0:
                with pytest.raises(ValueError):
                    ledger.capture(pid, amount)
            else:
                assert ledger.capture(pid, amount) is None
                captured[pid], refunded[pid] = amount, 0
        elif pid not in captured:
            with pytest.raises(KeyError):
                ledger.refund(pid, amount, key)
        elif key in used:
            request, result = used[key]
            if request == (pid, amount):
                assert ledger.refund(pid, amount, key) == result
            else:
                with pytest.raises(ValueError):
                    ledger.refund(pid, amount, key)
        elif amount <= 0 or amount > captured[pid] - refunded[pid]:
            with pytest.raises(ValueError):
                ledger.refund(pid, amount, key)
        else:
            refunded[pid] += amount
            left = captured[pid] - refunded[pid]
            used[key] = ((pid, amount), left)
            assert ledger.refund(pid, amount, key) == left

        for known in captured:
            left = captured[known] - refunded[known]
            expected = (
                "refunded" if left == 0
                else "partially_refunded" if refunded[known]
                else "captured"
            )
            assert state(ledger, known) == [(expected, left)]
