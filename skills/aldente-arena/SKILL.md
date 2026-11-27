---
name: aldente-arena
description: Run a design arena. Three to five isolated subagents design the same question in different directions with different methods, blind judges score them on a rubric frozen in advance, and the winner plus at most two grafted ideas gets built. Use when the user asks for an arena or competing designs, or a costly-to-undo design question has three or more plausible directions.
---

# aldente-arena

## Rules

- O1 Start an arena when the user asks for one, or when a design question has 3 or more plausible answers that differ in data shape, seam or main user flow and the choice is costly to undo (schema, wire format, module seam, a flow users learn). Otherwise decide by A3.
- O2 Unless the user asked for an arena, skip it when an experiment of 15 minutes or less settles it (A2), when exactly two options exist (A8: prototype both), or when the change is TINY. To judge one finished change, run nonna instead.
- O3 Before spawning anyone, write and freeze the question card: the goal in one sentence, the acceptance criteria, the constraints, the design system or style rules in force, and 3 named hard cases. Nothing on it changes once the first contestant starts.
- O4 Run 3 to 5 contestants, each a fresh subagent with no shared context, given only the contestant brief below, the question card and its own direction card. Never the parent transcript, another entry or your preferred answer. An entry missing one of the six sections goes back once; a second miss drops it.
- O5 Every direction card differs in kind, not degree. Pick from: delete-first (smallest change, remove before adding), user-first (fewest inputs and decisions), limits-first (start at the hardest constraint: failure, abuse, offline, budget), scale-first (100 times the data or traffic), wildcard (one `axis: value` line from `aldente seed idea`).
- O6 Give each contestant a distinct skill or method to lean on: aldente-design, aldente-product, aldente-creative, aldente-verify (hard-case tests first), aldente-map (reuse what exists). No two contestants share a direction or a method. Record the label, direction, method and model per contestant.
- O7 Before spawning, run `git worktree add <scratch>/arena-<slug>/<label> HEAD` per contestant (outside a git repo, one plain dir per label) and write `<scratch>/arena-<slug>/labels.json` mapping each shuffled label to its entry name, e.g. `{"A": "limits-first/aldente-verify"}`. No judge receives `labels.json`.
- O8 Judge blind: entries go out only as A to E, with direction, method, skill and model names removed. Use 2 or more judges, each a fresh subagent, from different model families when the host offers them (W1). Save each judge's JSON as `<scratch>/arena-<slug>/judge-<n>.json`. Judges never see each other's scores.
- O9 Fix the rubric before any entry exists: fit to the stated goal x3, simplicity x2, extensibility per M12 x2, risk x2 (5 is lowest risk), user effort per U6 x1. Each score is an integer 1 to 5 with a one-line reason citing the entry.
- O10 Run `aldente arena tally <scratch>/arena-<slug>`: it averages weighted totals across judges (max 50), rejects a score without a reason or outside 1 to 5, breaks ties by the higher risk score, then the higher simplicity score, and prints the ranking with unmasked names. Never rank by hand.
- O11 Graft at most 2 ideas from runners-up into the winner. A graft never changes the winner's data shape or seam; an idea that would is recorded, not grafted. Then build the winner through the normal stages and `git worktree remove` every arena worktree.
- O12 Record `Decided: arena <winner> over <the others> - <total> vs <totals>` plus one `Runner-up <direction>: <its best idea>` line per losing entry, in the reply or PR body. An arena picks a direction and never clears an A4 gate: a winner that changes a consumed API, wire format or non-local data stops for `Decision needed (A4:<item>)` before Build.

## Briefs

```text
Contestant brief
You are contestant [label] in a design arena. Other contestants answer the same question in other
directions. You will never see them and they will never see you.
Question card: [paste frozen card]
Direction: [direction card]. Push it all the way. A safe middle design loses.
Stay inside the constraints and the design system on the card.
Method: lean on [skill or method]. Do not use [methods assigned to others].
Work only in [worktree path]. Build a runnable prototype if it costs under 30 minutes, else a sketch
of the types and one call site. Return exactly these sections:
1 Summary (3 lines)  2 Data shape (types or schema)  3 Hard cases: what each of the 3 does, with
real output if prototyped  4 Cost: files, lines, new dependencies  5 Risks: top 3, each with the
input that triggers it  6 Prototype: path and run command, or "sketch only".
Never name your direction, method, skill or model in the entry.
```

```text
Judge brief
You judge a design arena blind. Entries are labeled [A..E]. You do not know who wrote them or how.
Question card: [paste frozen card]
Rubric, fixed before any entry existed: fit to goal x3; simplicity x2; extensibility x2 (the next
variant is one entry plus one test row; a new case touching more than 5 files scores 1); risk x2
(5 = lowest risk); user effort x1 (fewest required inputs and decisions on the main flow).
Run each prototype command before you score it. Polish and length earn nothing.
Return only this JSON, with all five keys for every entry and each score an integer 1 to 5:
{"judge": "[judge model]", "scores": {"A": {"fit": [4, "one-line reason citing the entry"],
"simplicity": [n, "reason"], "extensibility": [n, "reason"], "risk": [n, "reason"],
"effort": [n, "reason"]}, "B": {...}}}
```

## Don't

- Four direction cards that are small, medium, large and extra large: degrees, not kinds.
- Spawning all contestants in one context, or pasting entry A into contestant B's prompt.
- Writing or reweighting the rubric after reading the entries.
- A judge prompt that says "Entry C (wildcard, aldente-creative)".
- Ranking entries by hand, or editing a judge file after reading the tally.
- Grafting a runner-up's data model into the winner.
- An arena to rename a button or to fix a bug with one obvious root cause.
- Merging a prototype worktree straight into main, skipping Prove and Review.

## Example

Question: how should recurring invoices be stored? Hard cases: a Feb 29 start, a skipped month, a price change mid-series. Four contestants:

- delete-first with aldente-design: one recurrence column on invoices.
- user-first with aldente-product: a schedule picker with 3 presets.
- limits-first with aldente-verify: tests for the 3 hard cases first, then an append-only schedule table.
- wildcard with aldente-creative, seed "no stored dates": every invoice generated from one rule.

Two judges from different model families. `aldente arena tally` averages: limits-first 47, delete-first 41, wildcard 38, user-first 36. Grafts: the 3 presets from user-first, and the wildcard's preview of the next 12 dates.

`Decided: arena limits-first over delete-first, wildcard, user-first - 47 vs 41, 38, 36`
`Runner-up delete-first: no new table for the single-schedule case`
`Runner-up wildcard: a preview of the next 12 dates`
`Runner-up user-first: 3 presets cover most schedules`

## Done when

- The question card and rubric were frozen before the first contestant started (O3, O9).
- `aldente arena tally` output shows 2 or more judges, every score with a reason, and one winner out of 50.
- The reply holds one `Decided:` line, one `Runner-up` line per losing entry, and 2 grafts or fewer.
- The winner went through the normal stages, nonna included, and `git worktree list` shows no `arena-` path.
