"""`aldente own`: is the owner brief in .aldente/owner.toml complete enough to hand the repo over (aldente-own)?
Each section must say something that is not a guess and back it with evidence that resolves. A gap means map mode."""
import re
import subprocess
import tomllib
from pathlib import Path

BRIEF = ".aldente/owner.toml"
SECTIONS = {"what": "what it is", "who": "who uses it", "why": "why it exists", "state": "what works and what is broken now",
            "heading": "where it is going next", "limits": "what is off-limits"}
GUESS = re.compile(r"\b(probably|maybe|might|perhaps|likely|i think|unknown|tbd|todo|valószínűleg|talán|szerintem|nem tudom)\b|\?", re.I)
KINDS = 'file:line, commit <sha>, ran: <command> -> <output line>, or person: "<their words>"'


def evidence_problem(root, ev):
    """None when one evidence item resolves, else why it does not."""
    ev = str(ev).strip()
    if re.fullmatch(r'person: ".{3,}"', ev) or re.fullmatch(r"ran: .+ -> .+", ev):
        return None
    if m := re.fullmatch(r"commit ([0-9a-f]{7,40})", ev):
        found = subprocess.run(["git", "cat-file", "-e", m.group(1) + "^{commit}"], cwd=root, capture_output=True).returncode == 0
        return None if found else f"{m.group(1)} is not a commit in this repo"
    if m := re.fullmatch(r"(.+):(\d+)", ev):
        path = (Path(root) / m.group(1)).resolve()
        if not path.is_relative_to(Path(root).resolve()):
            return f"{m.group(1)} is outside the repo"
        if not path.is_file():
            return f"{m.group(1)} does not exist"
        n = len(path.read_text(errors="replace").splitlines())
        return None if 1 <= int(m.group(2)) <= n else f"{ev} is past the end of {m.group(1)} ({n} lines)"
    return f'"{ev[:60]}" is not {KINDS}'


def section_gaps(root, name, sec):
    sec = sec if isinstance(sec, dict) else {}
    says, evidence = str(sec.get("says", "")).strip(), sec.get("evidence") or []
    if not says:
        return [f"{name}: says nothing ({SECTIONS.get(name, 'a bet needs its why')})"]
    gaps = [f'{name}: "{says[:60]}" reads as a guess'] if GUESS.search(says) else []
    gaps += [] if evidence else [f"{name}: no evidence"]
    return gaps + [f"{name}: {why}" for why in (evidence_problem(root, e) for e in evidence) if why]


def bet_gaps(root, bets):
    """The ranked next bets: at most 5, each with its why, evidence and a size of 400 changed lines or fewer (Q5)."""
    gaps = [f"{len(bets)} bets: keep 5 or fewer"] if len(bets) > 5 else []
    for i, bet in enumerate(bets, 1):
        bet = bet if isinstance(bet, dict) else {}
        label = f"bet {i} ({str(bet.get('title', '?'))[:40]})"
        gaps += section_gaps(root, label, {"says": bet.get("why"), "evidence": bet.get("evidence")})
        size = bet.get("size")
        gaps += [] if isinstance(size, int) and 0 < size <= 400 else [f"{label}: size {size!r} is not 1 to 400 changed lines"]
    return gaps


def text_items(values):
    return isinstance(values, list) and bool(values) and all(isinstance(v, str) and v.strip() for v in values)


def journey_gaps(journeys):
    if not isinstance(journeys, list):
        return ["journey: use [[journey]] entries"]
    gaps = []
    for i, journey in enumerate(journeys, 1):
        if not isinstance(journey, dict):
            gaps.append(f"journey {i}: use a [[journey]] entry")
            continue
        title = journey.get("title")
        if not isinstance(title, str) or not title.strip():
            gaps.append(f"journey {i}: title needs text")
        if "check" in journey and (not isinstance(journey["check"], str) or not journey["check"].strip()):
            gaps.append(f"journey {i}: check needs a configured check name")
        for field in ("steps", "expect"):
            if not text_items(journey.get(field)):
                gaps.append(f"journey {i}: {field} needs a non-empty list of text entries")
    return gaps


def template():
    head = f"# {BRIEF}: the owner brief (aldente-own). Evidence is {KINDS}.\n"
    body = "".join(f'\n[{n}]  # {what}\nsays = ""\nevidence = []\n' for n, what in SECTIONS.items())
    journey = '\n# [[journey]]  # optional, document a user flow\n# title = "Edit profile"\n# steps = ["Save a new name", "Reload"]\n# expect = ["The new name remains"]\n'
    return head + body + journey + '\n[[bet]]  # up to 5, best first\ntitle = ""\nwhy = ""\nevidence = []\nsize = 0\n'


def run(root):
    path = Path(root) / BRIEF
    if not path.exists():
        print(f"no owner brief at {BRIEF}: map mode. Fill this in from the code, git history and the person:\n\n{template()}")
        return 1
    try:
        brief = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as e:
        print(f"{BRIEF}: {e}")
        return 1
    gaps = [g for name in SECTIONS for g in section_gaps(root, name, brief.get(name))]
    gaps += journey_gaps(brief.get("journey", [])) + bet_gaps(root, brief.get("bet") or [])
    for g in gaps:
        print("gap  " + g)
    if gaps:
        print("map mode: close each gap from the code and git history (aldente-map); ask the person once, as "
              "Decision needed (A5:scope), only for what the code cannot tell.")
        return 1
    print("ready: owner brief passed its checks. Owner mode starts when the person hands the repo over (OW5).")
    return 0
