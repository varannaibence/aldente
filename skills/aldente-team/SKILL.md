---
name: aldente-team
description: Split work across agents, staff each piece for its check, write self-contained briefs and keep one integrator. Use when a task splits across subagents or parallel sessions, when model choice and token cost matter, or when handing a change or service over to a person.
---

# aldente-team

The lead (you) plans, integrates and runs the checks. Workers each do one piece. Quality comes from the check every piece must pass, so most pieces can run on a cheaper model.

| Piece | Model (alias) | Effort |
|---|---|---|
| read, search, list call sites, summarize logs or a module into `file:line` facts | Haiku 5.5 (`haiku`) | low |
| mechanical edits a codemod, test or type check verifies | Haiku 5.5 (`haiku`), Sonnet 5.5 if it fails once | low |
| a build step with a written spec and tests, scouting, QA in a running app, one review lens | Sonnet 5.5 (`sonnet`) | medium |
| splitting the work, design and API choices, root-cause debugging, the last review before merge (nonna), arena judging | Opus 5.5 (`opus`) | medium, high for the last review |
| a piece Opus failed twice, or hours on one hard problem | Fable 5.2 (`fable`) | high |

Prices per million input and output tokens (Anthropic API, November 2026): Haiku 5.5 $0.10 and $0.50, Sonnet 5.5 $2 and $10, Opus 5.5 $4 and $20, Fable 5.2 $8 and $40.

## Rules

- TM1 Split before you spawn. List the pieces with their files, what each needs from the others, and its check. Pieces with no shared files and no result needed from each other run at once; the rest run in order (LP2).
- TM2 One integrator. Only the lead merges results, commits and runs `aldente ci`. Workers never edit the same files, never commit to the shared branch, and each writer works in its own worktree; readers work read-only.
- TM3 A worker brief stands alone: the goal, the exact files or area, the acceptance check, the commands to run, what not to touch, and the return shape (fixed sections or a JSON block). Never "as discussed" or the parent transcript.
- TM4 Staff each piece from the table above. The question is what a wrong answer costs and how much judgment the piece needs, never habit or "use the best model for safety".
- TM5 A piece counts only after its check passes, run by the lead: `aldente ci`, its test, the codemod's verify step, a schema check on the returned JSON. A piece with no runnable check goes to Opus or stays with the lead.
- TM6 Lower the effort before the model: try Opus at low or medium effort before handing a judgment piece to Sonnet. After a failed check move the piece one row up the table, once; a second failure comes back to the lead with both outputs.
- TM7 Fan out reading, not deciding. Many cheap readers may each return facts from one module; one agent decides from all of them.
- TM8 Run no more writers than there are disjoint file sets, and at most 6 agents at once. Readers may fan out wider. More agents than pieces only costs tokens.
- TM9 The reviewer comes from another model family than the builder when the host offers one, else a fresh Opus with no author context (W1).
- TM10 Judge cost per kept change, not per call: a cheap worker that needs three tries costs more than one Sonnet pass. Move a role to a cheaper model only after its kept count holds on real runs (`aldente afk report`).
- TM11 Unattended runs take their staffing from `[afk]` in `aldente.toml`, which stays human-only: propose the lines, for example `scouts = ["claude -p --model sonnet --permission-mode plan"]`, and let the person paste them.
- TM12 Record the staffing in the reply or PR body, one row per piece: piece, model, effort, check, result.

## Handoff to a person

Keep the handoff in the existing issue, PR or runbook. Agree with the receiving maintainer on what they own and when they take it over.

- Link the commit or release, the acceptance criteria, and the shortest command that verifies the change. Say which checks ran and which still need a person.
- Name the next action and its owner. Include pending decisions, their decision maker, and the evidence and tradeoffs needed to decide.
- For a service, link the dashboard, runbook, rollback and on-call contact. Name known failure modes and the first action on a page.
- Ask the new owner to confirm receipt and access through the team's usual channel. Record the remaining blocker and current owner until the transfer is accepted.

## Don't

- Every subagent on Opus at high effort "to be safe", or every subagent on Haiku "to save money".
- Two workers editing `src/billing/` at the same time.
- A worker that plans, builds and approves its own piece.
- Merging a worker's output because it says "done" before its check ran.

## Example

Rename `user_id` to `account_id` across 40 files and add `account_id` to the export API.

| Piece | Model | Effort | Check | Result |
|---|---|---|---|---|
| list every use of `user_id`, grouped by module | haiku | low | each `file:line` exists | 212 uses, 6 modules |
| decide the API shape and the migration order | opus | medium | lead reads it | expand, then contract |
| rename in `src/core` (codemod) | haiku | low | `aldente ci` | kept |
| rename in `src/api` and `src/jobs`, two worktrees | haiku | low | `aldente ci` | api kept, jobs failed: a string key |
| retry `src/jobs` | sonnet | medium | `aldente ci` | kept |
| export field and its test | sonnet | medium | test fails first, then passes | kept |
| review the whole diff | opus, fresh context | high | repro for each finding | 1 finding, fixed |

Only two of seven pieces needed Opus.

## Done when

- Every piece passed its own check before the lead used it.
- No two writers touched the same file, and only the lead committed.
- The staffing table is in the reply or PR body.
