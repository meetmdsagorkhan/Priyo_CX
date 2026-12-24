"""Phase 9 — production qualification: permission regression, sign-in /
password recovery, core flows, and local security / privacy / a11y /
localisation / capacity checks.

Everything here runs against test doubles (in-process SQLite + an
httpx.MockTransport standing in for native Zammad). No live provider,
staging host, or deployment is involved, and no test claims one is.

Roles in the fake native service (mirrors test_workspace.py; roles are
Admin+Agent / Agent / Customer exactly as Zammad 7.3.0 seeds them — the
Admin role does NOT grant ticket.agent, so supervisors 3 and 4 hold the
Agent role too, as Zammad seeds its first admin):
  3 supervisor — Admin+Agent, groups 1+2 full, manager
  4 approver   — Admin+Agent, group 1 full, manager
  7 agent      — Agent, group 1 full
  8 observer   — Agent, group 1 read-only
  9 customer   — Customer only
Anonymous = no session cookie at all.

Sign-in / password recovery are native Zammad's: the bridge holds no
password store and implements no reset endpoint. The tests prove that
boundary (portal only surfaces Zammad's flags; a bridge reset route
does not exist) rather than pretending the bridge owns recovery.
"""

import hashlib
import hmac
import json
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from priyo_bridge.admin_security import mask_profile
from priyo_bridge.golive import (
    AUTHORISATION_MATRIX,
    GATES,
    GO_LIVE_BLOCKERS,
    a11y_css_failures,
    check_bridge_security_headers,
    check_caddyfile,
    check_compose_security,
    check_env_example,
    expected_status,
    localisation_failures,
    manifest_status,
    run_capacity_smoke,
)
from priyo_bridge.native import Identity
from test_inbox import ROLE_PERMISSIONS, search_users

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def golive(system):
    client, config, engine, sessions = system
    state = {
        "inactive": set(),
        "portal_config": {"user_show_password_login": True, "user_create_account": True, "user_lost_password": True},
        "created": [],
        "posts": [],
        "writes": [],
    }
    ticket = {
        "id": 101, "number": "100101", "title": "Synthetic case", "group_id": 1,
        "owner_id": 7, "customer_id": 30, "state_id": 2, "priority_id": 2,
        "state": "open", "priority": "2 normal", "customer": "Customer",
        "owner": "Agent", "updated_at": "2026-11-25T14:00:00Z",
        "created_at": "2026-11-25T13:00:00Z",
    }
    own_ticket = {**ticket, "id": 102, "number": "100102", "customer_id": 9, "title": "My request"}
    articles = [{
        "id": 1, "ticket_id": 101, "sender": "Customer", "type": "email",
        "internal": False, "body": "Hello", "content_type": "text/plain",
        "attachments": [],
    }]
    users = {
        3: {"role_ids": [1, 2], "group_ids": {"1": ["full"], "2": ["full"]}, "firstname": "Supervisor"},
        4: {"role_ids": [1, 2], "group_ids": {"1": ["full"]}, "firstname": "Approver"},
        7: {"role_ids": [2], "group_ids": {"1": ["full"]}, "firstname": "Agent"},
        8: {"role_ids": [2], "group_ids": {"1": ["read"]}, "firstname": "Observer"},
        9: {"role_ids": [3], "group_ids": {}, "firstname": "Customer"},
    }

    def uid_from_cookie(cookie):
        # Exact match: a substring test would read "golive_user=999"
        # as user 9.
        for part in cookie.split(";"):
            part = part.strip()
            if part.startswith("golive_user="):
                value = part.split("=", 1)[1]
                return int(value) if value.isdigit() else None
        return None

    def handler(request):
        # /api/v1/signshow is a public guest endpoint in native Zammad
        # (the portal's account-options read it without a session, and
        # the identity flow reads it to resolve permission names), so
        # it must not require a session cookie here either.
        if request.url.path == "/api/v1/signshow":
            uid = uid_from_cookie(request.headers.get("cookie", ""))
            return httpx.Response(200, json={
                "session": {"id": uid or 0}, "config": state["portal_config"],
                "assets": {
                    "TicketArticleType": {str(i): {"id": i, "name": n} for i, n in enumerate(
                        ["email", "whatsapp message", "facebook feed post", "facebook feed comment",
                         "facebook direct-message", "phone"], 1)},
                    "TicketStateType": {str(i): {"id": i, "name": n} for i, n in enumerate(
                        ["new", "open", "pending reminder", "closed", "pending action"], 1)},
                    "TicketState": {str(i): {"id": i, "state_type_id": i} for i in range(1, 6)},
                }})
        cookie = request.headers.get("cookie", "")
        uid = uid_from_cookie(cookie)
        if uid is None or uid not in users:
            return httpx.Response(401)
        path = request.url.path
        if path == "/api/v1/users/me":
            return httpx.Response(200, headers={"CSRF-TOKEN": "native-session-csrf"},
                                  json={"id": uid, "active": uid not in state["inactive"], **users[uid]})
        if path.startswith("/api/v1/roles/"):
            role = int(path.rsplit("/", 1)[1])
            return httpx.Response(200, json={"id": role, "active": True, "permissions": sorted(ROLE_PERMISSIONS[role])})
        if path == "/api/v1/ticket_overview":
            return httpx.Response(200, json={"form_meta": {"dependencies": {"group_id": {"1": {"owner_id": [7]}}}}})
        if path == "/api/v1/ticket_states":
            return httpx.Response(200, json=[{"id": 2, "name": "open", "active": True},
                                             {"id": 4, "name": "closed", "active": True}])
        if path == "/api/v1/ticket_priorities":
            return httpx.Response(200, json=[{"id": 2, "name": "2 normal", "active": True}])
        if path == "/api/v1/groups":
            return httpx.Response(200, json=[{"id": 1, "name": "Support", "active": True},
                                             {"id": 2, "name": "Other", "active": True}])
        if path == "/api/v1/groups/1":
            return httpx.Response(200, json={"id": 1, "email_address_id": 1})
        if path == "/api/v1/email_addresses/1":
            return httpx.Response(200, json={"id": 1, "email": "support@example.invalid", "active": True})
        if path == "/api/v1/users/search":
            rows = search_users([{"id": p, "active": True, **info} for p, info in users.items()], request.url.params)
            return httpx.Response(200, json=rows)
        if path == "/api/v1/users/30":
            if request.method in ("POST", "PUT"):
                return httpx.Response(200, json={"id": 30, "firstname": "Synthetic", "lastname": "Customer",
                                                 "email": "customer@example.invalid", "active": True})
            return httpx.Response(200, json={"id": 30, "firstname": "Synthetic", "lastname": "Customer",
                                             "email": "customer@example.invalid", "phone": "", "active": True})
        if path.startswith("/api/v1/users/"):
            person = int(path.rsplit("/", 1)[1])
            return httpx.Response(200, json={"id": person, "active": True}) if person in users else httpx.Response(404)
        if request.method in ("POST", "PUT"):
            assert request.headers.get("x-csrf-token") == "native-session-csrf"
            data = json.loads(request.content)
            if path == "/api/v1/tickets":
                state["created"].append(data)
                return httpx.Response(201, json={**ticket, **data, "id": 201, "number": "100201"})
            if path == "/api/v1/ticket_articles":
                state["posts"].append(data)
                article = {**data, "created_by_id": uid, "id": len(articles) + 1}
                articles.append(article)
                return httpx.Response(201, json=article)
            if path == "/api/v1/tickets/101":
                state["writes"].append(data)
                ticket.update(data)
                return httpx.Response(200, json=ticket)
        if path == "/api/v1/tickets/search":
            return httpx.Response(200, json=[ticket])
        if path == "/api/v1/tickets/201" and state["created"]:
            return httpx.Response(200, json={**ticket, **state["created"][0], "id": 201, "number": "100201"})
        if path == "/api/v1/tickets/102":
            return httpx.Response(200, json=own_ticket)
        if path == "/api/v1/tickets/101":
            return httpx.Response(200, json=ticket)
        if path == "/api/v1/ticket_articles/by_ticket/101":
            return httpx.Response(200, json=articles)
        if path == "/api/v1/ticket_articles/by_ticket/102":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    client.app.state.native_transport = httpx.MockTransport(handler)

    def as_user(uid):
        client.cookies.clear()
        if uid is not None:
            client.cookies.set("golive_user", str(uid))

    as_user(3)
    headers = {"Origin": config.public_origin, "X-Priyo-Request": "1"}
    yield client, config, headers, as_user, state, sessions


