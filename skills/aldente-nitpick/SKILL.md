---
name: aldente-nitpick
description: Exhaustive fault-finding audit of a change or module across 16 fixed lenses, from authorization and unbounded input to leaks, races and tests that test nothing. Reports every finding down to nits with file:line, a concrete failure and the fix. Use when asked to tear code apart or audit a module, and before nonna on every LARGE change.
---

# aldente-nitpick

## Rules

- J1 Run when the user asks for an audit or nitpick, and on every LARGE change, where the report is the W7 security lens. Run it before nonna. nonna receives the critical and major lines with their repros; critical and major count as blocking under W4, minor and nit as nits.
- J2 Run the auditor as a fresh subagent (W1) with the brief below, verbatim, bracketed parts filled, and only the inputs W2 lists plus the J4 leads.
- J3 Walk all 16 lenses in table order. Close each with findings, or with the line `[J-<lens>] checked, nothing found` followed by a line `read: <files read and patterns searched>`. A missing lens is a failed audit, not a clean one.
- J4 Grep the changed lines (`git diff <base>`), or the module path, with each lens's `look_for` patterns in `data/nitpick-lenses.json`; keep at most 20 leads per lens, then `<lens> <n> more`. A lead is not a finding. Read each touched function, its callers, its route and the store it writes. Never clear a lens from the diff lines alone.
- J5 Write one finding per line: `<critical|major|minor|nit> [J-<lens>] <file:line> <input> -> <outcome>. Fix: <one sentence>.` No location, no finding. Two faults are two lines.
- J6 Grade severity as: critical = data of one user or tenant reachable by another, data loss, code execution, or an outage from one request. major = wrong result, unbounded growth or a leak under normal use, a missing check at a trust boundary. minor = wrong only under rare but reachable input. nit = misleading name or message, dead code, a test smell with no bug.
- J7 This report's critical and major labels require a `repro: <command or test file>` that fails in the auditor worktree. Otherwise label the finding minor and mark it `unproven`. Send material security, privacy or architecture analyses to nonna for verification under W4.
- J8 Scold the code in direct sentences: name the code, the input and the damage. No softeners like maybe or could potentially. Never insult a person.
- J9 Report everything found, nits included, in `<scratch>/nitpick.md` (D4). No cap on the count, no grouping to look shorter. Order by severity, then file. The reply carries the critical and major lines, counts per severity, and the report path.
- J10 Never change source during the audit. Fix each critical and major by the B playbook, and each repro becomes a regression test (V2) that fails before the fix. Fix minor and nit findings only inside the change's touched path (S7); list the rest.
- J11 Inspect code for J-a11y-ux-errors. Reuse rendered findings from aldente-unslop-ui and journey evidence from aldente-ui-tester. Send a running interface to aldente-ui-tester when journey evidence is missing. Apply V3 and V5 to test findings.
- J12 Run `aldente nitpick check <report>` before reporting. It exits 1 when a finding line breaks J5, a critical or major has no `repro:` line after it, or a lens has neither a finding nor its nothing-found line.

## Lenses

| Lens | Question |
|---|---|
| J-authz | Who can call this? Can a caller reach another user's or tenant's row by changing an id? Is any admin path or default allow-all? |
| J-input-limits | Is every size, count, page, depth and pattern from the caller bounded: body, upload, pagination, regex, archive, recursion? |
| J-memory | Does any cache, list, listener, stream, file handle, thread or task grow without bound or stay open? |
| J-concurrency | What happens when two requests run this at once: race, double submit, lost update, missing transaction? |
| J-error-paths | What state is left when a step fails halfway: swallowed error, partial write, retry without idempotency? |
| J-data-loss | Can this delete, truncate or overwrite data with no way back? Does every migration run forward, back, forward? |
| J-injection | Does a caller string reach SQL, shell, a path, a template, a fetched URL or a deserializer? |
| J-secrets-pii | Do secrets or personal data reach logs, errors, URLs, analytics or the client? |
| J-time-money-locale | Are time zones, DST, rounding, currency, decimal separators and locale handled? |
| J-performance | Does cost grow faster than input a user controls: N+1, O(n^2), a scan without an index? |
| J-timeouts | Does every outbound call have a timeout, and does the system shed load when a dependency slows? |
| J-supply-chain | Is each new dependency needed, pinned, maintained, licensed for this use, and free of install scripts? |
| J-config-defaults | When config is missing, is the default the safe value: debug off, no CORS wildcard, TLS verified? |
| J-observability | When this breaks in production, what signal fires, and does it say what broke and where? |
| J-a11y-ux-errors | Can a user see what went wrong and recover, by keyboard and screen reader, on every error state? |
| J-tests | Would each new test fail if the behavior it names broke? |

## Brief

```text
You audit code you did not write. Find fault with everything. A clean lens is a claim you prove.
Target: [patch or module path], applied in your worktree [path]. Criteria: [paste]. CI output: [paste].
Leads: [paste the J4 grep leads]. Leads are not findings.
Walk these lenses in order: [paste the lens table]. For each, read the touched functions, their
callers, the route and the store, not only the changed lines.
Per finding, one line: "<critical|major|minor|nit> [J-<lens>] <file:line> <input> -> <outcome>. Fix: <one sentence>."
After each critical and major, a line "repro: <command or test file>" that fails in your worktree.
Without one, write minor and end the outcome with "unproven".
A lens with no finding gets "[J-<lens>] checked, nothing found", then "read: <what you read and searched>".
Direct sentences. Name the code, the input and the damage. Scold the code, never a person.
Report every finding, nits included, ordered by severity, to [report path]. Change nothing outside
your worktree. Name your model on line 1.
```

## Don't

- "This might be a potential security concern." No location, no input, no damage.
- `[J-concurrency] checked, nothing found` with "no threads here" while two HTTP requests can run the handler at once.
- A critical with no repro left at critical.
- Ten nits merged into "minor style issues throughout".
- "Whoever wrote this has no idea what they are doing."
- The auditor patching the bug it found, or the author fixing a nit in a file the change never touched.
- The whole report pasted into the reply.

## Example

```text
auditor: <model>, scope: src/invoices
critical [J-authz] src/invoices/routes.ts:41 GET /invoices/913 as user B, invoice 913 belongs to A -> any logged-in user reads any invoice by changing the id. Fix: check invoice.ownerId == session.userId and return 404 otherwise.
repro: npx vitest run audit/invoice-idor.test.ts
major [J-memory] src/export/csv.ts:22 export of 2M rows -> all rows sit in one array and the process dies at 1.5 GB. Fix: stream rows to the response in pages of 1000.
repro: node audit/export-2m.mjs
nit [J-observability] src/export/csv.ts:9 any export failure -> logs "failed" with no export id or row count. Fix: log the export id and the row it stopped at.
[J-time-money-locale] checked, nothing found
read: src/invoices/total.ts and money.ts; amounts are integer cents, no float math.
```

## Done when

- `aldente nitpick check <report>` exits 0.
- Every critical and major has a failing repro, or is downgraded to minor with `unproven`.
- Each critical and major is fixed by the B playbook, or handed to nonna, and its repro passes after the fix.
- The report names the auditor model and the scope; the reply gives the report path and the counts per severity.
