"""UI and UX rules over one rendered snapshot. Each rule measures one thing a person would notice on screen
(contrast, target size, focus, clipped text, off-token values, template tells) and names the fix.
Measured usability failures stop a normal audit. Readability heuristics and template tells warn."""
import colorsys
import json
import re
LIMITS = {"contrast": 4.5, "contrast_large": 3.0, "target": 24, "min_font": 11, "line_chars": 90, "choices": 15, "tolerance": 10, "token_coverage": 0.8}
IGNORE = ["cookie", "consent", "onetrust", "cookiebot", "gdpr"]   # third-party banners: not the product's design
GENERIC_FONTS = {"inter", "roboto", "arial", "helvetica", "open sans", "system-ui", "-apple-system", "segoe ui", "sans-serif", "times new roman"}
FAMILY_WORDS = {"sans-serif", "serif", "monospace", "system-ui", "ui-sans-serif", "ui-serif", "ui-monospace", "cursive", "-apple-system", "blinkmacsystemfont"}
HEADING = {"h1", "h2", "h3"}
PROSE = {"p", "li", "dd", "blockquote"}
EMOJI = re.compile(r"^[\U0001F000-\U0001FAFF☀-➿⬀-⯿️‍ ]{1,8}$")
NUMBER = re.compile(r"^[~<>]?[$€£]?\d[\d.,]*\s?([kKmMbB]\+|\+|x|×)$")
ROLE_TOKEN = re.compile(r"primary|brand|accent", re.I)
RULES = {}


def rule(rid, sev, fix):
    def deco(fn):
        RULES[rid] = (sev, fix, fn)
        return fn
    return deco


def lum(c):
    ch = [v / 255 for v in c[:3]]
    ch = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in ch]
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def blend(fg, bg):
    a = fg[3] if len(fg) > 3 else 1
    return [round(fg[k] * a + bg[k] * (1 - a)) for k in range(3)]


def ratio(fg, bg):
    hi, lo = sorted((lum(blend(fg, bg)), lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def hsv(c):
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c[:3]))
    return h * 360, s, v


def near(a, b, tol):
    return sum((a[k] - b[k]) ** 2 for k in range(3)) ** 0.5 <= tol


class Page:
    """One snapshot with the lookups rules share."""

    def __init__(self, snap, lim, ignore):
        self.snap, self.lim = snap, lim
        self.els = [e for e in snap["elements"] if not any(s in e["sel"].lower() for s in ignore)]
        self.by = {e["i"]: e for e in snap["elements"]}
        self.kids = {}
        for e in snap["elements"]:
            self.kids.setdefault(e["p"], []).append(e)
        self.text = [e for e in self.els if e["text"]]
        self.inter = [e for e in self.els if e["inter"] and not e.get("disabled") and not e["hidden"]]
        self.tokens = snap.get("tokens", [])

    def ancestors(self, e):
        n = e["p"]
        while n >= 0:
            yield self.by[n]
            n = self.by[n]["p"]

    def first_screen(self, e):
        return e["y"] < self.snap["vh"]

    def next_text(self, e):
        """The next element in reading order that has text or is a heading, skipping e's own descendants."""
        for f in self.snap["elements"][e["i"] + 1:]:
            if e["i"] in {a["i"] for a in self.ancestors(f)}:
                continue
            if f["text"] or f["tag"] in HEADING:
                return f
        return None

    def token_colors(self):
        return [t["rgba"] for t in self.tokens if t["kind"] == "color" and t["rgba"]]

    def lengths(self, pattern, exclude="line-height|tracking|leading|weight|shadow"):
        return [t["px"] for t in self.tokens if t["kind"] == "length" and re.search(pattern, t["name"]) and not re.search(exclude, t["name"])]


def large(e):
    return e["fs"] >= 24 or (e["fs"] >= 18.66 and e["fw"] >= 700)


