---
name: aldente-onboard
description: First run of the pack on an existing repo. aldente onboard reads the code and proposes commands, import boundaries, and a one-page AGENTS.md map, then warns when the default branch has no required status check. Use when aldente is new to a repository, a repo has no aldente.toml yet, or the person asks to set the pack up.
---

# aldente-onboard

`aldente onboard` changes nothing. It prints the commands it would put in `aldente.toml`, whether runtime and package-manager versions are pinned, every pair of modules where one already imports the other and never the reverse (as `[[rule]]` boundary tables), whether this is a web app, and the repo's quality hotspots.

It also prints a repo map of at most 100 lines. The first line is `aldente ci`, then those boundaries, the protected paths, and the pause list. The last line says skills stay global and the skill gate loads them. The person may commit that map as `AGENTS.md`. The command does not write the file and does not copy skills into the repo.

When `gh` is on PATH it warns if the default branch has no branch protection or required status check. Otherwise it prints a skip note. The person pastes what they accept. aldente.toml stays human-only.

## Rules

- OB1 Run `aldente onboard` before any other work in a repo without `aldente.toml`, and show its output in the reply with one recommendation per section.
- OB2 Pin the commands with `aldente init` and get `aldente ci` green on the untouched base before the first change. A red base is reported under "Needs you", never fixed in passing.
- OB3 Propose boundaries, never impose them: each proposed `[[rule]]` names the direction the code already keeps. The person keeps the ones that match how they think about the code.
- OB4 For a web app, set `[qa]` and `[ui]` with a `{port}` placeholder, run `aldente ui` once, and write 3 to 5 hidden scenarios for the money and data paths (`aldente qa new`) with the person.
- OB5 Record the first baselines only after reading them: `aldente perf --record`, `aldente eval --record` for LLM features.
- OB6 Install the hooks (`aldente init --hooks`) so the skill gate and the guard run in every session.
- OB7 Legacy debt stays put: quality hotspots and old rule occurrences are listed for later (aldente-maintain, the afk loop), never fixed during setup.
- OB8 Finish with a watched first unattended run: `aldente afk run --hours 0.5`, read the report with the person, then hand over.
- OB9 Show the repo map in the reply and leave `AGENTS.md` unwritten. Skills stay installed globally. The skill gate loads them. Do not copy skills into the repo.
- OB10 When `gh` is on PATH, warn if the default branch has no required status check, from classic branch protection or a ruleset. When it is not, print the skip note and continue.
- OB11 A reproducible repo names its runtime and package-manager versions in one version-manager file and uses the same versions locally and in CI. If `aldente onboard` warns that none exists, propose the ecosystem's smallest pin file; never infer a version silently.

## Don't

- Writing aldente.toml with every proposed rule without asking.
- Fixing the red base test "while setting up".
- Recording a perf baseline before looking at the numbers.
- Writing the repo map to `AGENTS.md`, or copying skills into the repo.

## Example

```text
$ aldente onboard
commands: lint "pnpm eslint . --max-warnings 0", typecheck "pnpm tsc --noEmit", test "pnpm vitest run"
boundaries the code already keeps (paste the ones you agree with):
[[rule]]
id = "src-core-not-src-ui"
boundary = { from = ["src/core/*"], to = ["src/ui/*"] }
fix = "src/core does not import src/ui today; pass data in instead"
web app: yes (react); routes for scenarios: /invoices, /invoices/:id, /settings
hotspots: 3 functions over the quality limits (aldente quality --all)
repo map (copy into AGENTS.md if you want it; this command does not write the file):
aldente ci
boundaries:
[[rule]]
id = "src-core-not-src-ui"
boundary = { from = ["src/core/*"], to = ["src/ui/*"] }
fix = "src/core does not import src/ui today (src/ui imports it 4x); pass data in instead"
protected: aldente.toml, .github/workflows/*
pause: deploy
Skills stay global. The skill gate loads them. Do not copy skills into this repo.
branch protection: skipped (gh not on PATH)
```

## Done when

- `aldente.toml` holds the commands and the rules the person accepted, and `aldente ci` is green on the base.
- Hooks are installed, the web app has scenarios and a first `aldente qa run`, and baselines are recorded.
- The first unattended run's report was read with the person.
