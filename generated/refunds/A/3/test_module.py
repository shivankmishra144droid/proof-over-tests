"""Tests for the payment ledger, written from spec.md."""

import random

import pytest

from module import Payments


@pytest.fixture
def ledger():
    p = Payments()
    p.capture("a", 1000)
    return p


def state(p, *ids):
    return [(p.status(i), p.refundable(i)) for i in ids]


# capture

def test_capture_returns_none_and_is_fully_refundable():
    p = Payments()
    assert p.capture("a", 1) is None
    assert state(p, "a") == [("captured", 1)]


@pytest.mark.parametrize("amount", [0, -1, -1000])
def test_capture_zero_or_less_rejected_and_id_stays_free(amount):
    p = Payments()
    with pytest.raises(ValueError):
        p.capture("a", amount)
    with pytest.raises(KeyError):
        p.status("a")
    p.capture("a", 5)
    assert p.refundable("a") == 5


@pytest.mark.parametrize("amount", [1000, 1, 2000, 0, -1])
def test_duplicate_capture_rejected_and_changes_nothing(ledger, amount):
    ledger.refund("a", 400, "k")
    with pytest.raises(ValueError):
        ledger.capture("a", amount)
    assert state(ledger, "a") == [("partially_refunded", 600)]


def test_duplicate_capture_of_fully_refunded_payment_rejected(ledger):
    ledger.refund("a", 1000, "k")
    with pytest.raises(ValueError):
        ledger.capture("a", 1000)
    assert state(ledger, "a") == [("refunded", 0)]


def test_ledgers_are_independent(ledger):
    ledger.refund("a", 100, "k")
    other = Payments()
    with pytest.raises(KeyError):
        other.status("a")
    other.capture("a", 50)
    assert other.refund("a", 50, "k") == 0
    assert ledger.refundable("a") == 900


# refund amounts and status

def test_partial_then_full_refund(ledger):
    assert ledger.refund("a", 1, "k1") == 999
    assert state(ledger, "a") == [("partially_refunded", 999)]
    assert ledger.refund("a", 998, "k2") == 1
    assert state(ledger, "a") == [("partially_refunded", 1)]
    assert ledger.refund("a", 1, "k3") == 0
    assert state(ledger, "a") == [("refunded", 0)]


@pytest.mark.parametrize("amount", [0, -1, 1001])
def test_bad_amount_rejected_and_key_stays_free(ledger, amount):
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k")
    assert state(ledger, "a") == [("captured", 1000)]
    assert ledger.refund("a", 1000, "k") == 0


def test_total_refunds_cannot_exceed_capture(ledger):
    ledger.refund("a", 600, "k1")
    with pytest.raises(ValueError):
        ledger.refund("a", 401, "k2")
    assert ledger.refundable("a") == 400
    assert ledger.refund("a", 400, "k2") == 0


@pytest.mark.parametrize("amount", [1, 1000, 0, -1])
def test_fully_refunded_accepts_no_new_refund(ledger, amount):
    ledger.refund("a", 1000, "k1")
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k2")
    assert state(ledger, "a") == [("refunded", 0)]


# keys

def test_repeat_returns_first_result_after_later_refunds(ledger):
    assert ledger.refund("a", 300, "k1") == 700
    ledger.refund("a", 200, "k2")
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refundable("a") == 500


def test_repeat_works_after_fully_refunded(ledger):
    assert ledger.refund("a", 600, "k1") == 400
    ledger.refund("a", 400, "k2")
    assert ledger.refund("a", 600, "k1") == 400
    assert ledger.refund("a", 400, "k2") == 0
    assert state(ledger, "a") == [("refunded", 0)]


@pytest.mark.parametrize("amount", [299, 301, 700, 0, -300, 5000])
def test_used_key_with_different_amount_rejected(ledger, amount):
    ledger.refund("a", 300, "k")
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k")
    assert ledger.refundable("a") == 700
    assert ledger.refund("a", 300, "k") == 700


def test_used_key_on_another_payment_rejected(ledger):
    ledger.capture("b", 1000)
    ledger.refund("a", 300, "k")
    with pytest.raises(ValueError):
        ledger.refund("b", 300, "k")
    assert state(ledger, "a", "b") == [("partially_refunded", 700), ("captured", 1000)]
    assert ledger.refund("a", 300, "k") == 700


