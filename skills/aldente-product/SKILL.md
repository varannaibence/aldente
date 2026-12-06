---
name: aldente-product
description: Model real domain rules and let the system decide so the user does less. Use when building a domain feature, form, screen, CLI prompt, setting or error message, or when defining release outcome metrics, evaluating user feedback or deciding whether to keep, iterate or stop an experiment.
---

# aldente-product

## Rules

- E1 Name the expert: `domain.expert` in `aldente.toml`, or infer one ("senior accountant under Hungarian VAT", "clinical pharmacist", "freight planner", "economy designer"). In your reasoning, never in a file, list the domain nouns and their real lifecycle states, the invariants, the standards by name (IFRS, HL7 FHIR, ICD-10, Incoterms, GDPR), and the 5 edge cases that bite professionals.
- E2 Name types, functions and fields in the expert's vocabulary (`LedgerEntry`, `Reversal`, `DoseOrder`, `Consignment`), never `Item`, `Data`, `Record` or `process()`. The domain types file (`domain.model`) is the glossary.
- E3 Use domain-correct defaults: money as integer minor units or decimal with a currency, never float; time as a UTC instant plus an explicit zone for civil dates; quantities with units in the type; distinct ID types; lifecycles as explicit state machines; the real workflow (draft, approved, posted, reversed) instead of CRUD with an edit button.
- E4 Turn every E1 edge case into a test named in the expert's language ("reverse-charge invoice shows zero VAT and the legal note"), or list it as out of scope in the reply. These tests are the spec.
- E5 Before reporting, reread the diff as the expert. Fix whatever they would call naive.
- E6 Never invent regulatory numbers, rates or thresholds. Put them in a data table with a source field. An uncertain legal or safety rule gets the conservative default plus an A5 question.
- U1 Every input must justify itself. In order: derive it from existing data, default it to the most common value, infer it (country gives currency and time zone), defer it until needed, or drop it. Ask the user only when all five fail.
- U2 The common path shows 5 inputs per step at most; the rest sits behind one "More options". Pre-fill every choice and keep it editable. If the team can decide a behavior, decide it; do not ship it as a setting.
- U3 The server is authoritative. It validates, derives, autofills (city from postcode, company from VAT ID) and normalizes liberal input ("+36 30 123 4567"). Client checks only mirror it for instant feedback.
- U4 Show errors at the field, in the user's words, with the fix, and keep what they typed. Autosave drafts. Offer undo instead of a confirm dialog for reversible actions.
- U5 Every view has designed empty, loading (over 300 ms) and error states with a way forward. Keep labels, keyboard operation, focus order and contrast.
- U6 Report required inputs and user decisions on the main flow, before and after your change, as a table.

## Measure release outcomes

Record the decision in the existing release issue or experiment brief. Use [Operate in production](../aldente-release/SKILL.md#operate-in-production) for rollout health.

| When | Record |
|---|---|
| Before building | Name the user problem and the change you expect. Pick one outcome with a denominator, cohort, baseline, target and review date. For an experiment, set the comparison, minimum evidence and guardrail thresholds before exposing users. |
| Before rollout | Verify that events reflect the user journey and retries do not inflate counts. Collect only what the decision needs. Name who will review results and who can disable the experiment if a guardrail breaks. |
| At the review | Compare the outcome for the exposed cohort with the planned baseline or control. Check for missing events, changes in traffic mix and too little data. Compare support reports and interviews from users who completed or abandoned the flow with the measured drop-off. Note who is missing from the feedback. |
| Keep or expand | The outcome met its target, the comparison supports the decision and the guardrails held. Record the evidence and next rollout step. |
| Iterate | The evidence is inconclusive or points to a fixable problem. Record what you learned, the next hypothesis and what would change the decision. |
| Stop | A guardrail was breached or the planned comparison ruled out a worthwhile gain. Disable the experiment through the release runbook and record the reason. |

## Don't

- `total = price * 1.27` in floating point.
- Deleting posted ledger entries instead of reversing them.
- A dose field without a unit and with a silent default.
- A 14-field signup that asks country, currency and time zone separately.
- "Are you sure?" on archive.
- Price validation only in the browser.

## Example

Request: "add a shipping address form".

| | Before | After |
|---|---|---|
| Inputs | name, street, city, postcode, country, phone, currency, time zone | name, postcode + street, phone |
| Derived | none | city from postcode, country from phone prefix, currency and zone from country |
| Errors | "Invalid input" at the top | "Postcode 10 has 4 digits in Hungary, e.g. 1051" at the field |

## Done when

- Every E1 edge case is a passing test or listed as out of scope.
- No money is a float and no time lacks a zone.
- The U6 table shows the user doing less, or the reply explains why not.