def ops_headers(config):
    return {"Authorization": "Bearer " + config.operator_token.get_secret_value()}


def webhook_payload():
    return {"ticket": {"id": 42, "updated_at": "2026-11-25T12:00:00Z", "state_id": 2,
                       "group_id": 1, "owner_id": 3, "title": "Synthetic"},
            "article": {"body": "Hello", "internal": True}, "user": {"email": "private@example.com"}}


# ------------------------------------------------------- authorisation matrix

def test_matrix_is_complete_and_named(golive):
    # Every gate action the suite exercises has an expectation for
    # every role; a missing cell is a gap in the regression suite,
    # not a pass.
    roles = {"anonymous", "customer", "agent", "observer", "supervisor"}
    assert AUTHORISATION_MATRIX, "authorisation matrix is empty"
    for action, cells in AUTHORISATION_MATRIX.items():
        assert set(cells) == roles, f"{action} is missing a role: {set(cells) ^ roles}"
        assert all(status in (200, 201, 202, 401, 403, 404) for status in cells.values())
    assert expected_status("desk.me", "agent") == 200
    with pytest.raises(KeyError):
        expected_status("no.such.action", "agent")


def test_anonymous_and_customer_cannot_enter_the_agent_desk(golive):
    client, _, _, as_user, _, _ = golive
    as_user(None)
    assert client.get("/cx/me").status_code == 401
    assert client.get("/cx/desk/tickets").status_code == 401
    assert client.get("/cx/portal/me").status_code == 401
    as_user(9)
    assert client.get("/cx/me").status_code == 403
    assert client.get("/cx/desk/tickets").status_code == 403
    assert client.get("/cx/desk/tickets/101").status_code == 403


