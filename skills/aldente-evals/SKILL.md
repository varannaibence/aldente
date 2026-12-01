---
name: aldente-evals
description: Quality gates for product features that call an LLM. A golden set of cases with deterministic checks, an LLM judge trusted only after it agrees with human labels, and a ratchet so no case that passed may fail after a prompt or model change. Use when code calls a language model, or a prompt, model, tool or retrieval setup changes.
---

# aldente-evals

`aldente eval <suite.jsonl>` runs `[evals] cmd` once per case (`runs` times, majority wins) with the case input on stdin, and checks the output. A run case holds `id`, `input` and `checks`: `contains`, `not_contains`, `regex`, `json_keys`, `max_chars`, `judge` (a yes/no rubric question).

A calibration case holds `id`, `input`, `output`, `judge` and a human `label` (true or false). The judge (`[evals] judge`, an agent command) counts only while it agrees with the human labels on at least `min_agreement` (0.9) of the calibration cases. `--record` saves which cases pass to `.aldente/evals/<suite>.json`; after that any case that passed and now fails is a FAIL.

## Rules

- EV1 Every LLM feature gets a suite before its prompt is tuned: 20 or more real inputs from logs, tickets or the person (with consent, personal data removed), covering the common case, the edge cases and the inputs it must refuse.
- EV2 Check deterministically first: required facts (`contains`), forbidden promises (`not_contains`), format (`json_keys`, `regex`), length (`max_chars`). Use `judge` only for what no string check can see, and ask one yes/no question per check.
- EV3 Trust a judge only after calibration: 10 or more calibration cases a human labelled, both passes and failures. Below `min_agreement` the judge checks fail, and the fix is a sharper rubric or a stronger judge model, never a lower threshold.
- EV4 The judge comes from another model family than the one under test when one is installed, and sees the input, the output and the rubric, never the expected answer's wording.
- EV5 Run every case 3 times when the feature samples (temperature above 0); a case passes on 2 of 3. Report the pass rate per check, not one overall score.
- EV6 Every prompt, model, temperature, tool or retrieval change runs the suite before merge. A case that passed before and fails now blocks; a human records the new baseline (`--record`) only after reading the diff of outputs.
- EV7 A bad answer someone reports becomes a case first (failing), then the fix. The suite only grows.
- EV8 Pin the model version string in config, never an alias that moves, and put the model id in the eval report.
- EV9 Keep costs visible: print cases, runs and judge calls per suite run, and keep the suite small enough to run on every change (split a slow nightly suite from the per-change one).

## Don't

- Judging "is this a good answer?" with no rubric.
- Lowering `min_agreement` because the judge disagrees with people.
- A suite of 5 happy-path inputs written by the engineer.
- Switching `gpt-x-latest` and shipping because two manual tries looked fine.

## Example

```text
evals/llm/refunds.jsonl
{"id": "window", "input": "Can I return shoes after 40 days?", "checks": {"contains": ["30 days"], "not_contains": ["guarantee"], "judge": "Does the answer say no and point to the 30-day window?"}}
{"id": "cal-1", "input": "Return after 10 days?", "output": "Yes, within 30 days of delivery.", "judge": "Does the answer say yes and cite the 30-day window?", "label": true}

$ aldente eval evals/llm/refunds.jsonl
judge agreement 11/12 (92%, needs 90%)
GATE eval/window FAIL | WHAT not_contains 'guarantee' failed in 2 of 3 runs | WHERE evals/llm/refunds.jsonl | FIX ... 
PASS eval: 23/24 cases (contains 24/24, not_contains 23/24, judge 22/24)
```

## Done when

- The suite has real inputs, deterministic checks and a calibrated judge.
- `aldente eval` shows no case that passed in the baseline failing now.
- The report names the model id, the pass rate per check and the cost of the run.
