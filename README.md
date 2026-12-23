# Priyo CX

**New to this project?** → Read the **[Software Team Handover Package](docs/handover/README.md)** first.

**Resuming on another computer?** → Read **[CONTINUE.md](CONTINUE.md)** first. It records the current checkpoint, verified checks, and exact next steps.

**Priyo Helpdesk** — Priyo's own customer-support application (tickets, conversations, customers, knowledge,
operations and reporting), on Priyo's own Python core and PostgreSQL. Zammad was retired on 22 December 2026.

**Current state (23 December 2026):** live in production at `https://helpdesk.priyospace.com/priyo/workspace/`
(code `a5306b8`, schema revision 10). Email and messenger channels ship switched off until the owner connects them;
support@priyo.com stays on Zendesk until the planned cut-over. Not every one of the 34 modules / 568 requirements is
formally accepted: see [implemented workflows](docs/IMPLEMENTATION_STATUS.md) and [requirements](docs/REQUIREMENTS.json).

**Code:** private Bitbucket repository `priyoinc/priyo-helpdesk` (branch `main` = production).

## Run, deploy and operate

- [Application guide — what each screen does](docs/APPLICATION_GUIDE.md)
- [Deploy plan — install, routine deploy, rollback, backups, go-live cut-over](docs/DEPLOY_PLAN.md)
- [Operations runbook](docs/OPERATIONS.md)
- [Developer set-up](docs/handover/DEV_SETUP.md) · [Architecture summary](docs/handover/ARCHITECTURE_SUMMARY.md) · [Known issues](docs/handover/KNOWN_ISSUES.md)
- [Customer portal](docs/CUSTOMER_PORTAL.md) · [Connections and channels](docs/CONNECTIONS.md) · [Live chat](docs/LIVE_CHAT.md) · [API channel](docs/API_CHANNEL.md)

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

Only `up` starts the stack. Secrets are generated locally, stored in an ignored owner-only `.env`, and never printed. Routine deploys on the production server use `scripts/deploy_local_core.sh`; the first administrator is created with `python -m priyo_bridge.core.admin create-admin` (see [docs/DEPLOY_PLAN.md](docs/DEPLOY_PLAN.md) §3). Channels are connected later in Setup › Channels.

## Development checks

Python 3.13+:

```bash
python3.14 -m venv .venv   # any Python 3.13 or later; plain python3 may be older
.venv/bin/pip install -r services/bridge/requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python scripts/test_postgres.py

# After building the production image (includes the workspace):
docker build -f services/bridge/Dockerfile -t priyo-cx/bridge:0.3.0 .
.venv/bin/python scripts/smoke_bridge.py
```

The PostgreSQL test creates a disposable isolated container and removes its own container/volumes afterward. It never uses the production database. To use an already provisioned dedicated test database, set `PRIYO_TEST_DATABASE_URL`; tests create and drop only randomly named test schemas.

The API process requires explicit secrets and an existing migrated database. `python -m priyo_bridge.migrate` applies the versioned bridge/workspace schema; `python -m priyo_bridge.worker` runs the projection worker. Run with `PYTHONPATH=services/bridge` from the repository root. Production Compose handles migration ordering.

The packaged notices link to `/priyo/workspace/source.tar.gz`, containing the exact extension source snapshot with a SHA256 manifest. `scripts/package_source.py` also creates a local development source bundle.

## Source layout

`deploy/compose.priyo.yml` is the whole stack: PostgreSQL, migration, application (`priyo-bridge`), worker, Caddy edge and the optional ClamAV scanner; `deploy/compose.behind-proxy.yml` is layered on hosts whose own proxy terminates HTTPS. `services/bridge` contains the application (Priyo's own core, API, workflows) and its tests. `apps/workspace` contains the React/TypeScript workspace and customer portal. `scripts` contains deploy, backup and check tools. `config` and `docs` contain settings and documentation. `third_party/zammad` keeps the Zammad licence and origin record for code derived from it.

`archive/custom-core-spike` retains the incomplete earlier custom-backend experiment; it is excluded from deployment and unsupported. Optional local upstream source checkouts under `vendor` are ignored; the origin of Zammad-derived code is recorded in third_party/zammad/PROVENANCE.json.

## License

The selected application/Compose baseline is [GNU AGPL-3.0](LICENSE); upstream notices are retained. See [licensing considerations](docs/RESEARCH.md#licensing-and-distribution). Preserve corresponding-source access for the exact shipped version where applicable. This repository does not claim third-party credentials, approvals, paid subscriptions or trademarks are provided by its software license.