@rule("U-contrast", "fail", "use a text or background token that reaches 4.5:1 (3:1 for large text); check it on every state")
def contrast(pg):
    out = []
    for e in pg.text:
        if not e.get("ebg") or any(a["inter"] and a.get("disabled") for a in pg.ancestors(e)):
            continue
        if e.get("ink_error"):
            out.append((e, f"contrast not measured: {e['ink_error']} on '{e['text'][:30]}'"))
            continue
        ink = e.get("ink", e.get("fill", e["c"]))
        if not ink:
            continue
        need = pg.lim["contrast_large"] if large(e) else pg.lim["contrast"]
        colors = ink if isinstance(ink[0], list) else [ink]
        r = min(ratio(c, e["ebg"]) for c in colors)
        if r < need:
            out.append((e, f"{r:.2f}:1 (needs {need}:1) on '{e['text'][:30]}'"))
    return out


@rule("U-target", "fail", "make the control at least 24x24 px (padding, not font size), or space it 24 px from its neighbours (WCAG 2.5.8)")
def target(pg):
    t = pg.lim["target"]
    out = []
    for e in pg.inter:
        lab = e.get("label") or [0, 0]
        if e.get("inline") or min(e["w"], e["h"]) >= t or min(lab) >= t:
            continue
        cx, cy = e["x"] + e["w"] / 2, e["y"] + e["h"] / 2
        crowd = [o for o in pg.inter if o is not e and abs(max(o["x"], min(cx, o["x"] + o["w"])) - cx) < t / 2 and abs(max(o["y"], min(cy, o["y"] + o["h"])) - cy) < t / 2]
        if crowd:
            out.append((e, f"{e['w']}x{e['h']} px with a neighbour {crowd[0]['sel']} inside its 24 px circle"))
    return out


@rule("U-name", "fail", "give the control a visible <label>, or aria-label for an icon-only button; a placeholder is not a label")
def name(pg):
    return [(e, f"<{e['tag']}{' type=' + e['type'] if e['type'] else ''}> has no accessible name" + (f" (only placeholder '{e['ph'][:30]}')" if e["ph"] else ""))
            for e in pg.inter if e.get("named") and not e.get("name")]


@rule("U-focus", "fail", "add a :focus-visible style (outline or ring from a token) that changes how the control looks")
def focus(pg):
    out = []
    for f in pg.snap.get("focus", []):
        e = pg.by.get(f["i"])
        if e in pg.inter and e.get("sig") == f["sig"]:
            out.append((e, f"keyboard focus on '{(e.get('name') or e['tag'])[:30]}' changes nothing visible"))
    return out


@rule("U-overflow", "fail", "find the element wider than the screen and let it wrap, shrink or scroll inside itself")
def overflow(pg):
    vw = pg.snap["vw"]
    if pg.snap["sw"] <= vw + 1:
        return []
    wide = [e for e in pg.els if e["x"] + e["w"] > vw + 1 and not any(a["x"] + a["w"] > vw + 1 for a in pg.ancestors(e))]
    return [(e, f"page scrolls sideways ({pg.snap['sw']} px wide at {vw} px); {e['w']} px wide from x={e['x']}") for e in wide[:3]] or [({"sel": "html"}, "page scrolls sideways")]


@rule("U-cut", "fail", "let the text wrap or grow the box; truncate on purpose only with text-overflow: ellipsis or line-clamp plus the full text in a title")
def cut(pg):
    return [(e, f"text clipped {'sideways' if e['cut'] == 'x' else 'at the bottom'}: '{e['text'][:40]}'") for e in pg.text if e.get("cut")]


@rule("U-tiny", "warn", "check readability at the supported sizes and use a suitable step from the type scale")
def tiny(pg):
    return [(e, f"{e['fs']:g} px text '{e['text'][:30]}'") for e in pg.text if e["fs"] < pg.lim["min_font"] and len(e["text"]) > 1]


@rule("U-errors", "fail", "fix the uncaught error; a page that throws on load breaks for someone")
def errors(pg):
    return [({"sel": "window"}, f"uncaught: {m[:120]}") for m in pg.snap.get("errors", [])]


@rule("U-line", "warn", "cap prose width at about 70ch (max-width on the text column)")
def line(pg):
    out = []
    for e in pg.text:
        per_line = e["w"] / (e["fs"] * 0.5)
        if e["tag"] in PROSE and len(e["text"]) > 120 and per_line > pg.lim["line_chars"]:
            out.append((e, f"about {per_line:.0f} characters per line"))
    return out


