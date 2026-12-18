# Savoure — Agent Instructions

This file defines repository-wide working rules for coding agents. It is a workflow guide, not a complete product specification and not authorization to implement the entire roadmap.

## 1. Communication

- Communicate with the user in Ukrainian. Ukrainian may be written in Cyrillic or Latin transliteration; interpret both as Ukrainian.
- Write repository instructions, code comments, and technical documentation intended for agents in English unless a specific document or the user requests another language.
- Before changing behavior, establish the task scope and the relevant specifications. Ask only when a material product, security, data, or architecture decision cannot be inferred safely.

## 2. Start every task by checking context

1. Read this file and any `AGENTS.md` in directories relevant to the task.
2. Read the root `README.md` for the project overview and setup.
3. Read only the relevant specifications in `spec/`; use `spec/README.md` as the index.
4. Inspect the current implementation, related tests, migrations, and repository status before editing. Preserve existing uncommitted changes as the user's work.
5. Identify the acceptance criteria, affected modules, reusable logic, and relevant security and data risks.
6. Do not rely on roadmap checkmarks or documentation claims as proof that a feature exists. Verify the current code.

Treat the project as an unverified starting point, not as a completed or empty
project: existing code and data must be preserved, and no feature is presumed
implemented, correct, secure, or absent until inspected. A separate request is
required before undertaking a project-wide audit or remediation.

## 3. Source of truth and conflicting requirements

Use this order when interpreting requirements:

1. The user's direct request for the current task.
2. This file and relevant nested `AGENTS.md` files.
3. The relevant module specification in `spec/`.
4. The project overview and setup in `README.md`.
5. Current implementation, comments, and roadmap as evidence of current behavior, not automatic permission to change it.

Specifications may describe a target state that the current application has not reached. Do not implement unrelated roadmap items or assume every target-state requirement belongs to the current task.

If relevant instructions conflict, or a requested change depends on an unresolved product or architecture decision:

- Do not silently choose, invent a requirement, or hide the conflict.
- Explain the conflicting statements, practical consequence, and decision needed.
- Continue only with work that does not depend on that decision.

## 4. Scope and implementation discipline

- Make the smallest complete change that satisfies the task's acceptance criteria.
- Search for existing models, services, views, forms, templates, JavaScript, and tests before adding logic.
- Reuse the established implementation when appropriate. Keep each business rule in one authoritative place; do not copy it across views, models, templates, JavaScript, or background commands.
- Do not add a dependency, framework, abstraction layer, generalized refactor, or feature outside the requested scope without a clear need and user authorization where the change is material.
- Preserve existing routes, interfaces, design, data, roles, permissions, and state transitions unless the task explicitly requires a change.
- Do not edit unrelated user changes or rewrite existing history.
- Never commit, push, deploy, or start the next planned iteration without the user's explicit approval.

### Task contract and evidence

Before editing, identify the requested outcome, acceptance criteria, explicit
non-goals, relevant specifications, and affected files. When a material decision
cannot be inferred safely, ask the user instead of choosing it silently. Do not
treat a target specification or an example as permission to implement unrelated
features. Use the task template when it helps record this contract.

For each acceptance criterion, identify how it will be verified and report the
result with concrete evidence. Check the actual user-visible or server-side
behavior requested, not only an internal helper or a passing existing test.
Review the final diff for unrelated changes and preserve the user's work. If a
criterion cannot be verified or a check fails, report it as unresolved rather
than declaring the task complete.

Add focused tests for behavior introduced or fixed by the authorized task.
Where applicable, exercise real HTTP routes, allowed and denied direct requests,
and relevant state transitions. Existing tests are not proof of untested
behavior; SQLite results are not proof of PostgreSQL concurrency behavior.
Do not add tests or fix application behavior outside the approved iteration.

### Automation and Git

CI checks are evidence only for what they actually execute; a green check does
not prove task compliance, security, or production readiness. Use isolated test
databases and email backends; do not load local or production credentials or
send real email. Disable provider-specific API delivery as well as SMTP in
tests, since replacing Django's email backend alone may not disable an API
client. Never test against real user data.

