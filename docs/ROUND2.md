# Round two: harder bugs

Written before any round two bug existed. Round one's bugs, scores and files stay as they are, and
both rounds are always shown together, whatever this one finds.

## Why
Default tests caught all 30 bugs in round one, so it had no room to show a difference. Measured
afterwards, every one of those bugs showed up in at least 1 in 23 random uses of its module.

## What counts as hard
`src/proof/difficulty.py` uses a module at random in two ways: small (few names, amounts near the
edges, short histories) and wide (more names, any amount, longer histories). A hard bug shows in
fewer than 1 in 1,000 of 10,000 tries of **each** kind. No test suite is used to decide this.

## How the bugs are made and chosen
- One fresh AI session per module, the same model as before, sees the spec, the frozen module and
  the difficulty checker. It sees no tests, no results and no round one bugs.
- It writes 16 candidates, each with a call sequence that shows the bug.
- A candidate is dropped if it isn't rare enough, uses a number the original doesn't (other than
  -1, 0, 1 and 2), isn't shown by its calls, or repeats another. The original must agree with the
  reference on those calls.
- I also read each one before any test runs, and drop it if nobody would write it by accident, such
  as a check for one special name. Each of these is listed with its reason in `round2/refused.json`.
- The first ten valid ones per module are kept, in the order written. If a module has fewer, one
  more fresh session adds candidates. After that the round uses what there is.

## Tests and scoring
The same 30 frozen test sets, the same settings and the same scoring as round one. Nothing about a
bug changes after the first test run.

## Prediction
From the builder, who has seen round one: both kinds of tests catch clearly fewer, between 60% and
90%, and default tests stay ahead because many of them replay hundreds of random histories.

## Weak points known now
- The difficulty meter is itself random testing, so it favours bugs that random tests find hard.
  Most suites here use random testing.
- The builder has read round one's results and some suites. The bug writers have not.
- The bugs and tests come from the same model family.
