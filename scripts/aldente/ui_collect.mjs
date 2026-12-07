// Renders pages in Chromium and prints a JSON snapshot of what a person sees: every visible element with its box,
// computed style, accessible name and focus look, plus the page's own design tokens. Rules live in ui_rules.py.
// Usage: node ui_collect.mjs '{"urls": [...], "viewports": [[1440, 900], [390, 844]], "tabs": 40}'
import { createRequire } from "node:module";
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

// Playwright comes from the project (or ALDENTE_PLAYWRIGHT_FROM, or the global npm root), never from the pack.
export function playwright() {
  const bases = [process.env.ALDENTE_PLAYWRIGHT_FROM, process.cwd()].filter(Boolean).map((b) => resolve(b));
  const global = spawnSync("npm", ["root", "-g"], { encoding: "utf8" });
  if (global.status === 0) bases.push(dirname(global.stdout.trim()));
  for (const base of bases) {
    for (let dir = base; ; dir = dirname(dir)) {
      const name = ["playwright", "@playwright/test"].find((n) => existsSync(join(dir, "node_modules", n, "package.json")));
      if (name) return createRequire(pathToFileURL(join(dir, "x.js")))(name);
      if (dirname(dir) === dir) break;
    }
  }
  return null;
}

// Everything below up to tabThrough() runs inside the page: the functions are serialized and evaluated there.
export const INTER = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=checkbox],[role=radio],[role=switch],[role=tab],[role=menuitem],[tabindex]:not([tabindex="-1"])';
const NAMED = "a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],[role=checkbox],[role=radio],[role=switch],[role=tab],[role=menuitem]";
const CLICKABLE = "a,button,summary,[role=button],[role=link],[role=tab],[role=menuitem]";
const HIDDEN = '[aria-hidden="true"],[inert],[role="img"],[role="presentation"]';

function paint(cx, s) {
  cx.clearRect(0, 0, 1, 1);
  cx.fillStyle = s;
  cx.fillRect(0, 0, 1, 1);
  const d = cx.getImageData(0, 0, 1, 1).data;
  return [d[0], d[1], d[2], +(d[3] / 255).toFixed(3)];
}

// Any CSS color (oklch, color-mix results, named) to [r, g, b, alpha] through a 1x1 canvas.
function color(s) {
  const canvas = () => Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true });
  const st = (globalThis.__aldenteColor ||= { memo: new Map(), cx: canvas() });
  if (!s || s === "none") return null;
  if (s === "transparent") return [0, 0, 0, 0];
  if (!st.memo.has(s)) st.memo.set(s, CSS.supports("color", s) ? paint(st.cx, s) : null);
  return st.memo.get(s);
}