def test_agent_and_supervisor_identities_and_inactive_accounts(golive):
    client, _, _, as_user, state, _ = golive
    as_user(7)
    me = client.get("/cx/me").json()
    assert me["manager"] is False
    as_user(3)
    assert client.get("/cx/me").json()["manager"] is True
    state["inactive"].add(7)
    as_user(7)
    assert client.get("/cx/me").status_code == 403


def test_customer_portal_is_scoped_to_own_requests(golive):
    client, _, _, as_user, _, _ = golive
    as_user(9)
    assert client.get("/cx/portal/me").status_code == 200
    assert client.get("/cx/portal/tickets/102").status_code == 200
    # Ticket 101 belongs to customer 30, not to customer 9: the portal
    # answers 404, never 403, so it does not confirm the ticket exists.
    assert client.get("/cx/portal/tickets/101").status_code == 404
    as_user(7)
    assert client.get("/cx/portal/me").status_code == 403
    assert client.get("/cx/portal/tickets/102").status_code == 403


def test_workspace_records_are_supervisor_only_for_create_and_update(golive):
    client, _, headers, as_user, _, _ = golive
    incident = {"title": "Payment service issue", "summary": "Investigating delayed confirmations.",
                "severity": "major", "status": "investigating", "coordinator_id": 3}
    as_user(7)
    assert client.post("/cx/records/incidents", json={"group_id": 1, "data": incident}, headers=headers).status_code == 403
    as_user(3)
    created = client.post("/cx/records/incidents", json={"group_id": 1, "data": incident}, headers=headers)
    assert created.status_code == 201, created.text
    record_id = created.json()["id"]
    as_user(7)
    assert client.put(f"/cx/record/{record_id}", json={"version": 1, "data": incident}, headers=headers).status_code == 403
    as_user(3)
    updated = client.put(f"/cx/record/{record_id}",
                         json={"version": 1, "data": {**incident, "status": "identified"}}, headers=headers)
    assert updated.status_code == 200, updated.text
    # Stale versions are rejected, never silently overwritten.
    assert client.put(f"/cx/record/{record_id}", json={"version": 1, "data": incident}, headers=headers).status_code == 409


