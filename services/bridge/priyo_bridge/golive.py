"""Phase 9 — production qualification helpers (go-live gates).

Pure, locally testable checks only. Nothing here deploys anything,
contacts a live provider, or claims a gate has passed. Every check
returns its failures explicitly so a caller can record evidence
instead of asserting success it has not observed.

Sign-in and password recovery are native Zammad's: the bridge holds
no password store and implements no password-reset endpoint. The
tests in ``tests/test_phase9_golive.py`` prove that boundary against
the native test double (the portal only surfaces Zammad's
``user_lost_password`` / ``user_create_account`` flags).
"""

from __future__ import annotations

import hashlib
import json
import re
import statistics
import time
from pathlib import Path

# ---------------------------------------------------------------- gates
# status values: 'local' (verifiable on this VM), 'ci-deferred'
# (needs the final-push CI run), 'blocked' (needs a user-supplied
# input), 'not-run' (needs a staging host / live drill).

GATES = [
    {"id": "G1", "area": "staging-deployment", "status": "not-run",
     "evidence": "docs/STAGING-RUNBOOK.md — procedure only; no staging host exists here"},
    {"id": "G2", "area": "sign-in-and-password-recovery", "status": "local",
     "evidence": "tests/test_phase9_golive.py::test_sign_in_and_password_recovery_are_native_and_flagged"},
    {"id": "G3", "area": "authorisation-matrix", "status": "local",
     "evidence": "tests/test_phase9_golive.py permission-regression tests (roles x actions, test doubles)"},
    {"id": "G4", "area": "core-flows", "status": "local",
     "evidence": "tests/test_phase9_golive.py::test_core_flow_create_reply_close_reopen (test doubles)"},
    {"id": "G5", "area": "upgrade-and-restore-rehearsal", "status": "blocked",
     "evidence": "docs/UPGRADE-RESTORE-REHEARSAL.md — procedure only; the restore drill has NOT been run"},
    {"id": "G6", "area": "capacity-and-load", "status": "local",
     "evidence": "tests/test_phase9_golive.py::test_capacity_smoke_against_test_doubles — smoke only, not a load qualification"},
    {"id": "G7", "area": "security", "status": "local",
     "evidence": "tests/test_phase9_golive.py security-header / config / operator-token tests; live scan deferred to CI/staging"},
    {"id": "G8", "area": "privacy", "status": "local",
     "evidence": "tests/test_phase9_golive.py::test_privacy_masking_for_non_managers — masking only; retention/erasure policy still a blocker"},
    {"id": "G9", "area": "accessibility", "status": "local",
     "evidence": "tests/test_phase9_golive.py::test_accessibility_floor_in_shipped_css — static checks only; live browser pass still open"},
    {"id": "G10", "area": "localisation", "status": "local",
     "evidence": "tests/test_phase9_golive.py::test_localisation_bengali_and_english_core_strings — string checks only; live locale pass still open"},
    {"id": "G11", "area": "go-live-acceptance", "status": "blocked",
     "evidence": "docs/GO-LIVE-ACCEPTANCE.md — UNSIGNED template; signature requires the user and closed blockers"},
]

# ------------------------------------------------------------- blockers
# Each blocker names exactly what the user must supply. Nothing here
# invents a domain, credential, target, or policy value.

