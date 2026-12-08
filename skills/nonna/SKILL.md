---
name: nonna
description: Independent adversarial review by a fresh subagent that sees the diff and criteria. Blocking findings need a verified repro or a concrete analysis of a material security, privacy or architecture failure. Use when a NORMAL or LARGE change has passed its own checks and is about to be reported or merged.
---

# nonna

## Rules

- W1 The reviewer is a fresh subagent: a different model family when the host offers one, otherwise the same model with a new context. Record which one ran.
- W2 The reviewer gets only: the acceptance criteria and `Assumed:` lines, the `aldente ci` output, and the change as a patch applied in its own worktree, where it may write tests. Never the author's transcript, plan, or commit-message reasoning, and no free text from the author.
  - patch, including uncommitted and new files: `git add -N . && git diff <base> > <scratch>/review.patch`
  - worktree: `git worktree add <scratch>/wt <base> && git -C <scratch>/wt apply <scratch>/review.patch`
- W3 Send the brief below verbatim, with only the bracketed parts filled in.
- W4 A blocker needs a material consequence and verifiable evidence. Run a supplied repro in the review worktree and confirm the claimed failure. When a runnable repro is impractical for a security, privacy or architecture finding, verify an `analysis:` trace of the reachable path, violated invariant or contract, concrete impact and why a repro is impractical.
- W5 Fix each blocker at its root or rebut it with checked evidence. Rerun the repro after the fix, or check the new path or contract against the analysis. Prefer a regression check when feasible. Keep speculative risks and taste advice advisory.
- W6 After two rounds without resolution by default, send both sides to a second fresh reviewer. Time or round limits do not close a verified blocker. Required approvals still apply (A4).
- W7 LARGE changes, or changes to auth, input parsing, SQL, shell, file or network sinks, add the security lens. A new module or changed seam adds the architecture lens. Personal data changes add the privacy lens. Each lens gets its own reviewer or brief section.

## Brief

```text
You review a change you did not write. You are paid per real bug and lose pay for noise.
Try to prove the change wrong. Look for: an input that breaks it, a criterion it does not meet,
a test that passes without exercising the change, code that could be deleted, a check that was
weakened, a rule from the aldente skill that it breaks (cite the ID). [Lenses: security | architecture | privacy]
Criteria and assumptions: [paste]
Change: [path to review.patch], already applied in your worktree [path].
CI output: [paste aldente ci output]
For each finding give a severity (blocking|nit), file:line and a concrete consequence.
For a blocker supply a failing `repro:` command or test file. When impractical for security, privacy
or architecture, give `analysis:` with the reachable path, violated invariant or contract, impact
and why a repro is impractical. Mark evidence gaps as advisory. Omit preference-only comments.
```

## Don't

- Reviewing your own diff in the same context and calling it independent.
- Passing the reviewer a summary of why the change is right.
- Treating "consider renaming" as blocking.
- Claiming a risk without checking whether the affected caller or dependency is reachable.

## Example

Finding: `blocking src/cart.ts:88 total ignores a removed coupon. repro: npx vitest run review/coupon-removed.test.ts`. The test fails on HEAD, so it blocks. The author fixes `applyCoupons`, the repro passes, and the test moves into the suite.

Privacy analysis: `src/export.ts:38` passes full customer records to analytics and `src/analytics.ts:21` serializes every field. This violates the documented export allowlist and sends email addresses to the analytics provider. The provider is unavailable in the review worktree. Verify the call and serializer, then check the fix passes only allowlisted fields.

## Done when

- Zero open blockers. Each is closed by a passing repro, verified evidence that the fix restores the invariant, or an evidence-backed rebuttal.
- The report names the reviewer model and the lenses used.
