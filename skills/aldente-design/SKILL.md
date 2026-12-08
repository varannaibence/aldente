---
name: aldente-design
description: Module seams, data types, registries and API contracts that stay easy to extend and replace. Use when adding a module, endpoint, schema, data type or variant, changing an exported contract, or designing personal data handling, retention, export, deletion, backup or disaster recovery.
---

# aldente-design

## Rules

- M1 Design from the call site. Write the caller's code and the input, output and state types before any function body.
- M2 Make illegal states unrepresentable: tagged unions instead of a boolean plus optional fields, branded or newtype IDs and units, enums instead of boolean parameters. Parse untrusted input (HTTP, files, env, DB rows, LLM output) once at the boundary into validated types. Inner code trusts them.
- M3 One reason to change per module, behind a narrow seam: one entry file, few exports, plain data in and out. Push IO, time, randomness and network to the edges and pass them in. A module is replaceable when its seam tests pass against a new implementation.
- M4 One way per concern: one HTTP client, one error type per layer, one config loader, one logger, one date library. Before adding a second way, migrate everything to it, or do not add it. Two existing ways are P2 proof for consolidating.
- M5 A repeated switch or about 3 kinds is a signal to compare a registry with a local switch (S4). Choose the table if it centralizes variant changes, and check its exhaustiveness. Adding a kind then means one entry plus one test row.
- M6 Dependencies point inward. Domain code imports no framework, database or network code; adapters import the domain. Write each such boundary as a `[[rule]]` with `boundary = { from, to }` in aldente.toml, so a crossing import fails `aldente ci` instead of a review.
- M7 New code mirrors its nearest sibling or `design.exemplar`. Encode a new convention as a type, lint rule, `[[rule]]` ban, test or template, never as prose alone.
- M8 Default to one concept per file and a file name matching the main export. Prefer shallow inheritance and explicit wiring. Use framework conventions when they serve a real integration.
- M9 Expected failures return typed errors or results. Throw or panic only for bugs. Say what failed and what to do next; include the offending value only when safe to disclose. U4 owns how a product shows the error.
- M10 External API contracts are versioned and additive. Never change what an existing field means. Use stable error codes, idempotency keys on retried writes, cursor pagination, and size limits on every input.
- M11 Use the repo's file budget (`limits.file_lines`, default 400) and function budget (`quality.func_lines`, default 60). The guard fails a new file over budget and an over-budget file that grows. Calibrate per F2.
- M12 Check whether the seam file, types and one sibling explain how to add the next case, and whether the type checker rejects a wrong shape. If a variant touches more than 5 files, inspect which edits must travel together before proposing a rewrite (P2).

## Data governance and recovery

Use the existing data inventory and recovery runbook. Link release and rollback proof from [aldente-release](../aldente-release/SKILL.md) for schema changes. Run drills against isolated copies with synthetic or approved masked data.

| Check | Evidence |
|---|---|
| Personal data (PII) inventory | Trace each category from collection to primary stores, queues, logs, analytics, backups and processors. Record purpose, owner, access and protection for each copy. Collect the minimum fields the purpose needs. |
| Retention | Record retention periods, their source, the expiry mechanism and approved exceptions such as legal holds. Check deletion at the expiry boundary across copies, including processor requests and backup expiry. |
| Export and delete | Verify identity and account scope. Test a complete export and a retried deletion across all stores and processors. Cover denial for another account and partial failure. Keep evidence of completion without recording the exported data. |
| Backup-restore drill | Restore a backup to an isolated environment and replay permitted changes. Reapply deletions made since the backup before making restored data available. Check counts, domain invariants and a core journey. Compare measured data loss and time to recover with agreed targets (RPO and RTO). |
| Disaster or broken migration | Rehearse losing the primary store and a failed migration after partial writes. Show when to stop writes, choose a compatible rollback or recover the last known good point, and reconcile writes made since that point. Name who can approve reopening and what must pass first. |

## Don't

- `if provider == "stripe"` repeated across 6 files.
- `{ loading: boolean, error?: string, data?: T }`.
- A `utils` module of 40 unrelated helpers.
- A DI container to wire 3 classes.
- Raw request bodies passed three layers deep.

## Example

Before: `type Payment = { status: string; paidAt?: Date; refundId?: string }` and `if (p.status === "refunded")` in 4 files.

After:

```ts
type Payment =
  | { status: "pending" }
  | { status: "paid"; paidAt: Instant }
  | { status: "refunded"; paidAt: Instant; refundId: RefundId };
const label: Record<Payment["status"], string> = { pending: "Waiting", paid: "Paid", refunded: "Refunded" };
```

A new status fails to compile until `label` and every exhaustive `switch` handle it.

## Done when

- The types reject the wrong shape you can think of.
- A registry keeps adding the next variant local to one entry and its test (M5).
- Each new single-implementation abstraction names the boundary it serves (S4).
