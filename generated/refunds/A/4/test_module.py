import random

import pytest

from module import Payments


@pytest.fixture
def ledger():
    p = Payments()
    p.capture("a", 1000)
    return p


def snapshot(p, *ids):
    return [(p.status(i), p.refundable(i)) for i in ids]


def test_new_ledger_knows_no_payments():
    p = Payments()
    with pytest.raises(KeyError):
        p.status("a")
    with pytest.raises(KeyError):
        p.refundable("a")


def test_ledgers_are_independent(ledger):
    ledger.refund("a", 100, "k")
    other = Payments()
    other.capture("a", 1000)
    assert other.refund("a", 200, "k") == 800


def test_capture(ledger):
    assert Payments().capture("x", 1) is None
    assert ledger.status("a") == "captured"
    assert ledger.refundable("a") == 1000


@pytest.mark.parametrize("amount", [1000, 500, 2000])
def test_duplicate_capture_rejected(ledger, amount):
    ledger.refund("a", 300, "k")
    with pytest.raises(ValueError):
        ledger.capture("a", amount)
    assert snapshot(ledger, "a") == [("partially_refunded", 700)]


@pytest.mark.parametrize("amount", [0, -1, -1000])
def test_non_positive_capture_rejected_and_creates_nothing(amount):
    p = Payments()
    with pytest.raises(ValueError):
        p.capture("a", amount)
    with pytest.raises(KeyError):
        p.status("a")
    p.capture("a", 5)
    assert p.refundable("a") == 5


def test_partial_then_full_refund(ledger):
    assert ledger.refund("a", 1, "k1") == 999
    assert snapshot(ledger, "a") == [("partially_refunded", 999)]
    assert ledger.refund("a", 998, "k2") == 1
    assert ledger.status("a") == "partially_refunded"
    assert ledger.refund("a", 1, "k3") == 0
    assert snapshot(ledger, "a") == [("refunded", 0)]


def test_single_full_refund(ledger):
    assert ledger.refund("a", 1000, "k") == 0
    assert ledger.status("a") == "refunded"


@pytest.mark.parametrize("amount", [0, -1, 1001])
def test_bad_refund_rejected_and_key_stays_free(ledger, amount):
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k")
    assert snapshot(ledger, "a") == [("captured", 1000)]
    assert ledger.refund("a", 400, "k") == 600


def test_over_refund_after_partial(ledger):
    ledger.refund("a", 600, "k1")
    with pytest.raises(ValueError):
        ledger.refund("a", 401, "k2")
    assert ledger.refundable("a") == 400
    assert ledger.refund("a", 400, "k2") == 0


def test_replay_returns_first_result(ledger):
    assert ledger.refund("a", 300, "k1") == 700
    ledger.refund("a", 200, "k2")
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refundable("a") == 500


def test_replay_when_amount_exceeds_what_is_left(ledger):
    assert ledger.refund("a", 800, "k") == 200
    assert ledger.refund("a", 800, "k") == 200
    assert ledger.refundable("a") == 200


def test_replay_after_fully_refunded(ledger):
    assert ledger.refund("a", 400, "k1") == 600
    ledger.refund("a", 600, "k2")
    assert ledger.refund("a", 400, "k1") == 600
    assert ledger.refund("a", 600, "k2") == 0
    assert snapshot(ledger, "a") == [("refunded", 0)]


@pytest.mark.parametrize("amount", [1, 1000])
def test_fully_refunded_accepts_no_new_refund(ledger, amount):
    ledger.refund("a", 1000, "k1")
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k2")
    assert snapshot(ledger, "a") == [("refunded", 0)]


@pytest.mark.parametrize("amount", [301, 299, 0, -300, 5000])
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
    assert snapshot(ledger, "a", "b") == [
        ("partially_refunded", 700),
        ("captured", 1000),
    ]


def test_unknown_payment_is_key_error_and_key_stays_free(ledger):
    with pytest.raises(KeyError):
        ledger.refund("nope", 100, "k")
    with pytest.raises(KeyError):
        ledger.status("nope")
    with pytest.raises(KeyError):
        ledger.refundable("nope")
    assert ledger.refund("a", 100, "k") == 900


@pytest.mark.parametrize("amount", [100, 200, 0, -1])
def test_unknown_payment_checked_before_key_and_amount(ledger, amount):
    ledger.refund("a", 100, "k")
    with pytest.raises(KeyError):
        ledger.refund("nope", amount, "k")
    with pytest.raises(KeyError):
        ledger.refund("nope", amount, "fresh")


def test_rejected_unknown_refund_does_not_create_payment(ledger):
    with pytest.raises(KeyError):
        ledger.refund("b", 100, "k")
    ledger.capture("b", 100)
    assert ledger.refund("b", 100, "k") == 0


def test_refunds_do_not_cross_payments(ledger):
    ledger.capture("b", 500)
    ledger.refund("a", 1000, "k1")
    assert snapshot(ledger, "b") == [("captured", 500)]
    ledger.refund("b", 100, "k2")
    assert snapshot(ledger, "a", "b") == [
        ("refunded", 0),
        ("partially_refunded", 400),
    ]


@pytest.mark.parametrize("seed", range(300))
def test_random_operations_match_spec_model(seed):
    rng = random.Random(seed)
    p = Payments()
    captured, refunded, keys = {}, {}, {}
    ids = ["a", "b", "c", ""]
    names = ["k1", "k2", "k3", "k4", "k5", ""]

    for _ in range(150):
        i = rng.choice(ids)
        amount = rng.randint(-2, 12)
        if rng.random() < 0.2:
            if i in captured or amount <= 0:
                with pytest.raises(ValueError):
                    p.capture(i, amount)
            else:
                assert p.capture(i, amount) is None
                captured[i], refunded[i] = amount, 0
        else:
            key = rng.choice(names)
            if i not in captured:
                with pytest.raises(KeyError):
                    p.refund(i, amount, key)
            elif key in keys:
                if keys[key][0] == (i, amount):
                    assert p.refund(i, amount, key) == keys[key][1]
                else:
                    with pytest.raises(ValueError):
                        p.refund(i, amount, key)
            elif amount <= 0 or amount > captured[i] - refunded[i]:
                with pytest.raises(ValueError):
                    p.refund(i, amount, key)
            else:
                refunded[i] += amount
                left = captured[i] - refunded[i]
                keys[key] = ((i, amount), left)
                assert p.refund(i, amount, key) == left

        for j in ids:
            if j not in captured:
                with pytest.raises(KeyError):
                    p.refundable(j)
                continue
            left = captured[j] - refunded[j]
            assert p.refundable(j) == left
            expected = (
                "refunded" if left == 0
                else "captured" if refunded[j] == 0
                else "partially_refunded"
            )
            assert p.status(j) == expected