GO_LIVE_BLOCKERS = [
    {"id": "B1", "gate": "G1/G5", "title": "Production/staging hostname and DNS",
     "requires": "The real public hostname (e.g. the support subdomain) and confirmation that DNS points at the staging host, plus the ACME/operations email address for certificates."},
    {"id": "B2", "gate": "G1/G5", "title": "Deployment access",
     "requires": "SSH/host access (or the managed-host arrangement) for the staging host and, later, the production host, with the agreed Linux host meeting the OPERATIONS.md preflight floors (Docker Engine + Compose >= 2.24.4, vm.max_map_count=1048576, >= 10 GiB available RAM, >= 20 GiB free disk)."},
    {"id": "B3", "gate": "G3", "title": "Org/team structure",
     "requires": "The real groups, roles and supervisor (manager) role IDs, and who is agent / supervisor / admin — BRIDGE_MANAGER_ROLE_IDS cannot be set from a guess."},
    {"id": "B4", "gate": "G4/G6", "title": "Business hours and holidays",
     "requires": "Confirmed business hours, weekend days and the holiday calendar the SLA clocks (Asia/Dhaka) must use; Phase 5 ships Sun-Thu 09:00-18:00 as a placeholder, not a confirmed schedule."},
    {"id": "B5", "gate": "G4/G6", "title": "Response targets",
     "requires": "Agreed first-response / update / resolution targets per priority (and per channel, if they differ) so SLA policies can be set and capacity judged against them."},
    {"id": "B6", "gate": "G2", "title": "Mail identity",
     "requires": "The official sending identity (from address/domain, reply handling) for outbound mail and password-recovery mail, and confirmation that Zammad's mail settings use it."},
    {"id": "B7", "gate": "G1/G4", "title": "Official provider accounts and permissions",
     "requires": "Non-production WhatsApp Business / Messenger / email provider accounts, numbers/identities and credentials (or their secure handover route), with the scopes the adapters need. No provider is live-connected today."},
    {"id": "B8", "gate": "G6/G7", "title": "AI provider choice and data handling",
     "requires": "Which AI provider (if any) the copilot may call, how its key is held, what customer data may leave Priyo, and the retention policy for prompts/responses. Phase 6 ships a deterministic local provider only."},
    {"id": "B9", "gate": "G8", "title": "Retention rules",
     "requires": "Agreed retention periods for tickets, articles, attachments, quarantine (90 days is the bridge default), audit records, survey/consent records and backups — and the erasure owner for native Zammad identity/tickets."},
    {"id": "B10", "gate": "G6", "title": "Workload",
     "requires": "Expected concurrent agents, tickets/day, messages/day, attachment volume and peak concurrency, so staging load can be run against a real target instead of a smoke number."},
    {"id": "B11", "gate": "G5", "title": "Migration exports",
     "requires": "Exports (or a no-migration decision) from the system Priyo CX replaces, with the agreed cutover scope, so the restore/upgrade rehearsal can reconcile real counts."},
    {"id": "B12", "gate": "G5", "title": "Restore drill not completed",
     "requires": "A scheduled restore drill on an isolated host (docs/UPGRADE-RESTORE-REHEARSAL.md), run by an operator with deployment access, with measured RPO/RTO recorded in docs/GO-LIVE-ACCEPTANCE.md. Checksum verification alone does not close this."},
]

# -------------------------------------------------- authorisation matrix
# Expected HTTP status per role per action, as exercised against the
# native test double in tests/test_phase9_golive.py. Roles:
#   anonymous — no session cookie
#   customer  — ticket.customer, no ticket.agent
#   agent     — ticket.agent, group 1 full, not a manager
#   observer  — ticket.agent, group 1 read-only
#   supervisor— ticket.agent + admin.role, manager (BRIDGE_MANAGER_ROLE_IDS)
# Actions are the bridge routes the regression suite actually calls.

