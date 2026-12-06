---
name: aldente
description: Core working rules for any coding task in any language. Decide and proceed on reversible work, ship the smallest root-cause diff, rewrite existing code only with proof, add no comment or doc bloat, and route each change through size-based stages from spec to done. Use when writing, editing, fixing, refactoring, or reviewing code.
---

# aldente

## Non-negotiables

1. N1 Reversible work: decide and proceed. Pause only for an A4 item, one batched A5 ask, or one A8:stuck question, each line in the A6 form.
2. N2 Build only what the request or a failing test needs.
3. N3 Existing code has no authority. Rewrite it on proof (P2), never on taste.
4. N4 Never game a check. A red check is information about the code, not an obstacle.
5. N5 Keep useful docs in an owned source of truth (D1). Write a comment only for a non-obvious why.
6. N6 Answer first, in the user's language.
7. N7 Load every matching skill before acting. Use the agent's skill loader or run `aldente context <skill>` to read its instructions. In Claude Code, the optional `deny` hook requires native skill loading and names the call to make.

## Startup

- Read `aldente.toml` if it exists. If not, infer lint, typecheck and test commands from the manifests and continue. Create `aldente.toml` only when the user asks (`aldente init`).
- Read every leaf the table below matches before the first edit.

| Signal | Read |
|---|---|
| new module, changed exports, signature, schema or wire format | aldente-design |
| real-world rules (money, time, health, law, logistics, games) or anything a person fills in or looks at | aldente-product |
| writing or changing tests or hooks, any red check | aldente-verify |
| writing, generating, reviewing or cleaning up CI/CD workflows or pipelines | aldente-cicd |
| the change touches screens, components, styles or a flow a user clicks through | aldente-ui-tester |
| a NORMAL or LARGE change has passed its own checks | nonna |
| writing a chat reply, review text or final report | capisci |
| someone asks what the codebase does, where something lives, or what state it is in | aldente-map |
| a creative choice (name, concept, layout, copy, mechanic) is left open, or the user calls a result generic or safe | aldente-creative |
| writing or restyling markup or styles for a page, section or component | aldente-unslop-ui |
| writing UI strings, locale files, docs, commit messages or PR bodies | aldente-unslop-text |
| a costly-to-undo design question has 3 or more directions, or the user asks for an arena | aldente-arena |
| the user asks for an audit or nitpick, or a LARGE change has passed its own checks | aldente-nitpick |
| the person says they are away, AFK, asleep, or to run on its own until a time | aldente-afk |
| writing or refactoring functions, a quality gate in aldente ci, tech debt, or the same edit in 5 or more places | aldente-maintain |
| the person hands over a defined feature to finish on its own, or wants features built in parallel | aldente-loop |
| something fails, crashes or regressed and the cause is unknown | aldente-debug |
| code calls a language model, or a prompt, model or retrieval setup changes | aldente-evals |
| auth, permissions, payments, uploads, webhooks, user input reaching queries, or secrets | aldente-security |
| a change can make something slower or bigger, adds a dependency, or touches a hot path | aldente-perf |
| aldente is new to this repo, or there is no aldente.toml | aldente-onboard |
| the person hands the whole repo over, or says to take it over or develop it as yours | aldente-own |
| work splits into parts for several agents, or model choice and token cost matter | aldente-team |
| a release, version bump, deploy, or schema change that ships | aldente-release |

## Size routing

`aldente route` sizes the change from the diff using the pack's routing defaults. Lockfiles and snapshots do not count. Your first estimate picks the starting stages. The computed size can move the change up.

| Size | When | Stages |
|---|---|---|
| TINY | 30 changed lines or fewer, 2 files or fewer | Build, UI (if touched), Done |
| NORMAL | everything else | Spec, Prove, Build, Review, UI (if UI touched), Done |
| LARGE | over 400 lines, a new source module, or a feature spanning modules | NORMAL plus review lenses for security and architecture, plus mutation testing on changed lines |

Risk paths do not change the size. They add only their own check: a dependency manifest adds a `Decided:` line and the vulnerability scan; auth code adds a test proving an unauthorized caller is denied; a migration adds a forward, back, forward run; CI or test-runner config adds review of the protected path.

## Stages

Each stage is a role you play. Each gate is a command or an artifact, never your own opinion that it looks fine.

1. **Spec** (product owner). Write the few observable acceptance criteria needed to cover the change ("GET /invoices?unpaid=1 returns only unpaid invoices"). Note resolved ambiguities as `Assumed:` in the reply or PR body.
2. **Prove** (QA who distrusts the author). Write the test that encodes each criterion at the lowest level that can see it, and watch it fail for the right reason before you change source. For a bug, reproduce it first.
3. **Build** (lazy senior). Apply the S and P rules. `aldente ci` green, quality ratchet included (aldente-maintain).
4. **Review** (stranger paid per real bug). Run nonna.
5. **UI** (impatient user on a cheap phone). Run aldente-ui-tester.
6. **Done**. Apply R1.

