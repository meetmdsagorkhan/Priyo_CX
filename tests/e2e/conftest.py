"""Pytest fixtures and diagnostic telemetry hooks for tests/e2e/."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any, Iterator

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BRIDGE_ROOT = REPO_ROOT / 'services' / 'bridge'
for candidate in (str(REPO_ROOT), str(BRIDGE_ROOT)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from tests.e2e.harness import E2EHarness  # noqa: E402

_REPORT_RECORDS: list[dict[str, Any]] = []


@pytest.fixture
def e2e_env(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[E2EHarness]:
    db_url = os.environ.get('PRIYO_E2E_DATABASE_URL')
    harness = E2EHarness(tmp_path=tmp_path, database_url=db_url, repo_root=REPO_ROOT)
    request.node._e2e_harness = harness
    with harness:
        yield harness


@pytest.fixture
def bridge_client(e2e_env: E2EHarness) -> E2EHarness:
    return e2e_env


def _extract_markers(item: pytest.Item) -> dict[str, list[str]]:
    tiers: list[str] = []
    modules: list[str] = []
    for mark in item.iter_markers():
        if mark.name in ('tier1', 'tier2', 'tier3', 'tier4'):
            tiers.append(mark.name)
        elif mark.name == 'module' and mark.args:
            modules.append(str(mark.args[0]))
    return {'tiers': sorted(set(tiers)), 'modules': sorted(set(modules))}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[Any]):
    outcome = yield
    report = outcome.get_result()
    if not os.environ.get('PRIYO_E2E_REPORT_JSON'):
        return

    harness = getattr(item, '_e2e_harness', None)
    observed = list(harness.observed_responses) if harness is not None else []
    exc_type = None
    exc_message = None
    if call.excinfo is not None:
        exc_type = call.excinfo.type.__name__
        exc_message = str(call.excinfo.value)

    markers = _extract_markers(item)
    _REPORT_RECORDS.append({
        'nodeid': item.nodeid,
        'when': report.when,
        'outcome': report.outcome,
        'tiers': markers['tiers'],
        'modules': markers['modules'],
        'exc_type': exc_type,
        'exc_message': exc_message,
        'longrepr': str(report.longrepr) if report.failed else '',
        'observed_responses': observed,
    })


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    report_path = os.environ.get('PRIYO_E2E_REPORT_JSON')
    if not report_path:
        return
    target = Path(report_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_target = target.with_suffix(target.suffix + '.tmp')
    payload = {
        'exitstatus': exitstatus,
        'collected': getattr(session, 'testscollected', 0),
        'records': _REPORT_RECORDS,
    }
    tmp_target.write_text(json.dumps(payload, indent=2), encoding='utf-8')
    tmp_target.replace(target)
