---
name: aldente-release
description: Getting a green main branch to users safely. A changelog and version bump from the commits, expand and contract migrations, feature flags with a kill switch, a written rollback, and a smoke check after the deploy. Use when preparing a release, a version bump, a deploy, or a schema or config change that ships to users.
---

# aldente-release

`aldente changelog [--since <tag>]` groups the commits since the last tag by kind (breaking first, then features, fixes, performance, the rest) and suggests the next semver version. It prints; the person decides where the text goes. The deploy itself is always the person's (A4).

## Rules

- RL1 Release only what `aldente ci` passed on the main branch, from a tag on that commit. Never release a working tree.
- RL2 Write the changelog from `aldente changelog`, edited for the reader: what changed for them, with breaking changes first and their migration step. Update an existing CHANGELOG.md; never create one the project does not keep (D1).
- RL3 Version by semver from the commits: a breaking change bumps major (minor before 1.0), a feature bumps minor, anything else patch.
- RL4 Change a schema in expand and contract steps across releases: add the new column or table, write both, backfill, switch reads, stop writing the old, then drop it. Every step runs forward, back, and forward on seeded data before it ships.
- RL5 Put new behavior that can hurt behind a flag, off by default, with a kill switch that works without a deploy. Remove the flag and its dead branch within 2 releases after it reaches everyone.
- RL6 Write the rollback before the deploy: the exact command, and proof that the previous version runs against the new schema.
- RL7 Roll out in steps when the platform allows it (canary, a percentage, internal users first), and watch the error rate and the main latency metric between steps.
- RL8 After the deploy, run a smoke check of the golden journeys against production with read-only actions, and post the result next to the release notes.

## Don't

- Renaming a column in one migration that the old version still reads.
- A release from a laptop branch with uncommitted changes.
- "Rollback: redeploy the old version" with no check that it runs on the new schema.
- A flag that has been on for everyone for six releases.

## Example

```text
$ aldente changelog
## Breaking
- 3f1c2a9 invoices API returns amounts in minor units (migration: divide by 100 on the client)
## Features
- 8d0e7b1 send invoices by email
## Fixes
- 1a2b3c4 coupon applied twice since the cart refactor
next version: v2.0.0 (from v1.4.2: breaking change)
Rollback: `fly deploy --image registry/app:v1.4.2`; v1.4.2 reads the new amount_minor column through the view added in v1.4.0.
```

## Done when

- The release is a tag on a green main commit, with a changelog the reader can act on.
- Every schema step is expand or contract, tested forward, back and forward.
- The rollback command is written and checked, and the post-deploy smoke check passed.
