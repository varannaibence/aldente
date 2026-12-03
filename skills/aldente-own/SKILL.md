---
name: aldente-own
description: Take over a whole repository as its owner. Map mode first fills an evidence-backed brief (what it is, for whom, why, current state, direction, limits) until `aldente own` passes; owner mode then picks the next bets and ships them through the pack's stages and gates. Use when the person hands the repo over, says to take it over, or to keep developing it as if it were yours.
---

# aldente-own

Two modes. **Map mode** runs until `aldente own` passes: the agent learns the repo and writes the brief in `.aldente/owner.toml`. **Owner mode** starts when the person hands the repo over: the agent chooses what to build next and builds it, with every gate of the pack still in force.

`aldente own` exits 1 and lists the gaps while any section is empty, reads as a guess ("probably", "talán", a question mark), or cites evidence that does not resolve. Evidence is `file:line`, `commit <sha>`, `ran: <command> -> <output line>`, or `person: "<their words>"`.

## Rules

- OW1 Run `aldente own` before the first change. No brief, or any gap: map mode. In map mode write no product code; reading, running, and writing the brief are the work.
- OW2 Fill the brief from the repo first: aldente-map (T1, T2), `aldente onboard` when there is no `aldente.toml`, the last 50 commits and merged PRs for why things changed, the issues and TODOs, and one real run of the app and the tests. Each `says` line gets the evidence that settled it.
- OW3 What the repo cannot tell (who it is for, what matters most, where it goes next, what is off-limits) goes to the person once: one `Decision needed (A5:scope)` line per gap, at most 5, each with the default the evidence supports (N1, A6). Their answer is evidence as `person: "<their words>"`.
- OW4 A section stays a gap until it is sure. "Probably students" is a gap; "students of one course, 40 sign-ins a week" with `ran:` output is not. Never fill a gap with a guess to make the check pass.
- OW5 Owner mode starts when `aldente own` passes and the person hands over ("take it", "vedd át"). From then on pick and build without asking for reversible work (A1, A3).
- OW6 Keep up to 5 `[[bet]]` entries, best first: each with why it matters to the people in `who`, evidence (a failing check, a gap against `heading`, a complaint), and a size of 400 changed lines or fewer. Drop a bet that breaks `limits` or points away from `heading`.
- OW7 Every bet goes through the pack: size routing and stages, `aldente ci` green, nonna on NORMAL and LARGE. A feature runs as `aldente loop`, small fixes as an afk run, parallel work per aldente-team. Owning the repo widens what you pick, never what you skip.
- OW8 Owner limits stay A4: no push or merge to the default branch, no deploy, no `aldente.toml` edit, no paid or copyleft dependency, nothing in `limits`. The person keeps the merge.
- OW9 Health outranks features: a red or flaky check, a vulnerable dependency, a slipping perf or quality ratchet goes to the top of the bets (aldente-verify, aldente-security, aldente-perf).
- OW10 Keep the brief true. A change that makes a line wrong fixes that line in the same diff (D3). A request that contradicts `heading` sends that one section back to map mode and one A5 question.
- OW11 Report each work block per capisci: what you chose as owner and why, each kept commit with its revert command, what waits for the person, and the next bet.

## Don't

- Writing code from the README alone, before `aldente own` passes.
- "Who: probably developers" in the brief, or a `ran:` line for a command nobody ran.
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

[[bet]]
title = "CSV import for OTP Bank"
why = "two of the three users bank there and import by hand today"
evidence = ["tests/test_import.py:41", 'person: "az OTP-s exportot kézzel másolom át"']
size = 120
```

`aldente own` prints `ready`, the person says "vedd át", and bet 1 starts as `aldente loop "OTP Bank CSV import: ..."`.

## Done when

- `aldente own` passes, and the person handed the repo over.
- Each shipped bet went through its stages, with `aldente ci` green and its revert command in the report.
- The brief matches the repo after the last change.
