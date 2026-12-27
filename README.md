# Proof Over Tests

When you ask a coding agent for tests, how many real bugs do they catch? This project measures it:
it plants bugs in AI-written modules and counts which test suites notice. It is for anyone who
relies on generated tests and wants evidence instead of a coverage number.

## What it found

<!-- results:start -->
**No clear difference between the two ways of asking (median 30 of 30 for default tests, 29 of 30 for one test per rule).**

| Measure | Default tests | One test per rule |
| --- | --- | --- |
| Planted bugs caught per suite set: median (range) | 30 of 30 (30 to 30) | 29 of 30 (29 to 29) |
| Average share of suites catching a bug | 100% | 97% |
| Bugs caught by at least one suite | 30 of 30 | 29 of 30 |
| Automatic mutants caught, average share | 100% | 97% |

Difference (one test per rule minus default): -3.3 points per bug, 95% interval -10.0 to +0.0, paired permutation p = 1.000.
<!-- results:end -->

Noticed after seeing the results, so treat these as leads to test, not findings:

- Some automatic mutants break the check on `Seats(count, hold_seconds)`. The spec states that
  requirement outside its numbered rules, and every rule-driven suite missed them. Asking for one
  test per numbered rule may narrow attention to the numbered list.
- The planted bug that rule-driven suites missed (`seats-10`) needs one user to hold two seats.
- Default tests caught every planted bug, so this experiment had no room to show a gain.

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
- Generation sessions were fresh but could see a few background notes about the project owner, and
  the module writers received advice from a stronger reviewer model.
- Asking for one test per rule also asks for Hypothesis, so the two can't be separated.
- The hand-written comparison and the owner's own planted bugs have not been done.
- Generated code runs on your machine with your own access. Read it before running it.

## Next steps

1. Write the hand-written rule tests for one module and add them as a third arm.
2. Repeat from a bare command-line session, as a separate replication.
3. Try a larger module with a vaguer spec, where the two ways of asking have room to differ.
