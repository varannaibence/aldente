"""T rules: rendered values against the design tokens the page declares on :root. Drift from a system the page
mostly follows fails; a system that covers too little of the page only warns."""
from ui_rules import FAMILY_WORDS, RULES, near, rule

__all__ = ["RULES"]


def used_colors(e):
    out = []
    if e["text"] and e["c"]:
        out.append(("text", e["c"]))
    if e["bg"] and e["bg"][3] > 0:
        out.append(("background", e["bg"]))
    if any(e["bd"]) and e["bdc"] and e["bdc"][3] > 0:
        out.append(("border", e["bdc"]))
    return out + [("gradient", s) for s in e["stops"]] + [("shadow", s) for s in e["sh"] or [] if s[3] > 0.25]


def adopted(pg, on, total):
    """A token system the page mostly follows: drift from it fails. A partial one only warns (see report)."""
    pg.partial = total > 0 and on / total < pg.lim["token_coverage"]


@rule("T-color", "fail", "replace the value with the nearest color token, or add it to the tokens if the design system lacks it")
def color_tokens(pg):
    tokens = pg.token_colors() + [[255, 255, 255], [0, 0, 0]]
    if len(tokens) < 5:
        return []
    seen, on, total = {}, 0, 0
    for e in pg.els:
        for what, c in used_colors(e):
            total += 1
            if any(near(c, t, pg.lim["tolerance"]) for t in tokens):
                on += 1
            else:
                seen.setdefault("#%02x%02x%02x" % tuple(c[:3]), (e, what))
    adopted(pg, on, total)
    return [(e, f"{what} {hexc} is not a token ({on}/{total} color uses are)") for hexc, (e, what) in seen.items()]


def off_scale(values, scale, tol):
    return [v for v in values if not any(abs(v - s) <= tol for s in scale)]


@rule("T-radius", "fail", "use a radius token")
def radius_tokens(pg):
    scale = pg.lengths(r"radius|rounded")
    if len(scale) < 2:
        return []
    used = [e for e in pg.els if 0 < e["rad"] < min(e["w"], e["h"]) / 2]
    bad = {}
    for e in used:
        if off_scale([e["rad"]], scale, 1):
            bad.setdefault(e["rad"], e)
    adopted(pg, len(used) - sum(1 for e in used if off_scale([e["rad"]], scale, 1)), len(used))
    return [(e, f"radius {r:g}px is not on the scale {sorted(set(scale))}") for r, e in bad.items()]


@rule("T-size", "fail", "use a step of the type scale")
def size_tokens(pg):
    scale = pg.lengths(r"^--(text|font-size|fs)")
    if len(scale) < 3:
        return []
    bad, off = {}, 0
    for e in pg.text:
        if off_scale([e["fs"]], scale, 0.5):
            off += 1
            bad.setdefault(e["fs"], e)
    adopted(pg, len(pg.text) - off, len(pg.text))
    return [(e, f"{s:g}px text is not on the type scale") for s, e in bad.items()]


@rule("T-space", "warn", "use the spacing scale for padding and gap")
def space_tokens(pg):
    base = pg.lengths(r"^--spacing$")
    scale = pg.lengths(r"^--(space|spacing)-")
    if not base and len(scale) < 3:
        return []
    bad = {}
    for e in pg.els:
        for v in [*e["pad"], e["gap"]]:
            half = base[0] / 2 if base and base[0] else 0
            on = (half and abs(v / half - round(v / half)) * half <= 0.5) or not off_scale([v], scale + [0], 0.5)
            if v > 1 and not on:
                bad.setdefault(v, e)
    return [(e, f"{v:g}px spacing is off the scale") for v, e in bad.items()]


@rule("T-font", "fail", "use a font token")
def font_tokens(pg):
    fonts = {t["value"] for t in pg.tokens if t["kind"] == "font"}
    if not fonts:
        return []
    bad, off = {}, 0
    for e in pg.text:
        if e["ff"] not in fonts and e["ff"] not in FAMILY_WORDS:
            off += 1
            bad.setdefault(e["ff"], e)
    adopted(pg, len(pg.text) - off, len(pg.text))
    return [(e, f"font '{f}' is not a font token") for f, e in bad.items()]