def test_approval_decisions_reject_agents_and_self_approval(golive):
    client, _, headers, as_user, _, _ = golive
    request = {"title": "Approve correction", "reason": "Supporting evidence reviewed", "approver_ids": [3, 4]}
    as_user(7)
    created = client.post("/cx/records/approvals",
                          json={"group_id": 1, "ticket_id": 101, "data": request}, headers=headers)
    assert created.status_code == 201, created.text
    approval_id = created.json()["id"]
    decision = {"version": 1, "decision": "approved", "comment": "Verified the evidence."}
    assert client.post(f"/cx/approvals/{approval_id}/decision", json=decision, headers=headers).status_code == 403
    as_user(4)
    assert client.post(f"/cx/approvals/{approval_id}/decision", json=decision, headers=headers).status_code == 403
    as_user(3)
    first = client.post(f"/cx/approvals/{approval_id}/decision", json=decision, headers=headers)
    assert first.status_code == 200 and first.json()["data"]["status"] == "pending"
    as_user(4)
    second = client.post(f"/cx/approvals/{approval_id}/decision", json={**decision, "version": 2}, headers=headers)
    assert second.status_code == 200 and second.json()["data"]["status"] == "approved"


def test_operator_routes_and_webhook_require_their_own_credentials(golive):
    client, config, _, as_user, _, _ = golive
    assert client.get("/ops/queue").status_code == 401
    assert client.get("/ops/queue", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/ops/queue", headers=ops_headers(config)).status_code == 200
    # A session cookie is not an operator token, and vice versa.
    as_user(3)
    assert client.get("/ops/queue").status_code == 401
    raw = json.dumps(webhook_payload()).encode()
    assert client.post("/webhooks/zammad", content=raw).status_code == 401
    bad = "sha256=" + hmac.new(b"wrong", raw, hashlib.sha256).hexdigest()
    assert client.post("/webhooks/zammad", content=raw,
                       headers={"X-Hub-Signature-256": bad}).status_code == 401
    good = "sha256=" + hmac.new(config.webhook_secret.get_secret_value().encode(), raw, hashlib.sha256).hexdigest()
    first = client.post("/webhooks/zammad", content=raw, headers={"X-Hub-Signature-256": good})
    second = client.post("/webhooks/zammad", content=raw, headers={"X-Hub-Signature-256": good})
    assert first.status_code == second.status_code == 202
    assert first.json()["duplicate"] is False and second.json()["duplicate"] is True


def test_mutation_csrf_gate_blocks_cross_origin_writes(golive):
    client, _, headers, as_user, _, _ = golive
    data = {"request_id": str(uuid4()), "mode": "note", "body": "Only the team can read this."}
    assert client.post("/cx/desk/tickets/101/messages", json=data).status_code == 403
    assert client.post("/cx/desk/tickets/101/messages", json=data,
                       headers={**headers, "Origin": "https://attacker.test"}).status_code == 403
    assert client.post("/cx/desk/tickets/101/messages", json=data,
                       headers={"Origin": headers["Origin"]}).status_code == 403
    assert client.post("/cx/desk/tickets/101/messages", json=data, headers=headers).status_code == 200


# ------------------------------------------- sign-in + password recovery

def test_sign_in_and_password_recovery_are_native_and_flagged(golive):
    client, _, _, as_user, state, _ = golive
    # Recovery enabled in native config: the portal surfaces the flag.
    as_user(9)
    options = client.get("/cx/portal/account-options").json()
    # A2-D-10/11: guest/email/scanner truth rides along; exact key set.
    assert set(options) == {"registration", "password_reset", "guest_requests",
                            "email_configured", "confirmation_required",
                            "attachment_uploads", "attachment_scanner"}
    assert (options["registration"], options["password_reset"]) == (True, True)
    # Recovery disabled natively: the portal must not offer it.
    state["portal_config"] = {"user_show_password_login": True, "user_create_account": False,
                              "user_lost_password": False}
    options = client.get("/cx/portal/account-options").json()
    assert (options["registration"], options["password_reset"]) == (False, False)
    # Password login hidden natively: no account offer at all (guest/email/
    # scanner deployment truth is still reported, it is not an account offer).
    state["portal_config"] = {"user_show_password_login": False, "user_create_account": True,
                              "user_lost_password": True}
    options = client.get("/cx/portal/account-options").json()
    assert (options["registration"], options["password_reset"]) == (False, False)
    # The bridge implements no password-reset endpoint of its own:
    # recovery lives in native Zammad sign-in, not in this service.
    assert client.post("/cx/portal/password-reset", json={"email": "customer@example.invalid"}).status_code == 404
    assert client.get("/cx/portal/password-reset").status_code in (404, 405)


def test_expired_native_session_is_401_not_a_silent_desk(golive):
    client, _, _, as_user, _, _ = golive
    as_user(None)
    assert client.get("/cx/me").status_code == 401
    assert client.get("/cx/portal/me").status_code == 401
    # A cookie naming no known user is an expired/invalid session.
    client.cookies.clear()
    client.cookies.set("golive_user", "999")
    assert client.get("/cx/me").status_code == 401


# ------------------------------------------------------------- core flows

def test_core_flow_create_reply_close_reopen(golive):
    client, _, headers, as_user, state, _ = golive
    as_user(7)
    # Create (agent, private-note kind so no mail identity is needed).
    request_id = str(uuid4())
    created = client.post("/cx/desk/tickets", json={
        "request_id": request_id, "title": "Go-live check", "body": "Created by the Phase 9 suite.",
        "group_id": 1, "customer_id": 30, "priority_id": 2, "kind": "note"}, headers=headers)
    assert created.status_code == 200, created.text
    assert created.json()["ticket"]["id"] == 201 and created.json()["duplicate"] is False
    assert len(state["created"]) == 1
    receipt = client.get(f"/cx/desk/ticket-requests/{request_id}")
    assert receipt.status_code == 200
    # Same request id again: duplicate, no second native ticket.
    again = client.post("/cx/desk/tickets", json={
        "request_id": request_id, "title": "Go-live check", "body": "Created by the Phase 9 suite.",
        "group_id": 1, "customer_id": 30, "priority_id": 2, "kind": "note"}, headers=headers)
    assert again.json()["duplicate"] is True and len(state["created"]) == 1
    # Reply: private note, then an outbound email (server-derived addresses).
    note = client.post("/cx/desk/tickets/101/messages", json={
        "request_id": str(uuid4()), "mode": "note", "body": "Investigating."}, headers=headers)
    assert note.status_code == 200 and note.json()["delivery"] == "internal"
    email = client.post("/cx/desk/tickets/101/messages", json={
        "request_id": str(uuid4()), "mode": "email", "body": "We are investigating."}, headers=headers)
    assert email.status_code == 200 and email.json()["delivery"] == "queued"
    assert state["posts"][-1]["to"] == "customer@example.invalid"
    assert state["posts"][-1]["from"] == "support@example.invalid"
    # Close, then reopen — each against the ticket's current updated_at.
    updated_at = "2026-11-25T14:00:00Z"
    closed = client.put("/cx/desk/tickets/101", json={"updated_at": updated_at, "state_id": 4}, headers=headers)
    assert closed.status_code == 200 and closed.json()["state_id"] == 4, closed.text
    reopened = client.put("/cx/desk/tickets/101", json={"updated_at": updated_at, "state_id": 2}, headers=headers)
    assert reopened.status_code == 200 and reopened.json()["state_id"] == 2, reopened.text
    # A stale updated_at is a conflict, never a silent overwrite.
    stale = client.put("/cx/desk/tickets/101", json={"updated_at": "2020-01-01T00:00:00Z", "state_id": 4},
                       headers=headers)
    assert stale.status_code == 409


def test_core_flow_denies_read_only_and_customer_writers(golive):
    client, _, headers, as_user, _, _ = golive
    as_user(8)  # read-only group membership
    assert client.post("/cx/desk/tickets", json={
        "request_id": str(uuid4()), "title": "Nope", "body": "No write access.",
        "group_id": 1, "customer_id": 30, "kind": "note"}, headers=headers).status_code == 403
    assert client.post("/cx/desk/tickets/101/messages", json={
        "request_id": str(uuid4()), "mode": "note", "body": "Nope."}, headers=headers).status_code == 403
    assert client.put("/cx/desk/tickets/101", json={"updated_at": "2026-11-25T14:00:00Z", "state_id": 4},
                      headers=headers).status_code == 403
    as_user(9)  # customer accounts never write through the agent desk
    assert client.post("/cx/desk/tickets/101/messages", json={
        "request_id": str(uuid4()), "mode": "note", "body": "Nope."}, headers=headers).status_code == 403


# ------------------------------------------------- security / privacy / a11y

def test_security_headers_on_public_and_authenticated_responses(golive):
    client, _, _, as_user, _, _ = golive
    assert check_bridge_security_headers(client.get("/health/live").headers) == []
    as_user(7)
    assert check_bridge_security_headers(client.get("/cx/me").headers) == []
    # The shipped edge + compose hardening is present in the files.
    assert check_caddyfile((ROOT / "deploy" / "Caddyfile").read_text()) == []
    assert check_compose_security((ROOT / "deploy" / "compose.priyo.yml").read_text()) == []
    assert check_env_example((ROOT / ".env.example").read_text()) == []


def test_privacy_masking_for_non_managers(golive):
    profile = {"firstname": "Synthetic", "email": "customer@example.invalid", "phone": "+8801712345678"}
    agent = Identity(id=7, name="Agent", manager=False, groups={1: ["full"]},
                     client=httpx.Client(trust_env=False))
    supervisor = Identity(id=3, name="Supervisor", manager=True, groups={1: ["full"]},
                          client=httpx.Client(trust_env=False))
    masked = mask_profile(profile, agent)
    assert masked["email"] == "c***@example.invalid"
    assert masked["phone"] == "***78"
    assert masked["firstname"] == "Synthetic"  # non-sensitive fields are untouched
    assert "customer@example.invalid" not in json.dumps(masked)
    assert "+8801712345678" not in json.dumps(masked)
    assert mask_profile(profile, supervisor) == profile


def test_accessibility_floor_in_shipped_css():
    css = (ROOT / "apps" / "workspace" / "src" / "design-system.css").read_text()
    assert a11y_css_failures(css) == []
    app = (ROOT / "apps" / "workspace" / "src" / "App.tsx").read_text()
    assert "Sign in to Priyo Helpdesk" in app  # the sign-in entry point exists


def test_localisation_bengali_and_english_core_strings():
    assert localisation_failures() == []


def test_backup_manifest_reports_restore_not_verified(tmp_path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "priyo-bridge.sql").write_text("synthetic dump")
    manifest = {"created_at": "2026-12-04T00:00:00Z", "restore_verified": False,
                "files": {"priyo-bridge.sql": {"bytes": 15, "sha256": "x"}}}
    (bundle / "manifest.json").write_text(json.dumps(manifest))
    status = manifest_status(bundle)
    assert status["ok"] is True and status["files"] == 1
    # The flag is the point: a readable manifest is not restore evidence.
    assert status["restore_verified"] is False
    (bundle / "INCOMPLETE").touch()
    assert manifest_status(bundle)["ok"] is False


# ------------------------------------------------------- capacity (smoke only)

def test_capacity_smoke_against_test_doubles(golive):
    client, _, headers, as_user, _, _ = golive
    as_user(7)

    def one(i):
        response = client.post("/cx/desk/tickets", json={
            "request_id": str(uuid4()), "title": f"Smoke {i}", "body": "Capacity smoke.",
            "group_id": 1, "customer_id": 30, "kind": "note"}, headers=headers)
        assert response.status_code == 200, response.text
        assert client.get("/cx/me").status_code == 200

    summary = run_capacity_smoke(one, count=20)
    assert summary["failed"] == 0, summary["failures"]
    assert summary["within_budget"] is True, summary
    assert "Smoke only" in summary["note"]


# ------------------------------------------------------------- gates / blockers

def test_go_live_gates_and_blockers_are_honest():
    # Eleven gates, none claiming 'passed': the statuses are
    # local / ci-deferred / blocked / not-run only.
    assert {g["id"] for g in GATES} == {f"G{i}" for i in range(1, 12)}
    assert all(g["status"] in ("local", "ci-deferred", "blocked", "not-run") for g in GATES)
    assert any(g["status"] == "blocked" for g in GATES)
    assert any(g["status"] == "not-run" for g in GATES)
    # Twelve open blockers, each naming exactly what the user must supply.
    assert len(GO_LIVE_BLOCKERS) == 12
    for blocker in GO_LIVE_BLOCKERS:
        assert blocker["requires"].strip(), f"{blocker['id']} names nothing to supply"
        assert blocker["gate"] in {g["id"] for g in GATES} or "/" in blocker["gate"]
    # The restore drill is explicitly an open blocker, not a pass.
    drill = next(b for b in GO_LIVE_BLOCKERS if b["id"] == "B12")
    assert "restore drill" in drill["title"].lower()
    assert next(g for g in GATES if g["id"] == "G5")["status"] == "blocked"


def test_golive_check_script_reports_local_checks_as_json():
    result = subprocess.run(
        [sys.executable, "scripts/golive_check.py"], cwd=ROOT,
        capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert report["hard_failures"] == []
    assert report["blockers_open"] == 12
    assert report["restore_drill_completed"] is False
