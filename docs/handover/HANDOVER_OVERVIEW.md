# Priyo CX — Software Team Handover
**Prepared:** 1 December 2026  
**Version handed over:** 0.3.0 (Schema revision 5)  
**Repository:** https://github.com/meetmdsagorkhan/Priyo_CX (private)  
**Review branch:** `codex/antigravity-review-20261130`  
**Main branch:** `main` (last verified commit `b74865b`)

---

## What This Project Is

**Priyo CX** is an internal customer-support platform for Priyo's own support operations. It is **not** a SaaS product to sell to other businesses.

The goal is a single integrated application covering 34 modules and 568 requirements — the full scope of a modern enterprise CX platform (comparable to Zoho Desk highest tier), built on:

- **[Zammad 7.3.0](https://zammad.com/)** — open-source helpdesk engine (AGPL-3.0) that owns identity, tickets, customers, knowledge, and native channels
- **Python/FastAPI bridge** — extension API layer adding capabilities Zammad doesn't have natively
- **React 19 / TypeScript workspace** — custom agent desk UI replacing/extending Zammad's default interface

---

## Handover Document Index

| Document | Purpose |
|---|---|
| `HANDOVER_OVERVIEW.md` ← *you are here* | Executive summary and index |
| `ARCHITECTURE.md` | System design, boundaries, data flow |
| `DEV_SETUP.md` | Local development setup step-by-step |
| `MODULE_REFERENCE.md` | Every backend module and frontend component |
| `KNOWN_ISSUES.md` | Technical debt, open defects, caveats |
| `CONTINUATION_ROADMAP.md` | What to build next, in priority order |

Existing project docs that remain authoritative:
- [`../../CONTINUE.md`](../../CONTINUE.md) — always read first when resuming; records exact checkpoint
- [`../../DESIGN.md`](../../DESIGN.md) — approved design system; governs all UI work
- [`../../PRODUCT.md`](../../PRODUCT.md) — product purpose and principles
- [`../../docs/ARCHITECTURE.md`](../ARCHITECTURE.md) — full architecture detail
- [`../../docs/DELIVERY_PLAN.md`](../DELIVERY_PLAN.md) — full delivery packages A–G
- [`../../docs/CHANNEL_MATRIX.md`](../CHANNEL_MATRIX.md) — per-channel qualification matrix
- [`../../docs/REQUIREMENTS.json`](../REQUIREMENTS.json) — all 568 requirement IDs (acceptance tracking)
- [`../../docs/VERIFICATION.md`](../VERIFICATION.md) — observed test results and gaps

---

## Current State at a Glance

### What Passes Today
| Check | Result |
|---|---|
| Python unit + integration tests | **237 passed / 9 skipped** |
| PostgreSQL 15 integration tests | **229 passed** |
| Frontend tests + production build | **17 passed + build ✅** |
| Design token drift (36 tokens) | **✅ No drift** |
| Docker packaged smoke test | **✅ Image `64e25ba3ac20`** |
| Fresh Zammad 7.3.0 disposable native run | **✅ Full `--with-chat` suite** |
| Browser / visual UI acceptance | **❌ Blocked — needs manual tab restore** |

### Implementation Coverage (Rough)
> These are engineering estimates. Formal acceptance requires auditing every requirement ID in `REQUIREMENTS.json`. Currently 0/568 are formally accepted.

| Area | ~% |
|---|---|
| Infrastructure & deployment plumbing | ~85% |
| Core ticket desk (agent-facing) | ~60% |
| Agent workspace / composers | ~55% |
| Knowledge base | ~40% |
| Customer portal | ~35% |
| Operations / QA / workflows | ~35% |
| Routing & automation | ~25% |
| Reporting / analytics | ~20% |
| Admin UI | ~20% |
| Live channel delivery | ~15% |
| AI features | ~10% |
| **Overall vs. 568 requirements** | **~25–35%** |

---

## Critical Rules for the Incoming Team

### ✅ Must Do
1. **Read `CONTINUE.md` first** every time you pick up the project. It records exact checkpoint state.
2. **Read `DESIGN.md` before any frontend work.** The design system is approved and locked. Use its CSS variables and classes.
3. **Run `python -m pytest -q` and `npm --prefix apps/workspace run build`** after every change.
4. **Keep `CONTINUE.md` and `docs/WORK_LOG.md` updated** at meaningful checkpoints.
5. **Use explicit schema migrations** (never alter tables from application startup code). Current revision is 5.
6. **Keep Zammad as the authority** for tickets, customers, identity, and articles. Never store competing copies.

### ❌ Never Do
- Never put the bridge operator token or Zammad API token in a browser bundle.
- Never auto-retry an ambiguous (timeout/unknown) message send — this causes duplicate sends.
- Never modify `deploy/upstream/` files — only the override `deploy/compose.priyo.yml`.
- Never delete data-bearing Docker volumes to fix a startup problem.
- Never commit `.env`, credentials, customer data, or backup files.
- Never claim a feature is complete because navigation exists or a test passes — live delivery + acceptance evidence is required.

---

## Repository Layout

```
Priyo_CX/
├── CONTINUE.md              ← START HERE when resuming
├── DESIGN.md                ← Design system authority
├── PRODUCT.md               ← Product purpose
├── AGENTS.md                ← AI-agent rules (can ignore for human dev)
├── apps/
│   └── workspace/           ← React 19 / TypeScript agent desk (Vite)
│       └── src/             ← 34 .tsx component files
├── services/
│   └── bridge/              ← Python/FastAPI extension bridge
│       ├── priyo_bridge/    ← 45 Python modules
│       ├── requirements.txt
│       └── requirements-dev.txt
├── deploy/
│   ├── upstream/            ← Zammad official Compose (DO NOT EDIT)
│   └── compose.priyo.yml    ← Priyo override Compose
├── scripts/                 ← Dev, test, smoke, backup tools
├── docs/                    ← All documentation
│   ├── handover/            ← This handover package
│   ├── ARCHITECTURE.md
│   ├── DELIVERY_PLAN.md
│   ├── CHANNEL_MATRIX.md
│   ├── REQUIREMENTS.json    ← 568 requirement IDs
│   └── WORK_LOG.md
├── tests/                   ← Python test suite
└── config/                  ← Environment config templates
```

---

## Tech Stack Quick Reference

| Layer | Technology | Version |
|---|---|---|
| Helpdesk engine | Zammad | 7.3.0 (pinned) |
| Extension API | FastAPI + Uvicorn | 0.165.0 / 0.54.0 |
| Extension DB | PostgreSQL | 15 |
| ORM | SQLAlchemy | 2.1.9 |
| HTTP client | httpx | 0.28.1 |
| Config | pydantic-settings | 2.16.3 |
| Frontend framework | React + React DOM | 19.2.0 |
| Frontend build | Vite | (see package.json) |
| Icons | Lucide React | 0.468.0 |
| Fonts | Manrope Variable | (fontsource) |
| Edge / TLS | Caddy | (see Caddyfile) |
| Containers | Docker Compose | 2.24.4+ |
| Python | CPython | 3.13+ |
| Node | Node.js | 22+ |

---

## First Day Checklist for Incoming Developer

- [ ] Clone from `https://github.com/meetmdsagorkhan/Priyo_CX.git`
- [ ] Checkout `codex/antigravity-review-20261130` (latest safe review snapshot)
- [ ] Read `CONTINUE.md` end-to-end
- [ ] Read `DESIGN.md` (design system)
- [ ] Read `docs/ARCHITECTURE.md` (system boundaries)
- [ ] Follow `docs/handover/DEV_SETUP.md` to set up local environment
- [ ] Run `python -m pytest -q` → should be 237 passed / 9 skipped
- [ ] Run `npm --prefix apps/workspace run build` → should succeed
- [ ] Start synthetic preview and open `http://127.0.0.1:5173/priyo/workspace/#tickets`
- [ ] Read `docs/DELIVERY_PLAN.md` packages A–G for the full scope
- [ ] Read `docs/handover/CONTINUATION_ROADMAP.md` for immediate next work
