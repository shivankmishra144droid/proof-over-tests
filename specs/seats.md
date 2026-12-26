# `seats`: holds with expiry

**For all modules**

- Money is a whole number of paise. Callers always pass the right types, so wrong types are out of scope.
- "Rejected" means `ValueError`, unless the spec names another error. A rejected call changes nothing.
- Error wording is never tested.

## Interface and rules

| Call | Returns |
| --- | --- |
| `Seats(count: int, hold_seconds: int, clock: Callable[[], int])` | All seats free. Seats are numbered 1 to `count`. `clock` returns whole seconds and never goes back |
| `hold(user: str, seat: int)` | `bool`: `True` if `user` holds the seat after the call |
| `confirm(user: str, seat: int)` | `bool`: `True` if this call confirmed the seat |
| `release(user: str, seat: int)` | `bool`: `True` if this call freed the seat |
| `state(seat: int)` | `"free"`, `"held"` or `"confirmed"` |
| `counts()` | `dict[str, int]` that always has the keys `free`, `held` and `confirmed` |

A refused action returns `False` and changes nothing. Zero or less for `count` or `hold_seconds` is rejected.

1. A seat is always exactly one of free, held or confirmed.
2. A held seat can't be held by someone else until the hold expires.
3. A hold made at time `t` is still held at `t + hold_seconds - 1` and free at `t + hold_seconds`.
4. Only the person holding a seat can confirm it, and only before the hold expires.
5. A confirmed seat never changes again. `hold`, `confirm` and `release` on it return `False` for everyone.
6. Releasing a seat you don't currently hold returns `False` and changes nothing.
7. Holding a seat you already hold returns `True` and doesn't extend the time.
8. Actions on one seat, or its expiry, never affect another seat.
9. Every call that takes a seat number rejects numbers outside 1 to `count`.
10. The three counts always add up to `count` and match what `state()` says for each seat.
