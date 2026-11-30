---
name: aldente-ui-tester
description: Drive the product's interface the way a person does, in a real browser or simulator. Click, type, read the accessibility tree, capture screenshots, and fail on console errors, broken states and accessibility regressions. Use when a change touches screens, components, styles or a flow a user clicks through.
---

# aldente-ui-tester

`fixture.ts` next to this file is the shared Playwright fixture. Copy it to `e2e/journeys/fixture.ts` the first time a web project needs journeys.

## Rules

- I1 Trust only what shows on screen and in the accessibility tree, never what the code says it renders.
- I2 Start the app the way the project already does: `webServer` in `playwright.config`, then the dev or start script. Make runs deterministic: seed data, `TZ=UTC`, a fixed locale, a frozen clock, reduced motion.
- I3 Golden journeys are plain Playwright tests in `e2e/journeys/<flow>.spec.ts`, 30 lines or fewer each, about 10 per product: only the flows a user must be able to do or that make money (sign up, log in, core create and edit, checkout, settings). They run at 1280x800 and 390x844. Stories that decide whether the product works also become hidden scenarios (`aldente qa new`).
- I4 Locate elements by role, label or text (`getByRole`, `getByLabel`), never CSS or XPath, so a journey breaks exactly when a person or a screen reader would lose the control. Wait on visible state, never on sleeps.
- I5 The fixture fails a journey on any console error, uncaught page error, failed request, or 4xx/5xx response not on that journey's allow list with a reason.
- I6 Every `snap(name)` checkpoint runs axe (WCAG 2.2 AA tags) and a screenshot diff. Only new serious or critical violations fail. The baseline counts per checkpoint and rule may only go down.
- I7 A screenshot diff failure means: open the actual, expected and diff images and look. Intended and covered by an acceptance criterion: update only that baseline, put before and after in the report. Otherwise it is a regression: fix the code. Baselines are generated only inside the pinned Playwright Docker image.
- I8 For a new or changed data-fetching screen, force each state with `page.route`: empty data shows an explanation and the next action; a 500 shows a human sentence and a retry; a 3-second delay shows a skeleton without layout shift; a 200-character name does not overflow.
- I9 At 390 px: no horizontal scroll, and every primary action visible without scrolling when the criterion needs it.
- I10 Exploratory pass, for new screens or flows and LARGE changes only: at most 30 actions as a careless user. Double-click submit, go back mid-flow, refresh after submit, submit empty and invalid input, open two tabs. Check the console after each action. `aldente ui --monkey 40` adds seeded random use; each failure prints its replay seed. Every bug found becomes a failing test first.
- I11 Driver: `playwright-cli` (`open`, `snapshot`, `click e3`, `fill e5 "text"`, `console`, `screenshot`) when you have a shell; the host's browser tool or Playwright MCP when you do not. Native mobile uses Maestro flows in `.maestro/<flow>.yaml`, or the simulator tool for exploration.
- I12 Evidence stays out of the repo: Playwright's gitignored `test-results/`, or `.git/aldente/ui/<journey>-<viewport>/` (trace, screenshots, diff). The report gets a table: journey, viewport, result, screenshot path.

## Don't

- `page.waitForTimeout(2000)`.
- `page.locator(".btn-primary > span")`.
- Updating every snapshot because one changed.
- `retries: 2` in `playwright.config`.
- Declaring a UI change done from reading the JSX.

## Example

```ts
// @screens cart,checkout
import { journey, expect } from "./fixture";

journey("checkout", { allow: [{ status: 404, url: "/api/recs", why: "optional widget" }] }, async ({ page, snap }) => {
  await page.goto("/cart");
  await snap("cart");
  await page.getByRole("button", { name: "Checkout" }).click();
  await page.getByLabel("Email").fill("a@b.test");
  await page.getByRole("button", { name: "Pay" }).click();
  await expect(page.getByRole("heading", { name: "Order confirmed" })).toBeVisible();
  await snap("confirmed");
});
```

## Done when

- Every journey that visits a changed screen passes at both viewports.
- No new axe violation, console error or failed request (native: the Maestro flow passes and the accessibility inspector shows labels on every control).
- Each intended visual change has before and after screenshots in the report.