AUTHORISATION_MATRIX = {
    "desk.me": {"anonymous": 401, "customer": 403, "agent": 200, "observer": 200, "supervisor": 200},
    "desk.tickets.list": {"anonymous": 401, "customer": 403, "agent": 200, "observer": 200, "supervisor": 200},
    "desk.ticket.create": {"anonymous": 401, "customer": 403, "agent": 200, "observer": 403, "supervisor": 200},
    "desk.ticket.reply": {"anonymous": 401, "customer": 403, "agent": 200, "observer": 403, "supervisor": 200},
    "desk.ticket.close": {"anonymous": 401, "customer": 403, "agent": 200, "observer": 403, "supervisor": 200},
    "portal.me": {"anonymous": 401, "customer": 200, "agent": 403, "observer": 403, "supervisor": 403},
    "portal.own-ticket": {"anonymous": 401, "customer": 200, "agent": 403, "observer": 403, "supervisor": 403},
    "portal.other-customer-ticket": {"anonymous": 401, "customer": 404, "agent": 403, "observer": 403, "supervisor": 403},
    "workspace.record.create": {"anonymous": 401, "customer": 403, "agent": 403, "observer": 403, "supervisor": 201},
    "workspace.record.update": {"anonymous": 401, "customer": 403, "agent": 403, "observer": 403, "supervisor": 200},
    "workspace.approval.decide": {"anonymous": 401, "customer": 403, "agent": 403, "observer": 403, "supervisor": 200},
    "ops.queue.no-token": {"anonymous": 401, "customer": 401, "agent": 401, "observer": 401, "supervisor": 401},
    "ops.queue.wrong-token": {"anonymous": 401, "customer": 401, "agent": 401, "observer": 401, "supervisor": 401},
    "ops.queue.operator-token": {"anonymous": 200, "customer": 200, "agent": 200, "observer": 200, "supervisor": 200},
    "webhook.bad-signature": {"anonymous": 401, "customer": 401, "agent": 401, "observer": 401, "supervisor": 401},
    "webhook.good-signature": {"anonymous": 202, "customer": 202, "agent": 202, "observer": 202, "supervisor": 202},
}


def expected_status(action: str, role: str) -> int:
    """Expected HTTP status for one matrix cell; raises on an unknown cell."""
    return AUTHORISATION_MATRIX[action][role]


# ------------------------------------------------------- security checks

REQUIRED_BRIDGE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def check_bridge_security_headers(headers) -> list[str]:
    """Failures (empty = pass) for the bridge's own security headers.

    ``headers`` is any case-insensitive mapping (e.g. a response's
    ``.headers``). CSP is checked for presence and for the
    ``default-src 'self'`` anchor rather than an exact string, because
    the widget route legitimately widens it.
    """
    failures = []
    lowered = {k.lower(): v for k, v in headers.items()}
    for name, want in REQUIRED_BRIDGE_HEADERS.items():
        if lowered.get(name.lower()) != want:
            failures.append(f"missing or wrong {name}: {lowered.get(name.lower())!r}")
    csp = lowered.get("content-security-policy", "")
    if "default-src 'self'" not in csp:
        failures.append(f"CSP does not anchor on default-src 'self': {csp!r}")
    if "frame-ancestors" not in csp:
        failures.append("CSP has no frame-ancestors directive")
    if "object-src 'none'" not in csp:
        failures.append("CSP does not set object-src 'none'")
    return failures


def check_caddyfile(text: str) -> list[str]:
    """Failures for the edge (Caddy) configuration text."""
    failures = []
    for needle, why in (
        ('Strict-Transport-Security "max-age=31536000"', "HSTS header"),
        ("X-Content-Type-Options nosniff", "nosniff header"),
        ("Referrer-Policy strict-origin-when-cross-origin", "referrer policy"),
        ("-Server", "Server header removal"),
        ("max_size 55MB", "request-body size cap"),
        ("header_up -Remote-User", "Remote-User header stripping (bridge)"),
        ("header_up -X-Forwarded-User", "forwarded-user header stripping"),
        ("admin off", "Caddy admin endpoint disabled"),
    ):
        if needle not in text:
            failures.append(f"Caddyfile is missing {why}: {needle!r}")
    if "http://" in text and "{$PRIYO_DOMAIN}" not in text:
        failures.append("Caddyfile appears to hard-code a scheme/host instead of {$PRIYO_DOMAIN}")
    return failures


