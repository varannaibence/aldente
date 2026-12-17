---
name: aldente-team
description: Split work across agents, staff each piece for its check, write self-contained briefs and keep one integrator. Use when a task splits across subagents or parallel sessions, when model choice and token cost matter, or when handing a change or service over to a person.
---

# aldente-team

The lead plans, integrates and runs the checks. Delegate a piece when the worker's cost and the lead's verification cost are lower than doing it directly, or when the piece needs an independent verdict.

| Piece | Starting capability (Claude examples) | Effort |
|---|---|---|
| bounded fact gathering with verifiable `file:line` citations, or a mechanical edit a codemod or test can verify | lightweight (`haiku`) | host default |
| a build step with acceptance checks, open-ended scouting, browser QA, one review lens | general coding (`sonnet`) | medium |
| splitting work, design and API choices, root-cause debugging, arena judging | advanced reasoning (`opus`) | medium |
| final independent review | different model family if available, otherwise a fresh advanced reasoning model | high |

Use the models and effort levels the host exposes. Compare total cost per accepted piece using the account's billing or reported usage.

## Rules

- TM1 Split before you spawn. List the pieces with their files, what each needs from the others, and its check. Pieces with no shared files and no result needed from each other run at once; the rest run in order (LP2).
- TM2 One integrator. Only the lead merges results, commits and runs `aldente ci`. Workers never edit the same files, never commit to the shared branch, and each writer works in its own worktree; readers work read-only.
- TM3 A worker brief stands alone: the goal, the exact files or area, the acceptance check, the commands to run, what not to touch, and the return shape (fixed sections or a JSON block). Never "as discussed" or the parent transcript.
- TM4 Staff each piece from the table. Start cheaper when a deterministic check covers the risk. Keep ambiguous or hard-to-verify decisions with the lead or a stronger model. Use project measurements to override the starting model when they cover the same kind of task and checks.
- TM5 A piece counts only after its check passes, run by the lead: `aldente ci`, its test, the codemod's verify step, a schema check on the returned JSON. A piece with no runnable check goes to a stronger model or stays with the lead.
- TM6 After a substantive check fails, hand the stronger model the failing evidence and the smallest relevant context. If it also fails, return the two results to the lead. Fix tooling or access failures at their source.
- TM7 Fan out reading, not deciding. Many cheap readers may each return facts from one module; one agent decides from all of them.
- TM8 Run no more writers than there are disjoint file sets, and at most 6 agents at once. Readers may fan out wider. More agents than pieces only costs tokens.
- TM9 Use a reviewer from a different model family when the host offers one. Otherwise, use a fresh advanced reasoning model with no author context (W1).
- TM10 Compare the same tasks and starting commits with the same checks. Include probes, failed attempts, reviews and QA in the cost. Use a cheaper model only when the baseline's passing tasks still pass and cost per kept change drops. Record the provider's model ID and effort for each run.
- TM11 For `aldente afk run` and `aldente loop`, the built-in commands implement role defaults. CLI flags and `[afk]` commands override them. Read the run's `events.jsonl` for results and reported costs.
- TM12 Record the staffing in the reply or PR body, one row per piece: piece, model, effort, check, result.

## Across the API boundary

For a change that spans the client and server, the lead names one owner for the shared schema. Agree on a request, a success response and a failure response before splitting work. Use the same examples in both test suites.

- Backend owns validation, permissions and persistence. Check the stored result and prove a rejected request leaves data intact.
- Frontend owns the interaction and recovery. Check loading, failure and retry with the agreed responses. Keep the person's input after a failed save.
- The integrator runs the real client against the server. Save, reload and verify the value. Force a rejection, correct the input and retry. Give the reviewer the original request and the observed results.

Keep one writer when both pieces need the same files. In a feature loop these are ordered responsibilities within the plan.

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
