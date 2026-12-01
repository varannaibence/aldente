---
name: aldente-debug
description: Find a bug's root cause before changing code. Reproduce it as a failing command, keep a short hypothesis log, change one variable at a time, and run aldente bisect to find the commit that broke it. Use when something fails, crashes, regressed or behaves wrong and the cause is not yet known.
---

# aldente-debug

`aldente bisect "<command>" [--good <rev>]` finds the first commit where the command fails. It runs in a throwaway worktree, so the checkout stays untouched. With no `--good` it walks back (1, 2, 4, 8 commits) until the command passes. It prints the commit, its subject and the files it changed.

## Rules

- DB1 Reproduce before you touch anything: one command that fails now, with the exact error text. A report without a repro gets one, from the steps, logs or input given; a bug you cannot reproduce gets no fix, only what you tried.
- DB2 Read the whole error: the message, the first frame in your own code, the input that reached it. Never guess from the last line alone.
- DB3 Keep a hypothesis log in the reply: at most 5 lines, each a cause and the observation that would rule it out. Test the cheapest one first, and strike each one you rule out.
- DB4 Change one thing per run. Revert any change that did not move the result before you try the next one.
- DB5 When it used to work, bisect first: `aldente bisect "<repro>"`. Read the diff of the commit it names before reading anything else.
- DB6 Shrink the repro until every remaining part is needed: smallest input, fewest steps, one test. The small repro becomes the regression test (V5).
- DB7 Trace back to the first wrong decision, not the place it crashed. Grep for every other caller of the function you fix, and fix the shared path once (S5).
- DB8 Never make a symptom disappear: no added retry, sleep, longer timeout, broad try/except, null check that hides the bad value, or a test changed to match the bug (V9).
- DB9 State the cause in one line in the report: what was wrong, why it happened, and the test that now fails without the fix.
- DB10 When the bug came from an agent's mistake (yours included), log it with `aldente lesson add` and close it with a check (P9).

## Don't

- Editing three files "to see if it helps", then keeping all three.
- `await sleep(500)` before the flaky assertion.
- `except Exception: return None` around the line that crashed.
- Fixing the one caller in the ticket while two sibling callers stay broken.

## Example

```text
Repro: python3 -m pytest tests/test_invoice.py::test_total_with_coupon  ->  assert 90 == 81
Hypotheses:
1. coupon applied before tax (rule out: total without tax matches)      ruled out
2. coupon applied twice since the cart refactor  -> aldente bisect "python3 -m pytest tests/test_invoice.py -q"
   first bad commit 7c21e0a "refactor: one cart pipeline" (src/cart/pipeline.py, src/cart/apply.py)
Cause: pipeline.py:41 calls apply_coupons() and apply.py:12 calls it again, so every coupon counts twice.
Fix: apply.py no longer calls it; test_total_with_coupon failed before the fix and passes after.
```

## Done when

- A failing repro existed before the fix and is now a passing regression test.
- The report names the root cause in one line and the commit or decision that introduced it.
- No retry, sleep, swallow or loosened check was added.
