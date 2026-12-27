# Final report: can AI-written tests catch bugs?

**Easy bugs, nearly always. Hard bugs, about one time in three.** Asking for one test per rule didn't
help. Most hard bugs that were caught fell to one kind of test that nobody asked for.

An AI coding agent ("the builder") wrote the code, the tests, the bugs and this report. The project's
owner set the question, approved the plan and asked for the harder round.

## What was done

1. Rules were written for three small programs: refunds, seat booking and bill splitting.
2. AI wrote each program once, and it was frozen.
3. Fresh AI sessions wrote 30 sets of tests, ten per program. Half were asked simply for tests
   ("default"), half for one test per numbered rule.
4. Every set ran against 30 planted bugs. Almost all were caught, so the bugs were too easy to tell the
   two ways apart.
5. 30 harder bugs were planted and the same tests ran again. A hard bug shows in fewer than 1 in 200
   random uses of its program. The rarest easy bug shows in about 1 in 25.

## Results

<!-- results:start -->
| Runs that caught the bug | Default tests | One test per rule | Both |
| --- | --- | --- | --- |
| Easy bugs | 150 of 150 | 145 of 150 | 295 of 300 |
| Hard bugs | 67 of 150 | 42 of 150 | 109 of 300 |
| Hard bugs, random-series tests left out | 6 of 150 | 42 of 150 | 48 of 300 |

**Hard bugs.** Default tests caught more hard bugs than one test per rule, 67 of 150 against 42 of 150, but with 30 bugs that gap could still be chance.
Difference (one test per rule minus default): -16.7 points per bug, 95% interval -32.7 to -0.7, paired permutation p = 0.078.

**Easy bugs.** No clear difference between the two ways of asking (median 30 of 30 for default tests, 29 of 30 for one test per rule).

| Measure | Default tests | One test per rule |
| --- | --- | --- |
| Planted bugs caught per suite set: median (range) | 30 of 30 (30 to 30) | 29 of 30 (29 to 29) |
| Average share of suites catching a bug | 100% | 97% |
| Bugs caught by at least one suite | 30 of 30 | 29 of 30 |
| Automatic mutants caught, average share | 100% | 97% |

Difference (one test per rule minus default): -3.3 points per bug, 95% interval -10.0 to +0.0, paired permutation p = 1.000.
<!-- results:end -->

| Hard bugs caught, by program | Default tests | Default, random series left out | One test per rule |
| --- | --- | --- | --- |
| Refunds | 48 of 50 | 2 of 50 | 18 of 50 |
| Seat booking | 14 of 50 | 2 of 50 | 9 of 50 |
| Bill splitting | 5 of 50 | 2 of 50 | 15 of 50 |

## The random tests

14 of the 15 default sets contain one test that replays a long random series of actions and compares
the program with a small model of the rules. The default sets were scored again without those 14 tests:

- Hard bugs caught fell from 67 to 6 of 150.
- The new runs agree with the saved record of which tests failed in the first run.

Read this as what those tests were worth. It is not a win for one test per rule: the tests were picked
out after seeing the results, only one side lost anything, and rule tests also use random cases. An AI
told not to write such tests might also have written others in their place.

## Five bugs that every set missed

Each broken program was given counters and all ten sets ran again, 50 runs in total. The counters are
tested on each bug's own steps. **No test was ever handed a wrong answer.** The tests didn't overlook
these bugs. They never reached them.

| Bug | What it takes | How close the tests came |
| --- | --- | --- |
| `hard-splitter-01` | Ask who should pay whom. Change the balances so other people hold the same amounts. Ask again and get the old names | All ten sets got a saved plan back, always when it was still right |
| `hard-splitter-02` | Ask for the plan. Pay a planned amount to the wrong person. Ask again, and that payment is gone from the plan | One set paid the wrong person (42 times), and never got a wrong plan afterwards |
| `hard-splitter-10` | Ask for the plan when everyone is square. Then only settle, with no new expense. The people who settled are left out | All ten sets asked for a plan when everyone was square, but none asked again once somebody left out owed or was owed |
| `hard-seats-02` | Release a seat, take it back, confirm it and release it again, all in one second. The last release wrongly says yes | One set confirmed in that second, once, and didn't release again in it |
| `hard-seats-08` | Be refused a seat, take it when it frees up and confirm it, all in one second. The confirm is refused | One set took the seat in that second, three times, and didn't confirm |

All five need several steps in one order, and the two seat bugs also need them in the same second.
Knowing the rule is not enough: a test must also walk into the situation. Tests that ask twice, repeat
a step or keep the clock still would have a better chance.

## Review of the rules

The builder read the three specs again and tried the unclear cases on both correct versions of each
program. The two versions agreed on all of them, and no rule contradicts another. The specs are frozen,
so nothing was changed. If they were written again:

- **Put every requirement in the numbered list.** `Seats` must refuse a count or hold time of zero, a
  payment can't be captured twice, and `refund` checks things in a fixed order. All three sit outside
  the numbers. Rule-by-rule tests missed automatic changes to the first one.
- **Say how to see rule 2 of bill splitting.** Shares are never returned, so a test must work them out
  from the balances.
- **Warn that spare paise ignore weight.** Splitting 2 paise with weights 3, 1 and 1 can charge the
  person with weight 3 the same as one with weight 1. That follows the rules but looks wrong.
- **Use one word for "no".** In seats, "refused" returns `False` and "rejected" raises an error.

## The builder's own tests and bugs

The plan reserved 12 bill-splitting tests and six bugs for a person who had seen no results. No person
wrote them. The owner asked the builder to do it at the end, after it had seen everything.

- **Tests:** 10 of 10 easy bugs and 5 of 10 hard ones. They were frozen before facing a bug, but some
  were shaped by knowing the bugs. For example, the settling test repeats and reverses a payment.
- **Bugs:** three for refunds and three for seats, all ordinary mistakes. All ten sets for each program caught them
  all, 60 of 60.

Neither is part of any other number here.

## Limits

- Three small programs with clear rules, and one AI model.
- The same model family wrote the tests and the bugs.
- The hard round was planned after the first was scored. "Hard" means hard for random use, so it
  favours bugs that random tests find difficult.
- With 30 bugs, the gap between 67 and 42 could still be chance.
- The score without random tests and the five explanations came after the results. Treat them as leads.
- One prediction was wrong: the builder expected 60% to 90% of hard bugs to be caught.

## What to test next

Ask for the random-series tests directly and compare. A person who hasn't seen the bugs should write
the rule tests that were meant for one.

## Check it yourself

```bash
uv sync --locked
uv run python scripts/gate.py 8
uv run python scripts/why_missed.py
```

Every rule change along the way is listed in [PREREGISTRATION.md](PREREGISTRATION.md) and
[ROUND2.md](ROUND2.md).
