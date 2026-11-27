---
name: aldente-afk
description: Unattended improvement run while the person is away. Independent scouts find evidence-backed fixes, the best are built one small revertable commit at a time on a side branch, each gated by aldente ci and a fresh review, and a morning report lists every commit with its revert command. Use when the person says they are away, AFK, going to sleep, or to run on its own until a time or budget.
---

# aldente-afk

`aldente afk scout` prints machine-found candidates (red or flaky checks, guard and slop warnings, referenced TODOs, high-churn files). `aldente afk log` records each decision in `.git/aldente/afk/<date>.jsonl`. `aldente afk report` prints the morning table from that ledger.

## Rules

- Q1 Start only when the person hands over the work: they say they are away, AFK, asleep, or "run until X", or they invoke this skill. Write the budget in the first line: end time (default 2 hours), commit cap (default 10), branch `afk/<yyyy-mm-dd>` cut from the current branch in its own worktree.
- Q2 Keep every A4 item gated and add these: never push, merge, deploy, publish, or touch secrets and non-local data; never edit protected paths (G10); never add a dependency; never change a public API or wire format. A candidate that needs one of these is parked, not built.
- Q3 Scout before building. Run `aldente afk scout`, then send 2 to 4 fresh subagents with different lenses (aldente-nitpick on the 5 highest-churn files, red and flaky tests, slop in shipped text and UI, referenced TODOs and dead code). No scout sees another's list (O-style independence).
- Q4 Every candidate carries: what is wrong, the evidence (`file:line`, a failing command, a GATE line), value 1 to 5, risk 1 to 5, and an estimated size. A candidate without evidence is dropped. A rewrite needs a P2 proof.
- Q5 Rank by value minus risk, smallest first on ties. Park every product or taste call (A5) and every change over 400 lines. Build only from the top of the list.
- Q6 Build one candidate at a time with the normal stages (aldente). A bug fix starts with a test that fails. Each commit holds one concern, 200 changed lines or fewer outside lockfiles and snapshots, passes `aldente ci` on its own, and says why in the message with its `Proof:` or `Decided:` line.
- Q7 Order commits so each one reverts cleanly on its own: no commit depends on a later one, and a refactor never shares a commit with a behavior change.
- Q8 Review each candidate with nonna before the next one starts. A blocking finding gets 2 fix attempts; then revert the candidate's commits with `git revert` and log it as reverted with the reason.
- Q9 Log every decision with `aldente afk log` (kept, reverted, parked, dropped), with the evidence and the commit SHAs. The ledger lives in `.git/`, never in the repo (D1, D4).
- Q10 Stop at the budget, after 3 candidates in a row end reverted or dropped, when the base branch's own checks are red before any change, or when the next step is an A4 item. Stopping early is a valid result.
- Q11 Report with `aldente afk report` plus H8: per commit what, why, evidence and `git revert <sha>`; parked items under "Needs you"; how to take the branch (`git merge --ff-only afk/<date>`) or drop it (`git branch -D afk/<date>`).
- Q12 Never ask a question during the run. Decide reversible calls by A3, park the rest, and keep going.

## Don't

- Committing to main while the person sleeps.
- One 900-line "cleanup" commit that cannot be reverted in part.
- Bumping a dependency because a scout saw a newer version.
- Retrying a red candidate until it turns green by loosening the check.
- A morning report without revert commands.

## Example

```text
$ aldente afk report
afk/2026-11-27  10:42 -> 12:40  kept 3, reverted 1, parked 2
kept     a1c9e02  fix: invoice total ignored removed coupon   Proof: failing-test tests/cart.test.ts::removed coupon   git revert a1c9e02
kept     7be3310  refactor: one date parser instead of three   Proof: duplicate src/a.ts:10 src/b.ts:40   git revert 7be3310
kept     c04d1aa  copy: error states say what to do next        slop Z-oops x4                             git revert c04d1aa
reverted 9f2e811  cache for /search                             nonna: repro shows stale results after edit
parked   -        rename "Workspace" to "Team" in the UI        A5:copy
parked   -        upgrade the ORM to v6                         new dependency version (Q2)
```

## Done when

- Every kept commit passed `aldente ci` and a nonna review, and reverts cleanly on its own.
- The branch was never pushed and main was never touched.
- The report lists every candidate with its evidence and, for kept ones, the revert command.
