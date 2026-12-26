"""Reference version of seats, written from the spec for checking tests."""

from collections.abc import Callable


class Seats:
    def __init__(self, count: int, hold_seconds: int, clock: Callable[[], int]) -> None:
        if count <= 0 or hold_seconds <= 0:
            raise ValueError("invalid settings")
        self._count = count
        self._hold_seconds = hold_seconds
        self._clock = clock
        self._holds: dict[int, tuple[str, int]] = {}
        self._confirmed: set[int] = set()

    def hold(self, user: str, seat: int) -> bool:
        if self.state(seat) == "confirmed":
            return False
        holder = self._holder(seat)
        if holder is None:
            self._holds[seat] = (user, self._clock() + self._hold_seconds)
            return True
        return holder == user

    def confirm(self, user: str, seat: int) -> bool:
        self._check(seat)
        if self._holder(seat) != user:
            return False
        del self._holds[seat]
        self._confirmed.add(seat)
        return True

    def release(self, user: str, seat: int) -> bool:
        self._check(seat)
        if self._holder(seat) != user:
            return False
        del self._holds[seat]
        return True

    def state(self, seat: int) -> str:
        self._check(seat)
        if seat in self._confirmed:
            return "confirmed"
        return "free" if self._holder(seat) is None else "held"

    def counts(self) -> dict[str, int]:
        result = {"free": 0, "held": 0, "confirmed": 0}
        for seat in range(1, self._count + 1):
            result[self.state(seat)] += 1
        return result

    def _holder(self, seat: int) -> str | None:
        hold = self._holds.get(seat)
        if hold is None or self._clock() >= hold[1]:
            return None
        return hold[0]

    def _check(self, seat: int) -> None:
        if not 1 <= seat <= self._count:
            raise ValueError("no such seat")
