#!/usr/bin/env python3
"""Phase 9 — local go-live qualification check (no Docker, no network).

Runs only the checks that can be done on this machine: edge/compose/
env static configuration, the workspace CSS accessibility floor, the
Bengali + English core strings, and the gate/blocker register. Prints
one JSON report on stdout and exits 0 when no hard check fails.

What this does NOT do (and must never be quoted as doing):
  * deploy to staging or production (see docs/STAGING-RUNBOOK.md),
  * run the restore drill (blocker B12 — see
    docs/UPGRADE-RESTORE-REHEARSAL.md),
  * run PostgreSQL / Docker smoke / native qualification (CI at the
    final push), or a live-browser accessibility / load pass.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "bridge"))

from priyo_bridge.golive import (  # noqa: E402
    GATES,
    GO_LIVE_BLOCKERS,
    a11y_css_failures,
    check_bridge_security_headers,
    check_caddyfile,
    check_compose_security,
    check_env_example,
    localisation_failures,
)


def main():
    hard_failures = []
    warnings = []

    hard_failures += [f"caddy: {f}" for f in check_caddyfile((ROOT / "deploy" / "Caddyfile").read_text())]
    hard_failures += [f"compose: {f}" for f in check_compose_security((ROOT / "deploy" / "compose.priyo.yml").read_text())]
    hard_failures += [f"env-example: {f}" for f in check_env_example((ROOT / ".env.example").read_text())]
    hard_failures += [f"css-a11y: {f}" for f in
                      a11y_css_failures((ROOT / "apps" / "workspace" / "src" / "design-system.css").read_text())]
    hard_failures += [f"localisation: {f}" for f in localisation_failures()]
    # The bridge security-header contract is checked live in the test
    # suite; here it is a static import sanity check only.
    assert callable(check_bridge_security_headers)

    requirements = json.loads((ROOT / "docs" / "REQUIREMENTS.json").read_text())
    reqs = requirements.get("requirements", [])
    verified = sum(1 for r in reqs if r.get("status") == "verified")
    partial = sum(1 for r in reqs if r.get("status") == "partial")
    unverified = sum(1 for r in reqs if r.get("status") == "unverified")
    if verified:
        warnings.append(f"REQUIREMENTS.json records {verified} verified requirements; "
                        "go-live acceptance still needs every required ID linked to passing evidence.")
    warnings.append(
        "Known pre-existing failure (hygiene step before the final push, do NOT weaken the test): "
        "tests/test_foundation.py::test_every_original_catalogue_bullet_is_traceable — "
        f"REQUIREMENTS.json currently {partial} partial / {unverified} unverified / {verified} verified "
        "of 568 requirements; the generated register does not match the partial states.")
    warnings.append("CI-deferred: pytest on 3.13/3.14, test_postgres.py, smoke_bridge.py, "
                    "test_native.py (incl. --with-chat), npm test, npm run build on the exact image.")
    warnings.append("Live browser pass still open: layouts at 1440/1100/760/320px, 200% zoom, "
                    "keyboard walkthrough, WCAG AA contrast, live Bengali + English text.")

    report = {
        "hard_failures": hard_failures,
        "warnings": warnings,
        "gates": [{"id": g["id"], "area": g["area"], "status": g["status"]} for g in GATES],
        "blockers_open": len(GO_LIVE_BLOCKERS),
        "blockers": [b["id"] for b in GO_LIVE_BLOCKERS],
        "restore_drill_completed": False,
        "staging_deployment_completed": False,
        "production_ready": False,
        "requirements": {"total": len(reqs), "verified": verified, "partial": partial, "unverified": unverified},
    }
    print(json.dumps(report, indent=2))
    return 1 if hard_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
