import { randomUUID } from "node:crypto";

function hasClippedBackground(e, elements) {
  for (let n = e.i; n >= 0; n = elements[n].p) {
    const a = elements[n];
    if (a.clip === "text" && (a.bgi || a.bg?.[3] > 0)) return true;
  }
  return false;
}

function markText({ i, marker, width, height }) {
  const el = window.__aldente.node(i);
  if (!el?.isConnected) return null;
  const range = document.createRange();
  const bounds = el.getBoundingClientRect();
  const rects = [];
  for (const node of el.childNodes) {
    if (node.nodeType !== Node.TEXT_NODE || !node.textContent.trim()) continue;
    range.selectNodeContents(node);
    for (const box of range.getClientRects()) {
      const left = Math.max(0, Math.ceil(Math.max(box.left, bounds.left) + scrollX));
      const top = Math.max(0, Math.ceil(Math.max(box.top, bounds.top) + scrollY));
      const right = Math.min(width, Math.floor(Math.min(box.right, bounds.right) + scrollX));
      const bottom = Math.min(height, Math.floor(Math.min(box.bottom, bounds.bottom) + scrollY));
      if (right > left && bottom > top) rects.push({ left, top, right, bottom });
    }
  }
  if (!rects.length) return null;
  const x = Math.min(...rects.map((r) => r.left)), y = Math.min(...rects.map((r) => r.top));
  const w = Math.max(...rects.map((r) => r.right)) - x, h = Math.max(...rects.map((r) => r.bottom)) - y;
  if (w * h > 4_000_000) return null;
  let opacity = 1;
  for (let node = el; node; node = node.parentElement) {
    const style = getComputedStyle(node);
    opacity *= Number(style.opacity);
    if (style.backgroundClip === "text") node.setAttribute(marker, "clip");
  }
  el.setAttribute(marker, `${el.getAttribute(marker) ?? ""} text`);
  return { clip: { x, y, width: w, height: h }, rects, opacity };
}

async function lowestInk({ images, clip, rects, opacity }) {
  const { x, y, width, height } = clip;
  const cx = Object.assign(document.createElement("canvas"), { width, height }).getContext("2d", { willReadFrequently: true });
  const rgba = async (base64) => {
    const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
    const image = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
    cx.drawImage(image, 0, 0);
    image.close();
    return cx.getImageData(0, 0, width, height).data;
  };
  const pixels = [];
  for (const image of images) pixels.push(await rgba(image));
  const [actual, black, white, backdrop] = pixels;
  const linear = Array.from({ length: 256 }, (_, i) => i <= 10 ? i / 3294.6 : ((i / 255 + 0.055) / 1.055) ** 2.4);
  const lum = (r, g, b) => 0.2126 * linear[r] + 0.7152 * linear[g] + 0.0722 * linear[b] + 0.05;
  const fullCoverage = opacity === 1 ? 255 : Math.max(1, Math.floor(255 * opacity) - 1);
  let worst = { ink: null }, least = Infinity;
  for (const { left, top, right, bottom } of rects) {
    for (let row = top; row < bottom; row++) {
      for (let col = left; col < right; col++) {
        const k = ((row - y) * width + col - x) * 4;
        // The mask separation at full glyph coverage is scaled by ancestor opacity.
        if (white[k] - black[k] < fullCoverage || white[k + 1] - black[k + 1] < fullCoverage || white[k + 2] - black[k + 2] < fullCoverage) continue;
        const ink = [actual[k], actual[k + 1], actual[k + 2]];
        const ebg = [backdrop[k], backdrop[k + 1], backdrop[k + 2]];
        const l = lum(...ink), bg = lum(...ebg);
        const ratio = Math.max(l / bg, bg / l);
        if (ratio < least) [least, worst] = [ratio, { ink, ebg }];
      }
    }
  }
  return worst;
}

async function measure(page, e, snap) {
  const marker = `data-aldente-${randomUUID()}`;
  const crop = await page.evaluate(markText, { i: e.i, marker, width: snap.sw, height: snap.dh });
  if (!crop) return { ink: null };
  try {
    const shot = { fullPage: true, clip: crop.clip, scale: "css" };
    const capture = (style) => page.screenshot({ ...shot, style }).then((buffer) => buffer.toString("base64"));
    const fill = (color) => `[${marker}~="text"] { -webkit-text-fill-color: ${color} !important; }`;
    const hideInk = `${fill("transparent")} [${marker}~="clip"] { background-image: none !important; background-color: transparent !important; }`;
    const images = [await capture(""), await capture(fill("black")), await capture(fill("white")), await capture(hideInk)];
    return await page.evaluate(lowestInk, { ...crop, images });
  } finally {
    await page.evaluate((attr) => document.querySelectorAll(`[${attr}]`).forEach((node) => node.removeAttribute(attr)), marker);
  }
}

export async function measureClippedText(page, snap) {
  for (const e of snap.elements) {
    if (!e.text || !e.ebg || e.fill?.[3] === 1 || !hasClippedBackground(e, snap.elements)) continue;
    Object.assign(e, await measure(page, e, snap));
  }
}
