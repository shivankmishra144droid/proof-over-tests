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

## Changes made before any test ran on these bugs
1. **The bar moved from 1 in 1,000 to 1 in 200.** The first three sessions were asked for 1 in
   1,000. For seats and refunds most of what they wrote was an ordinary mistake plus a condition
   that only made it rarer, such as "only when sold out". Small programs leave little room for an
   honest mistake that rare. 1 in 200 is still about eight times rarer than round one's rarest bug.
2. **What "nobody would write by accident" means.** A bug is refused if it has a condition whose only
   effect is to make it rarer. That refused 11 of 16 for seats, 2 of 16 for splitter and all 16 for
   refunds.
3. **Second sessions** (one for seats at the old bar, one for refunds at the new one) were also told
   this, and to prefer stale caches, state left behind, wrong clean-up and missed resets.
4. **Reviewer advice.** The splitter session asked a stronger reviewer model once, before writing,
   although told not to. Its reply can't be read. That session had no tests or results in view.
5. **One read outside a folder.** The second seats session read one file outside its folder: the
   saved output of its own slow command, holding only its own difficulty scores. It was checked by
   hand and allowed. That session was also cut off by a network drop and resumed.
6. **Repeats.** In seats, 7 more were refused as the same mistake written twice, with confirm and
   release swapped. The first of each pair stays. One refund bug was refused as a copy of
   another.
7. **Tuning.** The writers could read the difficulty meter's code, and some adjusted bugs until they
   passed it. They had no tests to tune against.

## What happened
Added after the run. Nothing above this line changed.

- Default tests caught 67 of 150 and one test per rule caught 42 of 150. In round one it was 150 and
  145 of 150.
- The prediction was wrong. It said 60% to 90% for both kinds. They caught 45% and 28%.
- Default tests did come out ahead, but not surely: the 95% interval for the difference is -33 to -1
  points, and the paired test gives p = 0.078.
- The gap comes from refunds (48 against 18 of 50). Bill splitting went the other way (5 against 15).
- 7 of the 30 bugs got past all ten suites that faced them.
- Later, at the owner's request, the default suites were scored again without their random-series
  tests: 6 of 150. The 67 above stays the result; this second score was chosen after seeing it.
- Round one's difficulty was measured again with 10,000 tries of each kind instead of 4,000. Its rarest
  bug shows in 1 of 25, not 1 of 23 (`scripts/round1_difficulty.py`).