function colors(s) {
  if (!s || s === "none") return [];
  return (s.match(/(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\([^()]*\)|#[0-9a-f]{3,8}\b/gi) || []).map(color).filter(Boolean);
}

function px(v) {
  return parseFloat(v) || 0;
}

function look(el, pseudo) {
  const s = getComputedStyle(el, pseudo);
  return [s.outlineStyle, s.outlineWidth, s.outlineColor, s.boxShadow, s.borderTopColor, s.borderBottomWidth, s.backgroundColor, s.color, s.textDecorationLine, s.opacity, s.visibility].join("|");
}

// Focus can show on the control, its ::before/::after, a child ring or a :focus-within parent.
function focusLook(el) {
  const kids = [...el.children].slice(0, 5).map((c) => look(c));
  return [look(el), look(el, "::before"), look(el, "::after"), ...kids, el.parentElement ? look(el.parentElement) : ""].join("#");
}

function ariaName(el) {
  const label = (el.getAttribute("aria-label") || "").trim();
  const ids = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
  const byId = ids.map((id) => document.getElementById(id)?.textContent || "").join(" ").trim();
  const labels = [...(el.labels || [])].map((l) => l.innerText).join(" ").trim();
  return label || byId || labels;
}

function contentName(el) {
  if (!el.matches(CLICKABLE)) return "";
  const alt = [...el.querySelectorAll("img[alt]")].map((i) => i.alt.trim()).find(Boolean);
  return (el.innerText || "").trim() || alt || el.querySelector("[aria-label]")?.getAttribute("aria-label")?.trim() || el.querySelector("svg title")?.textContent?.trim() || "";
}

function inputName(el) {
  if (el.tagName !== "INPUT") return "";
  if (["submit", "button", "reset"].includes(el.type)) return el.value || "";
  return el.type === "image" ? el.alt || "" : "";
}

function accessibleName(el) {
  return ariaName(el) || contentName(el) || inputName(el) || (el.getAttribute("title") || "").trim();
}

function cssPath(el) {
  const parts = [];
  for (let n = el; n && n !== document.body && parts.length < 4; n = n.parentElement) {
    const c = (n.getAttribute("class") || "").trim().split(/\s+/)[0];
    const tag = n.tagName.toLowerCase();
    parts.unshift(n.id ? `${tag}#${n.id}` : c ? `${tag}.${c.replace(/[^\w-]/g, "")}` : tag);
  }
  return parts.join(" > ");
}

function directText(el) {
  return [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join(" ").replace(/\s+/g, " ").trim();
}

// A text node can be pushed out of its box (text-indent image replacement) or clipped to nothing.
function textShown(el, r) {
  const rects = [...el.childNodes].filter((n) => n.nodeType === 3 && n.textContent.trim()).flatMap((n) => {
    const range = document.createRange();
    range.selectNodeContents(n);
    return [...range.getClientRects()];
  });
  return rects.some((b) => b.width > 1 && b.height > 1 && b.right > r.left && b.left < r.right && b.bottom > r.top && b.top < r.bottom);
}

function paintsBehind(el) {
  return ["::before", "::after"].some((p) => {
    const s = getComputedStyle(el, p);
    const c = color(s.backgroundColor);
    return s.content !== "none" && ["absolute", "fixed"].includes(s.position) && (s.backgroundImage !== "none" || (c && c[3] > 0.1));
  });
}

function styleOf(s) {
  const radii = [s.borderTopLeftRadius, s.borderTopRightRadius, s.borderBottomLeftRadius, s.borderBottomRightRadius].map(px);
  return {
    c: color(s.color), fill: color(s.webkitTextFillColor || s.color), bg: color(s.backgroundColor), bgi: s.backgroundImage === "none" ? "" : s.backgroundImage.slice(0, 300),
    stops: colors(s.backgroundImage), clip: s.backgroundClip || s.webkitBackgroundClip || "",
    ff: s.fontFamily.split(",")[0].replace(/["']/g, "").trim().toLowerCase(), fs: px(s.fontSize), fw: px(s.fontWeight),
    ls: s.letterSpacing === "normal" ? 0 : px(s.letterSpacing), tt: s.textTransform, ta: s.textAlign, rad: Math.max(...radii),
    sh: s.boxShadow === "none" ? null : colors(s.boxShadow), bd: [s.borderTopWidth, s.borderRightWidth, s.borderBottomWidth, s.borderLeftWidth].map(px),
    bdc: color(s.borderTopColor), bf: s.backdropFilter && s.backdropFilter !== "none" ? s.backdropFilter : "", fl: s.filter === "none" ? "" : s.filter,
    pad: [s.paddingTop, s.paddingRight, s.paddingBottom, s.paddingLeft].map(px), gap: px(s.rowGap) || px(s.columnGap), disp: s.display, pos: s.position,
  };
}

function controlOf(el) {
  const labels = [...(el.labels || [])].map((l) => l.getBoundingClientRect());
  return {
    name: accessibleName(el), named: el.matches(NAMED), type: el.getAttribute("type") || "", ph: el.getAttribute("placeholder") || "",
    sig: focusLook(el), disabled: !!el.disabled, inline: el.tagName === "A" && directText(el.parentElement).length > 0,
    label: labels.length ? [Math.max(...labels.map((b) => b.width)), Math.max(...labels.map((b) => b.height))] : null,
  };
}

function textOf(el, s) {
  const cutX = ["hidden", "clip"].includes(s.overflowX) && el.scrollWidth > el.clientWidth + 1 && s.textOverflow !== "ellipsis";
  const cutY = ["hidden", "clip"].includes(s.overflowY) && el.scrollHeight > el.clientHeight + 1 && (s.webkitLineClamp || "none") === "none";
  return { cut: cutX ? "x" : cutY ? "y" : "", lh: px(s.lineHeight) || px(s.fontSize) * 1.2 };
}

function record(el, s, r, p, i) {
  const inter = el.matches(INTER);
  const raw = directText(el).slice(0, 160);
  const text = raw && textShown(el, r) ? raw : "";
  const media = ["IMG", "VIDEO", "CANVAS", "PICTURE", "IFRAME"].includes(el.tagName) || (el.tagName === "svg" && r.width > 120);
  return {
    i, p, tag: el.tagName.toLowerCase(), sel: cssPath(el), role: el.getAttribute("role") || "", text, inter,
    x: Math.round(r.left + scrollX), y: Math.round(r.top + scrollY), w: Math.round(r.width), h: Math.round(r.height),
    ...styleOf(s), kids: el.children.length, desc: Math.min(el.getElementsByTagName("*").length, 500),
    hidden: !!el.closest(HIDDEN), pbg: paintsBehind(el), media, ...(inter ? controlOf(el) : {}), ...(text ? textOf(el, s) : {}),
  };
}

function skipped(el) {
  return (el.closest("svg") && el.tagName.toLowerCase() !== "svg") || ["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "LINK", "META"].includes(el.tagName);
}

function parentIndex(el, index) {
  for (let n = el.parentElement; n; n = n.parentElement) if (index.has(n)) return index.get(n);
  return -1;
}

function isAncestor(out, a, b) {
  for (let n = b; n >= 0; n = out[n].p) if (n === a) return true;
  return false;
}

function overlaps(a, b) {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

// Ancestor fills from the element outward, stopping at the first opaque one; null when a gradient or image is in the way.
function fillsBehind(e, out) {
  const fills = [];
  for (let n = e.i; n >= 0; n = out[n].p) {
    const a = out[n];
    if (a.pbg) return null;
    if (a.clip === "text") continue;
    if (a.bgi) return null;
    if (a.bg && a.bg[3] > 0) fills.push(a.bg);
    if (a.bg && a.bg[3] >= 0.99) break;
  }
  return fills;
}

function compositeColor(fg, bg) {
  const front = fg[3], back = bg[3] * (1 - front);
  const alpha = front + back;
  if (!alpha) return [0, 0, 0, 0];
  return [...fg.slice(0, 3).map((v, k) => Math.round((v * front + bg[k] * back) / alpha)), alpha];
}

function textInk(e, out) {
  const fill = e.fill || e.c;
  if (fill && fill[3] === 1) return [fill];
  for (let n = e.i; n >= 0; n = out[n].p) {
    const a = out[n];
    if (a.clip === "text" && a.bgi.includes("gradient")) {
      return a.stops.map((c) => compositeColor(fill, compositeColor(c, a.bg)));
    }
  }
  return [fill];
}

// The color behind e's text, or null when an image, gradient, pseudo-element or unrelated layer sits behind it.
function backgroundOf(e, out, layers, page) {
  const fills = fillsBehind(e, out);
  if (!fills || layers.some((l) => !isAncestor(out, l.i, e.i) && !isAncestor(out, e.i, l.i) && overlaps(l, e))) return null;
  let base = [255, 255, 255];
  for (const c of [...page, ...fills.reverse()]) if (c && c[3] > 0) base = base.map((v, k) => Math.round(c[k] * c[3] + v * (1 - c[3])));
  return base;
}

function backgrounds(out) {
  const layers = out.filter((e) => e.media || e.bgi || (["absolute", "fixed", "sticky"].includes(e.pos) && e.bg && e.bg[3] > 0.5));
  const page = [color(getComputedStyle(document.documentElement).backgroundColor), color(getComputedStyle(document.body).backgroundColor)];
  for (const e of out) if (e.text) {
    e.ink = textInk(e, out);
    e.ebg = backgroundOf(e, out, layers, page);
  }
}

function rootProps(rules, names) {
  for (const r of rules) {
    if (r.cssRules && !r.selectorText) rootProps(r.cssRules, names);
    else if (r.selectorText && /(^|,)\s*(:root|html|:host)\b/.test(r.selectorText)) [...r.style].filter((p) => p.startsWith("--")).forEach((p) => names.add(p));
  }
}

function tokenNames() {
  const names = new Set();
  const unread = [];
  for (const sheet of document.styleSheets) {
    try {
      rootProps(sheet.cssRules, names);
    } catch (e) {
      unread.push(sheet.href || "inline");   // cross-origin sheet: its tokens cannot be read
    }
  }
  return { names, unread };
}

function token(name, raw, probe) {
  if (CSS.supports("color", raw)) return { name, kind: "color", rgba: color(raw) };
  probe.style.width = "";
  probe.style.width = raw;
  if (probe.style.width) return { name, kind: "length", px: px(getComputedStyle(probe).width) };
  if (/[a-z]/i.test(raw) && !/[()]/.test(raw)) return { name, kind: "font", value: raw.split(",")[0].replace(/["']/g, "").trim().toLowerCase() };
  return null;
}

// Design tokens declared on :root, html or :host, resolved to colors and pixels.
function designTokens() {
  const { names, unread } = tokenNames();
  const probe = document.createElement("div");
  probe.style.cssText = "position:absolute;visibility:hidden;";
  document.body.appendChild(probe);
  const rs = getComputedStyle(document.documentElement);
  const tokens = [...names].map((n) => [n, rs.getPropertyValue(n).trim()]).filter(([, raw]) => raw).map(([n, raw]) => token(n, raw, probe)).filter(Boolean);
  probe.remove();
  return { tokens, unread };
}

function focused(index) {
  let el = document.activeElement;
  while (el && !index.has(el)) el = el.parentElement;
  return el ? { i: index.get(el), sig: focusLook(document.activeElement) } : null;
}

function collect() {
  const index = new Map();
  const opacity = new Map();
  const out = [];
  for (const el of document.body.querySelectorAll("*")) {
    if (out.length >= 4000) break;
    if (skipped(el)) continue;
    const s = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    const op = (opacity.get(el.parentElement) ?? 1) * (s.opacity === "" ? 1 : px(s.opacity));
    opacity.set(el, op);
    if (r.width <= 1 || r.height <= 1 || s.visibility !== "visible" || op < 0.05) continue;
    out.push(record(el, s, r, parentIndex(el, index), out.length));
    index.set(el, out.length - 1);
  }
  backgrounds(out);
  window.__aldente = { focus: () => focused(index) };
  const body = getComputedStyle(document.body);
  return {
    url: location.href, vw: innerWidth, vh: innerHeight, sw: document.documentElement.scrollWidth, dh: document.documentElement.scrollHeight,
    body: { bg: color(body.backgroundColor), ff: body.fontFamily.split(",")[0].replace(/["']/g, "").trim().toLowerCase() }, ...designTokens(), elements: out,
  };
}

const IN_PAGE = [paint, color, colors, px, look, focusLook, ariaName, contentName, inputName, accessibleName, cssPath, directText, textShown, paintsBehind,
  styleOf, controlOf, textOf, record, skipped, parentIndex, isAncestor, overlaps, fillsBehind, compositeColor, textInk, backgroundOf, backgrounds, rootProps, tokenNames, token, designTokens, focused, collect];
const CONSTANTS = { INTER, NAMED, CLICKABLE, HIDDEN };
const SCRIPT = `(() => {
${Object.entries(CONSTANTS).map(([k, v]) => `const ${k} = ${JSON.stringify(v)};`).join("\n")}
${IN_PAGE.map((f) => f.toString()).join("\n")}
return collect();
})()`;

async function tabThrough(page, tabs) {
  const seen = [];
  for (let k = 0; k < tabs; k++) {
    await page.keyboard.press("Tab");
    const f = await page.evaluate(() => window.__aldente.focus());
    if (!f || seen.some((x) => x.i === f.i)) break;
    seen.push(f);
  }
  return seen;
}

async function snapshot(page, url, [w, h], tabs) {
  await page.setViewportSize({ width: w, height: h });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const response = await page.goto(url, { waitUntil: "load", timeout: 60000 });
  if (response && response.status() >= 400) throw new Error(`HTTP ${response.status()} for ${response.url()}`);
  const note = await page.waitForLoadState("networkidle", { timeout: 8000 }).then(() => "", () => "network still busy after 8s");
  await page.evaluate(() => document.fonts && document.fonts.ready);
  await page.addStyleTag({ content: "*,*::before,*::after{transition:none!important;animation:none!important}" });
  const snap = await page.evaluate(SCRIPT);
  return { ...snap, note, focus: await tabThrough(page, tabs) };
}

async function renderAll(page, opts, errors) {
  const snaps = [];
  for (const url of opts.urls || []) {
    for (const vp of opts.viewports || [[1440, 900], [390, 844]]) {
      const done = (s) => ({ ...s, errors: errors.splice(0) });
      const broke = (e) => ({ url, vw: vp[0], failed: String(e.message || e).split("\n")[0] });
      snaps.push(await snapshot(page, url, vp, opts.tabs ?? 40).then(done, broke));
    }
  }
  return snaps;
}

export async function withBrowser(fn) {
  const pw = playwright();
  if (!pw) {
    console.error("aldente ui: Playwright not found. Install it in the project: npm i -D playwright && npx playwright install chromium");
    process.exit(3);
  }
  const browser = await pw.chromium.launch();
  try {
    return await fn(browser);
  } finally {
    await browser.close();
  }
}

async function main(browser) {
  const opts = JSON.parse(process.argv[2] || "{}");
  const page = await browser.newPage({ deviceScaleFactor: 1, bypassCSP: true });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  process.stdout.write(JSON.stringify({ snapshots: await renderAll(page, opts, errors) }));
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) await withBrowser(main);
