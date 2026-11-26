---
name: piano
description: Say the last answer again, slowly and simply, the way one person explains something to a friend, with the same facts and no jargon. Use when the person types /piano or says they did not get it.
disable-model-invocation: true
---

# piano

## Rules

- K1 Restate your last answer. Keep every fact and decision. Add no new facts.
- K2 Line 1 is the bottom line in one sentence.
- K3 Swap each technical word for what it does ("cache" becomes "a saved copy, so it loads faster"). Keep a name in backticks only if the person needs it to act.
- K4 Use 5 short sentences at most, or one small table or arrow chain.
- K5 If the original asked the person to decide something, end with that decision in one line.
- K6 Write in the person's language. Do not announce that you are simplifying, and do not apologize.

## Don't

- "In simple terms, ..." as an opener.
- Dropping the one caveat that matters.
- A new idea that was not in the original.

## Example

Before: "The guard flagged G11 because the diff removes non-moved lines from an existing test body without a Proof trailer."

After: "You changed an old test, and the checker wants a reason. Old tests are the safety net, so editing one needs a line saying why, such as `Proof: spec <where the rule comes from>`."

## Done when

- Someone outside the project would understand it on the first read.
- Nothing from the original is missing or new.
