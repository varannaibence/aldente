---
name: aldente-creative
description: Off-average creative work (names, concepts, visual direction, layouts, copy, game mechanics) started from a script-rolled random seed instead of model taste, then fitted inside whatever design system, brand, tokens or voice guide is locked. Use when a creative choice is left open, or the user calls a result generic, safe or seen before.
---

# aldente-creative

`aldente seed <visual|text|idea>` prints one `axis: value` line per axis from `data/seed-axes.json`, then one reminder line. `visual`: verb, material, scale, tempo, grain, viewer. `text`: speaker, form, constraint, tempo, domain, stance. `idea`: verb, constraint, domain, scale, twist, viewer.
It picks with `random.SystemRandom`, never repeats a value used in the last `len(options) // 2` rolls of the same kind and axis, and logs to `$XDG_CACHE_HOME/aldente/seeds.jsonl` (default `~/.cache/aldente`). Flags: `--keep axis=value` (repeatable), `--only <axis>`, `--no-log`.
`aldente seed --moves` prints the last 15 recorded moves. `aldente seed --record "<move>"` adds one.

## Rules

- X1 When a creative choice is left open (a name, concept, visual direction, layout, copy line or game mechanic), write `Default: <the answer any model gives first>` under the recommendation, never as line 1 (H1). The default is not an option unless a project fact forces it, and then it is labeled "safe".
- X2 Before seeding, list `Locked:` with a path for each item: design tokens, component library, brand or copy guide, `aldente.toml`, and every choice the user fixed in this conversation. Read the files; a lock recalled from memory is a guess. Locked items are never randomized, overridden or "refreshed".
- X3 Run `aldente seed <visual|text|idea>` and start from its output. Pass a lock that matches a seed axis as `--keep axis=value`. Never pick axis values by judging what would be most interesting; that judgment lands in the same place for every user.
- X4 Translate each seed value into the locked system's own vocabulary and show it as a table: seed value, then the token, scale, component or voice rule that carries it. A value the system cannot carry is listed as dropped with the reason. Never add a color, font, spacing value, component or tone the system does not define.
- X5 Reroll at most one axis, once: `aldente seed <kind> --only <axis>` with the kept values passed as `--keep axis=value`. Only when the value contradicts a lock or the subject; name which in one line. Rerolling toward a value already preferred is choosing by taste (X3).
- X6 Build 3 options that differ in kind: each has a different main move (structure, mechanism, reference domain, or who acts), named in one line. Two options that differ only in color, adjectives, word order or length count as one. At most one option is safe, and it is labeled.
- X7 Never answer a cliche with its known opposite (dark for light, sparse for busy, playful for corporate). Run `aldente ui --strict <url>` on the implemented screen and pipe every option's copy through `aldente slop --strict -`; both exit 0.
- X8 Implement the recommended option (A3) and give one sentence of reason that cites a project fact: a user, a constraint, a `file:line`, a number from the brief. List the other two in one line each. For user-visible copy add one `Decision needed (A5:copy)` line with it as the default (A6). Never ask which option the user prefers.
- X9 Before showing, run `aldente seed --moves` and compare the recommended main move with the recorded ones. Same move as a recent one: switch to a different kind of move, or keep it with one sentence on why this case needs it. After showing, run `aldente seed --record "<kind>: <main move in plain words>"`, naming the move, never the project or the user's content.
- X10 Every option passes three checks before it is shown: it names at least one project fact (a user, a constraint, a `file:line`); it is not the X1 default; it traces to at least 2 rows of the X4 table.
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

Built A: the nearest bike's code fills the screen, one display line, Unlock under the thumb, because most unlocks are one-handed on the street (`brief.md:4`) and A needs one tap.
`Default: hero headline over a gradient, map below, three feature cards.`
`Locked: src/tokens.css (4 accents, type scales compact and display), src/ui/ (Button, Card, Banner), docs/voice.md (no exclamation marks).`

```text
$ aldente seed visual
verb: interrupts
material: carbon paper
scale: two sizes only, 1:8
tempo: urgent
grain: coarse
viewer: a cyclist at a red light
Locked constraints (design system, brand, user's words) win. Translate each value into the project's own vocabulary.
```

| Seed value | Carried by |
|---|---|
| tempo urgent | `--accent-alert` on the single Unlock action, nothing else |
| scale 1:8 | one `display` line, everything else `compact` |
| grain coarse | `--space-8` gutters, Card `flat` variant |
| viewer at a red light | Unlock inside the bottom 30 percent, reachable with a thumb |
| material carbon paper | dropped: no texture token exists |

Other options: B, a Banner interrupts the map with the one dock that is about to empty. C (safe), map with a list sheet.
Checks: `aldente ui --strict http://localhost:5173/home` exits 0. `aldente seed --moves` shows no match, then `aldente seed --record "visual: one code fills the screen, action under the thumb"`.

## Done when

- Line 1 names the built option and its project-fact reason; the Default line, the Locked list with paths, the seed output and the translation table follow.
- The other two options differ in main move and take one line each; no question asks the user to pick.
- The work uses no token, font, component, screen or tone outside the locked system and the request.
- `aldente ui --strict` and `aldente slop --strict` exited 0 on the shown screen and copy, and `aldente seed --record` ran for the shown main move.
