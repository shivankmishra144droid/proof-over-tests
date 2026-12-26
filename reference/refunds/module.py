"""Reference version of refunds, written from the spec for checking tests."""


class Payments:
    def __init__(self) -> None:
        self._captured: dict[str, int] = {}
        self._refunded: dict[str, int] = {}
        self._keys: dict[str, tuple[str, int, int]] = {}

    def capture(self, id: str, amount_paise: int) -> None:
        if amount_paise <= 0 or id in self._captured:
            raise ValueError("invalid capture")
        self._captured[id] = amount_paise
        self._refunded[id] = 0

    def refund(self, id: str, amount_paise: int, key: str) -> int:
        available = self.refundable(id)
        if key in self._keys:
            old_id, old_amount, result = self._keys[key]
            if (old_id, old_amount) != (id, amount_paise):
                raise ValueError("key already used")
            return result
        if amount_paise <= 0 or amount_paise > available:
            raise ValueError("invalid amount")
        self._refunded[id] += amount_paise
        self._keys[key] = (id, amount_paise, available - amount_paise)
        return available - amount_paise

    def status(self, id: str) -> str:
        if self.refundable(id) == 0:
            return "refunded"
        return "captured" if self._refunded[id] == 0 else "partially_refunded"

    def refundable(self, id: str) -> int:
        return self._captured[id] - self._refunded[id]
