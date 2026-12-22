"""Measure every page at phone, tablet and laptop widths, with touch emulation and the matching User-Agent.

Run the app (``uv run streamlit run app.py --server.port 8541``), then::

    uv run --no-project --with playwright python scripts/device_audit.py \\
        http://localhost:8541 findings.json 320,360,390,430,768,820,1024,1180 light en [VIEW|VIEW]

Arguments: base address, output file, widths, colour schemes (light,dark), languages (en,da) and optionally the
pages to cover. Each page is opened, every expander and tab is opened too, and after each step the page is
measured for: sideways scrolling (page, inner scrollers, anything beyond the screen), a box whose value is cut off, tap targets under 44 px
(widths up to 1024), text under 12 px, chart labels outside their figure or on top of each other, and a Streamlit
exception. It needs Chrome (``channel="chrome"``) and takes about 20 s a page; it is not part of the test suite
because it needs a browser and a running app, so ``tests/test_devices.py`` holds the same rules as CSS checks.
"""
import asyncio
import json
import sys
import urllib.parse

from playwright.async_api import async_playwright

BASE = sys.argv[1]
OUT = sys.argv[2]
WIDTHS = [int(w) for w in sys.argv[3].split(",")]
SCHEMES = sys.argv[4].split(",")
LANGS = sys.argv[5].split(",")
ONLY = sys.argv[6].split("|") if len(sys.argv) > 6 else None
VIEWS = ['Home prices', 'Rates and economy', 'Find an area', 'Area profile', 'Home types', 'Climate and nature',
         'Getting around', 'Sustainable Development Goals', 'Waste and recycling (experimental)', 'Affordability',
         'Taxes', 'Before you buy', 'Sources']
if ONLY:
    VIEWS = [v for v in VIEWS if v in ONLY]
HEIGHT = {320: 640, 360: 740, 390: 844, 430: 932, 768: 1024, 820: 1180, 960: 850, 1024: 768, 1180: 820, 1280: 800}
UA_PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
UA_IPAD = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"

JS = r"""(w) => {
  const out = [];
  const vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0; };
  const sel = e => { let s = e.tagName.toLowerCase(); if (e.dataset && e.dataset.testid) s += '[' + e.dataset.testid + ']';
    else if (e.className && typeof e.className === 'string') s += '.' + e.className.trim().split(/\s+/).slice(0,2).join('.');
    return s; };
  const txt = e => (e.innerText || e.getAttribute('aria-label') || e.textContent || '').trim().replace(/\s+/g,' ').slice(0,50);
  const add = (kind, e, what) => out.push({kind, sel: sel(e), text: txt(e), what});
  const de = document.documentElement;
  if (de.scrollWidth > innerWidth + 1) out.push({kind:'page-scroll', sel:'html', text:'', what:`scrollWidth ${de.scrollWidth} > ${innerWidth}`});
  const main = document.querySelector('[data-testid="stMain"], section.main');
  if (main && main.scrollWidth > main.clientWidth + 1) out.push({kind:'main-scroll', sel:'stMain', text:'', what:`scrollWidth ${main.scrollWidth} > ${main.clientWidth}`});
  const all = [...document.querySelectorAll('body *')].filter(vis);
  const insideChart = e => e.closest('.js-plotly-plot');
  for (const e of all) {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (e.closest('svg') && e.tagName.toLowerCase() !== 'svg') continue;
    // sideways scroller or clipped box
    if (['auto','scroll'].includes(s.overflowX) && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0)
      add('inner-scroll', e, `scrollWidth ${e.scrollWidth} > clientWidth ${e.clientWidth}`);
    if (s.overflowX === 'hidden' && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 20 && txt(e))
      add('clipped', e, `scrollWidth ${e.scrollWidth} > clientWidth ${e.clientWidth}`);
    // a box's chosen value cut off (an input clips its text without any sign of it)
    if (e.tagName === 'INPUT' && e.value && e !== document.activeElement && e.scrollWidth > e.clientWidth + 1)
      add('value-cut', e, `"${e.value}" needs ${e.scrollWidth} px, has ${e.clientWidth}`);
    if (r.right > innerWidth + 1 && !e.closest('[data-testid="stSidebar"]')) {
      if (!all.some(a => a !== e && a.contains(e) && ['hidden','auto','scroll'].includes(getComputedStyle(a).overflowX) && a.getBoundingClientRect().right <= innerWidth + 1))
        add('beyond-right', e, `right ${Math.round(r.right)} > ${innerWidth}`);
    }
    if (r.left < -1) add('beyond-left', e, `left ${Math.round(r.left)}`);
  }
  // tap targets on touch widths
  if (w <= 1024) {
    const sels = 'button, a[href]:not([data-testid=stSkipToContent]), input:not([type=hidden]), select, textarea, summary, [role=tab], [role=button], [role=switch], [role=checkbox], [role=radio], [role=option], [data-baseweb=select], label';
    const seen = new Set();
    for (const e of document.querySelectorAll(sels)) {
      if (!vis(e)) continue;
      if (e.closest('.js-plotly-plot')) continue;
      const r = e.getBoundingClientRect();
      if (e.tagName === 'LABEL' && !e.querySelector('input')) continue;
      if (e.tagName === 'INPUT' && e.closest('label,[data-baseweb]')) continue;
      if (r.width < 44 || r.height < 44) {
        // inline links in running text are exempt from the height rule
        const inline = e.tagName === 'A' && getComputedStyle(e).display === 'inline';
        if (inline) continue;
        const key = sel(e) + '|' + Math.round(r.width) + 'x' + Math.round(r.height) + '|' + txt(e);
        if (seen.has(key)) continue; seen.add(key);
        add('tap-target', e, `${Math.round(r.width)}x${Math.round(r.height)}`);
      }
    }
  }
  // text size in the page (HTML text) and charts
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const small = new Map();
  while (walker.nextNode()) {
    const n = walker.currentNode; if (!n.textContent.trim()) continue;
    const e = n.parentElement; if (!e || !vis(e)) continue;
    if (['SCRIPT','STYLE','NOSCRIPT'].includes(e.tagName)) continue;
    const fs = parseFloat(getComputedStyle(e).fontSize);
    const lim = e.closest('svg') ? 12 : 12;
    if (fs < lim - 0.01) {
      const key = (e.closest('svg') ? 'svg ' : 'html ') + fs.toFixed(1);
      const rec = small.get(key) || {n: 0, ex: ''}; rec.n++; if (!rec.ex) rec.ex = n.textContent.trim().slice(0, 40) + ' <' + sel(e) + '>'; small.set(key, rec);
    }
  }
  for (const [k, v] of small) out.push({kind: 'small-text', sel: k, text: v.ex, what: `${v.n} nodes`});
  // chart boxes and label collisions
  document.querySelectorAll('.js-plotly-plot').forEach(p => {
    const r = p.getBoundingClientRect();
    if (r.right > innerWidth + 1 || r.left < -1) out.push({kind:'chart-beyond', sel:'plotly', text:'', what:`${Math.round(r.left)}..${Math.round(r.right)} vs ${innerWidth}`});
    const svg = p.querySelector('svg.main-svg'); if (!svg) return;
    const sr = svg.getBoundingClientRect();
    const texts = [...p.querySelectorAll('svg.main-svg text')].filter(t => t.getBoundingClientRect().width > 0 && getComputedStyle(t).visibility !== 'hidden' && t.textContent.trim());
    const boxes = texts.map(t => ({t: t.textContent.trim().slice(0, 25), r: t.getBoundingClientRect()}));
    let clipped = 0, ex = '';
    for (const b of boxes) if (b.r.left < sr.left - 2 || b.r.right > sr.right + 2 || b.r.top < sr.top - 2 || b.r.bottom > sr.bottom + 2) { clipped++; ex ||= b.t; }
    if (clipped) out.push({kind:'chart-label-clipped', sel:'plotly', text: ex, what: `${clipped} labels outside the figure`});
    let overlaps = 0, ox = '';
    for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i].r, b = boxes[j].r;
      const iw = Math.min(a.right, b.right) - Math.max(a.left, b.left), ih = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (iw > 2 && ih > 3) { overlaps++; ox ||= boxes[i].t + ' / ' + boxes[j].t; }
    }
    if (overlaps) out.push({kind:'chart-label-overlap', sel:'plotly', text: ox, what: `${overlaps} pairs`});
  });
  return out;
}"""

