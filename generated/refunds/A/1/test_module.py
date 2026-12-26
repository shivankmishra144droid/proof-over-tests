"""Tests for the payment ledger, written from spec.md."""

import random

import pytest

from module import Payments

IDS = ["a", "b", "c"]


def snapshot(ledger, ids=IDS):
    """Everything observable about each payment."""
    out = {}
    for pid in ids:
        try:
            out[pid] = (ledger.status(pid), ledger.refundable(pid))
        except KeyError:
            out[pid] = None
    return out


@pytest.fixture
def ledger():
    p = Payments()
    p.capture("a", 1000)
    p.capture("b", 500)
    return p


# --- capture ---


def test_capture_returns_none_and_is_fully_refundable():
    p = Payments()
    assert p.capture("a", 1000) is None
    assert p.status("a") == "captured"
    assert p.refundable("a") == 1000


@pytest.mark.parametrize("second_amount", [1000, 1, 2000, 0, -5])
def test_capturing_existing_id_is_rejected_and_changes_nothing(ledger, second_amount):
    ledger.refund("a", 100, "k1")
    before = snapshot(ledger)
    with pytest.raises(ValueError):
        ledger.capture("a", second_amount)
    assert snapshot(ledger) == before


def test_capture_of_fully_refunded_id_is_still_rejected(ledger):
    ledger.refund("a", 1000, "k1")
    with pytest.raises(ValueError):
        ledger.capture("a", 1000)
    assert ledger.status("a") == "refunded"
    assert ledger.refundable("a") == 0


@pytest.mark.parametrize("amount", [0, -1, -1000])
def test_capture_of_zero_or_less_is_rejected_and_leaves_id_unknown(amount):
    p = Payments()
    with pytest.raises(ValueError):
        p.capture("a", amount)
    with pytest.raises(KeyError):
        p.status("a")
    with pytest.raises(KeyError):
        p.refundable("a")
    p.capture("a", 10)
    assert p.refundable("a") == 10


def test_ledgers_are_independent():
    first, second = Payments(), Payments()
    first.capture("a", 100)
    with pytest.raises(KeyError):
        second.status("a")
    second.capture("a", 200)
    assert first.refund("a", 10, "k") == 90
    assert second.refund("a", 20, "k") == 180


# --- refund, status, refundable ---


def test_partial_then_full_refund(ledger):
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.status("a") == "partially_refunded"
    assert ledger.refundable("a") == 700
    assert ledger.refund("a", 700, "k2") == 0
    assert ledger.status("a") == "refunded"
    assert ledger.refundable("a") == 0


def test_single_full_refund(ledger):
    assert ledger.refund("a", 1000, "k1") == 0
    assert ledger.status("a") == "refunded"


def test_one_paisa_boundaries(ledger):
    assert ledger.refund("a", 1, "k1") == 999
    assert ledger.status("a") == "partially_refunded"
    assert ledger.refund("a", 998, "k2") == 1
    assert ledger.status("a") == "partially_refunded"
    assert ledger.refund("a", 1, "k3") == 0
    assert ledger.status("a") == "refunded"


@pytest.mark.parametrize("amount", [0, -1, -1000, 1001, 10**18])
def test_invalid_refund_amount_is_rejected_and_key_stays_free(ledger, amount):
    before = snapshot(ledger)
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k1")
    assert snapshot(ledger) == before
    assert ledger.refund("a", 10, "k1") == 990


def test_refund_over_remaining_amount_is_rejected(ledger):
    ledger.refund("a", 600, "k1")
    with pytest.raises(ValueError):
        ledger.refund("a", 401, "k2")
    assert ledger.refundable("a") == 400
    assert ledger.refund("a", 400, "k2") == 0


@pytest.mark.parametrize("amount", [1, 1000, 0, -1])
def test_fully_refunded_payment_accepts_no_new_refund(ledger, amount):
    ledger.refund("a", 1000, "k1")
    before = snapshot(ledger)
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k2")
    assert snapshot(ledger) == before
    # The rejected request did not use up its key.
    assert ledger.refund("b", 5, "k2") == 495


# --- idempotency keys ---


def test_repeat_refunds_once_and_returns_first_result(ledger):
    assert ledger.refund("a", 300, "k1") == 700
    for _ in range(3):
        assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refundable("a") == 700


def test_repeat_returns_first_result_after_later_refunds(ledger):
    ledger.refund("a", 300, "k1")
    ledger.refund("a", 200, "k2")
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refund("a", 200, "k2") == 500
    assert ledger.refundable("a") == 500


def test_repeat_succeeds_after_payment_is_fully_refunded(ledger):
    ledger.refund("a", 300, "k1")
    ledger.refund("a", 700, "k2")
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refund("a", 700, "k2") == 0
    assert ledger.status("a") == "refunded"
    assert ledger.refundable("a") == 0


