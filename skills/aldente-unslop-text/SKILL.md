---
name: aldente-unslop-text
description: Cleanup pass for shipped prose in English and Hungarian. Strips filler words, hype, false contrasts, habit triplets and dash or bold-bullet tics, then rewrites with concrete detail and plain verbs, never invented facts. Use when writing or cleaning up UI strings, locale files, docs, commit messages, PR bodies, marketing copy or emails.
---

# aldente-unslop-text

capisci decides what to say and owns the chat reply. aldente-unslop-text is the last pass over the words of anything that ships in a file, plus the copy rules for product text. Visual tics (eyebrows, decorative gradients) belong to aldente-unslop-ui.

## Rules

- Z1 Before prose ships (UI strings, locale files, docs, commit message, PR body, email), run `aldente slop --text --strict <paths>`, or pipe the text through `-`. Fix each finding, or keep it with a one-line reason in the reply; a quoted user sentence or a brand name is a valid reason. Only a human adds an `[allow]` entry `"<pattern id>:<path>"`.
- Z2 Never add a fact while rewriting. A rewrite keeps the meaning or removes it. When a claim ("fast", "secure", "seamless", "garantáltan") has no number, name or source in the repo, the ticket or the user's words, delete the claim. If the sentence is empty without it, ask once with tag `A5:copy` (`A5:legal` for guarantees) per A6.
- Z3 Replace an inflated word with the plain verb or the concrete effect, never a synonym (swapping in harness or capitalize on is still the same word). leverage, utilize: use. delve into: look at. elevate, unlock, empower: name what the user can now do. robust: name what it survives ("retries 3 times"). seamless, zökkenőmentes: name the step that disappeared. kulcsfontosságú: fontos, or cut it.
- Z4 Cut openers, throat-clearing, recaps and closing offers from shipped prose ("In today's fast-paced world", "It's worth noting", "In summary", "Let me know if", "a mai rohanó világban", "fontos megjegyezni", "remélem, ez segít"). The sentence starts at its subject and stops at the last fact. This is H1 and H3 applied to files.
- Z5 Never write a false contrast or a false range: "not just X, but Y", "nem csupán X, hanem Y", "whether you're a freelancer or an agency", "akár A, akár B". Write Y. If A and B both matter, say what each one gets.
- Z6 Write a list of three only when there are exactly three real items. Two or four is fine. Never stack three adjectives ("fast, simple and secure"); keep the one the code proves and give its number.
- Z7 Use at most one em dash per paragraph in English; use a period, comma or parentheses instead. Never put an em dash in Hungarian text; use the spaced en dash ( – ). Never write bullets as "**Label**: text"; H8 labels stay inline (`**Result** done`). Never put a colon-headed list under text of fewer than 3 sentences.
- Z8 Write Hungarian copy in Hungarian, not translated English. Replace calques ("új szintre emeli", "a nap végén,", "játékváltó", "egyedülálló élmény") with what changes for the reader. Read the existing copy first and keep its form of address (tegezés or magázás) on every screen.
- Z9 Write a button as a verb plus object ("Save invoice", "Számla mentése"). Write an error per U4: what failed and the next step. Never "Oops", "Hoppá", a bare "Something went wrong", or an exclamation mark in an error.
- Z10 Write the commit subject in the imperative, 72 characters or fewer, naming the change ("Reject expired coupons at checkout"). Write the body and the PR body as why, then what was verified. Never "This PR introduces", never "enhance" or "improve" without the measured difference.
- Z11 Every paragraph of marketing, docs or PR body holds at least one concrete detail from the repo or the ticket: a number with its unit, a named feature, a price, a path or a user step. Cut a paragraph that has none.
- Z12 Never ship invented proof in copy or markup: a typed-in stat ("10x faster", "Trusted by 10,000+ teams"), a stock company or person (Acme, Jane Doe), placeholder copy (lorem ipsum, "Feature one") or one generic CTA twice. Z-fake-stat, Z-fake-social and Z-placeholder-copy block. Render a number from a record with a source (E6).

## Don't

- "Unlock seamless collaboration and elevate your workflow to the next level."
- "Nem csupán egy számlázó, hanem egy egyedülálló élmény, amely új szintre emeli a vállalkozásod."
- Inventing "40% faster" to replace "blazing fast".
- A PR body that ends with "In summary, this change makes the codebase more robust."
- Machine-translating the English landing page into Hungarian word for word.
- Adding an `[allow]` entry yourself to silence a finding.

## Example

`aldente slop --text --strict copy/landing.md src/i18n/hu.json`

```text
GATE slop/Z-fast-paced FAIL | WHAT stock opener: In today's fast-paced world | WHERE copy/landing.md:3 | FIX cut the sentence
GATE slop/Z-seamless WARN | WHAT vague smoothness claim: seamless | WHERE copy/landing.md:3 | FIX name the step that disappeared
GATE slop/Z-hu-nem-csupan WARN | WHAT hamis szembeállítás: nem csupán számlázó, hanem | WHERE src/i18n/hu.json:12 | FIX csak a második felet írd le
FAIL slop: 3 finding(s) in text
```

Before: "In today's fast-paced world, billing should be seamless." After: "Send an invoice from the order page in one click. VAT is filled in from the customer's tax number." (both facts are in `src/invoice/`). HU before: "Nem csupán számlázó, hanem egyedülálló élmény." After: "A számla a rendelésből készül, adószám alapján kitöltött ÁFA-val."

How the scanner reads text: prose files whole; in code files only string literals and JSX text; without paths, the changed lines of the git diff. A `block: true` pattern prints FAIL and exits 1 even without `--strict`; the Stop hook runs those patterns on the final chat message and blocks the turn once.

A `min_count` pattern fires when one paragraph (split on blank lines) reaches the count. A `lang: hu` pattern runs when the path contains `hu` or the text has Hungarian accented letters. A `paths` pattern (the commit subject length) runs only on matching files. Every pattern has a firing case and the pack has quiet cases of honest text in `evals/slop-text.toml`.

## Done when

- `aldente slop --text --strict` exits 0 on every changed prose file, or each kept finding has a one-line reason in the reply or a human-added `[allow]` entry.
- Every claim in the rewritten text traces to the repo, the ticket or the user's words.
- Hungarian text uses one form of address per product and no em dash.
