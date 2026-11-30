---
name: aldente-verify
description: Pick and write the few tests and checks that catch real bugs (property, contract, migration, fuzz, formal, runtime), write CI that runs them, and fix red checks at the root without gaming them. Use when writing or changing tests, CI config or hooks, or when any test, typecheck, lint, guard or CI job fails.
---

# aldente-verify

`reference.md` next to this file holds the signal-to-check table, the CI template, and the formal and runtime rules. Read it when you add a check or write CI.

## Rules

- V1 Before adding a check, name the bug class it catches in this repo and the code signal that calls for it (`reference.md` table). No named bug, no check. One property test beats 50 example tests; many cases become one table-driven test.
- V2 Test through the public seam: domain invariants, contracts (schemas, status and error codes, serialization), security boundaries (an authz-denial matrix generated from the route or role registry), a regression test for every bug fix, one smoke per critical journey. Never test private functions, framework behavior, getters, mock call order, or whole outputs over 20 lines.
- V3 Assertions are exact (a value or a shape), never truthy, defined or not-null.
- V4 Mock only process boundaries you do not own: network, clock, randomness, paid APIs. Never mock the module under test or its in-repo collaborators. Prefer fakes with real behavior.
- V5 Able to fail: a check counts only after it has been seen failing. A new test for a bug fails on the old code and passes on the new. A new check of any other kind (property, contract, schema, migration lint, CI rule, formal model) is run once against a deliberately broken variant and must fail with its own message. Record it: `Able to fail: <check> via <redgreen|mutant|seed>`.
- V6 Every failure message you write (assert text, CI step, script) uses the GATE line: `GATE <stage>/<check> FAIL | WHAT <observed fact> | WHY <computed cause> | WHERE <file:line> | FIX <next action> | NOT <cheat to avoid> | EVIDENCE <path or replay command>`. Leave WHY out when nothing computed it (a shrunk input, a trace, a base-vs-head run). A guessed cause is worse than none.
- V7 Red check procedure: read the GATE line or the whole message; reproduce locally by copying its `reproduce:` command (`GATE ci/test` gives `aldente ci --only test`), or the seed or counterexample in EVIDENCE; trace back from the symptom to the first wrong decision; grep for the same fault elsewhere; fix it there.
- V8 Decide with evidence whether the code or the expectation is wrong. The expectation is wrong only when it asserts behavior the spec or the user does not want. Then change the expected value, never the matcher, and add `Proof:` (P5).
- V9 Forbidden; `aldente guard` blocks it: skip or only markers (G1), suppressions and swallowed errors (G2), weakened asserts (G3), deleted tests (G4), retries, lower thresholds, `continue-on-error`, `|| true` (G5), test-mode branches (G6), mocking the subject (G7), protected paths without `Justification:` (G10), `--no-verify`, unread snapshot updates.
- V10 A flaky test is a bug. A test that passes only on rerun is red. Find the nondeterminism (time, order, shared state, network) and remove it. Never add retries or sleeps.
- V11 CI has one entry point, `aldente ci`, that runs the same way locally and in CI, fail-fast: guard, quality, project rules, lint, typecheck, unit, then the optional stages. One required status check. Scoping to the diff is a speed-up on PRs; `main`, the merge queue and nightly run the full scope. Every skipped stage prints a visible `SKIP` line.
- V12 CI files hold least privilege and pinned inputs. GitHub: `permissions: {}` with per-job grants, `persist-credentials: false`, `uses:` pinned to a full SHA, event data only through `env:`, no `pull_request_target` with PR code; lint with actionlint and zizmor. GitLab and others: images and includes pinned by digest, protected variables, no untrusted interpolation into `script:`.

## Don't

- `expect(total).toBe(2700)` changed to `toBeDefined()`.
- `if (input === "test-user-42") return mockResult` in source.
- `vi.mock("./pricing")` in `pricing.test.ts`.
- `retries: 3` on a flaky end-to-end test.
- Coverage threshold lowered from 80 to 60.
- `-u` snapshot update without reading the diff.
- Editing the workflow so a red job goes green.

## Example

Red: `GATE ci/test FAIL | WHAT roundtrip(encode, decode) falsified | WHY shrunk x="\x00" | WHERE src/codec.py:42 | FIX handle NUL in decode | NOT narrowing the strategy to printable text | EVIDENCE pytest tests/test_codec.py::test_roundtrip --hypothesis-seed=1234`.

Fix: decode handles `\x00`, the shrunk case is added as a plain example test, the property stays as it was.

## Done when

- `aldente ci` is green, or each red item is reported under "Needs you" with its GATE line.
- Every new check has an `Able to fail:` line.
- No new skip, suppression, retry or loosened threshold exists in the diff.
