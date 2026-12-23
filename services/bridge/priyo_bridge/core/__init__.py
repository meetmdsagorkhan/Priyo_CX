"""Priyo's own lightweight helpdesk core, replacing Zammad.

Plan: docs/LIGHTWEIGHT_CORE_PLAN.md. Selected with
``BRIDGE_CORE_BACKEND=local``; the default ``zammad`` keeps today's
behaviour unchanged.

* models.py    — the core tables (schema revision 7)
* calls.py     — every Zammad call the bridge makes: the contract
* transport.py — answers those calls in-process from the core tables
"""
from . import models  # noqa: F401  (registers the tables on Base.metadata)
