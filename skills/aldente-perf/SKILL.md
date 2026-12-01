---
name: aldente-perf
description: Performance budgets as a ratchet. Each user-facing number (bundle size, cold start, p95 latency, query count, memory) is measured by a command and compared with a recorded baseline and a hard budget by aldente perf. Use when a change may make something slower or bigger, adds a dependency, touches a hot path, or someone reports it got slow.
---

# aldente-perf

Each metric is a `[perf.<name>]` table: `cmd` prints one number, `max` is the hard budget, `tolerance` (0.1) is how much it may grow over the baseline, `runs` (1) takes the median, `higher_is_better` flips the direction. `aldente perf` measures every metric and fails on a budget or a growth over tolerance.

`aldente perf --record` writes the current values to `.aldente/perf.json`, a protected file a human updates after reading the numbers. Add `perf = "aldente perf"` to `[commands]` to run it in `aldente ci`.

## Rules

- PF1 Give every number a person feels a metric and a budget: bundle or binary size, cold start, time to interactive, p95 latency of the main endpoints, memory at idle, queries per request. A metric without a budget is a chart, not a gate.
- PF2 Measure before optimizing (P2): the same command, machine and data before and after, the median of 5 runs or more for anything timed. Report a Before/After table.
- PF3 Find the hot path with a profiler or a trace, never by reading code. Optimize the top frame first, and stop when the budget holds.
- PF4 Count queries per request in a test of each list endpoint. More than a constant number for N rows is an N+1 bug.
- PF5 Never trade one number silently: a change that improves one metric and worsens another lists both in the report, and the worse one still has to fit its budget.
- PF6 A new dependency states its cost (`du -sh` of what it adds, or the bundle diff) in the commit's `Decided:` line, and passes `aldente perf`.
- PF7 Every cache states its key, its expiry and how it is invalidated, and ships a test that a write invalidates it.
- PF8 The baseline moves only by a human's `aldente perf --record` after reading the numbers; an agent never edits `.aldente/perf.json` or a budget.

## Don't

- "Should be faster now" with no measurement.
- Lazy-loading one route while the main bundle grew 3 MB.
- A cache with no invalidation test.
- Raising `max` so the gate passes.

## Example

```toml
[perf.bundle_kb]
cmd = "npm run -s build >/dev/null && du -sk dist/assets | cut -f1"
max = 900
[perf.cold_start_ms]
cmd = "node scripts/measure-start.mjs"
runs = 5
max = 1500
```

```text
$ aldente perf
PASS perf/cold_start_ms   1395 (baseline 2304, budget 1500)
GATE perf/bundle_kb FAIL | WHAT 7700 is 285% over the baseline 2000 (tolerance 10%) | FIX ... | EVIDENCE npm run -s build ...
```

## Done when

- Every metric the change can move was measured before and after, with the table in the report.
- `aldente perf` passes, and nothing got worse without being named.
- No budget or baseline was changed by an agent.
