---
name: aldente-map
description: Give a person the plainest possible picture of a codebase, meaning what it is for, which part does what, how a user action flows through it, and what works or is broken right now, all with evidence. Use when someone asks what a project or folder does, how it is built, where something lives, what state it is in, or what changed lately.
---

# aldente-map

## Rules

- T1 Read before you describe. Open the manifest, the entry points (main, server, routes, CLI commands, screens), the top-level tree, the CI config, the last 20 commits and the TODOs. Open the main file of each part you name. A part named from its folder name alone is a guess.
- T2 Check the status before you state it. Run the cheapest real checks (`aldente ci --fast`, the test command, a build) when they finish within about 2 minutes. Otherwise mark the status Unknown and say which command would settle it.
- T3 Answer in this fixed order, so a reader always knows where to look: one sentence on what the product does and for whom; a map; the parts table; the status; where to start reading.
- T4 The map is a flowchart of 12 nodes or fewer that follows one real user action end to end ("user taps Pay" to "receipt email sent"), with each node naming its file. Where diagrams do not render, use an arrow chain.
- T5 The parts table has the columns Part, What it does, Where and Status. "What it does" says what the part does for the user in 12 words or fewer ("sends the reminder emails"), with the technical name in backticks after it.
- T6 Status uses four words only: Works, Half-done, Broken, Unknown. Each one carries its evidence: a passing or failing test, a command output, a TODO or stub with its `file:line`, or the date of the last commit. No evidence means Unknown.
- T7 Numbers always come with a comparison: "312 tests, 4 failing, all in billing", "last change 3 weeks ago, the rest changed this week".
- T8 "Start here" names at most 3 files, in reading order, each with one line on why.
- T9 The first answer fits on one screen. When the person asks about one part, answer in the same shape for that part.
- T10 "What changed?" means git history since the date they name, or the last 2 weeks by default, grouped by part, one plain line per change, with risky changes (migrations, auth, dependencies) listed first.
- T11 A big repo or monorepo gets its top level first: what each package is for. The person picks where to go deeper.
- T12 Answer in chat, in the person's language (H2). Write no file unless they ask for one (D1).

## Don't

- A tour of the folder tree ("`src/` contains the source code").
- "Works" next to a part nobody ran.
- A 40-node architecture diagram.
- Framework jargon in the "What it does" column ("handles SSR hydration").

## Example

A recipe-sharing app. People post recipes, others save and rate them.

```mermaid
flowchart LR
  A[app/recipe/new.tsx: form] --> B[api/recipes.ts: save]
  B --> C[(db: recipes)]
  B --> D[jobs/thumbnail.ts: photo resize]
```

| Part | What it does | Where | Status |
|---|---|---|---|
| Recipe form | lets a cook post a recipe with photos | `app/recipe/new.tsx` | Works: `recipe.spec.ts` passes |
| Saving | stores the recipe and checks it | `api/recipes.ts` | Works: 41 tests pass |
| Photo resize | makes small preview images | `jobs/thumbnail.ts` | Broken: `thumbnail.test.ts` fails on HEIC files |
| Ratings | stars from other cooks | `api/ratings.ts` | Half-done: `TODO(#88)` at line 30, no tests |

Start here: `api/recipes.ts` (the core), then `app/recipe/new.tsx`, then `jobs/thumbnail.ts` (the broken part).

## Done when

- Someone who does not code could answer three questions from your reply: what it does, which part handles X, what is broken.
- Every status has evidence or says Unknown.