Use a task branch and a pull request for changes destined for the protected
main branch. Before creating or switching branches, inspect the worktree and
preserve uncommitted changes; ask if they would conflict. The author cannot
approve their own pull request. The owner has authorized the proposed
automatic merge workflow for their own eligible pull requests, subject to
GitHub's required checks, approval, and resolved review conversations. Copilot
approval is not human approval; the owner reviews and resolves comments.
Do not claim that protection, automatic merging, or review is enforced until
verified on GitHub.

The local pre-commit hook checks staged content, not whether the task was
understood correctly. Do not bypass, disable, or weaken hooks, tests, CI, branch
protection, or review requirements without explicit user authorization. If a
check is missing or fails, stop and report it rather than silently proceeding.
Do not configure branch protection, commit, push, manually merge, or deploy
without the user's authorization for that action. The automatic merge workflow
is authorized only within the scope described above, once separately approved
for publication. Report unavailable checks and repository settings rather than
presenting them as enabled.

Agents must not resolve, dismiss, hide, or delete pull request review
comments, conversations, or reviews through the UI, API, CLI, or automation.
Only the repository owner decides whether to resolve review conversations.
Agents may address feedback and report evidence, but must leave conversations
open for the owner.

## 5. Security requirements

Security-sensitive work includes authentication, authorization, sessions, user or staff data, uploads, administration, email, payments, and public endpoints that change state.

Before implementing a security-sensitive change:

1. Identify the assets, trust boundaries, entry points, and actors involved.
2. Enumerate relevant threats and concrete abuse scenarios.
3. Map each threat to a specific, verifiable mitigation in the server-side implementation.
4. Add or update tests for allowed and denied behavior, including direct requests that bypass the UI.
5. Record residual risks or operational limitations in the relevant specification.

At minimum, assess whether the change introduces or affects:

- unauthenticated access, privilege escalation, broken object-level authorization (IDOR), or excessive permissions;
- CSRF, XSS, SQL injection, mass assignment, unsafe redirects, or untrusted HTML/JavaScript;
- session theft, fixation, replay, or sessions that remain valid after password, role, or account-block changes;
- brute force, enumeration, spam, abuse, or missing rate limits;
- exposure of credentials, personal data, tokens, or internal errors in Git, responses, logs, or diagnostics;
- malicious or oversized uploads, false file types, path traversal, symlinks, or unsafe media serving;
- duplicate requests, race conditions, replayed webhooks, or inconsistent concurrent state changes;
- insecure transport, cookie flags, security headers, CORS, host validation, or production configuration;
- data loss, unauthorized disclosure, or unsafe migration and backup behavior.

General safeguards:

- Never hard-code or expose secrets, passwords, tokens, private keys, or personal data. Do not read or print `.env` contents.
- Enforce authorization on the server for every sensitive action and object. Hiding UI controls is not access control.
- Keep Django template autoescaping enabled. Do not put untrusted data into HTML or JavaScript with `innerHTML` or equivalent unsafe sinks.
- Use Django ORM or parameterized SQL. Define explicit form fields and validate input server-side.
- Do not claim OWASP/GDPR certification or security guarantees unsupported by specific evidence.
- Consult `spec/spec-security-infra.md` and relevant role/module specifications. Security specifications must document each applicable risk, attack scenario, mitigation, verification, and residual limitation. If a necessary security requirement is missing or ambiguous, identify that gap instead of inventing a system-wide design.

## 6. Database, migrations, and user data

- Before changing a model, inspect its forms, services, admin, background tasks, data relationships, and tests.
- Create migrations for required model changes; do not rewrite applied migration history without a specific, justified need.
- Never run destructive database operations or migrations against production or a database containing real user data.
- Do not delete, reset, overwrite, or silently transform the existing Superadmin, users, reservations, content, media, or database.
- For a data migration, first document a backward-safe plan and a way to validate it on an isolated copy or fixture.
- SQLite is not sufficient evidence for PostgreSQL-specific locking, partial constraints, concurrency, or transaction behavior.

