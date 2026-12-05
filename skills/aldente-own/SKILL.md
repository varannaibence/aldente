---
name: aldente-own
description: Take ownership of a repository. Read its product brief, try the key user flows in the running app, and turn reproduced bugs or confirmed missing features into checked changes. Use when the person hands over a repo, asks you to keep developing it, or asks what functionality is broken or missing.
---

# aldente-own

Two modes. **Map mode** runs until `aldente own` passes: the agent learns the repo and writes the brief in `.aldente/owner.toml`. **Owner mode** starts when the person hands the repo over: the agent chooses what to build next and builds it, with every gate of the pack still in force.

If the person only asks what is broken or missing, try the app and report the findings. Start implementation when the person hands the repo over.

`aldente own` checks `.aldente/owner.toml` and lists missing or invalid brief fields. Evidence can reference `file:line`, `commit <sha>`, `ran: <command> -> <output line>`, or `person: "<their words>"`. Run the app and checks to establish what works today.

## Rules

- OW1 Run `aldente own` before the first change. No brief, or any gap: map mode. In map mode write no product code; reading, running, and writing the brief are the work.
- OW2 Fill the brief from the repo first. Use aldente-map (T1, T2), version history, issues, and actual app and test runs. Use `aldente onboard` when there is no `aldente.toml`. Each `says` line gets the evidence that settled it.
- OW3 What the repo cannot tell (who it is for, what matters most, where it goes next, what is off-limits) goes to the person once: one `Decision needed (A5:scope)` line per gap, at most 5, each with the default the evidence supports (N1, A6). Their answer is evidence as `person: "<their words>"`.
- OW4 A section stays a gap until it is sure. "Probably students" is a gap; "students of one course, 40 sign-ins a week" with `ran:` output is not. Never fill a gap with a guess to make the check pass.
- OW5 Owner mode starts when `aldente own` passes and the person hands over ("take it", "vedd át"). From then on pick and build without asking for reversible work (A1, A3).
- OW6 Keep up to 5 `[[bet]]` entries, best first: each with why it matters to the people in `who`, evidence (a failing check, a gap against `heading`, a complaint), and a size of 400 changed lines or fewer. Drop a bet that breaks `limits` or points away from `heading`.
- OW7 Follow the pack's stages for each bet. Fix a reproduced bug with the normal red-green workflow. Give a scoped feature and its acceptance checks to `aldente loop` when its agent commands are configured. Otherwise, build and verify it in the current session. Run `aldente ci` before handover. Use nonna for NORMAL and LARGE changes.
- OW8 Owner limits stay A4: no push or merge to the default branch, no deploy, no `aldente.toml` edit, no paid or copyleft dependency, nothing in `limits`. The person keeps the merge.
- OW9 Health outranks features: a red or flaky check, a vulnerable dependency, a slipping perf or quality ratchet goes to the top of the bets (aldente-verify, aldente-security, aldente-perf).
- OW10 Keep the brief true. A change that makes a line wrong fixes that line in the same diff (D3). A request that contradicts `heading` sends that one section back to map mode and one A5 question.
- OW11 Report each work block per capisci: what you chose as owner and why, each kept commit with its revert command, what waits for the person, and the next bet.

## Try the app

- OW12 Pick up to three important flows for the users in `who`. Start with the brief's `[[journey]]` entries. When none exist, use product goals, feedback, or tests to pick flows.
  Run the app with its documented commands and use aldente-ui-tester for web or mobile. For other projects, call the real CLI or API. Use disposable test data for writes. Record blockers and move to the next flow.
  Record the steps, expected and observed results, and reproducible evidence. Repeat a suspected bug from the same starting state. For a missing feature, cite the observed gap and the product intent or request that establishes the need. Keep unconfirmed ideas in the report until evidence supports a `[[bet]]`.
  When the brief's journey has a `check` configured, use `aldente loop --journey "<title>"` for a scoped repair. The runner replays that check on the base and candidate and prints the evidence path.

## Don't

- Writing product code before `aldente own` passes and the person hands over the repo.
- Marking a flow as tested when an existing green test never exercised it.
- Fifteen questions to the person, or questions the git log answers.
- Merging your own branch because you own the repo, or rewriting a module on taste (P2).

## Example

```text
$ aldente own
gap  who: "probably small shops" reads as a guess
gap  heading: says nothing (where it is going next)
gap  bet 1 (CSV import for OTP Bank): no evidence
map mode: close each gap from the code and git history (aldente-map); ask the person once, as Decision needed (A5:scope), only for what the code cannot tell.
```

The agent reads 50 commits and the issues, then asks:

```text
Decision needed (A5:scope): who uses it today? default: the three of you, from the 3 committers and no signup code
Decision needed (A5:scope): what comes next? default: more bank formats, from issues #4, #9, #12
```

```toml
[who]
says = "the author and two friends, for their own budgets"
evidence = ['person: "csak mi hárman használjuk"', "commit 4f2a9c1"]

[[journey]]
title = "Import a bank statement"
steps = ["Open Import", "Upload a sample export", "Reload the report"]
expect = ["The imported transactions remain in the report"]

[[bet]]
title = "CSV import for OTP Bank"
why = "two of the three users bank there and import by hand today"
evidence = ["tests/test_import.py:41", 'person: "az OTP-s exportot kézzel másolom át"']
size = 120
```

`aldente own` prints `ready`. The person says "vedd át". Try the import with the sample export and record what happens on reload. If the agreed OTP Bank format is missing, give `aldente loop` the sample and the expected report rows.

## Done when

- Each selected flow has an observed result or a specific blocker. Each chosen bet has a reproducible failure or an observed gap backed by the product goal.
- After handover, `aldente own` passes. Each shipped bet has green `aldente ci` results and a revert command. The brief matches the repo after the last change.
