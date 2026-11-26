# aldente-verify reference

## Which check, from which signal

Add a row's check only when its signal is in the diff or the repo. Cheapest rung first: a type or DB constraint beats a runtime check, and a runtime check beats a test.

| Signal in the code | Check | Tool and command | CI slot |
|---|---|---|---|
| Any CI config, and every edit to it | Workflow lint and security | `actionlint`; `zizmor --min-severity=medium .github`; `pinact run --check` | first stage |
| Always | Secrets, vulnerable dependencies | `gitleaks git --redact --log-opts="$BASE..HEAD"`; `osv-scanner scan source -r .` (fail only on IDs new versus base) | after CI lint |
| Pure logic with a law: parse/serialize, encode/decode, convert, money or unit math, sort/merge, validators | Property test: round-trip, idempotence, oracle, metamorphic relation | Hypothesis, fast-check, proptest, jqwik, Go `rapid`. Fixed seed on PR, random seed and 10x examples nightly | unit |
| Mutable component with a trivial model: cache, queue, reducer, undo | Stateful property test against a dict, list or counter model | Hypothesis `RuleBasedStateMachine`, `fc.commands`, `proptest-state-machine` | unit |
| Money, balances, permissions, quotas, "must/never" comments | Invariant at the site (DB constraint or type first), exercised by a property test | DB `CHECK`/`UNIQUE`/`FK`; `assert`, `debug_assert!`, `require` | unit, integ |
| Data crossing a trust boundary: request body, env, webhook, queue, LLM output, JSON column | Schema validation plus one known-bad fixture that must be rejected | zod, valibot, pydantic v2, serde + validator | unit |
| OpenAPI or GraphQL schema | Schema-driven API fuzzing, breaking-change diff | `schemathesis run <url>/openapi.json --max-examples 50`; `oasdiff breaking base.yaml head.yaml --fail-on ERR` | integ, path-filtered |
| Migrations directory | Drift check, up-down-up on a seeded DB, lock-safety lint, already-applied migrations unchanged | framework `--check`; `squawk` or `atlas migrate lint`; `git diff --diff-filter=MD $BASE -- migrations/` empty | integ, path-filtered |
| Refactor or rewrite with weak tests | Characterization: record base outputs, diff head against them on the same inputs | `git worktree add .verify/base $BASE`; Python `crosshair diffbehavior` | unit, until the rewrite lands |
| Untrusted bytes: parsers, binary formats, unsafe or C code | Coverage-guided fuzzing; PR replays the committed corpus | `go test -fuzz`, `cargo fuzz`, Atheris, Jazzer | corpus in unit, fuzzing nightly |
| Go goroutines, unsafe Rust, C/C++ | Race detector, sanitizers | `go test -race`; `-fsanitize=address,undefined`; `cargo miri test` | unit; TSan and Miri nightly |
| Clock, scheduling, billing periods, user-facing formatting | Hostile time zone and locale run, frozen-clock boundaries (month end, Feb 29, DST) | `TZ=Pacific/Chatham LC_ALL=tr_TR.UTF-8 aldente ci --only test`; freezegun, `vi.setSystemTime`, `Clock.fixed` | second unit job |
| Retries with idempotency keys, workers, locks, leases, outbox, "exactly once" | Model check of the design (see Formal) | Quint `quint run --invariant=inv`, TLA+ TLC; Kani for Rust | formal, path-filtered |
| The repo ships a package, CLI, container or binary | Smoke the built artifact, never the dev tree | install the built wheel or tarball in a temp dir and run one real command; `docker run img <cmd>` | smoke |
| ORM endpoints, loops around queries | Query or span count per request, not wall clock | Django `assertNumQueries`; OpenTelemetry in-memory exporter | integ |
| Prompts, LLM calls, tool definitions | Deterministic evals first (schema, required tool call, regex), judge only where nothing else works | `promptfoo eval`, model version pinned | eval, path-filtered |
| Large output without a semantic oracle | Small snapshot in no-write mode | `--ci`, `insta test --check`; never update in CI | unit |
| UI | Journeys plus accessibility (aldente-ui-tester) | `npx playwright test --retries=0` | e2e |

Changed-lines mutation testing proves tests can fail on LARGE logic changes: Stryker `--incremental --mutate <changed files>`, `cargo mutants --in-diff`, PIT with `-DtargetClasses`, mutmut 3 on the changed modules. Zero surviving mutants on changed logic lines, or a one-line reason per equivalent mutant.

