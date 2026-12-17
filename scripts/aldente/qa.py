"""Holdout scenarios and the QA agent. Scenarios are end-to-end user stories kept outside the repo, so no builder can
read them or tune code to them. The QA agent drives the running app like a person (playwright-cli) and the loop checks
its evidence itself: a verdict counts only with a screenshot the agent took, and a scenario that worked may never break."""
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import shutil
import signal
import socket
import stat
import sys
import tempfile
import time
from dataclasses import dataclass, field
from types import SimpleNamespace
import tomllib
from pathlib import Path

import afk_agents as ag
import gitdiff
import ui_audit
import ui_monkey

PNG = b"\x89PNG\r\n\x1a\n"
SCORES = ("functionality", "ux", "visual")
TEMPLATE = '''title = "{title}"
start = "/"   # the path the person starts on
story = """
As a <who>, I <do what> so that <outcome>. Tell it the way a user would tell a colleague, step by step.
"""
expect = [
  "one thing the person sees when it worked, per line",
]
'''


def configured_store(cfg):
    return os.environ.get("ALDENTE_SCENARIOS") or (cfg.get("qa") or {}).get("scenarios")


def store(root, cfg):
    """Linked worktrees share a holdout store. Independent clones get distinct stores."""
    explicit = configured_store(cfg)
    if explicit:
        return Path(explicit).expanduser().resolve()
    common = gitdiff.git(root, "rev-parse", "--path-format=absolute", "--git-common-dir", check=False).strip()
    key = hashlib.sha256(os.fsencode(Path(common or root).resolve())).hexdigest()[:20]
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return (data / "aldente" / "scenarios" / key).resolve()


def existing_store(root, cfg):
    directory = store(root, cfg)
    if not directory.exists() and not configured_store(cfg):
        first = gitdiff.git(root, "rev-list", "--max-parents=0", "HEAD", check=False).split()
        legacy = directory.parent / (first[-1][:12] if first else Path(root).resolve().name)
        if legacy.is_dir():
            raise SystemExit(f"aldente qa: choose the scenarios for this checkout. Move them from {legacy} to {directory}, or set [qa].scenarios explicitly.")
    return directory


def scenarios(root, cfg):
    """Returns (valid scenarios, problems with the others)."""
    d = existing_store(root, cfg)
    out, bad = [], []
    for f in sorted(d.glob("*.toml")) if d.is_dir() else []:
        try:
            s = tomllib.loads(f.read_text())
        except (tomllib.TOMLDecodeError, OSError) as e:
            bad.append(f"{f.name}: {e}")
            continue
        texts = all(isinstance(s.get(k), str) and s[k].strip() for k in ("title", "start", "story"))
        if not texts or not isinstance(s.get("expect"), list) or not s["expect"]:
            bad.append(f"{f.name}: needs title, start, story and a non-empty expect list")
            continue
        out.append({"id": f.stem, **{k: s[k] for k in ("title", "start", "story", "expect")}})
    return out, bad


def hidden(path, root, cfg):
    """True when path is inside the holdout store, or a directory that contains it."""
    if not path:
        return False
    p, s = Path(path).expanduser().resolve(), store(root, cfg)
    return p == s or s in p.parents or p in s.parents


@contextlib.contextmanager
def locked(directory):
    """Serialize use of an explicitly shared holdout directory before any scenario reads or chmod."""
    if not directory.is_dir():
        yield
        return
    lock = directory.with_name(directory.name + ".lock")
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"aldente qa: the scenario store is already in use: {directory}") from None
        yield


@contextlib.contextmanager
def sealed(d):
    """Make the store unreadable for the run (agents run as the same user); the mode comes back afterwards."""
    if not d.is_dir():
        yield
        return
    mode = stat.S_IMODE(d.stat().st_mode)
    os.chmod(d, 0)
    try:
        yield
    finally:
        os.chmod(d, mode)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def app(cfg):
    """(serve command or None, url) with {port} filled in, or None when the project has no web app to test."""
    q, ui = cfg.get("qa") or {}, cfg.get("ui") or {}
    url = q.get("url") or (ui.get("urls") or [None])[0]
    if not url:
        return None
    serve, port = q.get("serve") or ui.get("serve"), str(free_port())
    return (serve.replace("{port}", port) if serve else None), url.replace("{port}", port)


@contextlib.contextmanager
def running(cfg, cwd):
    """Start the app from cwd and yield its url; stop it afterwards."""
    serve, url = app(cfg)
    proc = ui_audit.serve(serve, url, cwd=cwd) if serve else None
    try:
        yield url
    finally:
        if proc:
            os.killpg(proc.pid, signal.SIGKILL)


