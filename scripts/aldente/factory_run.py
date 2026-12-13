"""Per-run evidence and reported agent usage. The day ledger stays the human summary."""
import json
import math
import tempfile
import time
from dataclasses import replace
from pathlib import Path
from threading import Lock

import afk_agents as ag
import gitdiff


def reported_usage(path):
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    result = {}
    for key in ("input_tokens", "output_tokens", "cost_usd"):
        value = data.get(key)
        kind = (int, float) if key == "cost_usd" else (int,)
        if type(value) in kind and 0 <= value < math.inf:
            result[key] = value
    models = data.get("model_ids")
    if isinstance(models, list) and models and all(isinstance(model, str) and model for model in models):
        result["model_ids"] = sorted(set(models))
    return result or None


class Evidence:
    def __init__(self, root, hours, timeout):
        self.started = time.monotonic()
        self.deadline = self.started + hours * 3600
        self.timeout = timeout
        common = gitdiff.git(root, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        runs = Path(common) / "aldente" / "afk" / "runs"
        runs.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="run-", dir=runs))
        self.lock = Lock()

    def event(self, event, **fields):
        with self.lock, (self.dir / "events.jsonl").open("a") as out:
            out.write(json.dumps({"event": event, **fields}, ensure_ascii=False) + "\n")

    def check(self, name, sha, status, output):
        with tempfile.NamedTemporaryFile(mode="w", prefix=name + "-", suffix=".log", dir=self.dir, delete=False) as log:
            log.write(output)
        self.event("check", name=name, sha=sha, exit_code=status, log=Path(log.name).name)

    def agent(self, request, role):
        started = time.monotonic()
        remaining = self.deadline - started
        if remaining <= 0:
            self.event("limit", role=role, reason="run deadline")
            return None, "aldente: run deadline reached before model call", 124
        request = replace(request, timeout=min(request.timeout, self.timeout, remaining))
        with tempfile.TemporaryDirectory(prefix="aldente-usage-") as temp:
            usage = Path(temp) / "usage.json"
            data, output, status = ag.execute(request, usage)
            self.event("agent", role=role, seconds=round(time.monotonic() - started, 3), exit_code=status,
                       prompt_bytes=len(request.prompt.encode()), usage=reported_usage(usage))
        return data, output, status

    def finish(self, status, base):
        rows = [json.loads(line) for line in (self.dir / "events.jsonl").read_text().splitlines()]
        calls = [r for r in rows if r["event"] == "agent"]
        costs = [r["usage"]["cost_usd"] for r in calls if r["usage"] and "cost_usd" in r["usage"]]
        kept = [r["sha"] for r in rows if r["event"] == "candidate" and r["status"] == "kept"]
        total = math.fsum(costs) if len(costs) == len(calls) else None
        self.event("finish", exit_code=status, sha=kept[-1] if kept else base, accepted=len(kept),
                   seconds=round(time.monotonic() - self.started, 3), agent_calls=len(calls), priced_calls=len(costs),
                   cost_usd=total, cost_per_kept_usd=total / len(kept) if total is not None and kept else None)
        print(f"aldente evidence: {self.dir / 'events.jsonl'}")