def test_distinct_keys_with_same_request_each_refund(ledger):
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refund("a", 300, "k2") == 400


def test_rejected_reuse_on_other_payment_does_not_overwrite_key(ledger):
    ledger.capture("b", 100)
    ledger.refund("a", 100, "k")
    with pytest.raises(ValueError):
        ledger.refund("b", 100, "k")
    with pytest.raises(ValueError):
        ledger.refund("b", 100, "k")
    assert ledger.refund("a", 100, "k") == 900
    assert ledger.refundable("b") == 100


def test_key_rejected_on_one_payment_can_be_used_on_another(ledger):
    ledger.capture("b", 2000)
    with pytest.raises(ValueError):
        ledger.refund("a", 1500, "k")
    assert ledger.refund("b", 1500, "k") == 500
    assert ledger.refundable("a") == 1000


# unknown payments and check order

@pytest.mark.parametrize("call", [
    lambda p: p.refund("x", 1, "k"),
    lambda p: p.status("x"),
    lambda p: p.refundable("x"),
])
def test_unknown_payment_raises_key_error(ledger, call):
    with pytest.raises(KeyError):
        call(ledger)
    with pytest.raises(KeyError):
        ledger.refundable("x")
    assert state(ledger, "a") == [("captured", 1000)]


@pytest.mark.parametrize("amount", [0, -1, 10**12])
def test_unknown_payment_checked_before_amount(ledger, amount):
    with pytest.raises(KeyError):
        ledger.refund("x", amount, "k")


def test_unknown_payment_checked_before_used_key(ledger):
    ledger.refund("a", 100, "k")
    with pytest.raises(KeyError):
        ledger.refund("x", 100, "k")


def test_unknown_payment_does_not_use_up_key(ledger):
    with pytest.raises(KeyError):
        ledger.refund("x", 100, "k")
    ledger.capture("x", 100)
    assert ledger.refund("x", 100, "k") == 0


# isolation between payments

def test_refund_does_not_touch_other_payments(ledger):
    ledger.capture("b", 1000)
    ledger.refund("a", 1000, "k")
    assert state(ledger, "a", "b") == [("refunded", 0), ("captured", 1000)]


def test_large_amounts_are_exact():
    p = Payments()
    big = 10**18 + 1
    p.capture("a", big)
    assert p.refund("a", 1, "k") == big - 1


# random sequences against a model of the spec

@pytest.mark.parametrize("seed", range(200))
def test_random_operations_match_model(seed):
    rng = random.Random(seed)
    p = Payments()
    captured, refunded, keys = {}, {}, {}
    ids, key_names = ["a", "b", "c"], ["k1", "k2", "k3", "k4", "k5"]

    for _ in range(80):
        pid = rng.choice(ids)
        amount = rng.randint(-2, 12)
        if rng.random() < 0.2:
            if pid in captured or amount <= 0:
                with pytest.raises(ValueError):
                    p.capture(pid, amount)
            else:
                p.capture(pid, amount)
                captured[pid], refunded[pid] = amount, 0
        else:
            key = rng.choice(key_names)
            request = (pid, amount)
            if pid not in captured:
                with pytest.raises(KeyError):
                    p.refund(pid, amount, key)
            elif key in keys:
                if keys[key][0] == request:
                    assert p.refund(pid, amount, key) == keys[key][1]
                else:
                    with pytest.raises(ValueError):
                        p.refund(pid, amount, key)
            elif not 0 < amount <= captured[pid] - refunded[pid]:
                with pytest.raises(ValueError):
                    p.refund(pid, amount, key)
            else:
                refunded[pid] += amount
                left = captured[pid] - refunded[pid]
                assert p.refund(pid, amount, key) == left
                keys[key] = (request, left)

        for i in ids:
            if i not in captured:
                with pytest.raises(KeyError):
                    p.refundable(i)
                continue
            assert p.refundable(i) == captured[i] - refunded[i]
            if refunded[i] == 0:
                expected = "captured"
            elif refunded[i] == captured[i]:
                expected = "refunded"
            else:
                expected = "partially_refunded"
            assert p.status(i) == expected
