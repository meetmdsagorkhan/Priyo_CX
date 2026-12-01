# Priyo CX — Software Team Handover Package

**Date:** 1 December 2026 | **Version:** 0.3.0 | **Schema:** Rev 5

This folder contains everything the incoming software team needs to understand, run, and continue the Priyo CX project.

For a live walkthrough, use the [demo guide](DEMO.md).

---

## 📖 Read in This Order

| # | Document | Purpose | Time |
|---|---|---|---|
| 1 | [HANDOVER_OVERVIEW.md](HANDOVER_OVERVIEW.md) | Executive summary, ground rules, repo layout, quick-start checklist | 15 min |
| 2 | [ARCHITECTURE_SUMMARY.md](ARCHITECTURE_SUMMARY.md) | System diagram, data flow, security model, DB schema overview | 20 min |
| 3 | [DEV_SETUP.md](DEV_SETUP.md) | Step-by-step local dev setup, running tests, preview | 30 min (+ setup time) |
| 4 | [MODULE_REFERENCE.md](MODULE_REFERENCE.md) | Every backend module + frontend component explained | Reference |
| 5 | [KNOWN_ISSUES.md](KNOWN_ISSUES.md) | Blockers, technical debt, honest gaps | 20 min |
| 6 | [CONTINUATION_ROADMAP.md](CONTINUATION_ROADMAP.md) | Phased backlog of what to build next | 20 min |

---

## 🔗 Project Root Documents (Also Read)

| Document | Purpose |
|---|---|
| [`../../CONTINUE.md`](../../CONTINUE.md) | Exact dev checkpoint — always read when resuming |
| [`../../DESIGN.md`](../../DESIGN.md) | Approved design system — governs all UI work |
| [`../../PRODUCT.md`](../../PRODUCT.md) | Product purpose and constraints |
| [`../ARCHITECTURE.md`](../ARCHITECTURE.md) | Full architecture (longer version) |
| [`../DELIVERY_PLAN.md`](../DELIVERY_PLAN.md) | Complete delivery packages A–G |
| [`../CHANNEL_MATRIX.md`](../CHANNEL_MATRIX.md) | Per-channel qualification matrix |
| [`../REQUIREMENTS.json`](../REQUIREMENTS.json) | 568 requirement IDs for acceptance tracking |
| [`../VERIFICATION.md`](../VERIFICATION.md) | Observed test results and open gaps |
| [`../WORK_LOG.md`](../WORK_LOG.md) | Chronological development log |

---

## ⚡ TL;DR for the Team

**What it is:** An internal customer support platform for Priyo, based on Zammad 7.3.0 + a Python FastAPI extension layer + React 19 frontend.

**Current state:** Core ticket desk, customer management, knowledge base, live chat, and customer portal foundations exist. Requirement-by-requirement acceptance is still open across the 568-item catalogue. Production infrastructure and live channel delivery are pending. See [progress accounting](../PROGRESS.md).

**Biggest immediate gaps:**
1. No real email/WhatsApp/channel delivery (only stored + queued)
2. No production server or domain
3. Browser visual acceptance unfinished
4. Privacy erasure, knowledge publication, and migration import return 501

**How to start:**
```bash
git clone https://github.com/meetmdsagorkhan/Priyo_CX.git
cd Priyo_CX
cat CONTINUE.md        # read the checkpoint
cat docs/handover/DEV_SETUP.md  # follow setup
python -m pytest -q    # should pass 237/9skip
npm --prefix apps/workspace run build  # should succeed
```

---

## 🏗️ Stack at a Glance

| Component | Technology |
|---|---|
| Helpdesk engine | Zammad 7.3.0 (AGPL-3.0) |
| Extension API | Python 3.13 + FastAPI 0.165 + PostgreSQL 15 |
| Agent desk UI | React 19 + TypeScript + Vite |
| Edge / TLS | Caddy |
| Containers | Docker Compose 2.24.4+ |
| Icons | Lucide React |
| Fonts | Manrope Variable |
| Design system | DESIGN.md → design-system.css (36 CSS tokens) |

---

## ✅ Last Verified Checks (30 November 2026)

| Check | Result |
|---|---|
| `python -m pytest -q` | 237 passed / 9 skipped |
| `python scripts/test_postgres.py` | 229 passed |
| `npm test` + `npm run build` | 17 passed + build ✅ |
| Docker smoke (`scripts/smoke_bridge.py`) | ✅ Image `64e25ba3ac20` |
| Fresh native Zammad run (`--with-chat`) | ✅ Project `bc25ad5086` |
| Browser visual acceptance | ❌ Needs manual review |

---

*Prepared by the AI development session on 1 December 2026. Contact the previous developer (meetmdsagorkhan) for questions about decisions and reasoning recorded in `docs/CONVERSATION_CHECKPOINT.md`.*
