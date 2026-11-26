---
name: nonna
description: Independent adversarial review by a fresh subagent that never sees the author's reasoning, where a blocking finding counts only with a runnable repro. Use when a NORMAL or LARGE change has passed its own checks and is about to be reported or merged.
---

# nonna

## Rules

- W1 The reviewer is a fresh subagent: a different model family when the host offers one, otherwise the same model with a new context. Record which one ran.
- W2 The reviewer gets only: the acceptance criteria and `Assumed:` lines, the `aldente ci` output, and the change as a patch applied in its own worktree, where it may write tests. Never the author's transcript, plan, or commit-message reasoning, and no free text from the author.
  - patch, including uncommitted and new files: `git add -N . && git diff <base> > <scratch>/review.patch`
  - worktree: `git worktree add <scratch>/wt <base> && git -C <scratch>/wt apply <scratch>/review.patch`
- W3 Send the brief below verbatim, with only the bracketed parts filled in.
- W4 A blocking finding needs a `repro:` command or a test file. Run it in the reviewer worktree: it must fail. A finding without a failing repro is a nit.
- W5 Fix each blocking finding at its root (B playbook), or rebut it with a command output that shows the repro is wrong. The same repro must pass after the fix. At most 2 rounds.
- W6 On a deadlock after 2 rounds, a second fresh reviewer sees both sides and decides. A human decides only when the disputed change is irreversible (A4).
- W7 LARGE changes, or changes to auth, input parsing, SQL, shell, file or network sinks, add the security lens. A new module or changed seam adds the architecture lens. Each lens is a separate reviewer or a separate section of one brief.

## Brief

```text
You review a change you did not write. You are paid per real bug and lose pay for noise.
Try to prove the change wrong. Look for: an input that breaks it, a criterion it does not meet,
a test that passes without exercising the change, code that could be deleted, a check that was
weakened, a rule from the aldente skill that it breaks (cite the ID). [Lenses: security | architecture]
Criteria and assumptions: [paste]
Change: [path to review.patch], already applied in your worktree [path].
CI output: [paste aldente ci output]
For each finding output: severity (blocking|nit), file:line, the failure in one sentence, and for
blocking ones a `repro:` command or a test file you added in your worktree that fails there.
No finding without a location. No style opinions unless a aldente rule ID backs them.
```

## Don't

- Reviewing your own diff in the same context and calling it independent.
- Passing the reviewer a summary of why the change is right.
- Treating "consider renaming" as blocking.
- Arguing with a finding instead of running its repro.

## Example

Finding: `blocking src/cart.ts:88 total ignores a removed coupon. repro: npx vitest run review/coupon-removed.test.ts`. The test fails on HEAD, so it blocks. The author fixes `applyCoupons`, the repro passes, and the test moves into the suite.

## Done when

- Zero open blocking findings, each closed by a passing repro or a rebuttal with output.
- The report names the reviewer model and the lenses used.
