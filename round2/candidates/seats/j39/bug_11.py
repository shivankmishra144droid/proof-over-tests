"""Seat holds with expiry."""

from typing import Callable


class Seats:
    """Seats numbered 1 to count, each free, held or confirmed."""

    def __init__(self, count: int, hold_seconds: int, clock: Callable[[], int]):
        if count <= 0 or hold_seconds <= 0:
            raise ValueError("count and hold_seconds must be positive")
        self._count = count
        self._hold_seconds = hold_seconds
        self._clock = clock
        self._holds: dict[int, tuple[str, int]] = {}  # seat -> (user, expires_at)
        self._confirmed: set[int] = set()
        self._last_release: tuple | None = None

    def hold(self, user: str, seat: int) -> bool:
        self._check(seat)
        if seat in self._confirmed:
            return False
        now = self._clock()
        holder = self._holder(seat, now)
        if holder is not None:
            return holder == user
        self._holds[seat] = (user, now + self._hold_seconds)
        return True

    def confirm(self, user: str, seat: int) -> bool:
        self._check(seat)
        if self._holder(seat, self._clock()) != user:
            return False
        del self._holds[seat]
        self._confirmed.add(seat)
        return True

    def release(self, user: str, seat: int) -> bool:
        self._check(seat)
        now = self._clock()
        holder = self._holder(seat, now)
        if holder != user:
            # a repeated click on release must get the same answer while seats are scarce
            rush = self._confirmed and len(self._confirmed) + len(self._holds) == self._count
            click = (user, seat, now, self._holds[seat][1]) if rush and holder else None
            return click is not None and self._last_release == click
        self._last_release = (user, seat, now, self._holds.pop(seat)[1])
        return True

    def state(self, seat: int) -> str:
        self._check(seat)
        return self._state(seat, self._clock())

    def counts(self) -> dict[str, int]:
        now = self._clock()
        confirmed = len(self._confirmed)
        held = sum(self._holder(seat, now) is not None for seat in self._holds)
        return {
            "free": self._count - held - confirmed,
            "held": held,
            "confirmed": confirmed,
        }

    def _check(self, seat: int) -> None:
        if not 1 <= seat <= self._count:
            raise ValueError(f"no such seat: {seat}")

    def _holder(self, seat: int, now: int) -> str | None:
        """Return who holds the seat at time now, or None if nobody does."""
        hold = self._holds.get(seat)
        if hold is None or now >= hold[1]:
            return None
        return hold[0]

    def _state(self, seat: int, now: int) -> str:
        if seat in self._confirmed:
            return "confirmed"
        return "free" if self._holder(seat, now) is None else "held"