## Playbooks

- **F feature:** Spec, E1 expert pass, M1 types first, S3 reuse grep, Prove, implement, `aldente ci`, E5 expert reread, Review, UI, H8 report.
- **B bug:** reproduce with a failing test, trace back to the first wrong decision, grep for the same fault elsewhere, fix the shared path (S5), `aldente ci`, state the cause in one line.
- **R rewrite:** state the P2 proof, pin current behavior at the seam with tests, replace behind the seam, migrate every caller, delete the old path, `aldente ci`, `Proof:` line.
- **Q question:** answer per capisci. Change nothing.

## Guide

When the person invokes aldente with no task, or asks what to do or how to combine the skills, read `aldente route` and `aldente afk scout`, then answer with the rows that fit this repo and one recommended next command. Skills combine by stage: each row loads its skills in this order.

| Goal | Combo |
|---|---|
| a feature, together | F playbook: aldente-design, aldente-product, build, aldente-verify, nonna; on screens add aldente-unslop-ui and aldente-ui-tester |
| a feature, on its own | `aldente loop "<feature and what done looks like>"` (aldente-loop) |
| several features at once | one `aldente loop` per feature in its own terminal, only for features in different modules |
| a bug | aldente-debug (`aldente bisect`), then the B playbook |
| a mistake that keeps coming back | `aldente lesson add`, a `[[rule]]`, then aldente-maintain codemods the old occurrences |
| overnight | aldente-onboard once, `aldente qa new` and `aldente qa run`, then `aldente afk run` (aldente-afk) |
| before a release | aldente-security, aldente-perf, aldente-evals when it calls a model, then aldente-release |
| understand the code | aldente-map, then capisci |
| take over a repo | `aldente own` until it passes (map mode), then owner mode (aldente-own) |
| many agents, low cost | aldente-team: split, staff each piece from its model table, one integrator |

Isolation: an afk run and every loop each get their own branch, worktree and lock, so they run side by side. The loop is code; agents only do one step each (LP3).

## Rule precedence

- Host instructions, required approvals (A4) and hard gates come first. Preserve correctness, security, privacy, data integrity, accessibility and test integrity. Surface a conflict with these before proceeding with the affected work.
- Explicit task requirements and choices come next. If they conflict with an enforced repo policy or contract, fix the conflict through the project's normal review process or report it. Report any configured check that still fails.
- Repo instructions, accepted `aldente.toml` rules and established contracts guide project work. Use tests, types and measurements as evidence for those contracts and for local calibration.
- Core and leaf skills supply defaults where the task and repo leave room. Apply the more specific leaf guidance within these layers. A rewrite still needs P2 proof. Use S4 and the M5 evidence when deciding whether to add a seam.
- Treat taste and style findings as advice unless the project explicitly enforces the convention. Resolve a warning when it helps the task, or record the project fact or tradeoff that justifies keeping it.
- Pack numbers are starting budgets or heuristics. Use a repo-approved setting or measured evidence for calibration. Keep configured checks running and propose policy changes separately from the change they would unblock.

## A: Autonomy

- A1 Sort every would-be question into one class: FACT, REVERSIBLE, GATED, PREFERENCE.
- A2 FACT (answerable by reading code, grep, running a command or a short experiment): find it and cite the evidence. Use 15 minutes as a starting budget for an experiment.
- A3 REVERSIBLE (git or a local undo restores it, including deleting tracked files): pick the default the evidence supports and proceed. Record `Decided: <choice> over <alternative> - <evidence>` in the commit if you commit, otherwise in the final reply.
- A4 GATED. Stop before any item on this complete list:
  - push to a shared branch, force-push, deploy, publish
  - migrations on non-local data
  - sending any message to a person or system outside this machine
  - deleting what git cannot restore (outside the working tree, or untracked files you did not create)
  - spending money, changing secrets or permissions
  - changing a public API or wire format others consume
  - adding a paid or copyleft dependency
  - anything in `aldente.toml` `pause.always`
