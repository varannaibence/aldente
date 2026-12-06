---
name: aldente-maintain
description: Keep code cheap and safe to change. Blocks only the length, nesting, parameter, branch and duplication debt a change adds, picks refactors by hotspot (over the limits and changed often), fixes by concept, and moves one edit across many files by codemod in small green batches. Use when writing or refactoring functions, when a quality gate fires, for tech debt, or for one edit in 5 or more places.
---

# aldente-maintain

`aldente quality` measures functions the diff touches and runs inside `aldente ci`. The repo can set budgets in `[quality]` in `aldente.toml`. Defaults are `func_lines` 60, `nesting` 4, `params` 5, `branches` 12 and `duplicate_lines` 8.

`aldente quality --all` lists hotspots across the repo, `aldente rules --all` lists old occurrences of a banned form, and `aldente afk run --goal maintainability` hunts them unattended.

## Rules

- F1 Treat a FAIL as real: a function you added or made worse is over a limit. A touched function you did not make worse only warns, an untouched one is not reported. Legacy debt never blocks, and it may never grow.
- F2 Keep the configured budget in force. For a poor fit, propose separate calibration with representative measurements and the cost of the current budget. Follow protected-path review (G10). Cramming lines, splitting into sequential halves or moving code merely to evade the metric is gaming it (N4).
- F3 Fix length and nesting by concept: name each step the function performs and give it its own function, so the parent reads as the list of steps. Return early on the edge cases, and move a loop body that does its own work into a named function.
- F4 Fix parameter count by grouping values that travel together into one typed object (M2), or by splitting the function by what each caller needs. A boolean that switches behavior becomes two functions.
- F5 Fix branch count with a table or registry keyed by kind (M5), or by splitting the cases into functions.
- F6 Treat duplication by meaning: copies that must change together move to one function at the nearest shared seam; copies that only look alike stay. Three copies, or two that already diverged by accident, are proof (P2).
- F7 Pick refactors by hotspot: a file over the limits (`aldente quality --all`) that also changes often (`git log --since=90.days --name-only --format= | sort | uniq -c | sort -rn`) comes first; code over the limits that nobody changes stays. Each refactor names its proof (P2): a bug, a change that needed edits in many places, a reviewer who got lost, or the churn count.
- F8 Edits across 3 or more modules are a signal to check for one concept repeated. When the edits must stay in sync, put it behind one function or type at the nearest shared seam. Names come from the domain (E2).
- F9 Delete dead code with proof: no caller found by a search for its name (strings, config and reflection included), and `aldente ci` green after the removal. No commented-out code, nothing "kept for later".
- F10 For the same mechanical edit in about 5 or more places, prefer a syntax-aware codemod. Dry run, list matches with `file:line`, inspect a representative sample, and narrow overbroad matches.
- F11 Keep refactor or codemod commits behavior-preserving, green and sized per R2. Record the codemod command. Revert a batch that turns a test red and fix the pattern. Handle leftover sites explicitly. Propose a `[[rule]]` if the old form needs to stay out.
- F12 Report each maintainability change with a Before/After table of the metrics per touched function (H4) and the proof that picked it. Long clean-ups run as `aldente afk run --goal maintainability`, one batch per candidate.

## Don't

- `handle()` split into sequential halves, or its budget raised just to get the patch through.
- A dict of six options passed to dodge the parameter limit while every caller sets all six.
- Rewriting a 900-line module nobody changed in two years because it scores badly.
- `sed -i 's/getUser(/fetchUser(/g' $(git ls-files)` over code, or one 3,000-line commit nobody can revert in part.
- A codemod commit that also "fixes a few things on the way".

## Example

```text
GATE quality/branches FAIL | WHAT price(): branches 15 (limit 12, was 11) | WHERE src/pricing.py:40
```

`src/pricing.py` changed 31 times in 90 days, so it goes first; `src/legacy/xml.py` scores worse, changed 0 times, and stays. Before: `price()` checks `plan == "free"`, `"pro"`, `"team"`, `"edu"` with discount rules mixed into each branch. After: `RULES = {"free": Free(), "pro": Pro(), ...}` and `price()` calls `RULES[plan].price(cart)`.

| Function | Before | After |
|---|---|---|
| `price()` branches | 15 | 2 |
| `price()` lines | 58 | 9 |

The 41 leftover `moment` calls: `npx @ast-grep/cli run -p 'moment($A).format("YYYY-MM-DD")' -r 'formatISODate($A)' -l ts src/billing` (dry run: 12 matches), four commits under 200 lines each, two dynamic sites by hand, then `aldente rules --all` shows `no-moment: 0`.

## Done when

- `aldente quality` shows no FAIL for the change under the accepted repo budget.
- Each refactor names its proof and follows F3 to F6 by concept.
- Codemod batches are separate green commits with their command; leftovers are fixed or listed, and the banned form counts 0.
