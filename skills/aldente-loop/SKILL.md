---
name: aldente-loop
description: Build one whole feature without supervision. A planner splits it into small ordered steps; each step is built, checked, QA'd and reviewed on its own loop/<slug> branch and worktree, so several features run side by side. Use when the person hands over a defined feature to finish on its own, or asks for parallel or isolated feature work.
---

# aldente-loop

`aldente loop "<feature>"` runs one feature end to end on `loop/<slug>`, in its own worktree (a temp folder named `aldente-wt-*`, since Claude Code edits nothing under `.git`) and its own lock. A fresh planner (read-only) splits the feature into at most 8 steps with acceptance checks.

`--goal` (the presets of `aldente afk run`, or own words) tells the planner and builder what the feature serves, for example `--goal ui`.

Every step then goes through the afk machinery: builder, size and path limits, `aldente ci`, red-green for bug and feature steps, the QA agent on a web app, and independent review. The ledger and `aldente afk report` show every step.

The planner must fit the whole feature into the step budget. A malformed step or an oversized plan stops the run before the first edit. The reviewer checks every acceptance criterion against the commit. A missing verdict leaves that review incomplete. A failed criterion goes back to the fixer.

Assign each step to backend, frontend, integration or general. Follow the shared examples in aldente-team when work crosses the API boundary. Use `[afk.specialists]` for optional per-role commands.

## Rules

- LP1 Start a loop only for a feature the person defined, with what done looks like. Write the outcomes into the argument: `aldente loop "Send invoices by email: a Send button on each draft, the sent date in the list, a failed send offers a retry"`. A goal with no observable outcome gets one A5 question first.
- LP2 One feature per loop. Features in different modules run at the same time, each in its own terminal. Features that edit the same files run one after the other, because their branches would conflict.
- LP3 The loop is code, never an agent. Never write a looping agent or a prompt that says "keep going until done": models stop early and grade their own work. Fresh agents do one step each, and the loop's own checks decide.
- LP4 Keep a feature to 8 steps of 200 changed lines or fewer. A bigger one becomes two features; start the second after the first is merged.
- LP5 The first step the loop cannot keep stops it, and the rest is parked as blocked. Read `aldente afk report`, fix the cause (a missing decision, a red base, an acceptance check nobody can observe), then start the loop again from the merged state.
- LP6 Never edit a running loop's worktree, never commit on a `loop/` branch yourself, and never push one from inside a loop (Q2, Q9).
- LP7 Take a finished loop with `git merge --ff-only loop/<slug>` only after the final feature review passes on that SHA and you read its commits and QA counts; drop it with `git branch -D loop/<slug>`.
- LP8 On a web app, write the feature's money and data paths as hidden scenarios before the loop starts (`aldente qa new`, Q12), so QA checks them on every step.

## Don't

- A "looper" prompt that asks one agent to plan, build, test and judge itself until it says done.
- Two loops that both edit `src/billing/`.
- A 20-step feature in one loop.
- Merging `loop/invoice-email` because the loop finished, without reading what it kept.

## Example

```text
terminal 1: aldente loop "Send invoices by email: Send button on drafts, sent date in the list, retry on failure"
terminal 2: aldente loop "CSV export of the client list with the same columns as the screen"

$ aldente afk report
kept     4c1e9a0  loop/send-invoices-by-email: Send button posts the draft (qa 5/5)   git revert 4c1e9a0
kept     a71d2f3  loop/send-invoices-by-email: sent date column                       git revert a71d2f3
reverted -        loop/send-invoices-by-email: retry on failure   QA: retry button does nothing after a 500
parked   -        loop/send-invoices-by-email: email copy          blocked: step 3 ended reverted
kept     9be0c44  loop/csv-export-of-the-client-list: export endpoint and button      git revert 9be0c44
```

The person merges the CSV loop, answers why the retry failed, and restarts the email loop.

## Done when

- For planned features, the final branch passes cumulative CI, configured browser QA and fresh review against the original request and every step check. A parked final review leaves the branch available for diagnosis.

- Every feature ran in its own loop, and loops that ran together never touched the same files.
- Each loop branch holds only kept steps, each passing `aldente ci`, QA and review on its own.
- The person has the report, with the merge and drop command for each branch.
