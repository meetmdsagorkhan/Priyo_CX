#!/usr/bin/env python3
"""Increment 11 BEFORE audit: screenshot every screen + probe overflow/clipping.
Synthetic preview data only. Saves under /tmp/inc11-after/."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5173/priyo/workspace/"
OUT = Path("/tmp/inc11-after")
OUT.mkdir(parents=True, exist_ok=True)
LOG = open(OUT / "probe.jsonl", "w")
CHROME = "/home/hatch/.cache/ms-playwright/chromium-1255/chrome-linux/chrome"

PROBE_JS = """() => {
  const r = {innerW: innerWidth, innerH: innerHeight, docScrollW: document.documentElement.scrollWidth,
    docScrollH: document.documentElement.scrollHeight, hOverflow: [], clippedText: [], rail: [], inspector: null, owner: null, viewsDisplay: null, viewsRect: null};
  for (const el of document.querySelectorAll('body *')) {
    const b = el.getBoundingClientRect();
    if (b.width > 0 && (b.right > innerWidth + 1 || b.left < -1)) {
      const cls = (el.className && el.className.baseVal !== undefined ? el.className.baseVal : el.className || '').toString().slice(0, 80);
      r.hOverflow.push({tag: el.tagName, cls, left: Math.round(b.left), right: Math.round(b.right), text: (el.textContent||'').trim().slice(0, 60)});
      if (r.hOverflow.length > 25) break;
    }
  }
  for (const el of document.querySelectorAll('.ticket-item-title, .ticket-item-meta strong, .conversation-person strong, h1, h2, h3, .desk-ticket-properties label, .property-owner, .report-row a, .knowledge-list strong, .customer-name')) {
    if (el.scrollWidth > el.clientWidth + 2) r.clippedText.push({cls: (el.className||'').toString().slice(0,60), sw: el.scrollWidth, cw: el.clientWidth, text: (el.textContent||'').trim().slice(0,70)});
  }
  const rail = document.querySelector('.desk-rail');
  if (rail) for (const el of rail.querySelectorAll(':scope > *')) {
    const b = el.getBoundingClientRect();
    r.rail.push({tag: el.tagName, cls: (el.className||'').toString().slice(0,40), top: Math.round(b.top), bottom: Math.round(b.bottom), h: Math.round(b.height), visible: b.bottom <= innerHeight + 1 && b.top >= -1});
  }
  const rb = document.querySelector('.rail-bottom');
  if (rb) { const b = rb.getBoundingClientRect(); r.railBottom = {top: Math.round(b.top), bottom: Math.round(b.bottom), h: Math.round(b.height)}; }
  const insp = document.querySelector('.desk-customer-panel');
  if (insp) { const b = insp.getBoundingClientRect(); r.inspector = {left: Math.round(b.left), right: Math.round(b.right), w: Math.round(b.width), visible: b.right <= innerWidth + 1, display: getComputedStyle(insp).display}; }
  const views = document.querySelector('.desk-views');
  if (views) { const b = views.getBoundingClientRect(); r.viewsDisplay = getComputedStyle(views).display; r.viewsRect = {left: Math.round(b.left), right: Math.round(b.right), w: Math.round(b.width)}; }
  const owners = [...document.querySelectorAll('.property-owner')].slice(0, 6).map(po => {
    const spans = [...po.querySelectorAll(':scope > span, :scope > strong')].map(s => ({t: (s.textContent||'').trim().slice(0,30), l: Math.round(s.getBoundingClientRect().left), r: Math.round(s.getBoundingClientRect().right)}));
    return {text: (po.textContent||'').trim().slice(0,60), spans};
  });
  r.owner = owners;
  const railLinks = [...document.querySelectorAll('.desk-rail > a, .desk-rail > button, .rail-bottom > a')].map(el => {
    const svg = el.querySelector('svg');
    return {label: el.getAttribute('aria-label') || el.getAttribute('title') || '', color: getComputedStyle(el).color,
      svgColor: svg ? getComputedStyle(svg).color : null, svgStroke: svg ? svg.getAttribute('stroke') : null};
  });
  r.railLinks = railLinks;
  const x = document.querySelector('.desk-views-close');
  if (x) { const b = x.getBoundingClientRect(); r.closeBtn = {display: getComputedStyle(x).display, top: Math.round(b.top), left: Math.round(b.left)}; }
  const ha = document.querySelector('.conversation-head-actions');
  if (ha) { const b = ha.getBoundingClientRect(); r.headActions = {display: getComputedStyle(ha).display, h: Math.round(b.height), top: Math.round(b.top), bottom: Math.round(b.bottom)}; }
  return r;
}"""

def probe(page, name):
    try:
        d = page.evaluate(PROBE_JS)
    except Exception as e:
        d = {"error": str(e)}
    d["screen"] = name
    LOG.write(json.dumps(d) + "\n"); LOG.flush()
    issues = []
    if d.get("docScrollW", 0) > d.get("innerW", 0) + 1:
        issues.append(f"DOC H-OVERFLOW scrollW={d['docScrollW']} innerW={d['innerW']}")
    for o in d.get("hOverflow", [])[:4]:
        issues.append(f"OVERFLOW {o['tag']}.{o['cls']} right={o['right']} :: {o['text']}")
    for c in d.get("clippedText", [])[:4]:
        issues.append(f"CLIPPED {c['cls']} sw={c['sw']} cw={c['cw']} :: {c['text']}")
    insp = d.get("inspector")
    if insp and not insp["visible"]:
        issues.append(f"INSPECTOR CUT OFF right={insp['right']} innerW={d['innerW']} w={insp['w']}")
    for item in d.get("rail", []):
        if not item["visible"]:
            issues.append(f"RAIL CLIPPED {item['tag']}.{item['cls']} bottom={item['bottom']} innerH={d['innerH']}")
    for o in d.get("owner", []) or []:
        sp = o.get("spans", [])
        if len(sp) >= 2 and sp[1]["l"] - sp[0]["r"] < 2:
            issues.append(f"OWNER RUN-TOGETHER gap={sp[1]['l']-sp[0]['r']} :: {o['text']}")
    print(f"[{name}] " + (" | ".join(issues) if issues else "no probe issues"))
    return d

def shot(page, name):
    page.screenshot(path=str(OUT / f"{name}.png"))

def go(page, h, wait=1800):
    page.evaluate(f"location.hash = '{h}'")
    page.wait_for_timeout(wait)

def main():
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("response", lambda r: errors.append(f"HTTP {r.status} {r.url}") if r.status >= 400 else None)
        page.goto(BASE + "#tickets", wait_until="networkidle")
        page.wait_for_timeout(1200)
        shot(page, "00-gate-1440"); probe(page, "00-gate-1440")
        page.get_by_text("Open sample workspace").click()
        page.wait_for_selector(".desk-shell", timeout=15000)
        page.wait_for_timeout(1800)

        go(page, "#tickets")
        page.wait_for_timeout(1200)
        shot(page, "01-inbox-1440"); probe(page, "01-inbox-1440")
        try:
            page.get_by_label("Hide customer details").click(); page.wait_for_timeout(800)
            shot(page, "02-inbox-noinspector-1440"); probe(page, "02-inbox-noinspector-1440")
            page.get_by_label("Show customer details").click(); page.wait_for_timeout(800)
        except Exception as e:
            print("inspector toggle failed:", e)
        go(page, "#tickets?view=all&source=chat")
        page.wait_for_selector("text=Waiting conversations", timeout=15000)
        page.wait_for_timeout(1000)
        shot(page, "03-chat-waiting-1440"); probe(page, "03-chat-waiting-1440")
        try:
            page.get_by_text("Accept new chats").click()
            page.wait_for_selector("text=Stop accepting chats", timeout=10000)
            page.get_by_text("Accept next conversation").click()
            page.wait_for_selector("text=Sample website visitor", timeout=15000)
            page.wait_for_timeout(1200)
            shot(page, "04-chat-open-1440"); probe(page, "04-chat-open-1440")
        except Exception as e:
            print("chat accept failed:", e)
        go(page, "#tickets?view=all&ticket=101")
        page.wait_for_timeout(2000)
        shot(page, "05-ticket101-1440"); probe(page, "05-ticket101-1440")
        try:
            page.get_by_label("Search tickets").fill("zzzqqq"); page.wait_for_timeout(1200)
            shot(page, "06-inbox-search-empty-1440"); probe(page, "06-inbox-search-empty-1440")
            page.get_by_label("Search tickets").fill(""); page.wait_for_timeout(1000)
        except Exception as e:
            print("queue search failed:", e)
        try:
            page.get_by_label("Table layout").click(); page.wait_for_timeout(1000)
            shot(page, "07-inbox-table-1440"); probe(page, "07-inbox-table-1440")
            page.get_by_label("Conversation layout").click(); page.wait_for_timeout(800)
        except Exception as e:
            print("table layout failed:", e)
        go(page, "#customers")
        shot(page, "08-customers-1440"); probe(page, "08-customers-1440")
        try:
            page.get_by_label("Search customers").fill("Amina"); page.wait_for_timeout(1500)
            shot(page, "09-customers-search-1440"); probe(page, "09-customers-search-1440")
            page.get_by_text("Amina Begum").first.click(); page.wait_for_timeout(2000)
            shot(page, "10-customers-profile-1440"); probe(page, "10-customers-profile-1440")
        except Exception as e:
            print("customers flow failed:", e)
        go(page, "#customers")
        try:
            page.get_by_text("Add customer", exact=True).click(); page.wait_for_timeout(800)
            shot(page, "11-customers-add-1440"); probe(page, "11-customers-add-1440")
        except Exception as e:
            print("add customer failed:", e)
        go(page, "#knowledge")
        page.wait_for_timeout(1500)
        shot(page, "12-knowledge-1440"); probe(page, "12-knowledge-1440")
        try:
            page.locator(".knowledge-list > button").first.click(); page.wait_for_timeout(1500)
            shot(page, "13-knowledge-article-1440"); probe(page, "13-knowledge-article-1440")
        except Exception as e:
            print("knowledge article failed:", e)
        try:
            go(page, "#knowledge"); page.wait_for_timeout(1200)
            page.get_by_text("Drafts", exact=True).click(); page.wait_for_timeout(1000)
            shot(page, "14-knowledge-drafts-1440"); probe(page, "14-knowledge-drafts-1440")
        except Exception as e:
            print("knowledge drafts failed:", e)
        go(page, "#reports")
        page.wait_for_timeout(1500)
        shot(page, "15-reports-1440"); probe(page, "15-reports-1440")
        for name, h in [("incidents","#operations/incidents"),("approvals","#operations/approvals"),
                        ("forms","#operations/forms"),("guides","#operations/guides"),
                        ("reviews","#operations/reviews"),("shifts","#operations/shifts"),
                        ("sla","#operations/sla"),("routing","#operations/routing"),
                        ("macros","#operations/macros"),("community","#operations/community"),
                        ("notifications","#operations/notifications")]:
            go(page, h, 2000)
            shot(page, f"16-ops-{name}-1440"); probe(page, f"16-ops-{name}-1440")
        try:
            go(page, "#operations/incidents", 2000)
            page.locator(".record-title").first.click(); page.wait_for_timeout(1200)
            shot(page, "17-ops-incident-open-1440"); probe(page, "17-ops-incident-open-1440")
        except Exception as e:
            print("incident open failed:", e)
        go(page, "#tickets/new")
        page.wait_for_timeout(1200)
        shot(page, "18-newticket-1440"); probe(page, "18-newticket-1440")
        try:
            page.get_by_label("Find customer for new ticket").fill("Amina"); page.wait_for_timeout(1500)
            page.locator(".new-ticket-customer-results button").first.click(); page.wait_for_timeout(800)
            shot(page, "19-newticket-customer-1440"); probe(page, "19-newticket-customer-1440")
        except Exception as e:
            print("new ticket customer failed:", e)
        go(page, "#widget-admin")
        page.wait_for_timeout(1500)
        shot(page, "20-widget-admin-1440"); probe(page, "20-widget-admin-1440")

        for w, h in [(1100, 900), (760, 900), (320, 800)]:
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(600)
            for name, hh, wait in [
                ("inbox", "#tickets", 1800),
                ("ticket101", "#tickets?view=all&ticket=101", 2000),
                ("chat", "#tickets?view=all&source=chat", 1800),
                ("customers", "#customers", 1200),
                ("knowledge", "#knowledge", 1500),
                ("reports", "#reports", 1500),
                ("ops-incidents", "#operations/incidents", 1800),
                ("newticket", "#tickets/new", 1200),
            ]:
                go(page, hh, wait)
                shot(page, f"{w}-{name}"); probe(page, f"{w}-{name}")
        page.set_viewport_size({"width": 720, "height": 900})
        go(page, "#tickets?view=all&ticket=101", 2000)
        shot(page, "zoom200-inbox"); probe(page, "zoom200-inbox")
        go(page, "#tickets?view=all&source=chat", 1800)
        shot(page, "zoom200-chat"); probe(page, "zoom200-chat")

        print("console/page errors:", len(errors))
        for e in errors[:15]:
            print("ERR:", e[:300])
        browser.close()

if __name__ == "__main__":
    main()
