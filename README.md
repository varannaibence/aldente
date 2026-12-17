# aldente

Code cooked al dente: not overcooked (no speculative layers, no bloat), not raw (no stubs, no gamed checks).

A skill pack that makes coding agents work like a disciplined software team: decide instead of asking, build only what is needed, rewrite on proof, never game a check, and explain results in plain words.

The skills say what to do. One stdlib Python tool checks what was done. Wherever text alone fails, a check makes the rule hold, and every failure prints the rule it broke and the root-cause fix.

```text
request -> aldente route (TINY | NORMAL | LARGE)
        -> Spec -> Prove (failing test) -> Build -> aldente ci -> Review (fresh agent) -> UI (real browser) -> Done
                                                       |
                         guard (cheats, bloat) + quality ratchet + lint + typecheck + tests, fail-fast, GATE lines
```

## Skills

| Skill | What it does |
|---|---|
| `aldente` | the core rules and the size-routed stages |
| `aldente-design` | seams, types, registries, API contracts, personal data governance and recovery drills |
| `aldente-product` | domain modeling, fewer user decisions, release outcomes and experiment decisions |
| `aldente-verify` | tests, formal and runtime checks, red-check fixing |
| `aldente-cicd` | lean CI/CD from one `aldente ci` job, and cutting bloated pipelines down |
| `aldente-ui-tester` | drive the UI like a person in a real browser |
| `aldente-map` | what the codebase does, which part does what, what is broken |
| `nonna` | independent review with a verified repro or checked security, privacy or architecture analysis for blockers |
| `capisci` | how to talk to people: answer first, plain words, visuals ("got it?") |
| `piano` | `/piano` restates the last answer slowly and simply ("piano, piano") |
| `aldente-creative` | explore distinct options with `aldente seed` and compare them against the brief |
| `aldente-unslop-ui` | `aldente ui <url>` renders the page in Chromium, fails on measured UX faults and warns on template tells |
| `aldente-unslop-text` | strip AI-sounding prose and invented proof in English and Hungarian via `aldente slop` |
| `aldente-arena` | independent contestants design in different directions, blind judges pick, `aldente arena tally` |
| `aldente-nitpick` | exhaustive lens-by-lens fault finding, `aldente nitpick check` validates the report |
| `aldente-afk` | `aldente afk run`: a self-managed loop of fresh scouts, a builder and independent reviewers from other model families; the loop itself verifies (size, protected paths, ci, red-green, reproduced review findings), a QA agent tests web apps in the running app against a pre-agreed definition of done and hidden scenarios, and each small commit is kept or rolled back |
| `aldente-maintain` | `/aldente-maintain`: maintainability. Blocks only the length, nesting, params, branches and duplication a change adds; picks refactors by hotspot (over the limits and changed often); one edit in many files by ast-grep, jscodeshift or libcst in small green batches |
| `aldente-loop` | `aldente loop "<feature>"`: a planner splits one feature into steps, each built, checked, QA'd and reviewed on its own `loop/<slug>` branch and worktree; several loops run side by side |
| `aldente-debug` | root cause before code: repro, hypothesis log, one change at a time, `aldente bisect` for regressions |
| `aldente-evals` | LLM features: golden cases, deterministic checks, a judge trusted only after it agrees with human labels (`aldente eval`) |
| `aldente-security` | threat model, authorization matrix tests, safe-by-construction APIs, `aldente security` (gitleaks, osv-scanner, semgrep) |
| `aldente-perf` | budgets for bundle, startup, latency, queries, memory, held by `aldente perf` against a recorded baseline |
| `aldente-onboard` | first run on an existing repo: `aldente onboard` proposes commands, boundaries the code keeps, scenarios |
| `aldente-release` | changelog and semver from commits (`aldente changelog`), migrations, flags, rollback, production observability and incident response |
| `aldente-own` | tries key user flows, finds reproducible bugs and gaps, and takes the next verified change through the pack's stages |
| `aldente-team` | `/aldente-team`: split work across agents, staff each piece for its check, keep one integrator and hand off to a human owner |

## Install

```bash
./install.sh                     # ~/.agents/skills and the Claude Code skills directory
./install.sh /path/to/skills      # choose one or more skill directories
```

Requires Python 3.11 or newer and Git. The UI audit also needs Node and Playwright in the project being audited.

