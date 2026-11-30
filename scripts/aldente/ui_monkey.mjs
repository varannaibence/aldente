// `aldente ui --monkey`: seeded random actions on a running local app, one fresh page per seed.
// Usage: node ui_monkey.mjs '{"urls": [...], "viewports": [[1440, 900]], "monkey": {"steps": 40, "seeds": [1, 2]}}'
import { INTER, withBrowser } from "./ui_collect.mjs";

// Stops at the first broken invariant, so any failure replays exactly from its seed.
// It never follows a link off the app's origin and never logs out.
const NASTY = ["", " ", "0", "-1", "99999999999999999999", "a".repeat(5000), "Ünnepi ajánlat 🎉 \u202ertl", "' OR 1=1 --", "<b>x</b>", "2026-02-30"];
const SKIP = /log ?out|sign ?out|kijelentkez|delete (my )?account|fiók törlése/i;

function rng(seed) {
  let s = (seed >>> 0) || 1;
  return () => {
    s ^= s << 13;
    s ^= s >>> 17;
    s ^= s << 5;
    return (s >>> 0) / 4294967296;
  };
}

// The next three run inside the page.
function leaves(el) {
  const href = el.getAttribute("href") || "";
  if (el.tagName !== "A") return false;
  return /^(mailto|tel|javascript):/i.test(href) || el.target === "_blank" || el.hasAttribute("download") || (el.origin && el.origin !== location.origin);
}

function kindOf(el) {
  if (el.tagName === "SELECT") return "select";
  const typed = "input:not([type=checkbox]):not([type=radio]):not([type=submit]):not([type=button]),textarea,[contenteditable=true]";
  return el.matches(typed) ? "type" : "click";
}

function targets(skip) {
  const out = [];
  for (const el of document.querySelectorAll(INTER)) {
    const r = el.getBoundingClientRect();
    const hidden = r.width < 2 || r.height < 2 || getComputedStyle(el).visibility !== "visible" || el.disabled;
    if (hidden || leaves(el) || new RegExp(skip, "i").test(el.innerText || el.value || "")) continue;
    el.setAttribute("data-aldente-monkey", String(out.length));
    out.push({ n: out.length, kind: kindOf(el), name: (el.innerText || el.getAttribute("aria-label") || el.name || el.tagName).trim().slice(0, 40) });
  }
  return out;
}

async function act(page, t, rand) {
  const loc = page.locator(`[data-aldente-monkey="${t.n}"]`);
  if (t.kind === "type") {
    const value = NASTY[Math.floor(rand() * NASTY.length)];
    await loc.fill(value, { timeout: 3000 });
    await loc.press(rand() < 0.5 ? "Enter" : "Tab", { timeout: 3000 });
    return { action: "type", target: t.name, value: value.length > 40 ? `${value.slice(0, 20)}... (${value.length} chars)` : value };
  }
  if (t.kind === "select") {
    const count = await loc.locator("option").count();
    await loc.selectOption({ index: Math.floor(rand() * Math.max(count, 1)) }, { timeout: 3000 });
    return { action: "select", target: t.name };
  }
  await loc.click({ timeout: 3000 });
  return { action: "click", target: t.name };
}

async function invariant(page, origin) {
  if (new URL(page.url()).origin !== origin) await page.goBack().then(() => 0, () => 0);
  return page.evaluate(() => {
    if (document.documentElement.scrollWidth > innerWidth + 1) return `the page scrolls sideways (${document.documentElement.scrollWidth} px wide at ${innerWidth} px)`;
    if (!(document.body.innerText || "").trim()) return "the page went blank";
    return "";
  });
}

async function monkey(page, url, [w, h], m) {
  await page.setViewportSize({ width: w, height: h });
  await page.goto(url, { waitUntil: "load", timeout: 60000 });
  const origin = new URL(page.url()).origin;
  const rand = rng(m.seed);
  const trace = [];
  const broke = [];
  const onError = (e) => broke.push(`uncaught error: ${e.message}`);
  const onConsole = (msg) => msg.type() === "error" && broke.push(`console error: ${msg.text().slice(0, 200)}`);
  const onResponse = (r) => r.status() >= 500 && new URL(r.url()).origin === origin && broke.push(`HTTP ${r.status()} from ${r.request().method()} ${r.url()}`);
  page.on("pageerror", onError);
  page.on("console", onConsole);
  page.on("response", onResponse);
  try {
    for (let k = 0; k < m.steps && !broke.length; k++) {
      const list = await page.evaluate(`(() => { const INTER = ${JSON.stringify(INTER)}; ${[leaves, kindOf, targets].map((fn) => fn.toString()).join("\n")}; return targets(${JSON.stringify(SKIP.source)}); })()`);
      if (!list.length) break;
      const step = await act(page, list[Math.floor(rand() * list.length)], rand).then((s) => s, (e) => ({ action: "skip", target: String(e.message).split("\n")[0].slice(0, 80) }));
      trace.push(step);
      await page.waitForLoadState("networkidle", { timeout: 2000 }).then(() => 0, () => 0);
      const bad = await invariant(page, origin);
      if (bad) broke.push(bad);
    }
  } finally {
    page.off("pageerror", onError);
    page.off("console", onConsole);
    page.off("response", onResponse);
  }
  return { url, vw: w, seed: m.seed, actions: trace.length, problem: broke[0] || "", trace: trace.slice(-6) };
}

async function main(browser) {
  const opts = JSON.parse(process.argv[2] || "{}");
  const runs = [];
  for (const url of opts.urls || []) {
    for (const vp of opts.viewports || [[1440, 900]]) {
      for (const seed of opts.monkey.seeds) {
        const page = await browser.newPage({ deviceScaleFactor: 1, bypassCSP: true });
        runs.push(await monkey(page, url, vp, { steps: opts.monkey.steps, seed }));
        await page.close();
      }
    }
  }
  process.stdout.write(JSON.stringify({ monkey: runs }));
}

await withBrowser(main);