def check_compose_security(text: str) -> list[str]:
    """Failures for the hardening claims in deploy/compose.priyo.yml."""
    failures = []
    for needle, why in (
        ("read_only: true", "bridge/worker read-only root filesystem"),
        ('security_opt: ["no-new-privileges:true"]', "no-new-privileges"),
        ("cap_drop: [ALL]", "capability drop"),
        ("scram-sha-256", "SCRAM-SHA-256 database auth"),
    ):
        if needle not in text:
            failures.append(f"compose file is missing {why}: {needle!r}")
    # The scanner socket and the bridge database must not be published
    # on host ports: check the priyo-clamd / priyo-db service blocks.
    for service in ("priyo-clamd:", "priyo-db:"):
        block = text.split(service, 1)[1].split("\n  priyo-", 1)[0] if service in text else ""
        if "\n    ports:" in block:
            failures.append(f"{service.rstrip(':')} publishes host ports")
    if "latest" in text:
        failures.append("compose file references an unpinned 'latest' image")
    return failures


def check_env_example(text: str) -> list[str]:
    """Failures for .env.example: placeholders only, no real secret."""
    failures = []
    for key in ("POSTGRES_PASS", "BRIDGE_DB_PASS", "BRIDGE_WEBHOOK_SECRET", "BRIDGE_OPERATOR_TOKEN"):
        if key not in text:
            failures.append(f".env.example is missing {key}")
    if "GENERATE_WITH_PRIYO_INIT" not in text and "GENERATE_" not in text:
        failures.append(".env.example has no GENERATE_ placeholders (secrets must be generated by scripts/priyo init)")
    if "support.example.com" not in text:
        failures.append(".env.example does not use the example.com placeholder domain")
    if "example.invalid" not in text and "example.com" not in text:
        failures.append(".env.example contains no example placeholder at all")
    return failures


# ------------------------------------------------------------ localisation

LOCALISATION = {
    "sign_in": {"en": "Sign in to Priyo CX", "bn": "Priyo CX-এ সাইন ইন করুন"},
    "sign_in_prompt": {"en": "Your team's support desk.", "bn": "আপনার দলের সহায়তা ডেস্ক।"},
    "create_ticket": {"en": "New ticket", "bn": "নতুন টিকিট"},
    "reply": {"en": "Reply", "bn": "উত্তর দিন"},
    "close_ticket": {"en": "Close ticket", "bn": "টিকিট বন্ধ করুন"},
    "reopen_ticket": {"en": "Reopen ticket", "bn": "টিকিট আবার খুলুন"},
    "password_recovery": {"en": "Forgot your password?", "bn": "পাসওয়ার্ড ভুলে গেছেন?"},
    "password_recovery_note": {
        "en": "Password recovery is handled by Priyo CX sign-in, not by this workspace.",
        "bn": "পাসওয়ার্ড পুনরুদ্ধার এই ওয়ার্কস্পেস দিয়ে নয়, Priyo CX সাইন-ইন দিয়ে করা হয়।"},
    "ticket_received": {"en": "Your request has been received.", "bn": "আপনার অনুরোধটি পৌঁছেছে।"},
    "ticket_closed": {"en": "This ticket is closed.", "bn": "এই টিকিটটি বন্ধ করা হয়েছে।"},
}

_BENGALI_RE = re.compile(r"[\u0980-\u09ff]")


def localisation_failures(strings: dict = LOCALISATION) -> list[str]:
    """Failures for the core Bengali + English string table."""
    failures = []
    for key, pair in strings.items():
        en, bn = pair.get("en", ""), pair.get("bn", "")
        if not en.strip() or not bn.strip():
            failures.append(f"{key}: missing English or Bengali text")
        elif en == bn:
            failures.append(f"{key}: Bengali text is identical to the English text")
        if bn.strip() and not _BENGALI_RE.search(bn):
            failures.append(f"{key}: Bengali text contains no Bengali characters")
    return failures


# -------------------------------------------------------------- accessibility