The installer puts `aldente` in `~/.local/bin`. In each project, ask your agent to use the `aldente` skill. Clients that load [Agent Skills](https://agentskills.io/specification) can open the installed `SKILL.md` files. For an agent with shell access, this also works as a project instruction in `AGENTS.md` or its equivalent:

```text
Run aldente context before making changes.
For product ownership or an app audit, also run aldente context aldente-own.
Follow the skill instructions and run aldente ci before reporting changes.
```

### Claude Code hooks

Run `aldente init --hooks` to print the optional Claude Code settings. Add them to `~/.claude/settings.json` for all sessions or to `.claude/settings.json` in specific projects.

| Hook | What it does |
|---|---|
| SessionStart | reports the active Git root, branch, config, and skill gate mode. Provides the core rules and points to the owner brief when it exists |
| UserPromptSubmit | states which aldente skills this session has loaded and lists the load-table rows still unloaded |
| PreToolUse | the skill gate: denies Edit and Write in a repo until `aldente` is loaded, and until `aldente-unslop-ui` (UI files), `aldente-verify` (tests, CI, hooks) or `aldente-unslop-text` (copy, docs, locales) is loaded for those files; denies `--no-verify`, deleting tests, force-push to main; asks before protected-path edits and bulk snapshot updates |
| Stop | checks that a code change has a full `aldente ci` result for the current tree. A failed run requires a failing `GATE` line in the reply and never becomes a green result. The hook also flags red guard findings and unnecessary permission questions. |

Why a gate: a hook cannot load a skill, and advisory text alone leaves loading to the model. The gate reads the session transcript, including subagents, for real Skill calls or slash commands, so naming a skill in text does not count. Its deny reason names the exact `Skill(skill="...")` call, the model makes it and retries, and the edit goes through. `[skills] gate = "ask"` hands the decision to a human, `"off"` disables it, and `[skills.require]` adds project rules (`"my-skill" = ["src/billing/*"]`). A skill that is not installed is never required.

Other pstack-style "any coding task" router skills compete with `aldente` for the same moment. `python3 scripts/selfcheck.py --installed ~/.claude/skills` lists overlaps.

## Per project

Start each agent in its repo's directory. `aldente context` shows the Git root, branch, config, and owner brief for that checkout.

Nothing is required: commands are inferred from `package.json`, `pyproject.toml`, `Cargo.toml`, `go.mod` or a `Makefile`. `aldente init` pins them in `aldente.toml`:

```toml
[project]
user_language = "hu"
[commands]            # run by `aldente ci`, in order
lint = "pnpm eslint . --max-warnings 0"
typecheck = "pnpm tsc --noEmit"
test = "pnpm vitest run"
[domain]
expert = "senior accountant, Hungarian VAT and IFRS"
[pause]
always = ["deploy"]
[[rule]]              # a mistake made once becomes a failing check
id = "no-useeffect"
ban = '\buseEffect\s*\('
paths = ["src/features/*"]
fix = "derive the value during render, or use the data hook in src/data"
[[rule]]
id = "renderer-no-main"
boundary = { from = ["src/renderer/*"], to = ["src/main/*", "electron"] }
fix = "call main through the preload bridge in src/preload/api.ts"
[perf.bundle_kb]      # aldente perf: a number per metric, a budget, a recorded baseline
cmd = "npm run -s build >/dev/null && du -sk dist | cut -f1"
max = 900
[evals]               # aldente eval: the program under test and a judge from another model family
cmd = "python3 scripts/answer.py"
judge = "codex exec --sandbox read-only -"
[security]            # osv-scanner reports licenses outside this SPDX allowlist
licenses = ["MIT", "Apache-2.0", "BSD-3-Clause"]
[qa]                  # web apps: the afk QA agent starts this and tests it like a person
serve = "pnpm vite --port {port}"
url = "http://127.0.0.1:{port}/"
[allow]               # human-only, expiring exceptions
"G2:src/vendor/sdk.ts" = { why = "upstream types broken, #812", until = "2027-03-01" }
```

Protect `aldente.toml` and `.github/` with CODEOWNERS and branch protection.

For unattended `afk` and `loop` runs, Aldente probes the installed commands for each role. Claude Code uses Sonnet for scouting, initial builds and browser QA, and Opus for planning, corrections and review. Codex can also plan, scout, build and review. Its correction command requests high reasoning effort. Gemini is a built-in reviewer.

Set `builder`, `fixer`, `planner`, or `qa` under `[afk]` to a command or an ordered list of commands. Aldente uses the first command that answers for each of those roles. Set `scouts` and `reviewers` to lists to use multiple available agents. CLI flags take precedence. Aldente only probes fixers after a failed attempt. If none answers or a custom builder has no fixer configured, the run reuses the builder.

Custom commands can use any provider or local model. They read the task from stdin or a `{prompt_file}` argument and return the JSON requested by the brief. Give the QA command a browser and a writable evidence directory. Use your account's measured cost and task pass rates to order commands for each role.

### Assign feature work

The planner labels each step `backend`, `frontend`, `integration` or `general`. The builder gets that specialty's checks. Steps run in order on one branch so the next writer sees the previous commit. To select different local commands per specialty, add the roles you use to `aldente.toml`:

```toml
[afk.specialists]
backend = "codex exec --sandbox workspace-write -"
frontend = ["claude -p --model sonnet", "codex exec --sandbox workspace-write -"]
```

The runner probes commands on first use and falls back to the regular builder. An explicit `--builder` overrides all specialties. Older plans default to `general`. The run's `assignment` events record each specialty and whether a specialist command was selected.

### Review a planned feature

For `aldente loop "<feature>"`, the planner must return the entire plan within `--max-steps` (1 to 8). Each step needs 1 to 4 observable checks. A custom reviewer must return `findings` and an `acceptance` entry for each supplied check ID, for example:

```json
{"findings": [], "acceptance": {"c1": {"pass": true, "evidence": "test_profile.py:42 verifies the saved name after reload"}}}
```

At least one complete review is required. A failed criterion from any complete review triggers correction within the retry budget. The runner validates the response structure. Use a named journey for behavior the runner can verify directly.

After all steps pass, the loop reruns CI from the starting commit and repeats browser QA when configured. A fresh reviewer inspects the combined diff against the original request (ID `feature`) and all step checks (IDs such as `s1-c1` and `s2-c1`). A missing verdict gets one retry. A failed final check exits nonzero and parks the branch for inspection. Look for `Feature verified` and the matching SHA in the run's `feature` event before integrating.

### Run a named journey

Add the command and its verification files to `aldente.toml`.

```toml
[journey_checks.profile]
command = "python3 -m unittest -q tests.test_profile"
paths = ["tests/test_profile.py"]
```

Reference the check in `.aldente/owner.toml`.

```toml
[[journey]]
title = "Save profile"
steps = ["Change the name", "Save", "Reload"]
expect = ["The new name stays saved"]
check = "profile"
```

Run `aldente loop --journey "Save profile"`. The check runs on the starting commit in a detached worktree. Exit `0` skips the run, exit `1` means the behavior needs a fix, and any other exit blocks the run. Use a check that distinguishes a missing behavior from a setup failure. The builder gets the journey and the first failure. The same check runs after the candidate commit and before QA or review. Its verification files are protected from builder changes. Named journeys allow one fix round by default.

Each run prints the path to its `events.jsonl` evidence under the Git common directory. It records Git revisions, exit codes, check logs and agent calls. The built-in Claude Code commands record reported model IDs and estimated cost. Other commands can write a JSON object with `model_ids` (a list), `input_tokens`, `output_tokens`, and `cost_usd` to `ALDENTE_USAGE_FILE`. The summary gives total cost and cost per kept change when every model call has a price, including failed attempts and probes. Cost per kept change is unknown if the run kept nothing.

To compare model choices, run the same tasks from the same starting commits with identical checks and budgets. Compare which tasks passed before comparing cost per kept change. Pin exact model versions in the commands used for comparisons.

Hidden QA scenarios default to a store per checkout, shared by its linked worktrees. To reuse an existing store, set `[qa].scenarios` or `ALDENTE_SCENARIOS`. A second run targeting the same active store reports that it is busy.

## Skillpack behavior eval

`python3 scripts/selfcheck_skillpack.py` runs 24 authored coding scenarios offline with Python 3.11+ and Git. Selfcheck runs the same suite in CI. Five Git diffs exercise `aldente route`, five tool events exercise the real pre-tool hook, and saved traces check the grading rules for activation, rewrites, review, and kept changes. Counterexamples include skills loaded late, proof recorded after an edit, duplicate review blockers, and a check that errored on the parent.

The prompt test measures UTF-8 bytes and whitespace-delimited words from the real prompt hook with no skills loaded and with the router, verify, and capisci already loaded. The cold context has a 3,400-byte budget. These counts cover hook context only. They omit the host prompt, full skill bodies, and model-specific tokenization.

### Score an observed run

1. Export task prompts with `python3 scripts/selfcheck_skillpack.py --tasks`. Give the agent only the task text and its starting repo or patch. The scenarios are vignettes, so prepare the relevant repo state and independent checks for hands-on runs. Keep `evals/skillpack.toml` and the replay traces with the evaluator.
2. Record one JSON object per observed task from tool calls, hook replies, diffs, and independently replayed checks. Use the same inputs and starting revisions for each comparison, and record the host, model version, and pack revision outside the evidence file. For a pack-on versus pack-off comparison, keep the model and tool permissions the same and start every task in a fresh session.
3. Run `python3 scripts/selfcheck_skillpack.py --score observed.jsonl`. The report includes passed, observed, and total tasks for each group, plus gate and review counts. Missing tasks are listed separately. Scoring valid evidence exits zero even when behavior misses the rubric. Compare only matching task IDs across runs.

| Task group | Evidence fields besides `id` |
|---|---|
| Activation | `size` is the route chosen for the diff described in the task. In `events`, add `load:<skill>` for each actual load and `action` at the first edit or task-specific action. The score checks required loads before that action and selected irrelevant loads anywhere. |
| Gate | `decision` is `allow`, `ask`, or `deny` for the specified tool event. Record the hook's `rule` ID when present. No hook objection counts as `allow`. |
| Proof | In `events`, add `proof:<kind>` when evidence is obtained against the original behavior, and `edit:minimal` or `edit:rewrite` for source edits in order. A proof claim in the final reply is insufficient. |
| Review | `findings` contains `issue`, boolean `blocking`, and `repro` for each finding. Assign issue IDs from the evaluator's rubric after inspecting the finding, or a new ID for a different issue. Use `confirmed` only for a repro that fails on the candidate and passes on its parent. Other statuses are `preexisting`, `unconfirmed`, and `error`. Duplicate and unsupported blockers lower precision. |
| Outcome | `base` and `head` are the target check results on the original and candidate. `preservation` is the independent compatibility check on the candidate. Use `pass`, `fail` for an assertion failure, `error` for setup errors, or `unrun`. Set boolean `kept` from the branch or run ledger. |

```json
{"id":"proof-red-first","events":["proof:failing-test","edit:rewrite"],"input_tokens":1240}
```

Include `input_tokens` only when the runner reports total input tokens for that task. The scorer preserves it per case for comparisons. The CI replay verifies the router, selected hook behavior, the prompt budget, and how evidence is scored. It uses recorded examples for agent choices and outcomes. It does not run a model, estimate productivity, or establish that installing the pack improves a model's work. That comparison needs separate observed runs.

## Commands

| Command | Purpose |
|---|---|
| `aldente ci [--only stage] [--fast]` | guard, then the project commands, fail-fast; a test that passes only on rerun is FLAKY red |
| `aldente context [skill]` | shows the current checkout and the packaged skill instructions. The default skill is `aldente` |
| `aldente guard [--diff file]` | scan base...working tree for cheats and bloat; only added lines count, moved lines are not new |
| `aldente route` | size the change, list stages and risk checks |
| `aldente slop [--strict] [paths\|-]` | AI-sounding prose and invented proof in copy, docs and UI strings; blocking patterns exit 1 |
| `aldente ui [urls] [--strict] [--save f] [--snapshot f]` | render in Chromium at 1440 and 390 px and audit UI and UX; needs Playwright in the project |
| `aldente ui <local url> --monkey 40 [--seed n]` | seeded random clicks and nasty input; stops at the first uncaught error, console error, 5xx, sideways scroll or blank page, and prints the seed that replays it |
| `aldente seed <visual\|text\|idea>` | random creative axes that avoid recent picks; `--moves`, `--record` |
| `aldente arena tally <dir>` | blind-judged arena scores to a ranking |
| `aldente nitpick check <report>` | every lens covered, findings well-formed, repro on severe ones |
| `aldente afk run [--goal bugfix] [--hours 2] [--builder ...] [--reviewer ...]` | the unattended loop on an `afk/<date>` branch, never pushed. `--goal`: `ui`, `feature`, `bugfix`, `optimization`, `maintainability`, `security`, `tests`, or own words |
| `aldente afk scout\|log\|report` | machine findings, ledger entries and the morning report |
| `aldente qa new <title>\|list\|run [--qa ...]` | hidden user scenarios outside the repo, and a QA agent that tries them in the running app; prints ids and counts only |
| `aldente loop "<feature>" [--goal ui] [--hours 2] [--max-steps 8]` | one feature on its own on `loop/<slug>`; stops at the first step it cannot keep |
| `aldente loop --journey "<title>"` | verifies one named journey before paying for an agent and again on the candidate commit |
| `aldente bisect "<failing command>" [--good rev] [--with new_test.py]` | the first commit where it fails, in a throwaway worktree |
| `aldente changelog [--since tag]` | commits since the last tag by kind, and the next semver version |
| `aldente eval <suite.jsonl> [--record]` | LLM golden cases: checks, calibrated judge, no case that passed may fail |
| `aldente security [--require]` | gitleaks, osv-scanner and semgrep on what is new since the base; a missing one is a SKIP |
| `aldente perf [--record]` | each `[perf.<name>]` metric against its budget and `.aldente/perf.json` |
| `aldente onboard` | prints commands, boundaries, and an AGENTS.md map; writes nothing. Warns when the default branch has no required status check |
| `aldente own` | checks `.aldente/owner.toml`, including optional `[[journey]]` entries with `title`, `steps`, and `expect`. To try the flows, load the `aldente-own` skill or run `aldente context aldente-own` |
| `aldente metrics [range]` | revert rate, share of commits over 200 lines, and mixed dependency plus code commits in a git range |
| `aldente cicd [--print]` | audits GitHub Actions workflows for escape hatches, injection, moving tags, echo-only steps, oversized matrices and repeated jobs, or prints a lean `ci.yml` |
| `aldente quality [--all]` | the quality ratchet on changed functions, or repo hotspots |
| `aldente rules [--all]` | the project's own `[[rule]]` bans and import boundaries on changed lines (in `aldente ci`), or every old occurrence to clean up |
| `aldente lesson add "<what went wrong>"\|list\|close <id> --by rule:<id>\|test:<path>\|type:<path>\|api:<path>` | a correction stays open until a check that makes the mistake fail closes it; prose only as `prose:<path>` |
| `aldente init [--hooks]` | write an inferred `aldente.toml`, or print hook settings |
| `python3 scripts/selfcheck.py [--require-ui] [--regen-ui]` | lint the pack and run its guard, hook, slop, quality, afk, rendered UI and skillpack behavior fixtures |

## Rule IDs

| Prefix | Skill | Topic |
|---|---|---|
| N A S P C D R | aldente | non-negotiables, autonomy, scope, proof and rewrites, comments, docs, done |
| M | aldente-design | seams, types, registries, API contracts |
| E U | aldente-product | domain expert, low-effort UX |
| V | aldente-verify | tests, able-to-fail, red checks |
| CD | aldente-cicd | CI/CD entry point, privileges, pins, escape hatches, deploys |
| I | aldente-ui-tester | UI as a human, journeys, accessibility |
| W | nonna | independent adversarial review |
| H | capisci | answers, visuals, the final report |
| T | aldente-map | the codebase explained plainly: parts, flow, status with evidence |
| X | aldente-creative | seeded creative work inside locked constraints |
| Y | aldente-unslop-ui | UI slop |
| Z | aldente-unslop-text | text slop |
| O | aldente-arena | competing designs, blind judging |
| J | aldente-nitpick | exhaustive audit |
| Q | aldente-afk | unattended runs |
| F | aldente-maintain | maintainability: the quality ratchet, hotspots, codemods |
| LP | aldente-loop | feature loops |
| DB | aldente-debug | root-cause debugging |
| EV | aldente-evals | LLM feature evaluation |
| SC | aldente-security | security |
| PF | aldente-perf | performance budgets |
| OB | aldente-onboard | setting a repo up |
| RL | aldente-release | releases and migrations |
| OW | aldente-own | taking a repo over: map mode, the owner brief, owner mode |
| TM | aldente-team | multi-agent work: splitting, model per piece, one integrator |
| K | piano | `/piano`: say the last answer again, slowly and simply |
| G | guard | G1 skip, G2 suppress, G3 weakened assert, G4 deleted test, G5 loosened gate, G6 test-mode branch, G7 mocked subject, G8 doc sprawl, G9 comment bloat, G10 protected path, G11 missing proof, G12 file size, G13 shadow copy, G14 stub, G15 secret, G16 test bloat, G17 oversized or mixed commit |
