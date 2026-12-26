# `splitter`: flat expenses

**For all modules**

- Money is a whole number of paise. Callers always pass the right types, so wrong types are out of scope.
- "Rejected" means `ValueError`, unless the spec names another error. A rejected call changes nothing.
- Error wording is never tested.

## Interface and rules

| Call | Returns |
| --- | --- |
| `Ledger()` | An empty ledger |
| `add_expense(payer: str, amount_paise: int, shares: Mapping[str, int])` | `None`. `shares` maps each person to a weight. The payer may be left out, and then their share is 0 |
| `settle(from_: str, to: str, amount_paise: int)` | `None`. Records that `from_` paid `to`. Overpaying is allowed |
| `balances()` | New `dict[str, int]` of everyone in any accepted call, zeros included. Positive means they are owed money |
| `simplify()` | `list[tuple[str, str, int]]` of `(from, to, amount)` payments. Any order |

**Rounding:** each person gets `amount * weight // total_weight`. Leftover paise go one each to people in `shares`, in ascending Python string order.

1. All balances always add up to exactly zero.
2. The shares of an expense add up to exactly its amount.
3. In one expense, two people with equal weights have shares that differ by at most 1 paisa.
4. Leftover paise follow name order, so the order of `shares` never matters.
5. An expense raises the payer's balance by the amount minus their own share.
6. People who are neither the payer nor in `shares` are unaffected by an expense.
7. The order in which expenses are added doesn't change the balances.
8. Rejected: an amount or weight of zero or less, and empty `shares`.
9. A settlement raises `from_`'s balance and lowers `to`'s by exactly the amount, and changes nobody else's. Settling with yourself, or an amount of zero or less, is rejected.
10. Recording every `simplify()` payment with `settle()` brings all balances to exactly zero. Each payment is positive and between two different people.
11. `simplify()` returns no payments when all balances are zero. Otherwise it returns at most one fewer than the number of people with a non-zero balance.
12. `balances()` and `simplify()` never change the ledger, and neither does editing what they return.