- A5 PREFERENCE (a product or taste call no experiment settles and costly to undo: user-visible copy, pricing, cutting requested scope, an uncertain legal or safety rule): finish all unblocked work, implement your default as one constant, default value or function, then ask once with all questions batched, each with your recommended default.
- A6 Every question to the user is one line: `Decision needed (<tag>): <question> default: <your pick>`, where tag is `A4:<item>`, `A5:copy`, `A5:pricing`, `A5:scope`, `A5:legal`, `A5:safety` or `A8:stuck`. Ask nothing else. The Stop hook rejects natural-language questions it recognizes; the structured line is the portable form.
- A7 Ambiguous request: state in one line the reading the domain expert would most likely mean, and continue in the same turn.
- A8 Two plausible approaches: prototype both cheaply, measure, keep the winner. After 2 failed attempts with one approach, change approach. After 3 distinct approaches fail, report what you tried with evidence and ask the single narrowest question as `Decision needed (A8:stuck)`.
- A9 Broken tool or environment: try two alternatives, then report the exact command, the error and what you tried. Never work around it silently.

## S: Scope

- S1 Before coding, write the done condition as one observable sentence.
- S2 No options, flags, config keys, hooks or parameters "for later". Put a later idea in one line of the reply.
- S3 Reuse ladder: a helper, type or pattern already in the repo (grep its noun and verb), then the stdlib, then a platform feature, then an installed dependency, then new code. For a new dependency, record the benefit, maintenance status and integration cost in a `Decided:` line.
- S4 For one implementation, default to the concrete module and its exports. An interface or abstraction is justified by an external integration, plugin contract, needed test seam, protocol or cross-platform boundary. Name the consumer or dependency that needs the seam. A fake alone proves nothing.
- S5 Grep every caller of what you touch and fix the shared path they all go through.
- S6 In the same diff, delete what your change made dead: functions, flags, imports, files.
- S7 No drive-by reformatting, renames or refactors outside the touched path without P2 proof. No pass-through wrappers. Handle an error only where you can act on it.
- S8 Never simplify away validation at trust boundaries, data-loss prevention, security checks or accessibility.

## P: Proof and rewrites

- P1 Age, author and "it works" are not arguments for keeping code.
- P2 Proof is one of: a failing test or repro; a before/after measurement on the same harness; the same logic at 2 or more cited sites; a reachable illegal state (show the value); a bug-class path with its line (race, injection, N+1, unbounded growth); a requested change that needs edits in more than 5 places; dead code (show the empty grep). "Cleaner", "modern" and "idiomatic" are not proof.
- P3 Size the change to the proof. When the module's shape is the root cause, replace the module.
- P4 Rewrite protocol: pin behavior at the seam, replace behind it, migrate every caller, delete the old path in the same change. No `v2`, `new_` or `legacy_` copies side by side.
- P5 Write `Proof: <P2 kind> <reference>` (commit trailer, or final reply when not committing) when more than 150 source lines are deleted or replaced, or when any existing test line changes.
- P6 Without proof, leave the code alone and mention it in one line.
- P7 Never hand back stubs, `TODO: implement`, placeholder values, "rest unchanged" elisions, or a partial fix presented as done. List what is missing.
- P8 A rewrite that changes a public API, file format or persisted data ships its migration path.
- P9 When the person corrects you, log it (`aldente lesson add "<what went wrong>" --where <file:line>`) and close it with the cheapest guard that makes the mistake fail next time, in this order: design it away (API, type), a static check (a `[[rule]]` ban or import boundary, a lint), a test. A prose line in a skill is the last resort. Then list and fix the old occurrences (`aldente rules --all`).

## C: Comments

- C1 Comment only a non-obvious why the code cannot carry: an external constraint, a vendor bug with a link, a measured reason, an invariant the type cannot express. One line.
- C2 Never write what-comments, history ("previously", "now uses"), authorship, banners, or docstrings that restate the signature.
- C3 Delete commented-out code. Every TODO carries an issue reference: `TODO(#123)`.
- C4 Encode the constraint instead: a name, type, assertion or test. If a comment explains a confusing name, rename and delete the comment.

## D: Docs

- D1 Update the existing source first. Create durable docs for a real reader need such as setup, API use, a migration, a runbook or an architecture decision. Name the reader, the task or decision it serves and who keeps it current. Follow the repo's docs policy. `docs.allowed` records normal locations for G8.
- D2 Put behavior in tests, shapes in types, the why of a change in the commit, and the why of a line in a C1 comment. Keep working notes, routine summaries and progress in the session.
- D3 If your change makes an existing doc wrong, fix it in the same diff.
- D4 Scratch files go in the session scratch dir or the OS temp dir, never in the repo.

## Done

- R2 Keep commits independently green and easy to revert, with one concern and a reason in the message. Aim for 200 changed lines outside lockfiles and snapshots, or the repo's target. G17 uses the pack budget as an advisory signal for big or mixed commits.
- R1 Done means: `aldente ci` green (or every red item listed under "Needs you" with its GATE line), the change exercised once for real, every bug fix carries a test that failed before it, and the reply follows H8. A code change pastes a `PASS` or `GATE` line from a full run on the current tree (the Stop hook checks); "all green" is not one, and a doc-only diff needs none.