OPEN_JS = r"""async () => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  let n = 0;
  for (const d of document.querySelectorAll('[data-testid="stExpander"] details:not([open]) summary')) { d.click(); n++; await sleep(150); }
  return n;
}"""


async def measure(ctx_factory, view, width, scheme, lang, sem):
    async with sem:
        ctx = await ctx_factory(width, scheme)
        page = await ctx.new_page()
        found = []
        try:
            q = urllib.parse.urlencode({"view": view, "lang": lang})
            await page.goto(f"{BASE}/?{q}", wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_selector('[data-testid="stApp"]', timeout=60000)
            await page.wait_for_function("document.querySelectorAll('[data-testid=stSkeleton], [data-testid=stStatusWidget] [aria-label*=Running]').length === 0 && document.body.innerText.length > 400", timeout=90000)
            await page.wait_for_timeout(2500)
            err = await page.evaluate("[...document.querySelectorAll('[data-testid=stException]')].map(e=>e.innerText.slice(0,200))")
            for e in err:
                found.append({"kind": "exception", "sel": "", "text": e, "what": ""})
            step = "closed"
            found += [dict(f, step=step) for f in await page.evaluate(JS, width)]
            opened = await page.evaluate(OPEN_JS)
            if opened:
                await page.wait_for_timeout(1500)
                found += [dict(f, step=f"expanders({opened})") for f in await page.evaluate(JS, width)]
            tabs = await page.query_selector_all('[role=tab]')
            for i in range(len(tabs)):
                tabs = await page.query_selector_all('[role=tab]')
                if i >= len(tabs):
                    break
                try:
                    await tabs[i].click(timeout=3000)
                except Exception:
                    continue
                await page.wait_for_timeout(1500)
                name = (await tabs[i].inner_text())[:20] if tabs else str(i)
                found += [dict(f, step=f"tab {name}") for f in await page.evaluate(JS, width)]
        except Exception as e:
            found.append({"kind": "load-failed", "sel": "", "text": repr(e)[:200], "what": ""})
        finally:
            await ctx.close()
        for f in found:
            f.update(view=view, width=width, scheme=scheme, lang=lang)
        print(f"{view} {width} {scheme} {lang}: {len(found)}", flush=True)
        return found


async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)

        async def ctx_factory(width, scheme):
            touch = width <= 1024
            phone = width <= 430
            return await browser.new_context(
                viewport={"width": width, "height": HEIGHT.get(width, 800)}, color_scheme=scheme,
                has_touch=touch, is_mobile=width <= 820, device_scale_factor=2 if touch else 1,
                user_agent=UA_PHONE if phone else (UA_IPAD if width <= 1024 else None),
            )
        sem = asyncio.Semaphore(6)
        jobs = [measure(ctx_factory, v, w, s, l, sem) for v in VIEWS for w in WIDTHS for s in SCHEMES for l in LANGS]
        res = await asyncio.gather(*jobs)
        with open(OUT, "w") as f:
            json.dump([x for r in res for x in r], f, ensure_ascii=False, indent=1)
        await browser.close()

asyncio.run(main())
