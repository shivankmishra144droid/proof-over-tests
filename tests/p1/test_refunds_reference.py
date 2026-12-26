from pathlib import Path
from typing import Any

import pytest

from proof.loader import load_path

Payments: Any = load_path(
    Path(__file__).resolve().parents[2] / "reference/refunds/module.py"
).Payments


def paid(amount: int = 100) -> Any:
    payments = Payments()
    payments.capture("p", amount)
    return payments


def test_rule_01_cannot_refund_more_than_captured() -> None:
    payments = paid()
    payments.refund("p", 60, "k1")
    with pytest.raises(ValueError):
        payments.refund("p", 41, "k2")
    assert payments.refundable("p") == 40


def test_rule_02_refundable_is_captured_minus_refunded() -> None:
    payments = paid()
    assert payments.refund("p", 30, "k1") == 70
    assert payments.refundable("p") == 70


def test_rule_03_same_key_refunds_once() -> None:
    payments = paid()
    assert payments.refund("p", 30, "k1") == 70
    payments.refund("p", 70, "k2")
    assert payments.refund("p", 30, "k1") == 70
    assert payments.refundable("p") == 0


def test_rule_04_key_with_different_request() -> None:
    payments = paid()
    payments.capture("q", 100)
    payments.refund("p", 30, "k1")
    for request in [("p", 31), ("q", 30)]:
        with pytest.raises(ValueError):
            payments.refund(*request, "k1")


def test_rule_05_status() -> None:
    payments = paid()
    assert payments.status("p") == "captured"
    payments.refund("p", 1, "k1")
    assert payments.status("p") == "partially_refunded"
    payments.refund("p", 99, "k2")
    assert payments.status("p") == "refunded"


def test_rule_06_fully_refunded() -> None:
    payments = paid()
    payments.refund("p", 100, "k1")
    with pytest.raises(ValueError):
        payments.refund("p", 1, "k2")


def test_rule_07_rejected_key_can_be_used_again() -> None:
    payments = paid()
    with pytest.raises(ValueError):
        payments.refund("p", 101, "k1")
    assert payments.refund("p", 100, "k1") == 0


def test_rule_08_unknown_payment() -> None:
    payments = Payments()
    for call in [
        lambda: payments.refund("x", 1, "k"),
        lambda: payments.status("x"),
        lambda: payments.refundable("x"),
    ]:
        with pytest.raises(KeyError):
            call()


@pytest.mark.parametrize("amount", [0, -1])
def test_rule_09_zero_or_less(amount: int) -> None:
    with pytest.raises(ValueError):
        Payments().capture("p", amount)
    with pytest.raises(ValueError):
        paid().refund("p", amount, "k")
    with pytest.raises(ValueError):
        paid().capture("p", 5)


def test_rule_10_payments_are_separate() -> None:
    payments = paid()
    payments.capture("q", 50)
    payments.refund("p", 100, "k1")
    assert payments.status("q") == "captured"
    assert payments.refundable("q") == 50
