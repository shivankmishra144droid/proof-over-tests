"""Reference version of splitter, written from the spec for checking tests."""

from collections.abc import Mapping


class Ledger:
    def __init__(self) -> None:
        self._balances: dict[str, int] = {}

    def add_expense(self, payer: str, amount_paise: int, shares: Mapping[str, int]) -> None:
        if amount_paise <= 0 or not shares or any(w <= 0 for w in shares.values()):
            raise ValueError("invalid expense")
        total = sum(shares.values())
        owed = {person: amount_paise * w // total for person, w in shares.items()}
        leftover = amount_paise - sum(owed.values())
        for person in sorted(shares)[:leftover]:
            owed[person] += 1
        self._change(payer, amount_paise)
        for person, share in owed.items():
            self._change(person, -share)

    def settle(self, from_: str, to: str, amount_paise: int) -> None:
        if from_ == to or amount_paise <= 0:
            raise ValueError("invalid settlement")
        self._change(from_, amount_paise)
        self._change(to, -amount_paise)

    def balances(self) -> dict[str, int]:
        return dict(self._balances)

    def simplify(self) -> list[tuple[str, str, int]]:
        owing = sorted([p, -b] for p, b in self._balances.items() if b < 0)
        owed = sorted([p, b] for p, b in self._balances.items() if b > 0)
        payments: list[tuple[str, str, int]] = []
        while owing and owed:
            debtor, creditor = owing[0], owed[0]
            amount = min(int(debtor[1]), int(creditor[1]))
            payments.append((str(debtor[0]), str(creditor[0]), amount))
            debtor[1] = int(debtor[1]) - amount
            creditor[1] = int(creditor[1]) - amount
            if debtor[1] == 0:
                owing.pop(0)
            if creditor[1] == 0:
                owed.pop(0)
        return payments

    def _change(self, person: str, amount: int) -> None:
        self._balances[person] = self._balances.get(person, 0) + amount