Not by default: Pact (only multi-team services), deterministic simulation (only consensus or replication code), chaos, load tests on PRs, coverage percentage gates.

## Able to fail

| Kind | Proof |
|---|---|
| Test for a bug fix | Fails on base source with head's tests, passes on head. The failure is an assertion, not a syntax or import error |
| Test for new behavior | Red-green: fails before the source change, passes after. LARGE changes add mutation on the changed lines |
| Any other check | A seed patch in `.verify/seeds/<stage>-<check>.patch` (a protected path: add `Justification: seed for <check>`): applied, the check fails with its own GATE id; reverted, it passes |
| Formal or assumption-based check | Also a non-vacuity witness that must succeed (a reachable cover goal, a positive-control span) |

## Formal and runtime verification

- Agents are good at proofs and harnesses once the property is fixed. They are bad at writing the right spec from prose. Anchor every spec to code: each model step names the function it stands for.
- Pick by question: event order, retries, concurrency use Quint or TLA+; Rust unsafe or arithmetic uses Kani; C uses CBMC; Python contracts and refactor equivalence use CrossHair; a pure core with a crisp spec may use Dafny. Use Lean, Verus, Alloy or P only if the repo already does.
- The property list, bounds, constants and assumptions are protected (`Justification:` to change). Proof bodies and implementation are free.
- A pass states its scope: `PASS (bounded: 3 workers, depth 15)`.
- A counterexample becomes a regular regression test.
- The spec header records the commit at which the step mapping was last confirmed. A covered file changed after it means `GATE formal/stale FAIL`.
- Runtime: validate at every trust boundary and use only the validated value. Keep O(1) invariants on in production as a log line plus a metric; run O(n) walks in debug and test builds. Fail CI when the test environment disables assertions (`python -O`, missing `-ea`).
- Deploy: build once, promote by digest, smoke the deployed artifact (`/healthz`, version equals commit SHA, one real journey), roll back on failure. A monitor query that returns nothing is a failure, not a pass.

## CI template (GitHub Actions)

Run `pinact run` after writing it to replace every tag with a full SHA.

```yaml
name: ci
on:
  pull_request:
  push: { branches: [main] }
  merge_group:
  schedule: [{ cron: "17 3 * * *" }]
permissions: {}
concurrency:
  group: ci-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
jobs:
  check:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    permissions: { contents: read }
    steps:
      - uses: actions/checkout@v6
        with: { persist-credentials: false, fetch-depth: 0 }
      - uses: actions/checkout@v6
        with: { repository: <owner>/aldente, ref: <pinned tag>, path: .aldente, persist-credentials: false }
      - run: python3 .aldente/scripts/aldente ci --base "$BASE_SHA"
        env:
          BASE_SHA: ${{ github.event.pull_request.base.sha || github.event.merge_group.base_sha || 'origin/main' }}
      - if: ${{ !cancelled() }}
        uses: actions/upload-artifact@v6
        with: { name: reports, path: reports/, retention-days: 7, if-no-files-found: ignore }
```

The pack is checked out at a pinned tag and never copied into the repo, so an agent working in the repo cannot edit the referee. Protect `aldente.toml` and `.github/` with CODEOWNERS and branch protection; a label is not protection, because the agent's own token can add it.

Banned in gating steps: `continue-on-error`, `if: always()` (use `!cancelled()` for uploads only), `|| true`, `set +e`, runner retries, wall-clock thresholds on shared runners.

## Red CI, step by step

1. `gh pr checks <pr>` or `gh run list --branch <b> --limit 5`, then `gh run view <id> --log-failed | grep -E '^GATE |::error'`.
2. No GATE line means infrastructure or YAML (checkout, install, cache, timeout). Fix the pipeline or the tool pin, not product code.
3. Reproduce with the `reproduce:` command the GATE line prints (`GATE ci/test` gives `aldente ci --base <base> --only test`) and the seed or counterexample from EVIDENCE.
4. Does not reproduce: compare environments before touching code (OS, versions, `CI=true`, TZ, LANG, test order, cold cache). One `gh run rerun <id> --failed` is allowed; a pass on rerun means FLAKY, not fixed.
5. Classify and fix the root cause: regression, wrong expectation (with `Proof:`), flaky, pipeline bug, or upstream outage (time-boxed ignore with `Justification:`).
6. Verify with `aldente ci`, push, `gh run watch <id> --exit-status`.
7. After 3 attempts on the same GATE without progress, or when the fix needs a protected path, a secret or a human-owned environment, stop and report the GATE line, what you tried and the EVIDENCE paths.
