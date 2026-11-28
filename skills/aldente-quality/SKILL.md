---
name: aldente-quality
description: Code quality ratchet for changed code, covering function length, nesting depth, parameter count, branch count and copied blocks, plus how to fix each by concept instead of gaming the number. Use when writing or refactoring functions, when aldente quality or aldente ci reports a quality gate, or when asked how healthy a module is.
---

# aldente-quality

`aldente quality` measures every function the diff touches (Python with `ast`, brace languages by structure) and runs inside `aldente ci` after the guard. `aldente quality --all` lists hotspots across the repo, advisory only. Limits come from `[quality]` in `aldente.toml`: `func_lines` 60, `nesting` 4, `params` 5, `branches` 12, `duplicate_lines` 8.

## Rules

- F1 Treat a FAIL as real: a function you added or made worse is over a limit. A function over a limit that you touched without making it worse only warns, and one you did not touch is not reported. Legacy debt never blocks, and it may never grow.
- F2 Fix length by concept: name each step the function performs and give each its own function, so the parent reads as the list of steps. Never cut a function into sequential halves (`process1`, `process2`).
- F3 Fix nesting with guard clauses: return early on the edge cases, then move a loop body that does its own work into a named function.
- F4 Fix parameter count by grouping values that travel together into one typed object (M2), or by splitting the function by what each caller needs. Never pass a boolean that switches behavior; make two functions.
- F5 Fix branch count with a table or registry keyed by kind (M5), or by splitting the cases into functions. A chain of `if kind == ...` in one function is the registry waiting to happen.
- F6 Treat duplication by meaning: when copies must change together, move them to one function at the nearest shared seam. When they only look alike and will diverge, leave them. Two copies are not yet proof (P2); three, or two that already diverged by accident, are.
- F7 Never game the number: no cramming statements onto one line, no moving code into a `utils` file to escape the count, no raising a limit in `aldente.toml` (a protected path, human-only).
- F8 Keep readability beyond the metrics: one level of abstraction per function, names from the domain (E2), no flag arguments, no hidden mutable state shared across functions (M3).
- F9 Before refactoring legacy code for quality alone, have P2 proof that it hurts: a bug in it, a change that needed edits in many places, or a reviewer who could not follow it. A metric alone is a pointer, not a proof.
- F10 Report quality work with a Before/After table of the metrics for each touched function (H4).

## Don't

- `handle()` split into `handle_part1()` and `handle_part2()`.
- A dict of six options passed to dodge the parameter limit while every caller sets all six.
- `x = a if b else (c if d else (e if f else g))` to cut branches.
- Raising `func_lines` to 120 in `aldente.toml`.

## Example

```text
GATE quality/branches FAIL | WHAT price(): branches 15 (limit 12, was 11) | WHERE src/pricing.py:40
```

Before: `price()` checks `plan == "free"`, `"pro"`, `"team"`, `"edu"` with discount rules mixed into each branch.
After: `RULES = {"free": Free(), "pro": Pro(), ...}` and `price()` calls `RULES[plan].price(cart)`.

| Function | Before | After |
|---|---|---|
| `price()` branches | 15 | 2 |
| `price()` lines | 58 | 9 |

## Done when

- `aldente quality` shows no FAIL for the change.
- Each fix follows F2 to F6 by concept, and no limit was raised.
