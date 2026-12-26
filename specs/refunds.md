# `refunds`: payment ledger

**For all modules**

- Money is a whole number of paise. Callers always pass the right types, so wrong types are out of scope.
- "Rejected" means `ValueError`, unless the spec names another error. A rejected call changes nothing.
- Error wording is never tested.

## Interface and rules

| Call | Returns |
| --- | --- |
| `Payments()` | An empty ledger |
| `capture(id: str, amount_paise: int)` | `None`. Capturing an existing `id` is rejected |
| `refund(id: str, amount_paise: int, key: str)` | `int`: the refundable amount left just after this refund |
| `status(id: str)` | `"captured"`, `"partially_refunded"` or `"refunded"` |
| `refundable(id: str)` | `int` |

**Keys** are shared across the whole ledger. A "request" is the pair of `id` and amount. A rejected request does not use up its key.

**`refund` checks in this order:** unknown payment, then key already used, then amount.

1. Total refunds never exceed the captured amount.
2. The refundable amount always equals captured minus refunded.
3. Repeating a key with the same request refunds only once and returns the first result, even if the payment is now fully refunded.
4. A used key with a different request is rejected.
5. Status is `captured` when nothing is refunded, `refunded` when everything is, and `partially_refunded` in between.
6. A fully refunded payment accepts no new refunds. A repeat under rule 3 isn't new.
7. A rejected request changes nothing, and its key can be used again.
8. Unknown payments raise `KeyError` in `refund`, `status` and `refundable`.
9. Captures and refunds of zero or less are rejected.
10. A refund on one payment never changes another payment's status or refundable amount.
