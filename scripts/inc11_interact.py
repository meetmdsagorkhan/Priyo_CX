from playwright.sync_api import sync_playwright
BASE="http://127.0.0.1:5173/priyo/workspace/"
CHROME="/home/hatch/.cache/ms-playwright/chromium-1255/chrome-linux/chrome"
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=CHROME,args=["--no-sandbox"])
    pg=b.new_page(viewport={"width":900,"height":900})
    pg.goto(BASE+"#tickets",wait_until="networkidle"); pg.wait_for_timeout(1000)
    pg.get_by_text("Open sample workspace").click()
    pg.wait_for_selector(".desk-shell",timeout=15000); pg.wait_for_timeout(1500)
    pg.evaluate("location.hash='#tickets?view=all&source=chat'"); pg.wait_for_timeout(1500)
    def state(label):
        d=pg.evaluate("""() => { const v=document.querySelector('.desk-views'); const a=document.querySelector('#ticket-views .inbox-folder-link.active');
          const b=a?a.getBoundingClientRect():null; const vb=v?v.getBoundingClientRect():null;
          return {viewsDisplay: v?getComputedStyle(v).display:'?', viewsPos: v?getComputedStyle(v).position:'?', viewsRect: vb?[Math.round(vb.left),Math.round(vb.top),Math.round(vb.width),Math.round(vb.height)]:null,
                   active: a?a.textContent.trim():'?', activeVisible: b? (b.top>=0 && b.bottom<=innerHeight):null, activeTop: b?Math.round(b.top):null, viewsScroll: v?Math.round(v.scrollTop):null}; }""")
        print(label, d)
    state("900 default (chat filter, nav should be hidden):")
    # open via queue header toggle
    pg.get_by_label("Toggle ticket views").first.click(); pg.wait_for_timeout(800)
    state("900 after queue toggle (drawer should be open, Live chat visible):")
    pg.screenshot(path="/tmp/inc11-after/900-drawer-open.png")
    # close via the X in the drawer
    pg.get_by_label("Close ticket views").click(); pg.wait_for_timeout(800)
    state("900 after X close (nav hidden again):")
    # open via rail toggle, then pick a channel
    pg.get_by_label("Toggle ticket views").first.click(); pg.wait_for_timeout(800)
    state("900 after rail toggle (drawer open):")
    pg.evaluate("document.querySelector('#ticket-views .inbox-folder-link.active')?.scrollIntoView()")
    # short viewport rail check at 1440x700
    pg.set_viewport_size({"width":1440,"height":700}); pg.wait_for_timeout(800)
    pg.evaluate("location.hash='#tickets'"); pg.wait_for_timeout(1500)
    d=pg.evaluate("""() => { const rail=document.querySelector('.desk-rail'); const items=[...rail.querySelectorAll(':scope > *, .rail-bottom > *')].map(el=>{const b=el.getBoundingClientRect(); return {l: el.getAttribute('aria-label')||el.className, top: Math.round(b.top), bottom: Math.round(b.bottom), vis: b.bottom<=innerHeight+1};});
      return {railScrollH: rail.scrollHeight, railClientH: rail.clientHeight, items}; }""")
    print("1440x700 rail:", d)
    pg.screenshot(path="/tmp/inc11-after/1440x700-rail.png")
    # desktop: rail toggle collapses nav at >=1101
    pg.set_viewport_size({"width":1440,"height":900}); pg.wait_for_timeout(800)
    pg.evaluate("location.hash='#tickets'"); pg.wait_for_timeout(1200)
    pg.get_by_label("Toggle ticket views").first.click(); pg.wait_for_timeout(800)
    print("1440 after rail toggle (nav should hide):", pg.evaluate("() => { const v=document.querySelector('.desk-views'); return v?getComputedStyle(v).display:'?'; }"))
    pg.get_by_label("Toggle ticket views").first.click(); pg.wait_for_timeout(800)
    print("1440 after rail toggle again (nav back):", pg.evaluate("() => { const v=document.querySelector('.desk-views'); return v?getComputedStyle(v).display:'?'; }"))
    b.close()