def filled(e, pg):
    if not e["bg"] or e["bg"][3] < 0.5 or e["tag"] not in ("a", "button") and e["role"] != "button":
        return False
    parent = pg.by.get(e["p"])
    return hsv(e["bg"])[1] > 0.3 and not (parent and parent.get("bg") and near(parent["bg"], e["bg"], 8))


@rule("X-primary", "warn", "keep one filled primary action per view; make the others secondary (outline or text) and name each by its outcome")
def primary(pg):
    groups = {}
    for e in pg.inter:
        if pg.first_screen(e) and filled(e, pg):
            groups.setdefault(tuple(e["bg"][:3]), []).append(e)
    big = max(groups.values(), key=len, default=[])
    return [(big[0], f"{len(big)} filled buttons of the same color in the first screen: " + ", ".join(f"'{(b.get('name') or '')[:20]}'" for b in big[:4]))] if len(big) >= 2 else []


@rule("X-choices", "warn", "cut or group the choices in the first screen; move rare actions behind one menu")
def choices(pg):
    chrome = {"nav", "header", "footer"}
    body = [e for e in pg.inter if pg.first_screen(e) and not any(a["tag"] in chrome for a in pg.ancestors(e)) and e["tag"] not in chrome]
    return [(body[0], f"{len(body)} controls compete in the first screen outside the nav")] if len(body) > pg.lim["choices"] else []


@rule("S-gradient-text", "warn", "solid text color from a token; let size and weight carry emphasis (Y3)")
def gradient_text(pg):
    return [(e, "gradient clipped to text") for e in pg.els if e["clip"] == "text" and "gradient" in e["bgi"]]


@rule("S-eyebrow", "warn", "delete the kicker, or keep one that states a fact the heading lacks (Y5)")
def eyebrow(pg):
    hits = []
    for e in pg.text:
        if e["tt"] == "uppercase" and e["ls"] >= 0.05 * e["fs"] and e["fs"] <= 14 and len(e["text"]) <= 40 and e["tag"] not in HEADING:
            nxt = pg.next_text(e)
            if nxt and nxt["tag"] in HEADING and 0 <= nxt["y"] - (e["y"] + e["h"]) <= 64:
                hits.append((e, f"kicker '{e['text']}' above '{nxt['text'][:30]}'"))
    return hits if len(hits) >= 2 else []


@rule("S-emoji-icon", "warn", "use the project's icon set with aria-hidden, or no icon (Y7)")
def emoji_icon(pg):
    out = []
    for e in pg.text:
        nxt = pg.next_text(e) if EMOJI.match(e["text"]) else None
        if nxt and nxt["tag"] in HEADING | {"h4"} and nxt["y"] - (e["y"] + e["h"]) <= 64:
            out.append((e, f"emoji '{e['text']}' as the icon of '{nxt['text'][:30]}'"))
    return out


def violet(c):
    h, s, v = hsv(c)
    return 235 <= h <= 300 and s > 0.4 and v > 0.3


@rule("S-ai-hue", "warn", "use the product's accent token, or a single-hue gradient of it; a violet brand needs a token named primary, brand or accent (Y4)")
def ai_hue(pg):
    brand = [t["rgba"] for t in pg.tokens if t["kind"] == "color" and t["rgba"] and ROLE_TOKEN.search(t["name"])]
    out = []
    for e in pg.els:
        stops = [s for s in e["stops"] if s[3] > 0.2]
        vio = [s for s in stops if violet(s) and not any(abs(hsv(s)[0] - hsv(b)[0]) < 20 for b in brand)]
        big = e["clip"] == "text" or e["w"] * e["h"] >= 0.02 * pg.snap["vw"] * pg.snap["vh"]
        if big and len(stops) >= 2 and vio and max(hsv(s)[0] for s in stops) - min(hsv(s)[0] for s in stops) > 30:
            out.append((e, "violet gradient mixed with another hue"))
    return out


@rule("S-glow", "warn", "drop the colored glow; show depth with one neutral shadow token (Y3)")
def glow(pg):
    bg = pg.snap["body"]["bg"]
    if not bg or bg[3] < 0.5 or lum(bg) > 0.05:
        return []
    hits = [e for e in pg.els if e["sh"] and any(max(c[:3]) > 100 and max(c[:3]) - min(c[:3]) > 60 for c in e["sh"])]
    return [(hits[0], f"{len(hits)} colored glows on a dark page")] if len(hits) >= 3 else []


