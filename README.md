# Priyo CX

**New to this project?** → Read the **[Software Team Handover Package](docs/handover/README.md)** first.

**Resuming on another computer?** → Read **[CONTINUE.md](CONTINUE.md)** first. It records the current checkpoint, verified checks, and exact next steps.

A Zammad-based customer-experience platform for the company's own support operation. The complete target contains **34 modules and 568 individual requirements**.

**Current state:** research, architecture, pinned deployment foundation, native bootstrap tooling, a durable signed event bridge, and a persisted operations workspace for incidents, approvals, forms, guides, quality reviews and shifts. The complete catalogue is **not implemented or approved for commercial launch yet**. No production deployment or live channel connection has been made.

See [implemented workflows and local preview](docs/IMPLEMENTATION_STATUS.md) for the exact current scope.

## Decision and plan

- [Approved design system](DESIGN.md)
- [All 568 catalogue requirements and added benchmark scope](docs/FEATURE_SCOPE.md)
- [Zoho capability traceability and acceptance gates](docs/ZOHO_PARITY.json)
- [Foundation research and alternatives](docs/RESEARCH.md)
- [All 34 modules: feature gap matrix](docs/FEATURE_GAP_MATRIX.md)
- [Individual requirement IDs and acceptance tracking](docs/REQUIREMENTS.json)
- [Architecture and ownership](docs/ARCHITECTURE.md)
- [Full delivery plan and additional requirements](docs/DELIVERY_PLAN.md)
- [Channel qualification matrix](docs/CHANNEL_MATRIX.md)
- [Deployment, backup, restore and upgrade runbook](docs/OPERATIONS.md)
- [Observed verification and remaining gaps](docs/VERIFICATION.md)

Zammad owns the cases, customers, identity, native agent workspace and portal. Priyo CX extends missing capabilities through explicit APIs and signed events. We do not create a competing ticket database or count an upstream feature name as acceptance of every related requirement.

## Prepare a staging deployment

Use a dedicated host and your real support hostname. Docker Compose 2.24.4+ is required. Review [OPERATIONS.md](docs/OPERATIONS.md) before starting.

```bash
scripts/priyo init --domain support.your-company.com --email ops@your-company.com
scripts/priyo validate
scripts/priyo preflight
scripts/priyo up
```

Only `up` starts the stack. Secrets are generated locally, stored in an ignored owner-only `.env`, and never printed. Complete the native first-run administrator wizard before running the dry-run API bootstrap:

```bash
python3 scripts/bootstrap_zammad.py --url https://support.your-company.com --organization 'Your company'
```

Add `--apply` after reviewing the proposed configuration. The script prompts privately for an API token. Channel credentials, domain configuration and production access must be provided through controlled deployment configuration.

## Development checks

Python 3.13+:

```bash
python3 -m venv .venv
.venv/bin/pip install -r services/bridge/requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python scripts/test_postgres.py

# After building the production image (includes the workspace):
docker build -f services/bridge/Dockerfile -t priyo-cx/bridge:0.3.0 .
.venv/bin/python scripts/smoke_bridge.py
.venv/bin/python scripts/test_native.py
```

The PostgreSQL test creates a disposable isolated container and removes its own container/volumes afterward. It never uses the Zammad production database. To use an already provisioned dedicated test database, set `PRIYO_TEST_DATABASE_URL`; tests create and drop only randomly named test schemas.

The API process requires explicit secrets and an existing migrated database. `python -m priyo_bridge.migrate` applies the versioned bridge/workspace schema; `python -m priyo_bridge.worker` runs the projection worker. Run with `PYTHONPATH=services/bridge` from the repository root. Production Compose handles migration ordering.

The packaged notices link to `/priyo/workspace/source.tar.gz`, containing the exact extension source snapshot with a SHA256 manifest. `scripts/package_source.py` also creates a local development source bundle.

## Source layout

`deploy/upstream` contains a checksum-tracked, unmodified copy of the official Zammad Compose baseline and license. `deploy/compose.priyo.yml` adds the HTTPS edge, separate extension database, migration, API and worker. `services/bridge` contains the extension API, workflow models, ingress and tests. `apps/workspace` contains the React/TypeScript operations UI. `scripts` contains deployment, bootstrap, backup and catalogue tools. `config` and `docs` contain versioned plans and settings.

`archive/custom-core-spike` retains the incomplete earlier custom-backend experiment; it is excluded from deployment and unsupported. Optional local upstream source checkouts under `vendor` are ignored; the pinned origin/commit is recorded in deploy/upstream/PROVENANCE.json.

## License

The selected application/Compose baseline is [GNU AGPL-3.0](LICENSE); upstream notices are retained. See [licensing considerations](docs/RESEARCH.md#licensing-and-distribution). Preserve corresponding-source access for the exact shipped version where applicable. This repository does not claim third-party credentials, approvals, paid subscriptions or trademarks are provided by its software license.
