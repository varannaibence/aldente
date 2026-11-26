import { test as base, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { readFileSync, existsSync } from "node:fs";

type Allow = { status?: number; url: string; why: string };
type Opts = { allow?: Allow[]; mask?: string[] };

const BASELINE = "e2e/baselines/a11y.json";
const baseline: Record<string, number> = existsSync(BASELINE) ? JSON.parse(readFileSync(BASELINE, "utf8")) : {};

function watch(page: Page, allow: Allow[]) {
  const problems: string[] = [];
  const allowed = (url: string, status?: number) =>
    allow.some((a) => url.includes(a.url) && (a.status === undefined || a.status === status));
  page.on("console", (m) => m.type() === "error" && problems.push(`console error: ${m.text()} (${m.location().url}:${m.location().lineNumber})`));
  page.on("pageerror", (e) => problems.push(`uncaught: ${e.message}`));
  page.on("requestfailed", (r) => !allowed(r.url()) && problems.push(`request failed: ${r.method()} ${r.url()} ${r.failure()?.errorText}`));
  page.on("response", (r) => r.status() >= 400 && !allowed(r.url(), r.status()) && problems.push(`HTTP ${r.status()}: ${r.request().method()} ${r.url()}`));
  return problems;
}

export function journey(name: string, opts: Opts, body: (a: { page: Page; snap: (n: string) => Promise<void> }) => Promise<void>) {
  base(name, async ({ page }, info) => {
    const problems = watch(page, opts.allow ?? []);
    const snap = async (checkpoint: string) => {
      await expect(page).toHaveScreenshot(`${name}-${checkpoint}.png`, {
        mask: (opts.mask ?? []).map((s) => page.locator(s)),
        animations: "disabled",
        maxDiffPixelRatio: 0.01,
      });
      const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
      for (const v of r.violations.filter((v) => v.impact === "serious" || v.impact === "critical")) {
        const key = `${name}/${checkpoint}/${v.id}`;
        expect.soft(v.nodes.length, `GATE ui/axe FAIL | WHAT ${v.id} on ${v.nodes.length} nodes (baseline ${baseline[key] ?? 0}) | WHERE ${v.nodes[0]?.target} | FIX ${v.help} | EVIDENCE ${v.helpUrl}`).toBeLessThanOrEqual(baseline[key] ?? 0);
      }
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
      expect.soft(overflow, `GATE ui/overflow FAIL | WHAT horizontal scroll at ${page.viewportSize()?.width}px | WHERE ${checkpoint} | FIX find the element wider than the viewport`).toBe(false);
    };
    await body({ page, snap });
    expect(problems, `GATE ui/runtime FAIL | WHAT ${problems.length} runtime problems in ${name} (project ${info.project.name}) | FIX fix each, or allow it with a reason`).toEqual([]);
  });
}

export { expect };
