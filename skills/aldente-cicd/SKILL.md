---
name: aldente-cicd
description: Generate lean CI/CD and cut down the bloated kind. One job runs aldente ci on every PR with least privilege and pinned actions, deploys get their own workflow, and aldente cicd flags escape hatches, injection, echo-only steps, oversized matrices and jobs no bug justifies. Use when writing, generating, reviewing or cleaning up CI/CD pipelines or workflow files.
---

# aldente-cicd

CI exists to stop a bad merge, CD to ship a green commit safely. Every job costs minutes on each PR and attention when it goes red, so a job stays only if it catches a bug class this repo has. `aldente cicd` audits `.github/workflows/`; `aldente cicd --print` prints a lean `ci.yml` for this repo.

## Rules

- CD1 CI has one entry point, `aldente ci`, that runs the same way locally and in CI, fail-fast: guard, quality, project rules, lint, typecheck, unit, then the optional stages. One required status check. Scoping to the diff is a speed-up on PRs; `main`, the merge queue and nightly run the full scope. Every skipped stage prints a visible `SKIP` line.
- CD2 Start from `aldente cicd --print`, run `pinact run`, then `aldente cicd` until it shows no FAIL. Workflow files are protected paths (G10): every edit carries `Justification:`.
- CD3 Every job names in its `name:` the bug class it catches here (V1). A PR runs at most 3 jobs and 10 minutes; lint, typecheck and test are stages of `aldente ci`, not jobs of their own.
- CD4 A matrix covers only what ships: the versions in `engines`, `requires-python` or the support policy, on the OS users run. CI reads the runtime and package-manager pin local development uses (`node-version-file`, `python-version-file`, `go-version-file` or equivalent); when none exists, onboarding makes one first. The full matrix runs nightly, never per PR.
- CD5 Least privilege and pinned inputs. GitHub: `permissions: {}` with per-job grants, `persist-credentials: false`, every `uses:` pinned to a full SHA, event data only through `env:`, no `pull_request_target` with PR code; then `actionlint` and `zizmor`. GitLab and others: images and includes pinned by digest, protected variables, no untrusted interpolation into `script:`.
- CD6 No escape hatch in a gating step: `continue-on-error`, `|| true`, `set +e`, `if: always()`, runner retries, wall-clock thresholds on shared runners. An upload after a failure uses `if: ${{ !cancelled() }}`.
- CD7 Cache through the setup action (`cache: npm`, `setup-uv`). No hand-written `actions/cache` keys, no artifacts passed between jobs to save a 30-second install.
- CD8 The referee stays outside the repo: the pack is checked out at a pinned commit, never copied in, and `aldente.toml` and `.github/` are guarded by CODEOWNERS and branch protection. A label is not protection, because the agent's own token can add it.
- CD9 CD is its own workflow, started by a green `main` or a tag (RL1). It `needs` the check, deploys through a GitHub `environment` with OIDC instead of stored cloud keys, uses `concurrency` without cancel, builds once and promotes by digest, then runs the smoke of RL8 and keeps the rollback of RL6.
- CD10 Heavy stages (end-to-end, UI, perf, security scans) run on a PR only when their paths change, through `paths:` or the diff scope of `aldente ci`, and in full nightly.
- CD11 Unslop existing CI one deletion per commit: run `aldente cicd`, delete jobs that only print, repeat another job or call a script that does not exist, and fold the rest into `aldente ci` stages. Each commit stays green, and its message names the job and why it goes.
- CD12 A red job follows V7: the fix lands in code, a test or a tool pin, never in a workflow edit that turns it green. Report jobs per PR and median PR minutes before and after (H4).

## Don't

- 14 jobs per PR: lint, typecheck, test, build and coverage, each on 3 OS and 4 Node versions.
- `- run: echo "All tests passed!"`.
- `uses: actions/checkout@v4`, or `@main`.
- `npm audit || true` in a gating job.
- `pull_request_target` with `ref: ${{ github.event.pull_request.head.sha }}`.
- Deleting a red job instead of fixing what it caught.

## Example

```text
GATE cicd/matrix WARN | WHAT job test fans out to 12 jobs per run | WHERE .github/workflows/ci.yml:14 | FIX test the versions you ship (engines, requires-python); run the full matrix nightly
GATE cicd/escape FAIL | WHAT continue-on-error: true lets a failing step pass | WHERE .github/workflows/ci.yml:31 | FIX remove it and fix what fails
FAIL cicd: 3 workflow(s), 7 blocking, 9 advisory
```

Six commits later: the echo steps and the coverage job that repeated `npm test` are gone, lint and typecheck became stages of `aldente ci`, the matrix shrank to the Node versions in `engines`, and the full matrix moved to a nightly workflow.

| Per PR | Before | After |
|---|---|---|
| jobs | 19 | 1 |
| median minutes | 23 | 6 |
| workflow lines | 412 | 38 |

## Done when

- `aldente cicd` shows no FAIL, and every job left names the bug class it catches.
- `aldente ci` runs the same stages locally and in CI.
- Each removed or merged job is its own green commit, and the report has the before and after table.
