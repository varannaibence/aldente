---
name: aldente-unslop-ui
description: Strip AI-template tells from interfaces (eyebrow kickers, decorative gradients, default violet palettes, glass blur, emoji icons, three-card grids, invented stats, uniform padding) and replace each with a choice from the product's content and tokens. Use when building or reviewing a page, section or component that looks generic or templated.
---

# aldente-unslop-ui

`aldente slop --ui [--strict] <paths>` reads `data/slop-ui.json`; with no paths it scans the changed lines of the git diff. A pattern with `block: true` prints `GATE slop/<id> FAIL` and makes the command exit 1. The others print WARN; `--strict` makes them exit 1 too.

`where: markup` patterns skip .css/.scss/.sass/.less and `where: style` patterns run only on them. `min_count` counts hits per file. `skip_tests` patterns skip test files and `*.stories.*`.

Findings go through the same human-only `[allow]` table as the guard, keyed `<pattern id>:<path>`. The cases in `evals/slop-ui.toml` pin which patterns fire and which honest code stays quiet.

## Rules

- Y1 Before styling, read the design system: token or theme files, the component library, `design.exemplar` (M7). Take every color, font, radius, shadow and spacing value from it. When none exists, write the smallest token set the screen uses (one accent, one neutral ramp, a type scale, two radii, one shadow, a 4 or 8 px spacing scale) and use only that set.
- Y2 Run `aldente slop --ui <changed paths>` after each UI edit and before the UI stage. Fix every FAIL finding; the command exits 1 until you do. Fix each WARN finding, or keep it with a one-line reason in the reply that names the content it serves. Never add an `[allow]` entry yourself: a human adds it.
- Y3 Every decoration encodes something or gets deleted. A gradient, blur, glow, blob, grain or tinted border stays only when it shows state, depth, brand or data, and its values come from a token. Never gradient text. Never a blurred blob behind a hero.
- Y4 Never ship the default AI palette: violet-family gradient stops mixed with another hue, neon on near-black, glow shadows. Use the product's accent token. A violet brand uses its token or a single-hue gradient; keeping any other stop needs a human `[allow]` entry `Y-ai-hue:<path>`, why "brand hue". With no brand, derive one accent from the subject and audience and record `Decided:` (A3).
- Y5 Use at most one eyebrow kicker per file, and only when it carries a fact the heading lacks (a release number, a date, a step count). Otherwise delete it and let the heading's size and weight carry the hierarchy.
- Y6 Build hierarchy with uneven emphasis: one primary element per view, tight spacing inside a group and wide spacing between groups, left-aligned body text and lists. Center only a short single line (a hero line, an empty state). Never give every section the same padding, every box the same radius and shadow, or every block `text-center`.
- Y7 Take icons from the project's one icon set, sized by token, with `aria-hidden="true"` when decorative and an accessible name when the icon is the only label. Never emoji as icons. Never a sparkle icon to mean AI: name the action ("Summarize thread").
- Y8 Never invent proof. Stats, logos, testimonials, ratings and "trusted by" lines render from a data record with a source field (E6) or not at all. Placeholder copy (lorem ipsum, "Feature one"), stock names and random avatars never ship. A number with a source path, URL or data binding on its line is not invented. Tests and stories may hold fixture names.
- Y9 Give each view one primary action. Label every action per Z10. Show a New or Beta badge only with a dated release behind it.
- Y10 When removing slop, keep each replaced element's role, label, focus style and WCAG 2.2 AA contrast, 4.5:1 for body text and 3:1 for large text and UI parts (S8, U5). The axe snapshot from I6 confirms it.
- Y11 Before reporting, list the page's sections in the reply, each with a line on what the reader learns or does. Cut a section with no line. If 4 or more follow the landing template (hero, feature grid, logos, testimonials, pricing, closing CTA), give each its own form: a detailed list, a comparison table, an annotated screenshot, numbered steps. For a deliberate break, use aldente-creative.

## Don't

- `<p className="text-xs uppercase tracking-widest text-indigo-500">` above every heading.
- `bg-gradient-to-r from-purple-600 to-pink-500 bg-clip-text text-transparent` on the headline.
- `absolute -z-10 blur-3xl bg-violet-500/30` behind the hero.
- Three cards, each an icon in a tinted circle, a bold word and one line of filler.
- "10x faster", "99.9% uptime" and "Trusted by 10,000+ teams" typed into the markup.
- Emoji or sparkles as section icons.
- "Get started" on three buttons of one page.
- `rounded-2xl shadow-lg` on every box.

## Example

Before (invoicing app): eyebrow "Features", violet gradient headline "Everything you need", three icon cards, "10x faster", two "Get started" links. `aldente slop --ui src/Home.tsx` reports Y-gradient-text, Y-ai-hue, Y-icon-tile, Y-fake-stat and Y-generic-cta.

After, with tokens from `theme.css`:

```tsx
<section className="section">
  <h2 className="text-display text-ink">Draft, send and chase invoices from one list</h2>
  <ol className="steps">{steps.map((s) => <Step key={s.id} title={s.title} shot={s.screenshot} />)}</ol>
  <a className="btn-primary" href="/invoices/new">Create invoice</a>
</section>
```

The scan reports 0 findings. The sequence shows the real flow with product screenshots; the claim and the stat are gone because no data backs them.

## Done when

- `aldente slop --ui` on the changed paths exits 0: no FAIL finding from Y-gradient-text, Y-ai-hue, Y-eyebrow, Y-emoji-icon, Y-fake-stat, Y-fake-social, Y-placeholder-copy.
- Every WARN finding left in place (Y-blob, Y-glass, Y-glow, Y-sparkle, Y-icon-tile, Y-new-pill, Y-generic-cta, Y-radius-everywhere, Y-shadow-everywhere, Y-center-all, Y-same-rhythm, Y-raw-color) has a one-line reason in the reply.
- aldente-ui-tester snapshots of each changed screen show no new axe violation and AA contrast.
- Every number, logo and quote on screen traces to a sourced data record.