@rule("S-glass", "warn", "use a solid surface token; keep blur only where content scrolls under a bar (Y3)")
def glass(pg):
    hits = [e for e in pg.els if "blur" in e["bf"]]
    return [(hits[0], f"{len(hits)} frosted-glass panels")] if len(hits) >= 3 else []


@rule("S-blob", "warn", "delete the blurred decoration, or make it carry brand or data (Y3)")
def blob(pg):
    out = []
    for e in pg.els:
        m = re.search(r"blur\(([\d.]+)px\)", e["fl"])
        if m and float(m.group(1)) >= 24 and not e["text"] and e["desc"] == 0 and e["w"] * e["h"] > 40000:
            out.append((e, f"blurred {e['w']}x{e['h']} decoration"))
    return out


@rule("S-cards", "warn", "give each item the form its content needs (list, table, steps, screenshot) instead of identical boxes (Y11)")
def cards(pg):
    out = []
    for parent, kids in pg.kids.items():
        boxed = [k for k in kids if k["w"] >= 100 and k["h"] >= 80 and k["rad"] > 4 and (k["sh"] or any(k["bd"]) or k["bg"] and k["bg"][3] > 0)]
        if len(boxed) >= 3 and len(boxed) == len(kids) and len({(k["w"] // 3, k["h"] // 3) for k in boxed}) == 1 and max(k["desc"] for k in boxed) - min(k["desc"] for k in boxed) <= 2:
            out.append((boxed[0], f"{len(boxed)} identical {boxed[0]['w']}x{boxed[0]['h']} cards"))
    return out


@rule("S-icon-heading", "warn", "drop the icon-above-heading pattern; an icon stays only when it names something the text does not (Y7)")
def icon_heading(pg):
    hits = []
    for e in pg.els:
        if e["tag"] not in ("h2", "h3", "h4"):
            continue
        sib = [k for k in pg.kids.get(e["p"], []) if k["i"] < e["i"]]
        prev = sib[-1] if sib else None
        if prev and prev["w"] <= 64 and prev["h"] <= 64 and (prev["media"] or prev["tag"] in ("svg", "img", "i") or prev["kids"] <= 1):
            hits.append((prev, f"icon above '{e['text'][:30]}'"))
    return [(hits[0][0], f"{len(hits)} headings with an icon tile above them")] if len(hits) >= 3 else []


@rule("S-center", "warn", "left-align body text and lists; center only a short single line (Y6)")
def center(pg):
    blocks = [e for e in pg.text if e["tag"] in PROSE | HEADING]
    mid = [e for e in blocks if e["ta"] == "center"]
    return [(mid[0], f"{len(mid)} of {len(blocks)} text blocks centered")] if len(blocks) > 4 and len(mid) / len(blocks) > 0.7 else []


@rule("S-same-box", "warn", "vary radius and elevation by role: flat for lists, raised only for what floats (Y6)")
def same_box(pg):
    groups = {}
    for e in pg.els:
        if e["rad"] > 4 and e["sh"] and e["w"] >= 80:
            groups.setdefault((e["rad"], json.dumps(e["sh"])), []).append(e)
    big = max(groups.values(), key=len, default=[])
    return [(big[0], f"{len(big)} boxes share radius {big[0]['rad']:g}px and one shadow")] if len(big) > 6 else []


@rule("S-hero-metric", "warn", "render each big number from a data record with a source, or delete it (Y8)")
def hero_metric(pg):
    hits = [e for e in pg.text if e["fs"] >= 24 and len(e["text"]) < 15 and NUMBER.match(e["text"])]
    return [(hits[0], "big numbers " + ", ".join(f"'{h['text']}'" for h in hits[:4]) + " with no visible source")] if len(hits) >= 2 else []


@rule("S-font", "warn", "pick a typeface for the product's voice and declare it as a font token (Y1)")
def font(pg):
    h1 = next((e for e in pg.els if e["tag"] == "h1"), None)
    fonts = [t for t in pg.tokens if t["kind"] == "font"]
    if fonts or not h1 or pg.snap["body"]["ff"] not in GENERIC_FONTS or h1["ff"] not in GENERIC_FONTS:
        return []
    return [(h1, f"body and h1 both in the default '{h1['ff']}'")]
