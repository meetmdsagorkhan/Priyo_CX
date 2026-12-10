#!/usr/bin/env python3
"""Capture Priyo_CX workspace screenshots at 6 widths for a given phase.

Usage: python3 screenshots.py before|after
       python3 screenshots.py light|dark <light|dark>
Requires: preview bridge on :8100 and vite dev on :5173 (see run_preview.sh).
Writes PNGs to ~/workspace/priyo-cx-team/.zoho-redesign/screenshots/<phase>/.
Widths match the tester's Responsive Layout Check sweep
(1440/1280/1024/768/390) plus 1920 desktop.

Light/dark theme passes (dark-mode round, DARK-SPEC.md §9): the second
argument forces a theme for a light-vs-dark comparison at 1440 and
390. Dark forces the theme three ways, because the app has three
theme sources: the server /hq/preferences (agent console — route
interception rewrites the GET to appearance 'dark', since the preview
server defaults to light and TopBar reconciliation would otherwise
flip a localStorage-only setting back); the pre-paint cache
(localStorage priyo:appearance, set by an init script so the
sign-in gate renders dark); and the visitor's OS (Playwright
color_scheme='dark', which the portal, sign-in gates and widget
resolve from). The light pass forces nothing — it records the
current light rendering at the same widths for comparison.
"""
import json
import sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

PHASE = sys.argv[1] if len(sys.argv) > 1 else "before"
THEME = sys.argv[2] if len(sys.argv) > 2 else None
DARK = THEME == "dark"
ROOT = Path.home() / "workspace/priyo-cx-team/.zoho-redesign"
OUT = ROOT / "screenshots" / PHASE
OUT.mkdir(parents=True, exist_ok=True)

BASE = "http://127.0.0.1:5173/priyo/workspace/"
WIDGET = "http://127.0.0.1:5173/priyo/workspace/widget.html"
# Theme passes compare at 1440 and 390 only; legacy phases keep the full sweep.
WIDTHS = [1440, 390] if THEME in ("light", "dark") else [1920, 1440, 1280, 1024, 768, 390]

# (name, hash, optional click selector after load)
SCREENS = [
    ("tickets-queue", "#tickets", None),
    ("ticket-detail", "#tickets", ".ticket-list-item"),
    ("ticket-detail-inspector", "#tickets", ".ticket-list-item"),
    ("new-ticket", "#tickets/new", None),
    ("customers", "#customers", None),
    ("knowledge", "#knowledge", None),
    ("reports", "#reports", None),
    ("hq-dashboard", "#hq", None),
    ("activities", "#activities", None),
    ("contracts", "#contracts", None),
    ("team-feeds", "#feeds", None),
    ("social", "#social", None),
    ("marketplace", "#marketplace", None),
    ("operations", "#operations/incidents", None),
    ("setup", "#setup", None),
    # The portal gate needs a customer session: open the sample one.
    ("portal", "#portal", "text=Open sample customer requests"),
]

def force_dark(page):
    """Make the dark pass actually render dark (see the module docstring)."""
    page.add_init_script("try{localStorage.setItem('priyo:appearance','dark')}catch(e){}")
    def dark_prefs(route):
        if route.request.method != "GET":
            route.continue_()
            return
        try:
            response = route.fetch()
            prefs = response.json()
            prefs["appearance"] = "dark"
            route.fulfill(response=response, json=prefs)
        except Exception:
            route.fulfill(json={
                "appearance": "dark", "font_size": "m", "notify_approvals": True,
                "notify_incidents": True, "notify_reminders": True,
                "default_scope": "workspace",
            })
    page.route("**/hq/preferences", dark_prefs)

def sign_in(page):
    page.goto(BASE, wait_until="networkidle")
    btn = page.locator("text=Open sample workspace")
    if btn.count():
        btn.first.click()
        page.wait_for_timeout(2500)
    page.wait_for_timeout(1000)

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        for width in WIDTHS:
            ctx = browser.new_context(viewport={"width": width, "height": 900},
                                      device_scale_factor=1,
                                      color_scheme="dark" if DARK else "light")
            page = ctx.new_page()
            if DARK:
                force_dark(page)
            if THEME in ("light", "dark"):
                # Sign-in gate (S16): fresh context, before any sign-in.
                try:
                    page.goto(BASE, wait_until="networkidle")
                    page.wait_for_timeout(1500)
                    page.screenshot(path=str(OUT / f"{width}-signin-gate.png"))
                    print(f"  [{width}] signin-gate ok")
                except Exception as e:
                    print(f"  [{width}] signin-gate FAILED: {e}")
            sign_in(page)
            for name, h, click in SCREENS:
                try:
                    page.goto(BASE + h, wait_until="networkidle")
                    page.wait_for_timeout(1800)
                    if click:
                        try:
                            loc = page.locator(click).first
                            if loc.count():
                                loc.click(timeout=3000)
                                # Ticket conversation or portal request list.
                                page.wait_for_selector(".conversation-heading, .portal-request-list", timeout=8000)
                                page.wait_for_timeout(1200)
                        except Exception as e:
                            print(f"  [{width}] {name}: click skipped ({e})")
                    page.screenshot(path=str(OUT / f"{width}-{name}.png"))
                    print(f"  [{width}] {name} ok")
                except Exception as e:
                    print(f"  [{width}] {name} FAILED: {e}")
            if THEME in ("light", "dark"):
                # Public widget (S14): standalone widget page; in the
                # preview the config defaults to 'Follow visitor's
                # system', so color_scheme above decides its theme.
                try:
                    page.goto(WIDGET, wait_until="networkidle")
                    page.wait_for_timeout(2000)
                    page.screenshot(path=str(OUT / f"{width}-widget-collapsed.png"))
                    print(f"  [{width}] widget-collapsed ok")
                    launcher = page.locator(".widget-launcher").first
                    if launcher.count():
                        launcher.click(timeout=3000)
                        page.wait_for_timeout(1500)
                    # Standalone widget.html opens the panel by default
                    # (window.parent === window), so a missing launcher
                    # means it is already open, not missing.
                    page.screenshot(path=str(OUT / f"{width}-widget-open.png"))
                    print(f"  [{width}] widget-open ok")
                except Exception as e:
                    print(f"  [{width}] widget FAILED: {e}")
            ctx.close()
        browser.close()
    print("done ->", OUT)

if __name__ == "__main__":
    main()
