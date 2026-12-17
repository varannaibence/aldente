---
name: aldente-afk
description: Unattended improvement run while the person is away. Independent scouts find evidence-backed fixes, the best are built one small revertable commit at a time on a side branch, each gated by aldente ci and a fresh review, and a morning report lists every commit with its revert command. Use when the person says they are away, AFK, going to sleep, or to run on its own until a time or budget.
---

# aldente-afk

`aldente afk run` is the loop; it cuts `afk/<yyyy-mm-dd>` from the current branch in its own worktree, a temp folder named `aldente-wt-*`. Start it and let it drive: scout, rank, build, verify, commit, review, keep or roll back, one candidate at a time, until a stop condition. Every agent call is a fresh process with a fixed brief.

- With Claude Code, scouts, the first build and browser QA use Sonnet at medium effort. Planning and corrections use Opus at medium effort, and review uses Opus at high effort. Codex can plan, scout, build and review, and its correction command requests high reasoning effort. Gemini can review.
- Set `builder`, `fixer`, `planner`, or `qa` in `[afk]` to a command or an ordered list. The first that answers is used. A fixer is probed after a failure. If none answers, the builder handles the correction. The planner uses the existing `scouts` setting if no planner is configured.
- Configure `scouts` and `reviewers` as lists of commands. CLI flags take precedence. Use any provider or local model that can fulfill the brief.
- A command receives the prompt on stdin or through a `{prompt_file}` argument and returns the requested JSON. For web QA, use an agent that can drive a browser and write evidence to its working directory.
- Goal: `--goal` takes a preset (`ui`, `feature`, `bugfix`, `optimization`, `maintainability`, `security`, `tests`) that gives the four scouts its lenses and every brief a goal line, or the person's own words as the goal (`--goal "Hungarian copy"`). No goal: general lenses.
- Budget flags: `--hours` (2), `--max-commits` (10), `--rounds` (2 fix attempts), `--timeout` (1800 s per call).
- `aldente afk report` prints the ledger; `aldente afk scout` prints the machine findings alone.

The loop trusts no agent, and checks everything with its own code:
- Before any branch exists, it pings the startup roles and drops commands that do not answer. If a required role has no working command, it stops and names the role.
- After every agent call: HEAD and the branch are where the loop left them (an agent's own commit is thrown away), and the person's checkout and refs are untouched (otherwise the run stops).
- A change must be 200 lines or fewer, touch no protected path, manifest or lockfile, and pass `aldente ci` (guard, quality, commands). A bug fix needs a changed test whose `test_cmd` fails on the old code and passes on the new one.
- Commands an agent hands back run only as plain test-runner calls, never through a shell; on macOS inside a sandbox with no network that can write only in its box.
- No reviewer verdict means no keep. A blocking finding counts only when its repro fails on the change and passes on the parent.
- With a web app (`[qa] url`, plus `serve` with a `{port}` placeholder), a QA agent writes the definition of done before the builder starts, then tests the committed change in the running app with playwright-cli against those checks and the hidden scenarios.
- QA fails closed: no verdict, an unmet check, a score under `[qa] min_score` (7), a blocking bug, or a scenario that worked on the base and no longer does means no keep. A verdict counts only with a real PNG screenshot the agent took.
- On a web app the scouts also get a seeded random-use pass over the running base app (`aldente ui --monkey`); each failure becomes a bug candidate with its replay seed.
- Builders, scouts and reviewers never receive the hidden scenarios: they live outside the repo, the loop seals the folder for the run, macOS sandboxes agents away from it when available, and the hook denies reading it. The QA agent does receive their text to execute them, so choose a QA command and provider allowed to see them; reports expose ids and counts only.

## Rules

- Q1 Start only when the person hands over the work: they say they are away, AFK, asleep, or "run until X", or they invoke this skill. Then run `aldente afk run` with the budget they gave (or the defaults) and say the budget and the branch in one line. Then ask nothing until it ends: decide reversible calls by A3 and park the rest.
- Q2 Keep every A4 item gated and add these: never push, merge, deploy, publish, or touch secrets and non-local data; never edit protected paths (G10); never add a dependency; never change a public API or wire format. A candidate that needs one of these is parked, not built.
- Q3 Let the loop scout: it feeds `aldente afk scout` output to fresh scouts with four different lenses (bugs with a failing input, red or missing tests, quality hotspots, slop and dead code). No scout sees another's list. Use one scout command per model family you have, so the lenses are not all seen by one model.
- Q4 Every candidate carries: what is wrong, the evidence (`file:line`, a failing command, a GATE line), value 1 to 5, risk 1 to 5, and an estimated size. A candidate without evidence is dropped. A rewrite needs a P2 proof.
- Q5 Rank by value minus risk, smallest first on ties. Park every product or taste call (A5) and every change over 400 lines. Build only from the top of the list.
- Q6 Build one candidate at a time with the normal stages (aldente). A bug fix starts with a test that fails. Each commit holds one concern, 200 changed lines or fewer outside lockfiles and snapshots, passes `aldente ci` on its own, and says why in the message with its `Proof:` or `Decided:` line.
- Q7 Keep each commit revertable on its own: every candidate is built on top of the last kept one, so `git revert <sha>` undoes exactly one concern, and a refactor never shares a commit with a behavior change.
- Q8 Give review to other model families than the builder when they are installed. The loop asks every reviewer independently, runs each blocking repro itself, and on a confirmed finding resets the commit, feeds the finding to the builder and retries up to `--rounds`; after that the candidate is rolled back and logged as reverted.
- Q9 Never bypass the loop's verification by hand: no committing on the afk branch yourself, no editing the ledger. The loop logs every decision (kept, reverted, parked, dropped) under `git rev-parse --git-dir` in `aldente/afk/`, never in the work tree (D1, D4).
- Q10 Stop at the budget, after 3 candidates in a row end reverted or dropped, when the base branch's own checks are red, when no agent answers, or when an agent touches the person's checkout. Every agent call is capped by the time left. Stopping early is a valid result.
- Q11 Report with `aldente afk report` plus H8: per commit what, why, evidence and `git revert <sha>`; parked items under "Needs you"; how to take the branch (`git merge --ff-only afk/<date>`) or drop it (`git branch -D afk/<date>`).
- Q12 Never read, edit or quote a hidden scenario. Write a new one when the person asks (`aldente qa new <title>`); they read and edit it in their own editor. Before a run on a web app, run `aldente qa run` once while they are there, to prove the QA agent answers. A scenario the app fails is fixed in the app, never in the scenario.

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
kept     a1c9e02  fix: invoice total ignored removed coupon (qa 6/6)   Proof: failing-test tests/cart.test.ts::removed coupon   git revert a1c9e02
kept     7be3310  refactor: one date parser instead of three   Proof: duplicate src/a.ts:10 src/b.ts:40   git revert 7be3310
kept     c04d1aa  copy: error states say what to do next        slop Z-oops x4                             git revert c04d1aa
reverted 9f2e811  cache for /search                             nonna: repro shows stale results after edit
parked   -        rename "Workspace" to "Team" in the UI        A5:copy
parked   -        upgrade the ORM to v6                         new dependency version (Q2)
```

## Done when

- Every kept commit passed `aldente ci`, a nonna review and, on a web app, the QA agent in the running app, and reverts cleanly on its own.
- The branch was never pushed and main was never touched.
- The report lists every candidate with its evidence and, for kept ones, the revert command.