def brief(template, url, contract, scens):
    return template.format(url=url, contract=json.dumps(contract, ensure_ascii=False), scenarios=json.dumps(scens, ensure_ascii=False))


def shown(item, box):
    """A verdict counts only with a PNG screenshot the agent wrote inside its own box."""
    for s in item.get("screenshots") or []:
        p = (box / str(s)).resolve()
        if box.resolve() in p.parents and p.is_file() and p.read_bytes()[:8] == PNG:
            return True
    return False


def passed(data, key, flag, box):
    return {str(x.get("id")) for x in data.get(key) or [] if isinstance(x, dict) and x.get(flag) is True and shown(x, box)}


@dataclass
class Exam:
    """What one QA verdict is judged against."""
    checks: list
    scenarios: list
    before: set = field(default_factory=set)
    min_score: int = 7


def judge(data, exam, box):
    """Returns (problems for the builder, satisfied scenario ids). Never names what a hidden scenario does."""
    if not isinstance(data, dict):
        return ["the QA agent gave no verdict, so the change counts as untested"], set()
    contract, min_score = exam.checks, exam.min_score
    sat = passed(data, "scenarios", "satisfied", box) & {s["id"] for s in exam.scenarios}
    problems = []
    lost = sorted(exam.before - sat)
    if lost:
        problems.append(f"{len(lost)} hidden user scenario(s) that worked before no longer work")
    open_checks = [c["check"] for c in contract if c["id"] not in passed(data, "criteria", "pass", box)]
    problems += [f"definition of done not met: {c}" for c in open_checks]
    scores = data.get("scores") if isinstance(data.get("scores"), dict) else {}
    low = [f"{k} {scores.get(k)}" for k in SCORES if not isinstance(scores.get(k), (int, float)) or scores[k] < min_score]
    if low:
        problems.append(f"QA scores under {min_score}/10: {', '.join(low)}")
    bugs = [b for b in data.get("bugs") or [] if isinstance(b, dict) and b.get("severity") == "blocking"]
    problems += [f"blocking bug: {b.get('title')}. Steps: {b.get('steps')}. Expected {b.get('expected')}, saw {b.get('actual')}" for b in bugs]
    return problems, sat


def report(root, cfg, data, sat, scens):
    """Print only ids and counts (an agent may be reading); the full verdict goes into the hidden store."""
    d = store(root, cfg) / "reports"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{datetime.datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False))
    print(f"satisfied {len(sat)}/{len(scens)}: " + ", ".join(f"{s['id']} {'ok' if s['id'] in sat else 'FAIL'}" for s in scens))
    print(f"full verdict (hidden from agents): {path}")


def new(root, cfg, title):
    d = existing_store(root, cfg)
    d.mkdir(parents=True, exist_ok=True)
    slug = "-".join(w for w in "".join(ch.lower() if ch.isalnum() else " " for ch in title).split())[:50] or "scenario"
    f = d / f"{slug}.toml"
    if f.exists():
        print(f"{f} exists; edit it")
        return 1
    f.write_text(TEMPLATE.replace("{title}", title.replace('"', "'")))
    print(f"wrote {f}\nEdit it in your own editor. Builders, scouts and reviewers never receive it; the QA agent receives the scenario text when it runs.")
    return 0


def listing(root, cfg):
    scens, bad = scenarios(root, cfg)
    print(f"{store(root, cfg)}: {len(scens)} scenario(s)" + (": " + ", ".join(s["id"] for s in scens) if scens else ""))
    for b in bad:
        print(f"WARN {b}")
    return 1 if bad else 0


# The afk loop's QA phase. ctx is afk_loop.Ctx: cfg, wt, scratch, agents, qa state and ask() for one agent call.

def ask_qa(ctx, template, contract, cwd_app, box):
    """Run the app from cwd_app and hand the QA agent the checks and the hidden scenarios. Returns its verdict or None."""
    with running(ctx.cfg, cwd_app) as url:
        data, _ = ctx.ask(ctx.agents["qa"], brief(template, url, contract, ctx.qa["scenarios"]), box, ctx.profiles["qa"])
    return data


def baseline(ctx, briefs):
    """Which scenarios already work on the base commit. Raises SystemExit when QA cannot give a verdict there."""
    box = Path(ctx.scratch) / "qa-base"
    box.mkdir()
    data = ask_qa(ctx, briefs["qa"], [], ctx.wt, box)
    if not isinstance(data, dict):
        raise SystemExit("the QA agent gave no verdict on the base app; check `aldente qa run` by hand")
    return passed(data, "scenarios", "satisfied", box) & {s["id"] for s in ctx.qa["scenarios"]}


