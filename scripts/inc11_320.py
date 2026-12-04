from playwright.sync_api import sync_playwright
CHROME="/home/hatch/.cache/ms-playwright/chromium-1255/chrome-linux/chrome"
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=CHROME,args=["--no-sandbox"])
    for w,h,name in [(320,800,"320-ticket101"),(360,800,"360-ticket101")]:
        pg=b.new_page(viewport={"width":w,"height":h})
        pg.goto("http://127.0.0.1:5173/priyo/workspace/#tickets",wait_until="networkidle"); pg.wait_for_timeout(800)
        pg.get_by_text("Open sample workspace").click(); pg.wait_for_selector(".desk-shell",timeout=15000); pg.wait_for_timeout(1500)
        pg.evaluate("location.hash='#tickets?view=all&ticket=101'"); pg.wait_for_timeout(3500)
        d=pg.evaluate("""() => { const s=document.querySelector('.conversation-person strong'); const b=s?s.getBoundingClientRect():null;
          const hd=document.querySelector('.conversation-heading'); const hb=hd?hd.getBoundingClientRect():null;
          const ha=document.querySelector('.conversation-head-actions'); const ab=ha?ha.getBoundingClientRect():null;
          return {name: s?s.textContent:'?', nameW: b?Math.round(b.width):null, nameSW: s?s.scrollWidth:null,
                  headH: hb?Math.round(hb.height):null, actionsTop: ab?Math.round(ab.top):null, actionsW: ab?Math.round(ab.width):null,
                  clipped: [...document.querySelectorAll('.conversation-person strong, .conversation-person span')].filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.textContent)}; }""")
        print(name, d)
        pg.screenshot(path=f"/tmp/inc11-after/{name}.png")
        pg.close()
    b.close()
