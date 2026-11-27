import json
import re
from pathlib import Path

LENSES = Path(__file__).resolve().parents[2] / "data" / "nitpick-lenses.json"
FINDING = re.compile(r"^\s*(?:[-*]\s*)?(critical|major|minor|nit)\s+\[(J-[\w-]+)\]\s+(\S+:\d+)\s+.+->.+\.\s+Fix:\s+\S.*$", re.I)
SEVERE = re.compile(r"^\s*(?:[-*]\s*)?(critical|major)\b", re.I)
CHECKED = re.compile(r"\[(J-[\w-]+)\]\s+checked, nothing found", re.I)


def check(report):
    lenses = [l["id"] for l in json.loads(LENSES.read_text())["lenses"]]
    lines = Path(report).read_text().splitlines()
    seen, errors = set(), []
    for i, line in enumerate(lines):
        if (m := CHECKED.search(line)):
            seen.add(m.group(1))
            continue
        if re.match(r"^\s*(?:[-*]\s*)?(critical|major|minor|nit)\b", line, re.I):
            m = FINDING.match(line)
            if not m:
                errors.append(f"line {i + 1}: finding must read '<severity> [J-lens] <file:line> <input> -> <outcome>. Fix: <sentence>.'")
                continue
            seen.add(m.group(2))
            if SEVERE.match(line) and not (i + 1 < len(lines) and lines[i + 1].strip().lower().startswith("repro:")):
                errors.append(f"line {i + 1}: {m.group(1)} finding needs a 'repro:' line right after it")
    for lens in lenses:
        if lens not in seen:
            errors.append(f"lens {lens} not covered: add a finding or '[{lens}] checked, nothing found'")
    for e in errors:
        print(f"GATE nitpick/check FAIL | WHAT {e} | WHERE {report}")
    print(f"{'FAIL' if errors else 'PASS'} nitpick check: {len(lenses) - len([l for l in lenses if l not in seen])}/{len(lenses)} lenses covered")
    return 1 if errors else 0
