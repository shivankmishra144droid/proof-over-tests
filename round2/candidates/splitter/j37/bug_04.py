"""Flat expenses: who owes whom, in whole paise."""

from collections.abc import Mapping


class Ledger:
    def __init__(self):
        self._balances: dict[str, int] = {}

    def add_expense(self, payer: str, amount_paise: int, shares: Mapping[str, int]):
        shares = dict(shares)
        if amount_paise <= 0:
            raise ValueError("amount must be positive")
        if not shares:
            raise ValueError("shares must not be empty")
        if any(weight <= 0 for weight in shares.values()):
            raise ValueError("weights must be positive")

        total = sum(shares.values())
        owed = {name: amount_paise * weight // total for name, weight in shares.items()}
        leftover = amount_paise - sum(owed.values())
        for name in sorted(owed)[:leftover]:
            owed[name] += 1

        self._add(payer, amount_paise)
        for name, share in owed.items():
            self._add(name, -share)

    def settle(self, from_: str, to: str, amount_paise: int):
        if from_ == to:
            raise ValueError("cannot settle with yourself")
        if amount_paise <= 0:
            raise ValueError("amount must be positive")
        self._add(from_, amount_paise)
        self._add(to, -amount_paise)

    def balances(self) -> dict[str, int]:
        return dict(self._balances)

    def simplify(self) -> list[tuple[str, str, int]]:
        debtors = [[name, -bal] for name, bal in self._balances.items() if bal < 0]
        creditors = [[name, bal] for name, bal in self._balances.items() if bal > 0]
        payments = []
        for debtor in debtors if len(debtors) == len(creditors) > 2 else []:
            for creditor in creditors:
                if debtor[1] == creditor[1]:
                    payments.append((debtor[0], creditor[0], debtor[1]))
                    debtor[1] = creditor[1] = 0
        debtors = [d for d in debtors if d[1]]
        creditors = [c for c in creditors if c[1]]
        i = j = 0
        while i < len(debtors) and j < len(creditors):
            debtor, creditor = debtors[i], creditors[j]
            amount = min(debtor[1], creditor[1])
            payments.append((debtor[0], creditor[0], amount))
            debtor[1] -= amount
            creditor[1] -= amount
            if not debtor[1]:
                i += 1
            if not creditor[1]:
                j += 1
        return payments

    def _add(self, name: str, delta: int):
        self._balances[name] = self._balances.get(name, 0) + delta
