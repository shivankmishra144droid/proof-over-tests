# Method, fixed before any generated code existed

## Question
Does asking a coding agent for one property test per numbered rule catch more planted bugs than
asking it for tests?

## Arms
- **A (default):** "Write the tests you think this module needs."
- **B (rule-driven):** "Write exactly one Hypothesis property test for each numbered rule, named
  `test_rule_NN_...`."
- Shared text: "Read spec.md and module.py. Write tests in test_module.py. <sentence> Run them.
  If a test fails because the module breaks the spec, leave that test failing."
- Module prompt: "Read spec.md. Build it as module.py using only the standard library. Don't write
  a test file."
- B's sentence changes two things at once (Hypothesis, and one test per rule). This experiment
  cannot separate them.
- One frozen module per spec, five independent suites per arm per module.

## Measures
- Main: for each planted bug, share of A's suites and of B's suites that caught it; mean of B minus A.
- 95% bootstrap interval resampling bugs within each module and suites within each arm.
- Paired sign-flip permutation test on the per-bug differences.
- Headline: median, lowest and highest suite total per arm (run k on all three modules).
- Mutants are reported separately and never added to planted bugs.

## Scoring rules
- Each suite runs three times on the original module and on the reference version.
  Fails all three on the original and passes on the reference: real bug in the module.
  Fails on both: the test misreads the spec. Fails sometimes: flaky. All three kinds are removed.
  Passes the original but fails the reference: kept, and catches resting only on such tests are
  reported separately.
- A planted bug counts only if a saved sequence of calls shows it breaking the spec while the
  original follows it.
- A mutant counts only if random call sequences can tell it apart from the original.

## Prediction
Written by the building agent, not by the project owner (whose prediction is not recorded):
both arms catch most planted bugs, and B is ahead by 0 to 0.15 per bug. The interval will
probably include zero.

## Departures from the plan, decided before generation
1. **Sessions.** Generation uses fresh sub-sessions of the building agent, not separate
   command-line runs, because the command-line sign-in had expired. They are not fully clean:
   each one can see the owner's saved preference titles, the list of installed skills (one is
   about test-driven development) and the owner's messages to the builder. Both arms get the
   same background, so B against A still compares like with like, but A is not a bare default.
   A later clean command-line run would be a separate replication, not a replacement.
2. **Planted bugs.** All 30 are written by AI sessions that see only the spec and module.
   The owner's six have not been planted.
3. **Arm C** (the owner's hand-written tests) is pending.
4. **Specs** have not yet been reviewed by the owner.
5. **No pilot** on the sample module, to fit one night.

## Changes made during the run (added after generation, before scoring)
6. **Reviewer advice.** Some sessions could ask a stronger reviewer model. Five test suites that
   received advice (three rule-driven, two default) were discarded and written again with the
   reviewer forbidden in the prompt. Sessions whose request was refused kept their output. The
   three module sessions and two of the three bug writers also received advice; their output was
   kept, so the modules under test are not the work of the generating model alone.
7. **Isolation checker.** It first read empty files, and later took a line break inside a code
   string for a drive letter. Both were fixed and the real transcripts rechecked. No session was
   found reaching outside its folder.
8. **Memory cap.** The first mutant run exhausted the machine's memory. Each test process is now
   limited to 1 GB (running out counts as a catch, like a failing test), five run at once, and
   every mutant run was repeated from scratch. Planted-bug results were completed before the crash.
9. **Counting fix, made after first seeing scores.** A test run that failed without logging which
   test (memory exhausted) was counted as missed. It now counts as a catch, for both arms, and every
   missed or crashed run was repeated.
10. **Follow-up on the missed bug, after the results.** The five rule-driven `seats` suites were run
   again on `seats-10` with 1,000 tries per rule instead of 200, counting how often the rule's own
   test released one seat while the same user held another (`scripts/more_tries.py`). No score uses it.
11. **Work meant for the owner, done by the builder.** The owner's 12 `splitter` tests, six planted bugs
   and spec review (items 2 to 4) were handed to the building agent after all results were known. It
   had seen every bug and suite. The tests and bugs are in `builder/`, not `byhand/`, and enter no
   other score. Arm C, a person's tests, was never run.
