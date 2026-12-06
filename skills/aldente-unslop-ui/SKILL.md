---
name: aldente-unslop-ui
description: Strip AI-template tells and UX failures from rendered interfaces (eyebrow kickers, gradient text, violet palettes, glass blur, emoji icons, identical cards, low contrast, tiny targets, missing focus, clipped text, off-token values) and replace each with a choice from the product's content and tokens. Use when building or reviewing a page, section or component that looks generic or templated.
---

# aldente-unslop-ui

`aldente ui <url> [--strict]` opens each page in Chromium (Playwright) at 1440x900 and 390x844, tabs through it, and measures what a person sees: computed colors, boxes, fonts, accessible names, focus changes and the design tokens the page declares on `:root`. Rules are code in `ui_rules.py` and `ui_tokens.py`, not text patterns, so class names, frameworks and CSS-in-JS do not matter.

| Family | Rules | Exit |
|---|---|---|
| U: usable | U-contrast (WCAG AA), U-target (24 px, WCAG 2.5.8), U-name, U-focus, U-overflow, U-cut, U-errors | FAIL |
| U: readable | U-line (default over 90 characters a line), U-tiny (default under 11 px) | WARN |
| X: cognitive load | X-primary (two filled accent buttons in the first screen), X-choices (over 15 controls outside the nav) | WARN |
| S: template tells | S-gradient-text, S-eyebrow (2 or more), S-emoji-icon, S-ai-hue | WARN |
| S: template tells | S-glow, S-glass, S-blob, S-cards, S-icon-heading, S-center, S-same-box, S-hero-metric, S-font | WARN |
| T: design system | T-color, T-radius, T-size, T-font | WARN by default. With explicit `[ui].token_coverage`, FAIL when coverage reaches that threshold |
| T: design system | T-space | WARN |

Each finding prints `GATE ui/<rule> FAIL|WARN | WHAT | WHERE <url> <selector> (measured value) | FIX`.

`[ui]` in `aldente.toml` sets `urls`, `serve` (a command that starts the app; the audit waits for the first URL), `viewports`, `ignore` (selector fragments; cookie and consent banners are ignored by default) and any limit: `contrast`, `target`, `min_font`, `line_chars`, `choices`, `tolerance`, `token_coverage`. With `urls` set, `aldente ci` runs the audit after the project commands.

Exceptions go through the human-only `[allow]` table, keyed `<rule>:<url>`. The pages in `evals/ui/` pin which rules fire and which honest pages stay quiet. Invented stats, stock people and placeholder copy are words, so `aldente slop` catches them (Z12).

## Rules

- Y1 Before styling, read the design system: token or theme files, the component library, `design.exemplar` (M7). Take every color, font, radius, shadow and spacing value from it as a CSS custom property. When none exists, write the smallest token set the screen uses (one accent, one neutral ramp, a type scale, two radii, one shadow, a 4 or 8 px spacing scale) and use only that set.
- Y2 Run `aldente ui` on each changed screen before review. Fix failures and assess warnings against the project. Give a short reason for a deliberate exception. `--strict` opts into failing on warnings. A human owns `[allow]` entries.
- Y3 Use decoration to convey state, depth, brand or data. Check whether effects such as gradient text or blur carry that job and preserve legibility.
- Y4 Start with the product's accent token. A violet brand may declare it as `primary`, `brand` or `accent`, which S-ai-hue accepts. With no brand, derive an accent from the subject and audience and record `Decided:` (A3).
- Y5 Keep an eyebrow kicker when it carries a fact the heading lacks, such as a date or a step count. Repeated kickers are a cue to check the hierarchy.
- Y6 Use distinct emphasis for the main content and supporting groups. Default to left-aligned body text and lists. Match alignment and spacing to content and reading direction.
- Y7 Prefer the project's icon set. Decorative icons use `aria-hidden="true"`. Icon-only controls need accessible names. If an icon is ambiguous, give the action a visible label.
- Y8 Never invent proof. Stats, logos, testimonials, ratings and "trusted by" lines render from a data record with a source field (E6) or not at all.
- Y9 Start with one primary action per view. Keep competing actions when the task gives them equal priority. Label actions per Z9 and tie New or Beta badges to a dated release.
- Y10 Keep accessible names, visible focus, WCAG AA contrast and target size, and unclipped content at supported viewports (S8, U5). Use 390 px as the default narrow viewport.
- Y11 Before reporting, list the page's sections in the reply, each with a line on what the reader learns or does. Cut a section with no line. If 4 or more follow the landing template (hero, feature grid, logos, testimonials, pricing, closing CTA), give each its own form: a list, a table, an annotated screenshot, numbered steps (aldente-creative for a deliberate break).
- Y12 Fix a finding at the token or component that produced it, so every screen using it is fixed. Never patch one element with a raw value: T rules flag the raw value next.

## Don't

- `<p className="text-xs uppercase tracking-widest text-indigo-500">` above every heading.
- `bg-gradient-to-r from-purple-600 to-pink-500 bg-clip-text text-transparent` on the headline.
- `absolute -z-10 blur-3xl bg-violet-500/30` behind the hero.
- Three cards, each an emoji in a tinted square, a bold word and one line of filler.
- `outline: none` on buttons with no `:focus-visible` replacement.
- An icon-only button with no `aria-label`, or an input whose only label is its placeholder.
- `rounded-2xl shadow-lg` on every box.
- Fixing a contrast FAIL with `color: #5a5a5a` on one element instead of the muted-text token.

## Example

Before (invoicing app landing): `aldente ui http://localhost:5173/` prints

```text
GATE ui/S-gradient-text WARN | WHAT 1x at 1440px | WHERE http://localhost:5173/ section.hero > h1 (gradient clipped to text) | FIX solid text color from a token; let size and weight carry emphasis (Y3)
GATE ui/S-eyebrow WARN | WHAT 2x at 1440px | WHERE ... p.eyebrow (kicker 'Features' above 'Everything you need') | FIX delete the kicker, or keep one that states a fact the heading lacks (Y5)
GATE ui/U-focus FAIL | WHAT 3x at 1440px | WHERE ... a.btn (keyboard focus on 'Get started' changes nothing visible) | FIX add a :focus-visible style ...
GATE ui/X-primary WARN | WHAT 1x at 1440px | WHERE ... a.btn (2 filled buttons of the same color in the first screen: 'Get started', 'Start free trial')
```

After, with tokens from `theme.css`:

```tsx
<section className="section">
  <h2 className="text-display text-ink">Draft, send and chase invoices from one list</h2>
  <ol className="steps">{steps.map((s) => <Step key={s.id} title={s.title} shot={s.screenshot} />)}</ol>
  <a className="btn-primary" href="/invoices/new">Create invoice</a>
</section>
```

`.btn-primary:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px }` lives in the button component. `aldente ui` reports `PASS ui: 0 failing, 0 advisory across 2 renders`.

## Done when

- `aldente ui` on each changed screen exits 0 at the supported viewports.
- Every WARN left in place has a one-line reason in the reply.
- aldente-ui-tester journeys over the changed screens show no new axe violation.
- Every number, logo and quote on screen traces to a sourced data record.
