---
name: aldente-codemod
description: Large mechanical changes across many files, done by a codemod tool (ast-grep, jscodeshift, libcst, comby) in small verified batches instead of hand edits. Use when the same edit is needed in 5 or more places, after a new rule lists old occurrences, or for an API rename or migration across the codebase.
---

# aldente-codemod

A codemod is a program that edits code by its syntax tree, so every site gets the same change. `aldente rules --all` and `aldente quality --all` give the work list; each batch is one commit that passes `aldente ci` on its own.

## Rules

- CM1 Use a codemod when the same edit lands in 5 or more places. Fewer: edit by hand.
- CM2 Pick the tool by language and shape: `ast-grep` (`npx @ast-grep/cli run -p '<pattern>' -r '<rewrite>' -l ts`) for most patterns in most languages; jscodeshift for TypeScript or JavaScript that needs scope or type information; libcst for Python; `gofmt -r` or `gopls rename` for Go; comby for templates across languages. Never regex over code except for plain text such as strings or comments.
- CM3 Dry run first and count: list every match with `file:line` before rewriting, and read 5 of them. A pattern that also matches code you must not touch gets narrowed before it runs.
- CM4 One codemod commit changes nothing else: no fixes, no renames by hand, no formatting beyond what the tool does (R2). The command goes in the commit message so anyone can rerun it.
- CM5 Batch by directory or module, 200 changed lines or fewer per commit, each passing `aldente ci`. A batch that turns a test red is reverted whole and the pattern fixed, never patched by hand inside the batch.
- CM6 Sites the codemod cannot handle (dynamic calls, generated code, strings) get listed with `file:line` and fixed by hand in a separate commit, or left with a one-line reason.
- CM7 After the last batch, add the `[[rule]]` that bans the old form (a human edits aldente.toml), then check `aldente rules --all` shows 0 occurrences.
- CM8 Long clean-ups go to the afk loop: one batch per candidate, so each one is reviewed and revertable on its own.

## Don't

- Hand-editing 40 call sites.
- `sed -i 's/getUser(/fetchUser(/g' $(git ls-files)` over code.
- A codemod commit that also "fixes a few things on the way".
- One 3,000-line commit that cannot be reverted in part.

## Example

```text
$ aldente rules --all
  no-moment  src/billing/dates.ts:3  banned pattern: import moment from "moment"
  ... 
no-moment: 41 existing occurrence(s) to clean up
$ npx @ast-grep/cli run -p 'moment($A).format("YYYY-MM-DD")' -r 'formatISODate($A)' -l ts src/billing   (dry run: 12 matches)
commit 1/4  refactor: billing dates use formatISODate     (codemod: ast-grep ... src/billing, 38 lines)
...
commit 4/4  refactor: last moment imports removed          (2 dynamic sites fixed by hand, listed in the body)
$ aldente rules --all   ->   no-moment: 0 existing occurrence(s)
```

## Done when

- Every site changed by the tool, each batch a separate green commit with its command in the message.
- The leftovers are fixed or listed with a reason.
- A rule keeps the old form from coming back, and `aldente rules --all` shows 0.