def a11y_css_failures(css_text: str) -> list[str]:
    """Static accessibility failures in the shipped workspace CSS.

    This is a cascade-aware floor check, not a naive grep: a selector
    only fails if its *last* font-size declaration in file order is
    10px or 11px (an earlier small value overridden later in the
    stylesheet is not a failure — that is how Phase 8's floor is
    actually implemented). The three remaining sub-12px selectors
    are Phase 8's documented incidental exceptions, not workflow
    metadata: ``.conversation-sample`` (the Sample chip) and the
    avatar-initials selectors ``.customer-avatar`` / ``.ticket-avatar``.
    Any other selector ending below 12px fails here.

    This is a static floor check only (12px rule, focus visibility,
    reduced motion). It is not a WCAG audit: contrast ratios,
    keyboard walkthroughs and zoom behaviour still need a live
    browser pass, recorded as open in the acceptance template.
    """
    failures = []
    text = re.sub(r"/\*.*?\*/", "", css_text, flags=re.S)
    final: dict[str, str] = {}
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
        sizes = re.findall(r"font-size:\s*([\d.]+)px", match.group(2))
        if not sizes:
            continue
        for selector in match.group(1).split(","):
            final[selector.strip()] = sizes[-1]
    exceptions = {".conversation-sample", ".customer-avatar", ".ticket-avatar"}
    small = {s: v for s, v in final.items() if v in ("10", "11") and s not in exceptions}
    if small:
        failures.append(
            "workflow CSS ends below the 12px floor for: "
            + ", ".join(f"{s} ({v}px)" for s, v in sorted(small.items())))
    if ":focus-visible" not in css_text:
        failures.append("CSS has no :focus-visible rule")
    if "prefers-reduced-motion" not in css_text:
        failures.append("CSS has no prefers-reduced-motion handling")
    return failures


# ------------------------------------------------------------- backup / restore

def manifest_status(folder: Path) -> dict:
    """Read a backup bundle's manifest without verifying a restore.

    Returns file count, checksum-manifest presence and the recorded
    ``restore_verified`` flag. A bundle whose flag is False (or a
    missing/incomplete bundle) is NOT restore evidence — see
    docs/UPGRADE-RESTORE-REHEARSAL.md.
    """
    folder = Path(folder)
    if (folder / "INCOMPLETE").exists():
        return {"ok": False, "reason": "INCOMPLETE marker present: backup did not finish", "files": 0, "restore_verified": False}
    manifest_path = folder / "manifest.json"
    if not manifest_path.is_file():
        return {"ok": False, "reason": "manifest.json missing", "files": 0, "restore_verified": False}
    manifest = json.loads(manifest_path.read_text())
    files = manifest.get("files", {})
    return {
        "ok": True,
        "reason": "manifest readable; checksums still need scripts/verify_backup.py and restore still needs a drill",
        "files": len(files),
        "restore_verified": bool(manifest.get("restore_verified", False)),
    }


def backup_manifest_sha256(folder: Path) -> dict[str, str]:
    """SHA-256 of every file listed in a bundle manifest (for the drill log)."""
    folder = Path(folder)
    manifest = json.loads((folder / "manifest.json").read_text())
    out = {}
    for name in manifest.get("files", {}):
        path = folder / name
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        out[name] = digest.hexdigest()
    return out


# ------------------------------------------------------------- capacity smoke

def run_capacity_smoke(operation, *, count: int = 20, max_mean_ms: float = 500.0) -> dict:
    """Run ``operation(i)`` ``count`` times and summarise it.

    This is a smoke check against test doubles (in-process SQLite +
    a fake native transport), not a load qualification: it proves the
    core path does not fall over or leak failures at trivial volume.
    Real capacity needs the workload in blocker B10 and a staging host.
    """
    durations, failures = [], []
    for i in range(count):
        started = time.perf_counter()
        try:
            operation(i)
        except Exception as error:  # noqa: BLE001 — the failure is the evidence
            failures.append(f"operation {i}: {type(error).__name__}: {error}")
        durations.append((time.perf_counter() - started) * 1000)
    return {
        "operations": count,
        "failures": failures,
        "failed": len(failures),
        "mean_ms": round(statistics.mean(durations), 2) if durations else 0.0,
        "max_ms": round(max(durations), 2) if durations else 0.0,
        "within_budget": not failures and (statistics.mean(durations) <= max_mean_ms if durations else False),
        "note": "Smoke only: test doubles, in-process SQLite, no network, no concurrent agents. Not a load qualification.",
    }
