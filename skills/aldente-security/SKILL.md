---
name: aldente-security
description: Security pass for changes that touch auth, user input, money, files or outbound requests. A short threat model, an authorization matrix test, APIs that are safe by construction, and aldente security running gitleaks, osv-scanner and semgrep on new code. Use when a change touches login, permissions, payments, uploads, queries, webhooks or secrets.
---

# aldente-security

`aldente security [--require]` runs installed scanners: gitleaks on new commits (secrets), osv-scanner on lockfiles (vulnerable dependencies, plus licenses when `[security].licenses` is set), semgrep on new code. A missing scanner prints a SKIP line with its install command; `--require` turns that into a FAIL. Commands are overridable in `[security]`.

With `[security].licenses` set, the OSV scan runs once as direct argv with the allowlist inserted after the scan mode. Custom overrides keep their targets and `--config`, but must be simple `osv-scanner` argv without shell operators, expansion, offline mode or a conflicting `--licenses` flag; unsupported overrides fail closed. Disabling the OSV scanner while setting an allowlist is rejected.

Add `security = "aldente security"` to `[commands]` to run it in `aldente ci`.

## Rules

- SC1 For a change at a trust boundary (login, roles, payments, uploads, webhooks, anything taking user input or fetching a URL), write a threat model of 3 lines in the reply: who can call it, what they control, what they could reach that they should not.
- SC2 Prove authorization with a matrix test: every role (anonymous, user, another tenant's user, admin) against every changed endpoint or action, each expected allowed or denied. Another tenant's id in the URL or body must be denied (IDOR).
- SC3 Validate input at the boundary with a schema (type, length, range, format) and reject what fails. Never trust a client-side check alone.
- SC4 Build queries, shell calls, HTML and file paths only through APIs that keep data out of the code: parameterized SQL, argv lists, escaping templates, path joins checked to stay inside their root. String-built SQL, shell or HTML is a blocking finding.
- SC5 Secrets come from the environment or a secret manager, never the repo, a log line, an error message or a client bundle. A leaked secret is rotated first, then removed from history.
- SC6 Outbound requests to a URL a user supplied go through an allowlist of hosts and schemes, with redirects off or re-checked (SSRF).
- SC7 Uploads: check size and type by content, store outside the web root under a generated name, serve with `Content-Disposition` and a safe `Content-Type`.
- SC8 Sessions and tokens: short expiry, rotation on privilege change, revocation that works, rate limits and lockout on login, reset and verification endpoints.
- SC9 A security fix starts with a failing exploit test (V5), and the threat model line it answers goes in the commit message.
- SC10 Set `[security].licenses` to the project's SPDX allowlist. New dependencies pass `aldente security` before they land; a vulnerability with a fixed version is fixed, and a license outside the allowlist is removed, overridden in the scanner config with a reason, or escalated as A4 legal.
- SC11 Dependency updates are a lifecycle, not a drive-by: exact versions plus the lockfile, one update concern per commit, security fixes ahead of feature work, routine updates at the cadence the project chooses, and no unreviewed major or install-script change.
- SC12 A dependency has an owner and a retirement path. Remove it when it is unused, unmaintained, outside the license policy or cheaper to replace than to keep; the commit names the proof (empty usage grep, maintenance evidence, vulnerability or cost).

## Don't

- `f"SELECT * FROM invoices WHERE id = {invoice_id}"`.
- `if user.is_admin or request.args.get("debug")`.
- An endpoint test that only checks the happy path as the owner.
- A webhook handler that does not verify the signature.

## Example

```text
Threat model: POST /invoices/:id/send. Any logged-in user can call it; they control :id and the email body;
they could send another tenant's invoice, or mail anything to anyone from our domain.
Matrix test: owner 200, same-tenant viewer 403, other tenant 404, anonymous 401, admin 200.
$ aldente security
PASS security/gitleaks
PASS security/osv
GATE security/semgrep FAIL | WHAT `semgrep scan ...` exited 1 | ... python.flask.security.injection.tainted-sql-string at src/invoices.py:41
```

## Done when

- Every trust-boundary change has its threat model lines and a matrix test that covers another tenant.
- `aldente security` shows no FAIL, and any SKIP is listed under "Needs you" with its install command.
- No string-built query, shell call or HTML was added.