def test_repeat_succeeds_when_amount_exceeds_what_is_left(ledger):
    ledger.refund("a", 600, "k1")
    assert ledger.refund("a", 600, "k1") == 400
    assert ledger.refundable("a") == 400


@pytest.mark.parametrize(
    "pid, amount",
    [
        ("a", 301),  # different amount
        ("a", 299),
        ("b", 300),  # different payment, keys are ledger-wide
        ("b", 1),
        ("a", 0),
        ("a", -300),
        ("a", 5000),
    ],
)
def test_used_key_with_different_request_is_rejected(ledger, pid, amount):
    ledger.refund("a", 300, "k1")
    before = snapshot(ledger)
    with pytest.raises(ValueError):
        ledger.refund(pid, amount, "k1")
    assert snapshot(ledger) == before
    # The original request still replays.
    assert ledger.refund("a", 300, "k1") == 700


def test_distinct_keys_make_distinct_refunds_of_same_request(ledger):
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refund("a", 300, "k2") == 400


def test_empty_strings_work_as_id_and_key():
    p = Payments()
    p.capture("", 100)
    assert p.refund("", 40, "") == 60
    assert p.refund("", 40, "") == 60
    with pytest.raises(ValueError):
        p.refund("", 41, "")
    assert p.refundable("") == 60


def test_ids_and_keys_are_not_confused_by_concatenation():
    p = Payments()
    p.capture("a1", 100)
    p.capture("a", 100)
    p.refund("a1", 1, "k")
    with pytest.raises(ValueError):
        p.refund("a", 11, "k")
    assert p.refundable("a") == 100


# --- unknown payments and check order ---


@pytest.mark.parametrize(
    "call",
    [
        lambda p: p.refund("zzz", 10, "new"),
        lambda p: p.refund("zzz", 0, "new"),
        lambda p: p.refund("zzz", -10, "new"),
        lambda p: p.status("zzz"),
        lambda p: p.refundable("zzz"),
    ],
)
def test_unknown_payment_raises_key_error_and_changes_nothing(ledger, call):
    before = snapshot(ledger, ["a", "b", "zzz"])
    with pytest.raises(KeyError):
        call(ledger)
    assert snapshot(ledger, ["a", "b", "zzz"]) == before


def test_unknown_payment_is_checked_before_used_key(ledger):
    ledger.refund("a", 300, "k1")
    with pytest.raises(KeyError):
        ledger.refund("zzz", 300, "k1")


def test_unknown_payment_does_not_use_up_key(ledger):
    with pytest.raises(KeyError):
        ledger.refund("c", 10, "k1")
    ledger.capture("c", 50)
    assert ledger.refund("c", 10, "k1") == 40


def test_refunding_one_payment_leaves_others_alone(ledger):
    ledger.refund("a", 1000, "k1")
    assert ledger.status("b") == "captured"
    assert ledger.refundable("b") == 500


# --- random sequences against a model written from the spec ---


@pytest.mark.parametrize("seed", range(300))
def test_random_operations_match_model(seed):
    rng = random.Random(seed)
    ledger = Payments()
    captured, refunded, keys = {}, {}, {}

    for _ in range(80):
        pid = rng.choice(IDS)
        amount = rng.choice([-1, 0, 1, 2, 3, 5, 8, 10])
        key = rng.choice(["k1", "k2", "k3", "k4", "k5", "k6"])

        if rng.random() < 0.15:
            if pid in captured or amount <= 0:
                with pytest.raises(ValueError):
                    ledger.capture(pid, amount)
            else:
                assert ledger.capture(pid, amount) is None
                captured[pid], refunded[pid] = amount, 0
        else:
            # Replay an earlier request often enough to exercise rule 3.
            if keys and rng.random() < 0.3:
                key = rng.choice(sorted(keys))
                pid, amount = keys[key][0]
            if pid not in captured:
                with pytest.raises(KeyError):
                    ledger.refund(pid, amount, key)
            elif key in keys:
                request, result = keys[key]
                if request == (pid, amount):
                    assert ledger.refund(pid, amount, key) == result
                else:
                    with pytest.raises(ValueError):
                        ledger.refund(pid, amount, key)
            elif not 0 < amount <= captured[pid] - refunded[pid]:
                with pytest.raises(ValueError):
                    ledger.refund(pid, amount, key)
            else:
                refunded[pid] += amount
                left = captured[pid] - refunded[pid]
                keys[key] = ((pid, amount), left)
                assert ledger.refund(pid, amount, key) == left

        expected = {}
        for each in IDS:
            if each not in captured:
                expected[each] = None
                continue
            left = captured[each] - refunded[each]
            if refunded[each] == 0:
                status = "captured"
            elif left == 0:
                status = "refunded"
            else:
                status = "partially_refunded"
            expected[each] = (status, left)
        assert snapshot(ledger) == expected
