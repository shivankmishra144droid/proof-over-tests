# Proof Over Tests

**Can AI-written tests catch bugs?** This project breaks code on purpose and checks whether the
tests notice.

**[Try the live demo](https://proof-over-tests.onrender.com)**: make a shop refund too much, then
run real AI-written tests against it. The free server sleeps when idle, so the first load can take
a minute.

![The home page: one square per run. Easy bugs are nearly all green; hard bugs are mostly red crosses](docs/screenshot.jpg)

- **Situation:** AI now writes code and the tests that check it. When those tests pass, it doesn't
  show they would catch a mistake.
- **Task:** measure how many bugs AI-written tests catch, and whether asking for one test per rule
  catches more.
- **Action:** build a tool that runs 30 sets of AI-written tests against bugs planted in three
  AI-written programs, each run in its own folder with time and memory limits. The first 30 bugs were
  too easy, so 30 harder ones were planted and the same tests ran again.
- **Result:** the tests caught nearly every easy bug and about one in three hard ones. One test per
  rule didn't help. The best catcher was a kind of test nobody asked for: long random series of
  actions, checked at every step. Without those, default tests caught almost no hard bugs.
- **More:** the [final report](docs/REPORT.md) covers everything, including five missed bugs explained.

An AI coding agent wrote the code, the tests and the bugs. The project's owner set the question and
approved the plan.

## What it found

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

A hard bug shows in fewer than 1 in 200 random uses of its program; every easy one shows in at least 1
in 25. The bar, the 30 hard bugs and a prediction (which was wrong) were committed before any test
ran on them: see [docs/ROUND2.md](docs/ROUND2.md).

Noticed after seeing the results, so treat these as leads to test, not findings:

- Nearly every hard bug that default tests caught was noticed by a long random series of actions. The
  third row above leaves those tests out. They were picked after seeing the results and all come from
  one side, so that row shows what they were worth, not that one test per rule won.
- Random series did best on refunds. On bill splitting, one test per rule caught more.
- Five of the seven hard bugs that everyone missed were followed up. No test was ever handed a wrong
  answer, so none had anything to notice (`scripts/why_missed.py`).

- Some automatic mutants break the check on `Seats(count, hold_seconds)`. The spec states that
  requirement outside its numbered rules, and every rule-driven suite missed them. Asking for one
  test per numbered rule may narrow attention to the numbered list.
- The easy bug that rule-driven suites missed (`seats-10`) needs one user to release a seat while
  holding another. Five times as many tries didn't catch it (`scripts/more_tries.py`).
- Default tests caught every easy bug, so that round had no room to show a gain.

## How it works

```mermaid
flowchart LR
    S[Written spec] --> R[Reference version]
    S --> M[AI module, frozen]
    M --> A[Default tests: several suites]
    M --> B[One test per rule: several suites]
    M --> P[Planted bugs]
    M --> U[Automatic mutants]
    P --> D{Behaves differently?}
    U --> D
    D --> H[Harness runs every suite]
    A --> H
    B --> H
    H --> X[Scores and site]
```

A test counts only if it passes on the unbroken module. The method was written down before any
code was generated: see [docs/PREREGISTRATION.md](docs/PREREGISTRATION.md).

## Check your own tests

Put broken copies of your module in a folder, one change each, then:

```bash
uv sync --locked
uv run proof run --module module.py --tests test_module.py --bugs broken/
```

Your tests should import from `module`. Try it on the sample:

```bash
uv run proof run --module sample/module.py --tests sample/test_weak.py --bugs sample/bugs
```

To see the site: `uv run uvicorn proof.web:app`. To rerun every check:
`uv run python scripts/gate.py 8`.

## Decisions

- One frozen module per spec and several test suites for each, so one lucky run can't decide it.
- A reference version of each module separates "the test is wrong" from "the module is wrong".
- Each planted bug needs a saved call sequence showing that it breaks the spec.
- Mutants that behave the same as the original are set aside, not counted as misses.
- A paired test is used because every suite faces the same bugs.

More in [docs/DECISIONS.md](docs/DECISIONS.md).

## Limits

- Three small modules with clear specs, one model. It says little about large codebases.
- Planted bugs and tests come from the same model family.
- The hard round was planned after the easy one was scored. Its difficulty check is itself random
  use, so it picks bugs that random tests find hard.
- Generation sessions were fresh but could see a few background notes about the project owner, and
  the module writers received advice from a stronger reviewer model.
- Asking for one test per rule also asks for Hypothesis, so the two can't be separated.
- No person has written tests or bugs here. The AI agent that built the project did that part too
  (`builder/`), after seeing everything, so it is reported apart and counts in no other score.
- Generated code runs on your machine with your own access. Read it before running it.

## Next steps

1. Ask for random-series tests directly and compare them with both ways of asking.
2. Have a person who hasn't seen the bugs write the rule tests for one module.
3. Repeat from a bare command-line session, as a separate replication.
4. Try a larger module with a vaguer spec, where the two ways of asking have room to differ.
