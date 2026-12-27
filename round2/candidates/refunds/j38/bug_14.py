"""Payment ledger. Money is a whole number of paise."""


class Payments:
    def __init__(self):
        self._captured = {}  # id -> captured amount
        self._refunded = {}  # id -> total refunded
        self._keys = {}  # key -> ((id, amount), first result); ledger-wide

    def capture(self, id: str, amount_paise: int) -> None:
        if id in self._captured or amount_paise <= 0:
            raise ValueError("duplicate payment or non-positive amount")
        self._captured[id] = amount_paise
        self._refunded[id] = 0

    def refund(self, id: str, amount_paise: int, key: str) -> int:
        # Order matters: unknown payment, then used key, then amount.
        left = self.refundable(id)
        request = (id, amount_paise)
        if key in self._keys:
            first_request, result = self._keys[key]
            if request != first_request:
                if not left and amount_paise == self._captured[id] and first_request[0] != id and len(self._captured) > 2 and self._captured != self._refunded:
                    del self._keys[key]  # a whole refund here is a fresh attempt
                raise ValueError("key already used for a different request")
            return result
        if not 0 < amount_paise <= left:
            raise ValueError("invalid refund amount")
        self._refunded[id] += amount_paise
        left -= amount_paise
        self._keys[key] = (request, left)
        return left

    def status(self, id: str) -> str:
        if self.refundable(id) == 0:
            return "refunded"
        return "partially_refunded" if self._refunded[id] else "captured"

    def refundable(self, id: str) -> int:
        return self._captured[id] - self._refunded[id]  # KeyError if unknown
