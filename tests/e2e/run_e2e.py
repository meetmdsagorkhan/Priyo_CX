#!/usr/bin/env python3
"""Opaque-box E2E CLI test runner for Priyo CX (strict & diagnostic modes)."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
E2E_INI = REPO_ROOT / 'tests' / 'e2e' / 'pytest.ini'

# Baseline endpoints implemented in M1; a 404 {"detail": "Not Found"} on any of
# these is ALWAYS a regression FAIL, never PENDING_IMPLEMENTATION.
_M1_RAW_ROUTES: tuple[tuple[str, str], ...] = (
    ('GET', r'/health/live'),
    ('GET', r'/health/ready'),
    ('POST', r'/webhooks/zammad'),
    ('GET', r'/ops/queue'),
    ('GET', r'/ops/events'),
    ('POST', r'/ops/events/[^/]+/replay'),
    ('GET', r'/license'),
    ('GET', r'/cx/status'),
    ('GET', r'/cx/me'),
    ('GET', r'/cx/groups'),
    ('GET', r'/cx/people'),
    ('GET', r'/cx/people/\d+'),
    ('GET', r'/cx/tickets'),
    ('GET', r'/cx/records/[^/]+'),
    ('POST', r'/cx/records/[^/]+'),
    ('GET', r'/cx/record/[^/]+'),
    ('PUT', r'/cx/record/[^/]+'),
    ('GET', r'/cx/record/[^/]+/activity'),
    ('POST', r'/cx/approvals/[^/]+/decision'),
    ('POST', r'/cx/forms/[^/]+/submissions'),
    ('POST', r'/cx/guides/[^/]+/sessions'),
    ('POST', r'/cx/guide-sessions/[^/]+/advance'),
    ('POST', r'/cx/incidents/[^/]+/tickets'),
    ('GET', r'/cx/desk/live-chat'),
    ('GET', r'/cx/desk/tickets'),
    ('GET', r'/cx/desk/options'),
    ('GET', r'/cx/desk/new-ticket-email'),
    ('POST', r'/cx/desk/tickets'),
    ('GET', r'/cx/desk/ticket-requests/[^/]+'),
    ('GET', r'/cx/desk/tickets/\d+'),
    ('GET', r'/cx/desk/tickets/\d+/articles/\d+/attachments/\d+'),
    ('POST', r'/cx/desk/tickets/\d+/messages'),
    ('GET', r'/cx/desk/tickets/\d+/messages/[^/]+'),
    ('PUT', r'/cx/desk/tickets/\d+'),
    ('GET', r'/cx/desk/customers'),
    ('POST', r'/cx/desk/customers'),
    ('GET', r'/cx/desk/customer-requests/[^/]+'),
    ('GET', r'/cx/desk/customers/\d+'),
    ('PUT', r'/cx/desk/customers/\d+'),
    ('GET', r'/cx/desk/reports'),
    ('GET', r'/cx/desk/reports/channels'),
    ('GET', r'/cx/desk/reports/time'),
    ('GET', r'/cx/desk/reports/csat'),
    ('GET', r'/cx/desk/knowledge'),
    ('GET', r'/cx/desk/knowledge/\d+'),
    ('GET', r'/cx/desk/knowledge/drafts'),
    ('POST', r'/cx/desk/knowledge/drafts'),
    ('POST', r'/cx/desk/knowledge/drafts/[^/]+/approve'),
    ('POST', r'/cx/desk/knowledge/drafts/[^/]+/publish'),
    ('GET', r'/cx/desk/tickets/\d+/saved-replies'),
    ('GET', r'/cx/desk/tickets/\d+/saved-replies/\d+'),
    ('GET', r'/cx/desk/tickets/\d+/knowledge-inserts'),
    ('GET', r'/cx/desk/tickets/\d+/knowledge-inserts/\d+'),
    ('POST', r'/cx/desk/tickets/bulk'),
    ('GET', r'/cx/desk/tickets/\d+/links'),
    ('POST', r'/cx/desk/tickets/\d+/links'),
    ('POST', r'/cx/desk/tickets/\d+/links/[^/]+/delete'),
    ('GET', r'/cx/desk/macros'),
    ('POST', r'/cx/desk/macros'),
    ('POST', r'/cx/desk/macros/[^/]+/delete'),
    ('POST', r'/cx/desk/tickets/\d+/macros/[^/]+'),
    ('GET', r'/cx/desk/sla-policies'),
    ('POST', r'/cx/desk/sla-policies'),
    ('POST', r'/cx/desk/sla-policies/[^/]+/delete'),
    ('GET', r'/cx/desk/tickets/\d+/sla'),
    ('GET', r'/cx/desk/routing-rules'),
    ('POST', r'/cx/desk/routing-rules'),
    ('POST', r'/cx/desk/routing-rules/[^/]+/delete'),
    ('POST', r'/cx/desk/tickets/\d+/auto-route'),
    ('GET', r'/cx/desk/tickets/\d+/reminders'),
    ('POST', r'/cx/desk/tickets/\d+/reminders'),
    ('POST', r'/cx/desk/tickets/\d+/reminders/[^/]+/complete'),
    ('GET', r'/cx/desk/gamification/leaderboard'),
    ('GET', r'/cx/desk/customers/\d+/consent'),
    ('PUT', r'/cx/desk/customers/\d+/consent'),
    ('GET', r'/cx/portal/consent'),
    ('PUT', r'/cx/portal/consent'),
    ('GET', r'/cx/portal/community'),
    ('POST', r'/cx/portal/community'),
    ('POST', r'/cx/portal/community/[^/]+/replies'),
    ('POST', r'/cx/portal/community/[^/]+/vote'),
    ('POST', r'/cx/portal/community/[^/]+/accept/[^/]+'),
    ('GET', r'/cx/desk/community'),
    ('POST', r'/cx/desk/community/[^/]+/replies'),
    ('POST', r'/cx/desk/community/[^/]+/escalate'),
    ('POST', r'/cx/desk/tickets/\d+/copilot-suggest'),
    ('GET', r'/cx/desk/custom-objects/schemas'),
    ('POST', r'/cx/desk/custom-objects/schemas'),
    ('GET', r'/cx/desk/custom-objects/records'),
    ('POST', r'/cx/desk/custom-objects/records'),
    ('PUT', r'/cx/desk/workforce/capacity'),
    ('GET', r'/cx/desk/workforce/capacity'),
    ('POST', r'/cx/desk/workforce/leave'),
    ('GET', r'/cx/desk/workforce/workload'),
    ('GET', r'/cx/desk/campaigns'),
    ('POST', r'/cx/desk/campaigns'),
    ('GET', r'/cx/desk/campaigns/[^/]+/audience-preview'),
    ('POST', r'/cx/desk/campaigns/[^/]+/approve'),
    ('POST', r'/cx/desk/migrations/import'),
    ('GET', r'/cx/desk/migrations/jobs'),
    ('GET', r'/cx/desk/integrations/apps'),
    ('POST', r'/cx/desk/integrations/apps'),
    ('POST', r'/cx/desk/integrations/apps/[^/]+/toggle'),
    ('POST', r'/cx/desk/ai/evaluations/run'),
    ('GET', r'/cx/desk/privacy/export/\d+'),
    ('PUT', r'/cx/desk/privacy/retention'),
    ('GET', r'/cx/desk/privacy/retention'),
    ('POST', r'/cx/desk/privacy/erasure-requests'),
    ('POST', r'/cx/desk/privacy/erasure-requests/[^/]+/execute'),
    ('GET', r'/cx/desk/notifications'),
    ('GET', r'/cx/desk/tickets/\d+/time-entries'),
    ('POST', r'/cx/desk/tickets/\d+/time-entries'),
    ('GET', r'/cx/desk/coaching/sessions'),
    ('POST', r'/cx/desk/coaching/sessions'),
    ('POST', r'/cx/desk/coaching/sessions/[^/]+/acknowledge'),
    ('GET', r'/cx/desk/channels/adapters'),
    ('POST', r'/cx/desk/channels/adapters'),
    ('POST', r'/cx/webhooks/channel/[^/]+'),
    ('GET', r'/cx/desk/admin/feature-flags'),
    ('PUT', r'/cx/desk/admin/feature-flags'),
    ('GET', r'/cx/desk/admin/audit-log'),
    ('GET', r'/cx/portal/help'),
    ('GET', r'/cx/portal/account-options'),
    ('GET', r'/cx/portal/me'),
    ('GET', r'/cx/portal/tickets'),
    ('GET', r'/cx/portal/incidents'),
    ('GET', r'/cx/portal/tickets/\d+'),
    ('GET', r'/cx/portal/tickets/\d+/articles/\d+/attachments/\d+'),
    ('GET', r'/cx/portal/request-options'),
    ('POST', r'/cx/portal/tickets'),
    ('GET', r'/cx/portal/ticket-requests/[^/]+'),
    ('POST', r'/cx/portal/tickets/\d+/messages'),
    ('GET', r'/cx/portal/tickets/\d+/messages/[^/]+'),
    ('GET', r'/cx/portal/notifications'),
    ('POST', r'/cx/portal/notifications/read'),
    ('GET', r'/cx/portal/notifications/preferences'),
    ('PUT', r'/cx/portal/notifications/preferences'),
    ('GET', r'/cx/portal/tickets/\d+/csat'),
    ('POST', r'/cx/portal/tickets/\d+/csat'),
    ('GET', r'/cx/widget/settings'),
    ('PUT', r'/cx/widget/settings'),
    ('GET', r'/cx/widget/config'),
    ('GET', r'/cx/widget/knowledge'),
    ('GET', r'/cx/widget/article'),
)

M1_BASELINE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (m, re.compile(f'^{pat}/?$')) for m, pat in _M1_RAW_ROUTES
)


def is_m1_baseline_route(method: str, path: str) -> bool:
    normalized = path[6:] if path.startswith('/priyo/') else path
    normalized = normalized.split('?', 1)[0]
    upper = method.upper()
    return any(m == upper and pat.match(normalized) for m, pat in M1_BASELINE_PATTERNS)


def _resolve_python() -> str:
    venv_py = REPO_ROOT / '.venv' / 'bin' / 'python'
    if venv_py.is_file():
        try:
            if Path(sys.executable).resolve() == venv_py.resolve():
                return sys.executable
        except OSError:
            pass
        # If current interpreter lacks pytest, use project venv python
        try:
            import pytest  # noqa: F401
            return sys.executable
        except ImportError:
            return str(venv_py)
    return sys.executable


def classify_test_records(
    records: list[dict[str, Any]],
    pytest_exitstatus: int,
) -> list[dict[str, Any]]:
    by_node: dict[str, dict[str, dict[str, Any]]] = {}
    for rec in records:
        by_node.setdefault(rec['nodeid'], {})[rec['when']] = rec

    classified: list[dict[str, Any]] = []
    for nodeid, phases in by_node.items():
        setup = phases.get('setup')
        call = phases.get('call')
        teardown = phases.get('teardown')
        sample = call or setup or teardown or {}
        tiers = sample.get('tiers', [])
        modules = sample.get('modules', [])

        if setup and setup['outcome'] == 'failed':
            classified.append({
                'nodeid': nodeid,
                'classification': 'FAIL',
                'sub_reason': 'HARNESS_ERROR',
                'tiers': tiers,
                'modules': modules,
                'exc_type': setup.get('exc_type'),
                'detail': setup.get('exc_message') or 'Setup failed',
            })
            continue
        if teardown and teardown['outcome'] == 'failed':
            classified.append({
                'nodeid': nodeid,
                'classification': 'FAIL',
                'sub_reason': 'HARNESS_ERROR',
                'tiers': tiers,
                'modules': modules,
                'exc_type': teardown.get('exc_type'),
                'detail': teardown.get('exc_message') or 'Teardown failed',
            })
            continue
        if call and call['outcome'] == 'passed':
            classified.append({
                'nodeid': nodeid,
                'classification': 'PASS',
                'sub_reason': None,
                'tiers': tiers,
                'modules': modules,
                'exc_type': None,
                'detail': '',
            })
            continue
        if not call or call['outcome'] != 'failed':
            classified.append({
                'nodeid': nodeid,
                'classification': 'FAIL',
                'sub_reason': 'HARNESS_ERROR',
                'tiers': tiers,
                'modules': modules,
                'exc_type': sample.get('exc_type'),
                'detail': f"Unexpected test phase outcome: {sample.get('outcome')}",
            })
            continue

        exc_type = call.get('exc_type') or ''
        exc_message = call.get('exc_message') or ''
        observed = call.get('observed_responses') or []

        if exc_type in ('ImportError', 'ModuleNotFoundError', 'SyntaxError', 'FixtureLookupError'):
            classified.append({
                'nodeid': nodeid,
                'classification': 'FAIL',
                'sub_reason': 'HARNESS_ERROR',
                'tiers': tiers,
                'modules': modules,
                'exc_type': exc_type,
                'detail': exc_message,
            })
            continue

        has_server_crash = any(r.get('status_code') in (500, 503) for r in observed)
        pending_ui = exc_type in ('PendingUIContractError', 'RouteNotWiredError', 'EndpointNotWiredError')

        unimplemented_http = [
            r for r in observed
            if (r.get('path', '').startswith('/cx/') or r.get('path', '').startswith('/priyo/cx/'))
            and (
                r.get('status_code') == 501
                or (
                    r.get('status_code') == 404
                    and r.get('detail') == 'Not Found'
                    and not is_m1_baseline_route(r.get('method', 'GET'), r.get('path', ''))
                )
            )
        ]

        m1_404_regression = any(
            r.get('status_code') == 404
            and r.get('detail') == 'Not Found'
            and is_m1_baseline_route(r.get('method', 'GET'), r.get('path', ''))
            for r in observed
        )

        # Auth/ACL bypass heuristic: failure expected 401/403/422/424 but observed 200/201/202 on last response
        last_status = observed[-1].get('status_code') if observed else None
        possible_bypass = (
            last_status in (200, 201, 202, 204)
            and any(code in exc_message for code in ('401', '403', '422', '424'))
        )

        if (
            not has_server_crash
            and not m1_404_regression
            and not possible_bypass
            and exc_type in ('AssertionError', 'PendingUIContractError', 'RouteNotWiredError', 'EndpointNotWiredError')
            and (pending_ui or bool(unimplemented_http))
        ):
            classified.append({
                'nodeid': nodeid,
                'classification': 'PENDING_IMPLEMENTATION',
                'sub_reason': 'UI_NOT_WIRED' if pending_ui else 'ROUTE_NOT_IMPLEMENTED',
                'tiers': tiers,
                'modules': modules,
                'exc_type': exc_type,
                'detail': exc_message,
            })
        else:
            classified.append({
                'nodeid': nodeid,
                'classification': 'FAIL',
                'sub_reason': 'CONTRACT_FAIL',
                'tiers': tiers,
                'modules': modules,
                'exc_type': exc_type,
                'detail': exc_message,
            })

    if pytest_exitstatus in (2, 3, 4) and not classified:
        classified.append({
            'nodeid': '<collection>',
            'classification': 'FAIL',
            'sub_reason': 'HARNESS_ERROR',
            'tiers': [],
            'modules': [],
            'exc_type': 'PytestError',
            'detail': f'Pytest exited with collection/usage error code {pytest_exitstatus}',
        })
    return classified


def summarize(classified: list[dict[str, Any]], collected: int) -> dict[str, Any]:
    counts = {'pass': 0, 'pending_implementation': 0, 'fail': 0, 'harness_error': 0, 'contract_fail': 0}
    by_tier: dict[str, dict[str, int]] = defaultdict(lambda: {'pass': 0, 'pending_implementation': 0, 'fail': 0})
    by_module: dict[str, dict[str, int]] = defaultdict(lambda: {'pass': 0, 'pending_implementation': 0, 'fail': 0})

    for row in classified:
        cls = row['classification']
        if cls == 'PASS':
            key = 'pass'
        elif cls == 'PENDING_IMPLEMENTATION':
            key = 'pending_implementation'
        else:
            key = 'fail'
            if row.get('sub_reason') == 'HARNESS_ERROR':
                counts['harness_error'] += 1
            else:
                counts['contract_fail'] += 1
        counts[key] += 1

        for t in (row.get('tiers') or ['untagged']):
            by_tier[t][key] += 1
        for m in (row.get('modules') or ['untagged']):
            by_module[m][key] += 1

    return {
        'collected': collected,
        'summary': counts,
        'tiers': dict(sorted(by_tier.items())),
        'modules': dict(sorted(by_module.items())),
        'tests': classified,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Priyo CX Opaque-Box E2E Test Runner')
    parser.add_argument('--tier', choices=['1', '2', '3', '4', 'all'], default='all')
    parser.add_argument('--diagnostic', action='store_true', help='Classify unimplemented M2/M3 routes/UI separately without faking pass counts.')
    parser.add_argument('--json-out', type=Path, default=None, help='Write structured JSON report to path.')
    args = parser.parse_args(argv)

    python_exe = _resolve_python()
    cmd = [
        python_exe,
        '-m',
        'pytest',
        '-c',
        str(E2E_INI),
        f'--rootdir={REPO_ROOT}',
    ]
    if args.tier != 'all':
        cmd.extend(['-m', f'tier{args.tier}'])
    cmd.append(str(REPO_ROOT / 'tests' / 'e2e'))

    with tempfile.NamedTemporaryFile(prefix='priyo_e2e_raw_', suffix='.json', delete=False) as tmp:
        raw_report_path = Path(tmp.name)

    env = dict(os.environ)
    env['PRIYO_E2E_REPORT_JSON'] = str(raw_report_path)

    try:
        proc = subprocess.run(cmd, cwd=REPO_ROOT, env=env)
        raw_data: dict[str, Any] = {'exitstatus': proc.returncode, 'collected': 0, 'records': []}
        if raw_report_path.is_file():
            raw_data = json.loads(raw_report_path.read_text(encoding='utf-8'))
    finally:
        try:
            raw_report_path.unlink(missing_ok=True)
        except OSError:
            pass

    collected = int(raw_data.get('collected', 0))
    records = list(raw_data.get('records', []))
    classified = classify_test_records(records, proc.returncode)
    report = summarize(classified, collected=collected)
    report['mode'] = 'diagnostic' if args.diagnostic else 'strict'
    report['tier'] = args.tier
    report['pytest_exitstatus'] = proc.returncode

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2), encoding='utf-8')

    s = report['summary']
    print(f"\n=== Priyo CX E2E Summary (mode={report['mode']}, tier={args.tier}, collected={collected}) ===")
    print(f"PASS: {s['pass']} | PENDING_IMPLEMENTATION: {s['pending_implementation']} | FAIL: {s['fail']} (CONTRACT_FAIL={s['contract_fail']}, HARNESS_ERROR={s['harness_error']})")
    if report['tiers']:
        print('By Tier:')
        for tier_name, tc in report['tiers'].items():
            print(f"  {tier_name}: pass={tc['pass']} pending={tc['pending_implementation']} fail={tc['fail']}")
    if report['modules']:
        print('By Module:')
        for mod_name, mc in report['modules'].items():
            print(f"  {mod_name}: pass={mc['pass']} pending={mc['pending_implementation']} fail={mc['fail']}")

    if collected <= 0:
        print('ERROR: Zero E2E tests were collected.', file=sys.stderr)
        return 1

    if args.diagnostic:
        return 0 if s['fail'] == 0 else 1

    # Strict mode: exit 0 ONLY if 100% of selected tests passed and pytest exited 0
    if proc.returncode == 0 and s['fail'] == 0 and s['pending_implementation'] == 0 and s['pass'] == collected:
        return 0
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