def monkey_candidates(ctx, steps=40, seeds=(1, 2, 3)):
    """Bugs a seeded random walk finds in the running base app. Skipped, with a warning, when Playwright is missing."""
    try:
        with running(ctx.cfg, ctx.wt) as url:
            runs = ui_monkey.explore(ctx.wt, [url], [[1440, 900], [390, 844]], steps, list(seeds))
    except (RuntimeError, OSError, ValueError, KeyError) as e:
        print(f"WARN random-use pass skipped: {e}", file=sys.stderr)
        return []
    return ui_monkey.candidates(runs, steps)


def contract(ctx, briefs, cand):
    """The QA agent writes the definition of done before the builder starts; the builder cannot weaken it."""
    serve_url = app(ctx.cfg)
    text = briefs["contract"].format(url=serve_url[1] if serve_url else "the app", candidate=json.dumps(cand, ensure_ascii=False))
    data, _ = ctx.ask(ctx.agents["qa"], text, Path(ctx.scratch), ctx.profiles["qa"])
    items = data.get("criteria") if isinstance(data, dict) else None
    good = [{"id": str(c.get("id") or f"c{i + 1}"), "check": str(c["check"])} for i, c in enumerate(items or []) if isinstance(c, dict) and c.get("check")]
    return good[:6]


def check(ctx, briefs, checks):
    """QA on the committed change in the running app. Returns (problems for the builder, whether QA gave a verdict)."""
    box = Path(ctx.scratch) / f"qa-{len(list(Path(ctx.scratch).glob('qa-*')))}"
    box.mkdir()
    data = ask_qa(ctx, briefs["qa"], checks, ctx.wt, box)
    min_score = int((ctx.cfg.get("qa") or {}).get("min_score", 7))
    problems, sat = judge(data, Exam(checks, ctx.qa["scenarios"], ctx.qa["baseline"], min_score), box)
    if not problems:
        ctx.qa["baseline"] |= sat
    ctx.qa["last"] = f"qa {len(sat)}/{len(ctx.qa['scenarios'])}"
    return problems, isinstance(data, dict)


def holdout(root, cfg):
    """The hidden scenarios and whether QA runs. Raises SystemExit when scenarios exist but no app can be started."""
    scens, bad = scenarios(root, cfg)
    for b in bad:
        print(f"WARN skipping scenario {b}", file=sys.stderr)
    on = bool(app(cfg))
    if scens and not on:
        raise SystemExit("holdout scenarios exist but [qa] has no url (and serve) to run the app; set them in aldente.toml")
    if on and not ag.confine():
        print("WARN no sandbox-exec: hidden scenarios are protected by file permissions and the hook only", file=sys.stderr)
    return scens, on


def run_once(root, cfg, a, briefs):
    """`aldente qa run`: the QA agent tests the app as checked out now against the hidden scenarios. Prints ids only."""
    root = Path(root).resolve()
    with locked(store(root, cfg)):
        return _run_once(root, cfg, a, briefs)


def _run_once(root, cfg, a, briefs):
    scens, on = holdout(root, cfg)
    if not on or not scens:
        print("aldente qa run: needs [qa] url (and serve) in aldente.toml and at least one scenario (`aldente qa new <title>`)")
        return 2
    profile = ag.confine(read_deny=[store(root, cfg)], write_deny=[root])
    commands = ag.configured_commands("qa", a, cfg.get("afk") or {}) or ag.installed_commands("qa")
    working, broken = ag.probe("qa", commands, root, profile, evidence=None)
    if not working:
        detail = "\n  " + "\n  ".join(broken) if broken else ""
        print("aldente qa run: no working QA command. Set [afk].qa or use --qa." + detail)
        return 1
    deadline = time.time() + a.timeout
    ask = lambda cmd, text, cwd, prof=None: ag.call(cmd, text, cwd, max(1, deadline - time.time()), prof)[:2]
    ctx = SimpleNamespace(cfg=cfg, agents={"qa": working[0]}, profiles={"qa": profile}, qa={"scenarios": scens}, ask=ask)
    box = Path(tempfile.mkdtemp(prefix="aldente-qa-")).resolve()
    try:
        with sealed(store(root, cfg)):
            data = ask_qa(ctx, briefs["qa"], [], root, box)
        problems, sat = judge(data, Exam([], scens, set(), int((cfg.get("qa") or {}).get("min_score", 7))), box)
        report(root, cfg, data if isinstance(data, dict) else {"raw": "no verdict"}, sat, scens)
    finally:
        shutil.rmtree(box, ignore_errors=True)
    return 0 if not problems and len(sat) == len(scens) else 1
