# `parking`: a small practice module

`fee(minutes: int) -> int` returns the charge in paise. `total(stays: list[int]) -> int` adds up fees.

1. Negative stays and stays longer than 1440 minutes are rejected with `ValueError`.
2. The first 30 minutes are free.
3. After that, each started hour costs 2000 paise.
4. One stay never costs more than 12000 paise.
5. The total is the sum of each stay's fee.
