---
name: aldente-creative
description: Explore distinct names, concepts, visual directions, layouts, copy or game mechanics with a random seed, then judge the options against the brief, design system and audience. Use when a creative choice is left open, or the user calls a result generic, safe or seen before.
---

# aldente-creative

`aldente seed <visual|text|idea>` prints one `axis: value` line per axis from `data/seed-axes.json`, then one reminder line. `visual`: verb, material, scale, tempo, grain, viewer. `text`: speaker, form, constraint, tempo, domain, stance. `idea`: verb, constraint, domain, scale, twist, viewer.
It picks with `random.SystemRandom`, never repeats a value used in the last `len(options) // 2` rolls of the same kind and axis, and logs to `$XDG_CACHE_HOME/aldente/seeds.jsonl` (default `~/.cache/aldente`). Flags: `--keep axis=value` (repeatable), `--only <axis>`, `--no-log`.
`aldente seed --moves` prints the last 15 recorded moves. `aldente seed --record "<move>"` adds one.

## Rules

- X1 Name the conventional option as a baseline. It can win on the same criteria as the other options (X8).
- X2 Before seeding, list the applicable locks. Cite paths for design tokens, component, brand and voice guides or `aldente.toml`. Record requirements fixed in the conversation. Read the sources and keep the locks in force.
- X3 Use `aldente seed <visual|text|idea>` to explore directions. Pass locks that match seed axes as `--keep axis=value`. A roll supplies prompts. The brief, constraints and evaluation determine the choice.
- X4 Adapt useful seed values to existing tokens, components or voice rules. Drop a value that clashes with the brief or adds nothing. Record what influenced the options and why a conflicting value was dropped.
- X5 If a roll gives little to work with, default to one reroll of an unhelpful axis (`aldente seed <kind> --only <axis>`) and keep the locked values. Move on once there are enough distinct options to compare.
- X6 Develop distinct options, typically three including the baseline. Vary the structure, mechanism, reference domain or who acts. Cosmetic variants count as one.
- X7 Run `aldente ui <url>` for an implemented screen and `aldente slop -` on copy. Fix hard failures and assess advisory findings against the project (Y2, Z1).
- X8 Explicitly compare each option against the same brief-derived criteria: audience or task fit, locked constraints and a relevant tradeoff. Give a concrete reason for choosing or rejecting each. Implement the winner when reversible (A3), and handle costly preferences per A5 and A6.
- X9 Before showing, run `aldente seed --moves` and compare the recommended main move with the recorded ones. Same move as a recent one: switch to a different kind of move, or keep it with one sentence on why this case needs it. After showing, run `aldente seed --record "<kind>: <main move in plain words>"`, naming the move, never the project or the user's content.
- X10 Ground the comparison in at least one explicit project fact per option. Keep a constraint-breaking option out of the recommendation and name the disqualifying constraint if it matters to the comparison.
- X11 If the user asks for the plain, standard or expected version, or every axis is locked, skip the seed and say so in one line. Never apply this skill to identifiers, bug fixes, error messages (U4) or text whose form a standing rule fixes.
- X12 Keep the length, format and language the user set (H2); four lines asked means four lines, and no fact is invented to look concrete. Options reshape what was asked; they never add a feature, screen, setting or input the request did not name (S2, U1). An extra idea is one line in the reply.

## Don't

- A pink-to-violet gradient hero because the seed said "urgent".
- A new hex value, font or `<FancyCard>` the design system does not define.
- Three options that are one layout in three accent colors.
- "Bold and modern" as the reason for the pick.
- Rolling five times until the seed says what you already wanted.
- The same "ticket stub" move for the third project in a row, unrecorded.
- Ending with "which one do you like best?" instead of building one.
- A settings panel or onboarding tour as option B when the brief asked for a home screen.

## Example

Brief: home screen for a bike-share app. `brief.md:4` says 60 percent of unlocks happen on the street, one-handed.

Built A: the nearest bike's code fills the screen with Unlock under the thumb.
`Locked: src/tokens.css (4 accents, type scales compact and display), src/ui/ (Button, Card, Banner), docs/voice.md (no exclamation marks).`

```text
$ aldente seed visual
verb: interrupts
material: carbon paper
scale: two sizes only, 1:8
tempo: urgent
grain: coarse
viewer: a cyclist at a red light
Use the seed to explore. Keep locked constraints and compare the options against the brief.
```

| Seed value | Carried by |
|---|---|
| tempo urgent | `--accent-alert` on the single Unlock action, nothing else |
| scale 1:8 | one `display` line, everything else `compact` |
| grain coarse | `--space-8` gutters, Card `flat` variant |
| viewer at a red light | Unlock inside the bottom 30 percent, reachable with a thumb |
| material carbon paper | dropped: no texture token exists |

Compared one-handed effort and dock visibility. All three fit the token and component set.

- A puts Unlock one tap away, matching the one-handed trips in `brief.md:4`. Nearby alternatives sit one level down.
- B shows more docks on the map but the Banner's near-empty dock takes priority over the closest ride, delaying the street unlock (`brief.md:4`).
- C (baseline) keeps the map and dock list accessible together, at the cost of opening the sheet before Unlock (`brief.md:4`).

Checks: `aldente ui http://localhost:5173/home` exits 0. `aldente seed --moves` shows no match, then `aldente seed --record "visual: one code fills the screen, action under the thumb"`.

## Done when

- The recommendation follows an explicit comparison with genuinely different options and a baseline (X8).
- The decision identifies the locks with paths and the seed ideas that shaped the options. Fit the comparison to the requested format (X12).
- The work uses no token, font, component, screen or tone outside the locked system and the request.
- The applicable checks in X7 ran, and the recommended move was recorded if the seed workflow was used.