## 7. Email, payments, and other external effects

- For email work, follow `spec/spec-mail.md`. Use the repository's outbox and retry design where specified. Tests must use an isolated backend and must not send real messages.
- Do not send real emails, contact external services, create charges or refunds, or trigger deployment as part of local verification.
- Payment and purchase behavior is financially sensitive. Do not implement or alter cart, order, cancellation, refund, or payment-state behavior without an explicit task and an applicable specification.
- Payment specifications must define server-verified provider results, authenticated webhooks, replay protection, idempotency, allowed state transitions, delayed or ambiguous outcomes, reconciliation, price and owner validation, and safe retention of provider identifiers.
- Never store card numbers, CVV values, payment credentials, or provider secrets in this application, logs, tests, or Git. A browser redirect to a success page is not proof of payment.

## 8. Repository documentation

- `README.md` is the project overview and developer setup guide.
- `spec/README.md` is the index of module specifications and the workflow summary.
- Detailed behavior belongs in the relevant specification under `spec/`, not in a second monolithic copy.
- When adding a module specification, update `spec/README.md` with its purpose and when an agent should read it.
- Keep specifications focused. As applicable, state scope, actors, behavior, states and transitions, validation, authorization, failure handling, security risks and mitigations, and verification criteria.
- Do not maintain a root-level `SPECS.md` as a second monolithic copy of the modular specifications. If requirements appear in multiple places, identify the authoritative file and update references rather than maintaining divergent copies.

Use `spec/README.md` to discover current module specifications and read only
those relevant to the task. Treat observations in specifications, including
the threat model, as leads to verify rather than proof of current behavior.
For a future module without a specification, follow the direct task and this
file; call out missing decisions that materially affect the design.

## 9. Iteration, verification, and STOP gate

Treat each explicitly scoped implementation iteration as a complete unit of work. Before every PR and at the end of every iteration:

1. **Pre-PR Adversarial / Red-Team Self-Review:** actively try to break your own diff across adjacent files and entry points:
   - Check cross-file auth/RBAC bypasses (e.g., `/staff/login/`, `/backstage/`, API endpoints, `is_superuser`/`is_staff` desync, Django Groups, profile-less users, blocked/inactive accounts).
   - Check object-level authorization (IDOR), forged POST/bulk-action payloads, invalid state transitions, and missing session revocation on role/password/block changes.
   - Check concurrency and data integrity (`transaction.atomic()`, `select_for_update()`, DB `CheckConstraint`/`UniqueConstraint`, idempotency races, backward-safe migrations).
   - Check frontend/template hygiene (no raw `|safe` or `innerHTML` with untrusted data, no inline `style="..."` outside dynamic floor-plan coordinates, no native `alert()`/`confirm()`/`prompt()`, `rel="noopener noreferrer"` on every `target="_blank"`).
   - Check rate-limiting, TOTP MFA boundaries (where implemented), secret-free audit/error logs, and `manage.py check --deploy` under production env settings.
2. Review the diff against every acceptance criterion.
3. Run the project test suite: `uv run python manage.py test`.
4. Run Ruff: `uv run ruff check .`.
5. Report the exact result of both commands and any holes found & fixed during the adversarial self-review. If a command cannot run or fails, report that without claiming success and explain the blocker or failure.
6. Stop and provide a concise summary for the user's review.

Do not commit, push, or proceed to the next iteration until the user explicitly approves those actions. User approval to continue authorizes only the scope they approved; it does not authorize unrelated changes.

For documentation-only edits, do not claim application tests validate the documentation. Run the mandated iteration checks when the documentation edit is the completed iteration, and report their limited relevance.

## 10. Completion report

Every completed iteration report must state:

- what changed and why;
- which files changed;
- the result of `uv run python manage.py test` and `uv run ruff check .`;
- any acceptance criteria not met, open decisions, or residual risks;
- that work is stopped at the iteration gate when user review is required.
