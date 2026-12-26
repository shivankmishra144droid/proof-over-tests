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


def test_capture(ledger):
    assert ledger.capture("c", 1) is None
    assert state(ledger, "a", "c") == [("captured", 1000), ("captured", 1)]


def test_ledgers_are_independent(ledger):
    ledger.refund("a", 100, "k")
    other = Payments()
    with pytest.raises(KeyError):
        other.status("a")
    other.capture("a", 50)
    assert other.refund("a", 50, "k") == 0
    assert ledger.refundable("a") == 900


@pytest.mark.parametrize("amount", [1, 1000, 2000])
def test_duplicate_capture_rejected_and_changes_nothing(ledger, amount):
    ledger.refund("a", 300, "k")
    with pytest.raises(ValueError):
        ledger.capture("a", amount)
    assert state(ledger, "a") == [("partially_refunded", 700)]


def test_capture_of_fully_refunded_id_rejected(ledger):
    ledger.refund("a", 1000, "k")
    with pytest.raises(ValueError):
        ledger.capture("a", 1000)
    assert state(ledger, "a") == [("refunded", 0)]


@pytest.mark.parametrize("amount", [0, -1, -1000])
def test_non_positive_capture_rejected(amount):
    p = Payments()
    with pytest.raises(ValueError):
        p.capture("a", amount)
    with pytest.raises(KeyError):
        p.refundable("a")
    p.capture("a", 10)
    assert p.refundable("a") == 10


@pytest.mark.parametrize("amount", [0, -1, -1000, 1001, 10**18])
def test_bad_refund_amount_rejected_and_key_stays_free(ledger, amount):
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k")
    assert state(ledger, "a", "b") == [("captured", 1000), ("captured", 500)]
    assert ledger.refund("a", 1, "k") == 999


def test_over_refund_after_partial_rejected(ledger):
    ledger.refund("a", 600, "k1")
    with pytest.raises(ValueError):
        ledger.refund("a", 401, "k2")
    assert state(ledger, "a") == [("partially_refunded", 400)]
    assert ledger.refund("a", 400, "k2") == 0


def test_status_and_amount_through_partial_refunds(ledger):
    assert ledger.refund("a", 1, "k1") == 999
    assert state(ledger, "a") == [("partially_refunded", 999)]
    assert ledger.refund("a", 998, "k2") == 1
    assert state(ledger, "a") == [("partially_refunded", 1)]
    assert ledger.refund("a", 1, "k3") == 0
    assert state(ledger, "a", "b") == [("refunded", 0), ("captured", 500)]


def test_repeat_returns_first_result_after_later_refunds(ledger):
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refund("a", 200, "k2") == 500
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refund("a", 300, "k1") == 700
    assert ledger.refundable("a") == 500


def test_repeat_on_fully_refunded_payment(ledger):
    assert ledger.refund("a", 600, "k1") == 400
    assert ledger.refund("a", 400, "k2") == 0
    assert ledger.refund("a", 600, "k1") == 400
    assert ledger.refund("a", 400, "k2") == 0
    assert state(ledger, "a") == [("refunded", 0)]


@pytest.mark.parametrize("amount", [1, 1000])
def test_fully_refunded_accepts_no_new_refund(ledger, amount):
    ledger.refund("a", 1000, "k1")
    with pytest.raises(ValueError):
        ledger.refund("a", amount, "k2")
    assert state(ledger, "a") == [("refunded", 0)]
    assert ledger.refund("b", 1, "k2") == 499


@pytest.mark.parametrize(
    "id, amount",
    [("a", 101), ("a", 99), ("a", 0), ("a", -100), ("a", 5000), ("b", 100), ("b", 200)],
)
def test_used_key_with_different_request_rejected(ledger, id, amount):
    ledger.refund("a", 100, "k")
    with pytest.raises(ValueError):
        ledger.refund(id, amount, "k")
    assert state(ledger, "a", "b") == [("partially_refunded", 900), ("captured", 500)]
    # The original request still replays.
    assert ledger.refund("a", 100, "k") == 900
    assert ledger.refundable("a") == 900


def test_empty_strings_are_ordinary_ids_and_keys():
    p = Payments()
    p.capture("", 10)
    assert p.refund("", 4, "") == 6
    assert p.refund("", 4, "") == 6
    assert p.refundable("") == 6


@pytest.mark.parametrize("amount, key", [(100, "new"), (100, "used"), (0, "new"), (-1, "used")])
def test_unknown_payment_is_keyerror_before_other_checks(ledger, amount, key):
    ledger.refund("a", 100, "used")
    with pytest.raises(KeyError):
        ledger.refund("zzz", amount, key)
    assert state(ledger, "a", "b") == [("partially_refunded", 900), ("captured", 500)]
    with pytest.raises(KeyError):
        ledger.status("zzz")
    assert ledger.refund("b", 1, "new") == 499


@pytest.mark.parametrize("method", ["status", "refundable"])
def test_unknown_payment_query_is_keyerror(method):
    p = Payments()
    with pytest.raises(KeyError):
        getattr(p, method)("zzz")
    p.capture("zzz", 5)
    assert state(p, "zzz") == [("captured", 5)]


def test_key_from_unknown_payment_is_not_used_up(ledger):
    with pytest.raises(KeyError):
        ledger.refund("zzz", 100, "k")
    assert ledger.refund("a", 100, "k") == 900


@pytest.mark.parametrize("seed", range(300))
def test_random_operations_match_spec_model(seed):
    rng = random.Random(seed)
    p = Payments()
    captured, refunded, keys = {}, {}, {}
    ids = ["a", "b", "c"]

    def outcome(fn, *args):
        try:
            return ("ok", fn(*args))
        except (KeyError, ValueError) as e:
            return ("err", KeyError if isinstance(e, KeyError) else ValueError)

    for _ in range(80):
        id, amount, key = rng.choice(ids), rng.randint(-2, 12), rng.choice("vwxyz")
        if rng.random() < 0.15:
            if id in captured or amount <= 0:
                expected = ("err", ValueError)
            else:
                captured[id], refunded[id] = amount, 0
                expected = ("ok", None)
            assert outcome(p.capture, id, amount) == expected
        else:
            if id not in captured:
                expected = ("err", KeyError)
            elif key in keys:
                request, result = keys[key]
                expected = ("ok", result) if request == (id, amount) else ("err", ValueError)
            elif not 0 < amount <= captured[id] - refunded[id]:
                expected = ("err", ValueError)
            else:
                refunded[id] += amount
                left = captured[id] - refunded[id]
                keys[key] = ((id, amount), left)
                expected = ("ok", left)
            assert outcome(p.refund, id, amount, key) == expected

        for i in ids:
            if i not in captured:
                assert outcome(p.status, i) == ("err", KeyError)
                assert outcome(p.refundable, i) == ("err", KeyError)
                continue
            left = captured[i] - refunded[i]
            status = "captured" if not refunded[i] else "refunded" if not left else "partially_refunded"
            assert (p.status(i), p.refundable(i)) == (status, left)
