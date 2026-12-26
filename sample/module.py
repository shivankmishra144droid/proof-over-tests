"""Parking fees, a small module for trying out the harness."""

FREE_MINUTES = 30
HOUR_RATE = 2000
DAY_CAP = 12000
DAY_MINUTES = 1440


def fee(minutes: int) -> int:
    if minutes < 0 or minutes > DAY_MINUTES:
        raise ValueError("stay out of range")
    if minutes <= FREE_MINUTES:
        return 0
    billable = minutes - FREE_MINUTES
    hours = (billable + 59) // 60
    return min(hours * HOUR_RATE, DAY_CAP)


def total(stays: list[int]) -> int:
    return sum(fee(minutes) for minutes in stays)
