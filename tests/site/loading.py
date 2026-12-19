# 本机运行，不在发布闸里。E:/Python/python.exe -B tests/site/loading.py [FB1 ...] [--trace DIR]
import argparse
import hashlib
import json
import mimetypes
import sys
import subprocess
import traceback
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "https://site.test/"
BOOT = json.loads((ROOT / "data/v2/boot.json").read_bytes())
PAPERS = sorted(BOOT["papers"], key=lambda p: (-p["score_total"], p["id"]))
DAY = BOOT["manifest"]["days"][BOOT["briefing_date"]]["path"]
DAYS = BOOT["manifest"]["index_shards"]
FIRST = BOOT["first_detail"]["id"]
NEXT = PAPERS[1]["id"]
COUNT = sum(DAYS[k]["count"] for k in ("1d", "7d"))
READ = '[data-act="read-next"]'
RETRY = '[data-act="retry-shards"]'
DETAIL = '[data-act="retry-detail"]'
CASES = []


def case(name, *variants):
    def register(fn):
        for arg in variants or (None,):
            CASES.append((name, arg, fn))
        return fn
    return register


class Site:
    def __init__(self, browser, width=1366):
        self.ctx = browser.new_context(viewport={"width": width, "height": 900},
                                       locale="zh-CN", service_workers="block", has_touch=True)
        self.ctx.set_default_timeout(3500)
        self.page = self.ctx.new_page()
        self.faults = {}
        self.held = {}
        self.requests = []
        self.errors = []
        self.ctx.on("page", lambda p: p.on("pageerror", lambda e: self.errors.append(str(e))))
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.ctx.route("**/*", self.route)

    def route(self, route):
        if not route.request.url.startswith(ORIGIN):
            return route.abort()
        path = urlsplit(route.request.url).path.lstrip("/") or "index.html"
        self.requests.append(path)
        fault = self.faults.get(path)
        if fault == "hold":
            self.held.setdefault(path, []).append(route)
            return
        self.reply(route, path, fault)

    def release(self, path, fault=None):
        self.faults.pop(path, None)
        routes = self.held[path]
        while routes:
            self.reply(routes[-1], path, fault)
            routes.pop()
        del self.held[path]

    def close(self):
        # Aborting a fetch in the page does not complete Playwright's route handler.
        try:
            self.faults.clear()
            for path in list(self.held):
                self.release(path, "404")
            for page in self.ctx.pages:
                page.close()
            assert not self.held, f"FE8 outstanding {list(self.held)}"
            self.ctx.unroute_all(behavior="wait")
            print("drained", sum(map(len, self.held.values())))
        finally:
            self.ctx.close()

    def reply(self, route, path, fault):
        f = ROOT / path
        if fault == "404" or not f.is_file() or ROOT not in f.resolve().parents:
            return route.fulfill(status=404, body="missing")
        if fault == "html":
            return route.fulfill(path=ROOT / "index.html", content_type="text/html; charset=utf-8")
        if fault == "timeout":
            return route.abort("timedout")
        body = f.read_text(encoding="utf8")
        if callable(fault):
            body = fault(body)
        mime = "text/javascript" if f.suffix == ".js" else mimetypes.guess_type(f)[0]
        route.fulfill(body=body, content_type=mime + "; charset=utf-8")

    def start(self):
        self.page.goto(ORIGIN)
        return self.page


def boot_variant(change):
    def inject(html):
        marker = '<script id="thoradar-boot" type="application/json">'
        head, rest = html.split(marker)
        raw, tail = rest.split("</script>", 1)
        return head + marker + change(raw).replace("<", r"\u003c") + "</script>" + tail
    return inject


def current(p):
    return p.locator(".paper-body").get_attribute("data-paper")


def settle(p):
    p.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))")


def window(p, n):
    p.click(f'[data-days="{n}"]')


def ready(p, count=COUNT):
    p.wait_for_function("n=>document.querySelector('.hub b')?.textContent===String(n)", arg=count)


@case("FB1", *[(f"assets/{f}.js", mode) for f in ("app", "reader")
               for mode in ("404", "timeout", "html", "hold")], ("assets/app.css", "404"))
def startup(s, variant):
    path, mode = variant
    s.faults[path] = mode
    p = s.page
    p.goto(ORIGIN, wait_until="commit" if mode == "hold" else "load")
    if path.endswith(".css"):
        box = p.locator(".mark").bounding_box()
        rail = p.locator(".rail").bounding_box()
        print("mark", box, "rail", rail)
        assert box["width"] <= 64 and rail["y"] < 900, "oversized mark/missing directory"
        return
    if mode == "hold":
        p.wait_for_timeout(8500)
    else:
        p.wait_for_timeout(250)
    button = p.get_by_role("button", name="重新加载")
    text = p.locator("body").inner_text()
    print("fallback", repr(text[:70]), "retry", button.count())
    assert "页面没有加载出来" in text and button.is_visible(), "missing standalone fallback"
    if mode == "hold":
        s.release(path)
    else:
        s.faults.clear()
        button.click()
    ready(p, len(PAPERS))
    assert not button.count() and "页面没有加载出来" not in p.locator("body").inner_text()


@case("FB2", "missing", "wrong", "short", "anchor", "cross", "404", "html")
def shard(s, variant):
    path = DAYS["7d"]["path"]

    def corrupt(raw):
        data = json.loads(raw)
        if variant == "missing":
            del data["papers"]
        elif variant == "short":
            data["papers"].pop()
        elif variant == "cross":
            data["papers"][1]["id"] = BOOT["papers"][1]["id"]
        elif variant == "anchor":
            data["anchor_date"] = "2000-01-01"
        else:
            return (ROOT / DAYS["30d"]["path"]).read_text(encoding="utf8")
        return json.dumps(data)
    s.faults[path] = variant if variant in ("404", "html") else corrupt
    p = s.start()
    window(p, 7)
    p.locator(".shard-banner:not(.error)").wait_for(state="hidden")
    print("count", p.inner_text(".hub b"), "retry", p.locator(RETRY).count())
    assert p.locator(RETRY).is_visible() and p.inner_text(".hub b") == str(len(PAPERS)), "B-01 incomplete"
    s.faults.clear()
    p.click(RETRY)
    ready(p)
    assert not p.locator(".shard-banner").count()


@case("FB2", "swap", "absent", "404")
def detail(s, variant):
    def corrupt(raw):
        data = json.loads(raw)
        rows = data["details"]
        if variant == "swap":
            rows[NEXT] = rows[PAPERS[2]["id"]]
        else:
            del rows[NEXT]
        return json.dumps(data)
    s.faults[DAY] = "404" if variant == "404" else corrupt
    p = s.start()
    p.click(f'.entry[data-id="{NEXT}"]')
    p.wait_for_timeout(350)
    text = p.inner_text(".folio")
    print("paper", current(p), "abstract", p.locator(".abs").count(), "links", p.locator(".folio a").count(),
          "retry", p.locator(DETAIL).count(), "note", p.locator(".folio .note").all_text_contents())
    assert current(p) == NEXT and p.inner_text(".article-title")
    assert "这条的详细内容加载失败" in text and p.locator(DETAIL).is_visible(), "B-02 bad detail"
    assert not p.locator(".folio a,.abs").count()
    s.faults.clear()
    p.click(DETAIL)
    p.locator(".abs").wait_for()
    assert NEXT in p.get_attribute(".pubmeta a", "href")


@case("FB2", 1, 7)
def broken_boot(s, days):
    fallback(s)
    s.faults["data/v2/manifest.json"] = "404"
    p = s.page
    p.add_init_script(f"localStorage.setItem('thoradar.view.v1',JSON.stringify({{v:1,days:{days}}}))")
    s.start()
    p.wait_for_timeout(350)
    print("boot", p.inner_text("#app")[:90], "errors", s.errors)
    assert "加载失败" in p.inner_text("#app") and p.locator(RETRY).is_visible(), "B-01 no recovery"
    assert not p.locator(".rail .chip,.hub b").count() and "0 篇" not in p.inner_text("#app")
    s.faults.clear()
    p.click(RETRY)
    ready(p, COUNT if days == 7 else len(PAPERS))
    p.locator(".article-title").wait_for()


@case("FB2", "404", "success", "retry")
def late(s, variant):
    path = DAYS["7d"]["path"]
    s.faults[path] = "404" if variant == "retry" else "hold"
    p = s.start()
    window(p, 7)
    if variant == "retry":
        p.locator(RETRY).wait_for()
        s.faults[path] = "hold"
        p.click(RETRY)
    window(p, 1)
    during = p.locator(".shard-banner").all_text_contents()
    s.release(path, None if variant == "success" else "404")
    p.wait_for_timeout(300)
    after = p.locator(".shard-banner").all_text_contents()
    print("cached", during, "after", after)
    assert not during and not after, "A-01 stale display"
    ready(p, len(PAPERS))
    window(p, 7)
    ready(p)


@case("FB4")
def persist(s, _):
    p = s.start()
    old = current(p)
    p.click(READ)
    new = current(p)
    p.reload()
    actual = current(p)
    print("before", old, "advanced", new, "restored", actual)
    assert actual == new != old, "restored wrong paper"
    assert p.locator(f'.seen [data-id="{old}"]').count()


@case("FB6")
def language(s, _):
    p = s.start()
    window(p, 7)
    ready(p)
    p.fill("#q", "cancer")
    p.click('[data-act="page-down"]')
    settle(p)
    snapshot = """() => [document.querySelector('.vlist').scrollTop, document.querySelector('#q').value,
      document.querySelector('.paper-body').dataset.paper,document.querySelector('[data-days].on').dataset.days,
      document.querySelector('.rail .chip').textContent]"""
    before = p.evaluate(snapshot)
    assert before[0] > 0
    for _ in range(2):
        p.click('[data-act="lang"]')
        settle(p)
        print("language", before, "->", p.evaluate(snapshot))
        assert p.evaluate(snapshot) == before, "directory moved"


@case("FB10")
def position(s, _):
    p = s.start()
    for direction in ["down", "down", "up", "up"]:
        p.click(f'[data-act="page-{direction}"]')
        settle(p)
        observed = p.evaluate("""() => {
          const box=document.querySelector('.vlist').getBoundingClientRect();
          const rows=[...document.querySelectorAll('.item')].filter(el=>{
            const r=el.getBoundingClientRect();
            return Math.min(r.bottom,box.bottom)-Math.max(r.top,box.top)>=r.height/2;
          });
          return [rows[0].querySelector('button').dataset.id,parseInt(document.querySelector('#position').textContent)];
        }""")
        first = next(i for i, row in enumerate(PAPERS, 1) if row["id"] == observed[0])
        print("legible", first, "counter", observed[1])
        assert first == observed[1], "sliver counted"


@case("FB11")
def links(s, _):
    def bad(raw):
        data = json.loads(raw)
        data["first_detail"]["url"] = "invalid:link"
        return json.dumps(data)
    s.faults["index.html"] = boot_variant(bad)
    p = s.start()
    urls = p.locator(".pubmeta a, .sources a:first-child").evaluate_all("els=>els.map(e=>e.getAttribute('href'))")
    print("links", urls)
    assert urls == [f"https://pubmed.ncbi.nlm.nih.gov/{FIRST}/"] * 2

@case("FB7", False, True)
def contrast(s, chosen):
    p = s.start()
    if chosen:
        p.locator(".legend-name").first.click()
        p.mouse.move(1, 1)
    for theme in ("light", "dark"):
        if theme == "dark":
            p.click('[data-act="theme"]')
        p.wait_for_timeout(350)
        ratios = p.evaluate("""() => {
          const style=getComputedStyle;
          const c=document.createElement('canvas').getContext('2d');
          const rgb=color=>{ c.fillStyle=color; c.fillRect(0,0,1,1);
            return Array.from(c.getImageData(0,0,1,1).data).slice(0,3) };
          const mix=(a,b,x)=>a.map((v,i)=>v*x+b[i]*(1-x));
          const lum=a=>a.map(v=>v/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4)
            .reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0);
          const base=rgb(style(document.querySelector('.scope')).backgroundColor);
          return [...document.querySelectorAll('.legend-name')].map(label=>{
            const sector=style(document.querySelector('.sector[data-dir="'+label.dataset.dir+'"]'));
            const bg=mix(rgb(sector.fill),base,+sector.fillOpacity);
            const fg=mix(rgb(style(label.querySelector('small')).color),bg,+style(label).opacity);
            return (Math.max(lum(fg),lum(bg))+.05)/(Math.min(lum(fg),lum(bg))+.05);
          });
        }""")
        print(theme, "chosen", chosen, "ratios", [round(x, 3) for x in ratios])
        assert len(ratios) == 6 and (theme == "light" or min(ratios) >= 4.5), "low contrast"


@case("FB8")
def keyboard(s, _):
    p = s.start()
    failures = []
    for key in ["view=1", "view=2", "tab=1", "jtab=1", "jtab=2", "jtab=0", "tab=0",
                "act=edit-dir", "act=new-dir", "tab=2", "view=0"]:
        attr, value = key.split("=")
        selector = f'[data-{attr}="{value}"]'
        p.locator(selector).first.press("Enter")
        settle(p)
        active = p.evaluate("""sel=> {
            const a=document.activeElement;
            return [a.matches(sel+',h1,h2,h3'),a.tagName,a.dataset];
        }""", selector)
        p.keyboard.press("Tab")
        nxt = p.evaluate("()=>[document.activeElement.tagName,document.activeElement.dataset]")
        print(key, active, "Tab", nxt)
        if not active[0] or nxt[0] == "BODY" or nxt[1].get("view") == "0":
            failures.append(key)
    assert not failures, failures


@case("FB9", "success", "404")
def draft(s, variant):
    path = DAYS["7d"]["path"]
    s.faults[path] = "hold"
    p = s.start()
    window(p, 7)
    p.click('[data-view="2"]')
    box = p.locator('#topic-form [name="name"]')
    box.fill("待录主题")
    box.press("ArrowLeft")
    before = p.locator(".pref-row .num").all_text_contents()
    s.release(path, None if variant == "success" else variant)
    p.wait_for_timeout(450)
    after = p.locator(".pref-row .num").all_text_contents()
    result = box.evaluate("e=>[e.value,e===document.activeElement,e.selectionStart]")
    print("draft", result, "counts", before, "->", after)
    assert result == ["待录主题", True, 3], "lost draft"
    assert before and (before != after) == (variant == "success")
    p.click('[data-view="0"]')
    if variant == "404":
        p.click(RETRY)
    ready(p)


def trace(name, rows):
    gaps = [b["t"]-a["t"] for a, b in zip(rows, rows[1:])]
    print(name, "events", max(r["event"] for r in rows), "samples", len(rows),
          "ms", round(rows[-1]["t"]-rows[0]["t"]), "maxGap", round(max(gaps, default=0)),
          "last", rows[-1], flush=True)
    if args.trace:
        args.trace.mkdir(parents=True, exist_ok=True)
        (args.trace / (name + ".json")).write_text(json.dumps(rows, ensure_ascii=False), encoding="utf8")
    assert gaps and max(gaps) <= 200, "FE4 sampling gap >200ms, rerun required"


# Clip through every scrolling ancestor, not only the nearest scroll container.
VISIBILITY = """() => {
  window.inView = el => {
    if (!el || el === document.body ||
        !el.checkVisibility({opacityProperty:true, visibilityProperty:true})) return false;
    const r=el.getBoundingClientRect();
    let x=Math.max(r.left,0), y=Math.max(r.top,0);
    let right=Math.min(r.right,innerWidth), bottom=Math.min(r.bottom,innerHeight);
    for(let n=el;n;n=n.parentElement) {
      const style=getComputedStyle(n);
      if (+style.opacity===0 || style.clipPath!=='none') return false;
      if(n===el) continue;
      const box=n.getBoundingClientRect();
      if(style.overflowX!=='visible') {
        x=Math.max(x,box.left+n.clientLeft);
        right=Math.min(right,box.left+n.clientLeft+n.clientWidth);
      }
      if(style.overflowY!=='visible') {
        y=Math.max(y,box.top+n.clientTop);
        bottom=Math.min(bottom,box.top+n.clientTop+n.clientHeight);
      }
    }
    return right>x && bottom>y && el.contains(document.elementFromPoint((x+right)/2,(y+bottom)/2));
  };
}"""


def natural_row(p):
    settle(p)
    pos = p.evaluate("""() => {
      const list = document.querySelector('.vlist'), r = list.getBoundingClientRect();
      const row = list.querySelector('.item.sel'), box = row?.getBoundingClientRect();
      return {top: r.top + list.clientTop, end: r.top + list.clientTop + list.clientHeight,
              scroll: list.scrollTop, id: row?.querySelector('.entry').dataset.id,
              rowTop: box?.top, rowEnd: box?.bottom};
    }""")
    print("FH9 natural", current(p), pos)
    assert pos.get("id") == current(p) and pos["top"] <= pos["rowTop"] and pos["rowEnd"] <= pos["end"], \
        "FH9 current row not visible before scroll"


@case("FH9")
def natural_month(s, _):
    p = s.start()
    window(p, 30)
    ready(p, COUNT + DAYS["30d"]["count"])
    natural_row(p)


def long_directory(s):
    # Keep the real first detail. Give each additional copy a unique id on the anchor day.
    data = json.loads((ROOT / PACKAGE).read_bytes())
    papers = data["papers"]
    if not papers:
        raise AssertionError("今天没验到首屏样本，无法构造长列表")
    rows = [papers[0]]
    for i in range(1, 60):
        row = papers[i % len(papers)]
        rows.append({**row, "id": str(900000000 + i), "pmid": str(900000000 + i)})
    data["papers"] = rows
    data["manifest"]["index_shards"]["1d"]["count"] = len(rows)
    data["manifest"]["days"][data["briefing_date"]]["count"] = len(rows)
    data["manifest"]["total_papers"] += len(rows) - len(papers)
    s.faults["index.html"] = boot_variant(lambda _: json.dumps(data))
    return sorted(rows, key=lambda row: (-row["score_total"], row["id"]))


@case("FB3", 1, 7, "long")
def tab_path(s, days):
    papers = long_directory(s) if days == "long" else PAPERS.copy()
    p = s.start()
    if days == "long":
        ready(p, 60)
        assert PACKAGE not in s.requests, "FH9 fixture did not pass validBoot"
    if days == 7:
        window(p, 7)
        ready(p)
        natural_row(p)
    # Independent ordering from the published index. No reliance on currently mounted rows.
    if days == 7:
        papers.extend(json.loads((ROOT / DAYS["7d"]["path"]).read_bytes())["papers"])
        papers.sort(key=lambda r: r["id"])
        papers.sort(key=lambda r: (r["score_total"], r["briefing_date"]), reverse=True)
    expected = [f"{kind}:{row['id']}" for row in papers for kind in ("id", "star")]
    # The list opens scrolled to the paper being read. Begin at its first row, whichever paper today's data put there.
    settle(p)
    p.locator(".vlist").evaluate("e => e.scrollTop = 0")
    settle(p)
    overflows = p.locator(".vlist").evaluate("e => e.scrollHeight > e.clientHeight + 1")
    p.locator(".entry").first.focus()
    tail = p.evaluate("""() => {
      window.control = el => el.closest('.track') ? (el.dataset.id?'id:'+el.dataset.id:'star:'+el.dataset.star)
        : el.classList.contains('hub')?'hub':el.dataset.dir?'dir:'+el.dataset.dir:
        el.dataset.act||el.getAttribute('href')||el.dataset.abstract||el.className;
      const controls=[...document.querySelectorAll('.rail-foot button,.instrument button,.scope button,.folio button,.folio a,.paper-scroll')];
      return controls.filter(el=>!el.disabled && el.getClientRects().length).map(control);
    }""")
    print("tail", tail)
    assert tail[:2] == ["page-up", "page-down"] and sum(x.startswith("dir:") for x in tail) == 6
    assert "hub" in tail and tail[-1] == "read-next" and "toggle-read" in tail
    expected.extend(tail)
    p.evaluate(VISIBILITY)
    p.evaluate("""() => {
      window.samples=[]; window.step=0;
      addEventListener('keydown',e=>{if(e.key==='Tab')step++});
      function frame(){
        const el=document.activeElement, r=el.getBoundingClientRect();
        const visible=inView(el);
        samples.push({t:performance.now(),event:step,name:control(el),visible,top:r.top,bottom:r.bottom,
          rows:document.querySelectorAll('.item').length,scroll:document.querySelector('.vlist').scrollTop});
        requestAnimationFrame(frame);
      } frame();
    }""")
    try:
        for i, name in enumerate(expected):
            if i:
                p.keyboard.press("Tab")
            if args.calibrate and i == 2:
                p.evaluate("document.activeElement.blur()")
            settle(p)
            row = p.evaluate("samples.at(-1)")
            assert row["visible"] and row["name"] == name, f"C-03 expected {name}, got {row}"
    finally:
        rows = p.evaluate("samples")
        trace(f"FB3-{days}", rows)
    assert all(x["visible"] and x["name"] == expected[x["event"]] for x in rows), "C-03 frame"
    assert set(x["event"] for x in rows) == set(range(len(expected)))
    if days == "long":
        assert overflows and max(x["scroll"] for x in rows) > 0, "FH9 long list never scrolled"
    if not overflows:
        # Every row is mounted and nothing can scroll, so this day cannot exercise the virtual window here.
        print(f"FB3-{days}: the whole list fits on one screen ({len(papers)} rows); 今天没验到滚动")
    if days == "long":
        print("FH9 long", len(papers), "max mounted", max(x["rows"] for x in rows),
              "max scroll", max(x["scroll"] for x in rows))
    assert not overflows or max(x["rows"] for x in rows) < len(papers) and max(x["scroll"] for x in rows) > 0


@case("FB5", 360, 390, 1366)
def mobile(s, width):
    p = s.start()
    old = current(p)
    p.locator(READ).scroll_into_view_if_needed()
    settle(p)
    p.evaluate(VISIBILITY)
    p.evaluate("""args=>{
      window.samples=[]; window.turn=0;
      document.addEventListener('click',e=>{
        if(e.target.closest(args[0])) {
          turn=performance.now();
          if(args[1])document.head.insertAdjacentHTML('beforeend','<style>.article-title{transform:translateY(-2000px)}</style>');
        }
      }, true);
      function frame(){
        const title=document.querySelector('.article-title'), r=title.getBoundingClientRect();
        samples.push({t:performance.now(), event:+!!turn, since:turn?performance.now()-turn:null,
          id:document.querySelector('.paper-body').dataset.paper, visible:inView(title), top:r.top, scroll:scrollY,
          pane:document.querySelector('.paper-scroll').scrollTop,focus:document.activeElement.tagName});
        requestAnimationFrame(frame);
      } frame();
    }""", [READ, args.calibrate])
    p.click(READ)
    p.wait_for_timeout(1100)
    rows = p.evaluate("samples")
    trace(f"FB5-{width}", rows)
    after = [x for x in rows if x["event"] and x["id"] == NEXT and x["since"] <= 1000]
    assert old != NEXT and len(after) >= 3 and rows[-1]["id"] == NEXT
    turned = [x for x in rows if x["event"]]
    for row in turned:
        assert row["id"] == NEXT and row["visible"], f"C-05 hidden or stale title {row}"
        if width < 610:
            assert 0 <= row["top"] <= 250 and abs(row["top"] - turned[0]["top"]) <= 2, f"C-05 jump {row}"
    if width < 610:
        assert rows[0]["top"] < 0 and rows[0]["scroll"] > 0
        assert 0 <= after[-1]["top"] <= 250 and 0 <= rows[-1]["top"] <= 250, "C-05 title"
    else:
        assert rows[0]["scroll"] == rows[-1]["scroll"] == rows[-1]["pane"] == 0



@case("FB1")
def offline_styles(s, _):
    s.faults.update({"assets/app.js": "404", "assets/app.css": "404"})
    s.page.add_init_script("localStorage.setItem('thoradar.lang.v1','en')")
    p = s.start()
    button = p.get_by_role("button", name="Reload")
    button.wait_for()
    assert "failed to load" in p.inner_text("#app")
    s.faults.clear()
    button.click()
    ready(p, len(PAPERS))
    assert not button.count()



@case("FB2")
def stalled_manifest(s, _):
    fallback(s)
    path = "data/v2/manifest.json"
    s.faults[path] = "hold"
    p = s.start()
    p.wait_for_timeout(8500)
    print("stalled manifest", p.inner_text("#app")[:70])
    assert p.locator(RETRY).is_visible(), "B-01 stalled manifest"
    s.faults.clear()
    p.click(RETRY)
    ready(p, len(PAPERS))

@case("FB2")
def overlapping(s, _):
    small, big = DAYS["7d"]["path"], DAYS["30d"]["path"]
    s.faults.update({small: "hold", big: "hold"})
    p = s.start()
    for days in [30, 7, 7]:
        window(p, days)
    assert s.requests.count(small) == s.requests.count(big) == 1
    s.release(big, "404")
    settle(p)
    assert p.locator(".shard-banner:not(.error)").count() == 1
    s.release(small)
    ready(p)
    assert not p.locator(".shard-banner").count()
    window(p, 30)
    ready(p, COUNT + DAYS["30d"]["count"])
    print("shared requests", s.requests.count(small), "large incl retry", s.requests.count(big))


@case("FB2")
def parallel_detail(s, _):
    s.faults[DAY] = "hold"
    p = s.start()
    p.click(f'.entry[data-id="{NEXT}"]')
    other = PAPERS[2]["id"]
    p.click(f'.entry[data-id="{other}"]')

    def missing(raw):
        data = json.loads(raw)
        del data["details"][other]
        return json.dumps(data)
    s.release(DAY, missing)
    p.locator(DETAIL).wait_for()
    assert current(p) == other and not p.locator(".folio a").count()
    p.click(f'.entry[data-id="{NEXT}"]')
    p.locator(".abs").wait_for()
    assert current(p) == NEXT and NEXT in p.get_attribute(".pubmeta a", "href")
    print("shared day", s.requests.count(DAY), "good sibling accessible")


@case("FB3")
def pointer(s, _):
    p = s.start()
    window(p, 7)
    ready(p)
    for mode in ["click", "tap"]:
        sc = p.locator(".vlist")
        sc.evaluate("(e, top)=>e.scrollTop=top", 1900 if mode == "click" else 0)
        settle(p)
        entry = p.locator(".entry").nth(3)
        target = entry.get_attribute("data-id")
        getattr(entry, mode)()
        assert current(p) == target
        star = p.locator(f'.track [data-star="{target}"]')
        for value in ("true", "false"):
            getattr(star, mode)()
            # The star is redrawn once its save has gone through the shared storage lock, so wait for the redraw.
            p.wait_for_function(
                "([id, v]) => document.querySelector('.track [data-star=\"' + id + '\"]')?.getAttribute('aria-pressed') === v",
                arg=[target, value])
        print(mode, target, p.locator(".item").count(), "mounted")


@case("FB4")
def empty_single(s, _):
    p = s.start()
    p.fill("#q", "no-title-0000000000")
    assert not p.locator(READ).count() and not p.locator(".track").count()
    p.fill("#q", FIRST)
    ready(p, 1)
    p.click(READ)
    assert p.locator(READ).is_disabled() and current(p) == FIRST
    p.fill("#q", "")
    for i in (1, 2):
        p.click(READ)
        assert current(p) == PAPERS[i]["id"]
    p.reload()
    print("empty/single/repeated", current(p), p.locator(".seen").count())
    assert current(p) == PAPERS[2]["id"] and p.locator(".seen").count() == 2


@case("FB5", 360, 390)
def slow_desk(s, width):
    s.faults[DAY] = "hold"
    p = s.start()
    p.click('[data-view="1"]')
    p.click(READ)
    p.wait_for_timeout(850)
    top = p.locator(".article-title").bounding_box()["y"]
    print("desk pending", top)
    pending_top = top
    assert current(p) == NEXT and 0 <= top <= 250, "C-05 loading title"
    s.release(DAY, "404")
    p.locator(DETAIL).wait_for()
    settle(p)
    top = p.locator(".article-title").bounding_box()["y"]
    print("desk failed", top)
    assert 0 <= top <= 250, "C-05 failure title"
    p.click(DETAIL)
    p.locator(".abs").wait_for()
    settle(p)
    final_top = p.locator(".article-title").bounding_box()["y"]
    print("desk detail", final_top)
    assert 0 <= final_top <= 250 and max(abs(top - pending_top), abs(final_top - pending_top)) <= 2, "FE9 desk jump"


@case("FB9")
def two_tabs(s, _):
    a = s.start()
    b = s.ctx.new_page()
    b.goto(ORIGIN)
    window(b, 7)
    ready(b)
    window(a, 7)
    window(b, 1)
    ready(a)
    ready(b, len(PAPERS))
    a.click('[data-view="2"]')
    form = a.locator('#topic-form [name="keys"]')
    form.fill("test topic")
    b.click('[data-act="lang"]')
    window(b, 30)
    ready(b, COUNT + DAYS["30d"]["count"])
    assert form.input_value() == "test topic" and form.evaluate("e=>e===document.activeElement")
    a.click('[data-view="0"]')
    ready(a)
    assert current(a) != NEXT
    b.locator(".entry").first.click()
    assert a.locator('[data-days="7"].on').count()
    print("two tabs", a.inner_text(".hub b"), b.inner_text(".hub b"))


MANIFEST = "data/v2/manifest.json"
PACKAGE = "data/v2/boot.json"


def altered(fn):
    def edit(raw):
        data = json.loads(raw)
        fn(data)
        return json.dumps(data)
    return edit


def fallback(s):
    s.faults.update({"index.html": boot_variant(lambda _: "{"), PACKAGE: "404"})


@case("FE1", "count", "date", "index", "day", "week")
def recovery(s, variant):
    def damage(m):
        if variant == "date":
            m["anchor_date"] = "not-a-date"
        else:
            m["index_shards"]["1d"]["count"] += 1

    path = {"day": DAY, "index": DAYS["1d"]["path"], "week": DAYS["7d"]["path"]}.get(variant)
    if variant not in ("week", "day"):
        fallback(s)
    if path:
        s.faults[path] = "hold"
    else:
        s.faults["index.html"] = boot_variant(altered(lambda b: damage(b["manifest"])))
        s.faults[MANIFEST] = altered(damage)
    p = s.start()
    if variant == "week":
        window(p, 7)
    if variant == "day":
        p.click(f'.entry[data-id="{NEXT}"]')
    button = DETAIL if variant == "day" else RETRY
    if path:
        p.wait_for_timeout(9200)
        assert path in s.held
    else:
        p.locator(button).wait_for()
    print(variant, "retry", p.locator(button).count(), "manifest", s.requests.count(MANIFEST))
    assert p.locator(button).is_visible(), "FE1 missing timeout or retry"
    s.faults.clear()
    start = len(s.requests)
    p.click(button)
    settle(p)
    print("retry requests", s.requests[start:], "banner", p.locator(".shard-banner").all_text_contents())
    assert s.requests[start] == MANIFEST, "FE1 retry skipped manifest"
    if variant == "day":
        p.locator(".abs").wait_for()
    else:
        ready(p, COUNT if variant == "week" else len(PAPERS))
    assert not p.locator(button).count()


@case("FE1", "same", "changed", "offline")
def missing_day(s, variant):
    s.faults["index.html"] = boot_variant(altered(lambda b: b["manifest"]["days"].pop(BOOT["briefing_date"])))
    p = s.start()
    ready(p, len(PAPERS))
    p.click(f'.entry[data-id="{NEXT}"]')
    p.locator(DETAIL).wait_for()
    assert current(p) == NEXT and not p.locator(".folio a").count()
    if variant == "changed":
        s.faults[MANIFEST] = altered(lambda m: m.update(release_id="next"))
    if variant == "offline":
        s.faults[MANIFEST] = "404"
    p.click(DETAIL)
    settle(p)
    print(variant, "requests", s.requests[-3:], "message", p.locator(".folio .note").all_text_contents())
    if variant != "same":
        assert DAY not in s.requests and p.locator(DETAIL).is_visible()
        if variant == "changed":
            assert "请刷新" in p.inner_text(".folio")
        s.faults.clear()
        p.click(DETAIL)
    p.locator(".abs").wait_for()
    assert current(p) == NEXT and s.requests.count(MANIFEST) >= 1


@case("FE1")
def release_change(s, _):
    path = DAYS["7d"]["path"]
    s.faults[path] = "404"
    p = s.start()
    window(p, 7)
    p.locator(RETRY).wait_for()
    s.faults.clear()
    s.faults[MANIFEST] = altered(lambda m: m.update(release_id="next"))
    p.click(RETRY)
    settle(p)
    print("different version", p.locator(".shard-banner").all_text_contents(), s.requests.count(path))
    assert "请刷新" in p.inner_text("#app") and s.requests.count(path) == 1
    # Changing the range must not bypass the version guard after a failed retry.
    window(p, 1)
    window(p, 7)
    settle(p)
    print("reselect", p.locator(".shard-banner").all_text_contents(), s.requests.count(path))
    assert "请刷新" in p.inner_text("#app") and s.requests.count(path) == 1, "FE1 mixed releases"
    s.faults.clear()
    p.click(RETRY)
    ready(p)


@case("FE2", True, False)
def host(s, valid):
    def corrupt(b):
        b["first_detail"]["url"] = "http://bad host/"
        if not valid:
            b["papers"][0]["pmid"] = "bad"
    s.faults["index.html"] = boot_variant(altered(corrupt))
    p = s.start()
    urls = p.locator(".pubmeta a,.sources a").evaluate_all(
        "es=>es.filter(e=>/PMID|PubMed/.test(e.textContent)).map(e=>e.href)")
    print("canParse", p.evaluate("URL.canParse('http://bad host/')"), "valid PMID", valid, "links", urls)
    assert urls == ([f"https://pubmed.ncbi.nlm.nih.gov/{FIRST}/"] * 2 if valid else []), "FE2 invalid host"


@case("FE5")
def no_dictionary(s, _):
    s.faults["assets/i18n.js"] = "404"
    p = s.start()
    p.locator("#startup:not([hidden])").wait_for()
    settle(p)
    print("startup", p.inner_text("#startup"), "exceptions", s.errors)
    assert not s.errors and "页面没有加载出来" in p.inner_text("#startup")
    assert p.get_by_role("button", name="重新加载").is_visible(), "FE5 unreadable retry"
    s.faults.clear()
    p.get_by_role("button", name="重新加载").click()
    ready(p, len(PAPERS))


@case("FE6", ".entry", ".star")
def handoff(s, selector):
    p = s.start()
    window(p, 7)
    ready(p)
    p.locator(".track " + selector).first.focus()
    for top in (99999, 0, 550, 1000, 1500, 0):
        p.evaluate("() => { window.before = document.activeElement; }")
        p.eval_on_selector(".vlist", "(e,y)=>e.scrollTop=y", top)
        settle(p)
        active = p.evaluate("""sel=>{
          const e=document.activeElement, r=e.getBoundingClientRect();
          const clip=document.querySelector('.vlist').getBoundingClientRect();
          return [e.tagName,e.matches('.track '+sel),r.top>=clip.top && r.bottom<=clip.bottom,
                  e.dataset.id || e.dataset.star, document.querySelector('.vlist').scrollTop,
                  window.before.isConnected, e === window.before];
        }""", selector)
        print("handoff", selector, top, active)
        # A row still mounted keeps its focus. A row removed hands it to a fully visible button of the same kind.
        assert active[1], "FE6 lost focus"
        assert (active[5] and active[6]) or (not active[5] and active[2]), "FE6 lost or clipped focus"
        if top in (0, 99999):
            assert (active[4] == 0) == (top == 0)


@case("FE7", "dial", "cancel", "directory", "folio")
def controls(s, variant):
    p = s.start()
    if variant == "dial":
        results = []
        for i in range(6):
            btn = p.locator(".legend-name").nth(i)
            direction = btn.get_attribute("data-dir")
            btn.press("Enter")
            settle(p)
            results.append(btn.evaluate("(e,d)=>e===document.activeElement && e.dataset.dir===d", direction))
        print("dial focus", results)
        assert all(results), "FE7 radar buttons"
        return
    if variant == "cancel":
        p.click('[data-view="2"]')
        button = p.locator('[data-act="edit-dir"]').nth(1)
        button.click()
        p.click('[data-act="new-dir"]')
    else:
        button = p.locator((".track" if variant == "directory" else ".folio") + " .star").first
        button.press("Enter")
        p.wait_for_function("s=>document.querySelector(s)?.getAttribute('aria-pressed')==='true'",
                            arg=".track .star" if variant == "directory" else ".folio .star")
    settle(p)
    print(variant, "focus", p.evaluate("()=>[document.activeElement.tagName,document.activeElement.dataset]"))
    assert button.evaluate("e=>e===document.activeElement"), "FE7 focus not restored"


@case("FE9", "error", "short", "tall-short")
def tail_space(s, variant):
    if variant == "tall-short":
        s.page.set_viewport_size({"width": 390, "height": 1000})

    def shorten(data):
        data["details"][NEXT] = {"id": NEXT}
    s.faults[DAY] = "hold"
    p = s.start()
    p.locator(READ).scroll_into_view_if_needed()
    p.click(READ)
    settle(p)
    top = p.locator(".article-title").bounding_box()["y"]
    s.release(DAY, "404" if variant == "error" else altered(shorten))
    p.locator(DETAIL if variant == "error" else ".interpretation").wait_for()
    settle(p)
    y, gap = p.evaluate("""()=>[document.querySelector('.article-title').getBoundingClientRect().top,
        document.documentElement.scrollHeight-scrollY-document.querySelector('.foot-nav').getBoundingClientRect().bottom]""")
    print(variant, "title", top, y, "tail px", gap)
    assert 0 <= y <= 250 and abs(top-y) <= 2 and 0 <= gap <= 60, "FE9 excess space or title jump"


@case("FH6", "draft", "range", "article", "second", "uninterrupted", "filtered", "journal", "model", "slider", "keyboard", "search")
def pending_favorite(s, action):
    path = next((DAYS[k]["path"] for k in ("90d", "30d", "7d") if DAYS[k]["count"]), None)
    assert path, "今天没验到范围外收藏"
    target = json.loads((ROOT / path).read_bytes())["papers"][0]["id"]
    p = s.start()
    p.evaluate("""ids => localStorage.setItem('thoradar.view.v1',
      JSON.stringify({v:1, days:1, favs:ids}))""", [target, NEXT])
    p.reload()
    if action == "filtered":
        p.fill("#q", "FH6-missing-title")
        # Already in the catalog but excluded by the current filter: only the second await runs.
        target = NEXT
    p.click('[data-view="2"]')
    p.click('[data-tab="2"]')
    s.faults[path] = "hold"
    with p.expect_request_finished(lambda r: r.url.endswith(path), timeout=10000) as finished:
        p.click(f'[data-favorite="{target}"]')
        p.wait_for_function("document.querySelector('#days').value==='90'")
        if action == "draft":
            p.click('[data-view="2"]')
            p.click('[data-tab="0"]')
            p.fill('#topic-form [name=name]', "未存的方向")
            p.fill('#topic-form [name=keys]', "draft")
        if action == "journal":
            p.click('[data-view="2"]')
            p.click('[data-tab="1"]')
            p.click('[data-jtab="2"]')
            p.fill("#add-journal input", "Journal draft")
        if action == "model":
            p.click('[data-view="2"]')
            p.click('[data-tab="2"]')
            p.fill("#api-form [name=model]", "Model draft")
        if action == "search":
            query = "FH6-no-match-" + str(target)
            p.fill("#q", query)
            assert p.input_value("#q") == query and p.locator('[data-view="0"].on').count()
        if action == "keyboard":
            p.keyboard.press("j")
        if action == "slider":
            p.locator("#days").press("Home")
        if action in ("range", "filtered"):
            window(p, 1)
        if action == "article":
            p.click(f'.entry[data-id="{NEXT}"]')
        if action == "second":
            p.click('[data-view="2"]')
            p.click('[data-tab="2"]')
            p.click(f'[data-favorite="{NEXT}"]')
        assert path in s.held, "FH6 no pending shard"
        s.release(path)
    assert finished.value.response().ok
    # Wait until all window loads have consumed their bodies, including superseded windows.
    p.wait_for_function("""paths => paths.every(path => performance.getEntriesByType('resource')
        .some(r => r.name.endsWith(path) && r.responseEnd))""",
        arg=[DAYS[k]["path"] for k in ("7d", "30d", "90d")])
    settle(p)
    result = p.evaluate("""() => ({
        days: document.querySelector('#days')?.value,
        view: document.querySelector('[data-view].on')?.dataset.view,
        id: document.querySelector('.paper-body')?.dataset.paper,
        draft: [...document.querySelectorAll('#topic-form input')].map(el=>el.value)
    })""")
    print("FH6", action, target, result)
    if action == "draft":
        assert result["view"] == "2" and result["draft"] == ["未存的方向", "draft"], "FH6 lost draft"
    elif action == "search":
        actual = p.input_value("#q")
        print("FH6 search after shard", repr(actual), result["view"])
        assert actual == query and result["view"] == "0", "FH6 lost search or changed view"
    elif action in ("journal", "model"):
        field = "#add-journal input" if action == "journal" else "#api-form [name=model]"
        assert result["view"] == "2" and p.input_value(field) == action.title() + " draft", "FH6 lost " + action
    elif action in ("range", "filtered", "slider"):
        assert result["days"] == "1" and result["view"] == "0", "FH6 range overridden"
    elif action in ("article", "second", "keyboard"):
        assert result.get("id") == NEXT and result["view"] == ("1" if action == "second" else "0"), \
            "FH6 later paper overridden"
    else:
        assert result.get("id") == target and result["view"] == "1" and result["days"] == "90"
        p.wait_for_function("id=>JSON.parse(localStorage.getItem('thoradar.view.v1')).current===id", arg=target)
        p.reload()
        p.locator(f'.desk .paper-body[data-paper="{target}"]').wait_for()
        assert current(p) == target, "FH6 out-of-range favorite not restored"


@case("FH7", "404", "hold", "late", "invalid")
def recovery_timeline(s, mode):
    fallback(s)
    p = s.page
    if mode in ("hold", "late"):
        s.faults[PACKAGE] = "hold"
    elif mode == "invalid":
        s.faults[PACKAGE] = altered(lambda b: b.pop("journal_catalog"))
    if mode == "hold":
        s.faults[MANIFEST] = "404"
    lang = "en" if mode in ("late", "invalid") else "zh"
    p.add_init_script("localStorage.setItem('thoradar.lang.v1', " + json.dumps(lang) + ")")
    # Mark module entry, then observe actual text and nav. Include short-lived states between checkpoints.
    s.faults["assets/app.js"] = lambda raw: """
      window.started = performance.now();
      window.samples = [];
      window.changes = [];
      const sample = () => ({ms: Math.round(performance.now()-started),
        text: document.body.innerText.trim().slice(0,80), nav: document.querySelectorAll('[data-view]').length,
        retry: !!document.querySelector('[data-act=retry-shards]'),
        reload: !!document.querySelector('#startup:not([hidden]) button:not([hidden])')});
      new MutationObserver(() => {
        const row = sample(), prev = changes.at(-1);
        if (row.text!==prev?.text || row.reload!==prev?.reload) changes.push(row);
      }).observe(document.body, {subtree:true,childList:true,attributes:true,attributeFilter:['hidden']});
      for (const ms of [200,1400,4000,5900,6400,7800,8300])
        setTimeout(() => samples.push({at:ms,...sample()}), ms);
    """ + raw
    s.start()
    if mode == "late":
        p.wait_for_function("performance.now()-started>=6500", timeout=8000)
        s.release(PACKAGE)
    p.wait_for_function("samples.length===7", timeout=10000)
    rows, changes = p.evaluate("[samples,changes]")
    print("FH7 changes", mode, changes)
    for row in rows:
        print("FH7 sample", mode, row)
    assert s.requests.count(PACKAGE) == 1
    if mode == "hold":
        p.locator(RETRY).wait_for()
        s.faults.pop(MANIFEST)
        p.click(RETRY)
    ready(p, len(PAPERS))
    p.locator(".article-title").wait_for()
    print("FH7 recovered", mode, p.locator("[data-view]").count(), "retry", mode == "hold",
          "manifest", s.requests.count(MANIFEST))
    assert (MANIFEST in s.requests) == (mode != "late"), "FH7 wrong fallback route"
    assert all(row["text"] for row in rows), "FH7 blank during recovery"
    assert not any(r["reload"] or "页面没有加载出来" in r["text"] or "failed to load" in r["text"]
                   for r in changes + rows if not r["retry"]), "FH7 premature failure"
    label = "Loading the page…" if lang == "en" else "正在加载页面…"
    assert changes and changes[0]["ms"] < 200 and label in changes[0]["text"], "FH7 missing immediate feedback"
    if mode in ("late", "hold"):
        end = 6500 if mode == "late" else 8000
        assert all(label in r["text"] and not r["retry"] for r in rows if r["at"] < end)
        assert not any(r["retry"] and r["ms"] < end for r in changes), "FH7 early shard failure"


@case("FH10", "plain", "recover", "held", "render", "render-held")
def startup_crash(s, mode):
    # The module itself throws while the page is still starting. The module must say so and offer a reload
    # at once: the page's 6-second fallback stays silent once data recovery has begun.
    if mode != "plain":
        fallback(s)
    p = s.page
    render = mode.startswith("render")
    held = mode.endswith("held")
    if held:
        s.faults[PACKAGE] = "hold"
    if render:
        # Leave the module intact. Fail just the first DOM write, never the reload.
        p.add_init_script("""if (!sessionStorage.fh10) {
          const html = Object.getOwnPropertyDescriptor(Element.prototype, 'innerHTML');
          Object.defineProperty(Element.prototype, 'innerHTML', {...html, set(value) {
            if (this.id === 'app') {
              Object.defineProperty(Element.prototype, 'innerHTML', html);
              sessionStorage.fh10 = 'hit';
              window.__fh10 = performance.now();
              throw Error('first render failed');
            }
            html.set.call(this, value);
          }});
        }""")
    else:
        anchor = "const boot = readBootJson() || await recoverBoot();"
        crash = "\n  throw new Error('startup crash probe');"
        where = anchor + crash if mode != "plain" else crash + anchor
        s.faults["assets/app.js"] = lambda raw: ("window.__fh10 = performance.now();\n" + raw).replace(anchor, where, 1)
    p.goto(ORIGIN, wait_until="commit")
    box = p.locator("#startup")
    if held:
        box.wait_for()
        p.wait_for_timeout(1500)
        early = box.inner_text()
        print("FH10", mode, "while held", early)
        assert "正在加载页面" in early and not p.locator("#startup button:not([hidden])").count(), "FH10 failure while still recovering"
        s.release(PACKAGE, "404" if render else None)
    try:
        elapsed = p.wait_for_function("""() => {
          const button = document.querySelector('#startup:not([hidden]) button:not([hidden])');
          return button ? performance.now() - window.__fh10 : false; }""", timeout=9000).json_value()
    except PlaywrightTimeoutError:
        elapsed = None
    text = box.inner_text()
    if render:
        assert s.requests.count(PACKAGE) == 1 and p.evaluate("sessionStorage.fh10 === 'hit'"), "FH10 missed first write"
    print("FH10", mode, "notice ms since", "write" if render else "module start", elapsed, repr(text[:60]))
    assert elapsed is not None, "FH10 stuck without a reload: " + text[:40]
    assert elapsed < 2500, "FH10 notice came from the fallback timer, not from the module"
    assert "页面没有加载出来" in text and "重新加载" in text and "正在加载" not in text, "FH10 stuck without a reload"
    for key in ("assets/app.js", "index.html", PACKAGE):
        s.faults.pop(key, None)
    p.get_by_role("button", name="重新加载").click()
    ready(p, len(PAPERS))
    assert not box.count(), "FH10 startup box left after a normal start"
    print("FH10 reloaded", mode, "rows", p.locator(".track .entry").count())


@case("FH8")
def model_hosts(s, _):
    p = s.start()
    p.click('[data-view="2"]')
    p.click('[data-tab="2"]')
    calls = []

    def mock(route):
        calls.append(route.request.url)
        if route.request.url.startswith("https://bad"):
            return route.abort()
        route.fulfill(json={"data": [{"id": "m"}]}, headers={"Access-Control-Allow-Origin": "*"})

    p.route("**/models", mock)
    p.fill('#api-form [name=model]', 'm')
    wrong = []
    for value, expected in [
        ("  https://model.test  ", "https://model.test"),
        ("https://model.test/v1/", "https://model.test/v1"),
        ("https://model.test/space path", "https://model.test/space%20path"),
        ("HTTPS://MODEL.TEST", "https://model.test"),
        ("http://localhost", "http://localhost"),
        ("https://bad host/", None), ("https://bad%20host/", None), ("https://bad%09host/", None),
        ("https://bad|host/", None), ("https://[xyz]/", None), ("https://model.test?q=1", None)
    ]:
        calls.clear()
        p.fill('#api-form [name=url]', value)
        p.click('[data-act="test-api"]')
        p.wait_for_function("!document.querySelector('#api-status').textContent.includes('正在测试')")
        status = p.inner_text("#api-status")
        print("FH8", repr(value), calls, status)
        if expected:
            assert calls == [expected + "/models"] and "测试地址 " + expected + " · 连接成功" in status
        elif calls or status != "请填写不含凭证、参数和片段的 HTTPS 地址（本地调试可用 http://localhost）。":
            wrong.append(value)
    assert not wrong, f"FH8 bad host sent or wrong message {wrong}"


@case("FE10")
def opened_favorite(s, _):
    p = s.start()
    p.click(f'.track [data-star="{NEXT}"]')
    p.locator(f'.track [data-star="{NEXT}"][aria-pressed=true]').wait_for()
    p.click('[data-view="2"]')
    p.click('[data-tab="2"]')
    p.click(f'[data-favorite="{NEXT}"]')
    assert current(p) == NEXT
    p.reload()
    print("favorite", NEXT, "restored", current(p))
    assert current(p) == NEXT and p.locator(".desk").count(), "FE10 favorite not restored"


@case("FE11", "syntax", "missing", "bad index")
def restore_boot(s, variant):
    p = s.start()
    p.click('[data-view="2"]')
    p.click('[data-tab="1"]')
    journals = p.locator("[data-journal]")
    picks = journals.evaluate_all("rows => rows.slice(0,-1).map(row => row.dataset.journal.toUpperCase())")
    assert picks and len(set(picks)) == sum(j["pool"] == "official" for j in BOOT["journal_catalog"]) - 1
    journals.last.click()
    p.click('[data-tab="2"]')
    # Export reads every collection under the reader lock first, so the file is built after an await.
    backup = p.evaluate("""async ()=>{
      let resolveBlob;
      const made = new Promise(resolve => {resolveBlob =resolve;});
      URL.createObjectURL=b=>{resolveBlob(b);return 'blob:local'};
      document.addEventListener('click',e=>{if(e.target.matches('a[download]'))e.preventDefault()});
      document.querySelector('[data-act=export]').click();
      return JSON.parse(await (await Promise.race([made, new Promise((_, reject) =>
        setTimeout(() => reject(new Error('export produced no file within 6 s')), 6000))])).text());
    }""")
    assert sorted(backup["myJournals"]["picks"]) == sorted(picks), "FE11 saved picks missing from backup"
    # Restore all checks before import: an ignored backup must not pass on its own source selection.
    p.click('[data-tab="1"]')
    journals.last.click()
    p.wait_for_function("n => JSON.parse(localStorage.getItem('thoradar.myjournals.v1')).picks.length === n",
                        arg=len(picks) + 1)
    if variant == "syntax":
        corrupt = lambda _: "{"
    elif variant == "missing":
        corrupt = altered(lambda b: b.pop("journal_catalog"))
    else:
        corrupt = altered(lambda b: b["papers"].pop())
    s.faults["index.html"] = boot_variant(corrupt)
    s.faults[DAY] = "404"
    p.reload()
    ready(p, len(PAPERS))
    dirs = p.locator(".legend-name").evaluate_all("es=>es.map(e=>e.dataset.dir)")
    detail_ok = p.locator(".abs").count()
    boot_requests = s.requests.copy()
    p.click('[data-view="2"]')
    p.click('[data-tab="1"]')
    journals = p.locator("[data-journal]").count()
    p.click('[data-tab="2"]')
    p.once("dialog", lambda d: d.accept())
    p.set_input_files("#import", {"name": "backup.json", "mimeType": "application/json",
                                  "buffer": json.dumps(backup).encode()})
    p.locator("#toast:not([hidden])").wait_for()
    print("boot", variant, "catalog", journals, "directions", dirs, "detail", detail_ok, p.inner_text("#toast"))
    s.faults.clear()
    p.reload()
    saved = p.evaluate("()=>JSON.parse(localStorage.getItem('thoradar.myjournals.v1'))?.picks || []")
    print("restored picks", len(saved), "boot requests", s.requests.count(PACKAGE))
    assert sorted(saved) == sorted(picks), "FE11 lost picks"
    assert journals == sum(j["pool"] == "official" for j in BOOT["journal_catalog"])
    assert dirs == [d["id"] for d in BOOT["directions"]] and detail_ok
    assert boot_requests.count(PACKAGE) == 1 and DAY not in boot_requests, boot_requests


@case("FE12")
def worker(s, _):
    # Exercise the template itself in Node. Feed its actual responses to the browser.
    result = subprocess.run(["node", "--input-type=module", "-e", """
      import worker from './docs/cf-worker-ai-proxy.js';
      const responses=[];
      for (const status of [200,401,503,201,405]) {
        const posted=status===201;
        const path=posted?'/chat/completions':status===405?'/other':'/models';
        const calls=[];
        const body=JSON.stringify(posted?{ok:true}:status===200?{data:[{id:'m'}]}:{error:status});
        globalThis.fetch=async(url,init)=>{
          calls.push([url,init.method,init.body?await new Response(init.body).text():null]);
          return new Response(body,{status,headers:{'Content-Type':'application/json'}});
        };
        const req=new Request('https://worker.test'+path,posted?{method:'POST',body:'{}'}:{});
        const res=await worker.fetch(req,{TARGET:'https://upstream.test/v1/'});
        responses.push({status:res.status,body:await res.text(),cors:res.headers.get('Access-Control-Allow-Origin'),
                        calls,expected:body});
      }
      console.log(JSON.stringify(responses));
    """], cwd=ROOT, check=True, capture_output=True, text=True)
    rows = json.loads(result.stdout)
    print("worker", rows)
    p = s.start()
    p.click('[data-view="2"]')
    p.click('[data-tab="2"]')
    p.fill('#api-form [name="url"]', "https://worker.test")
    p.fill('#api-form [name="model"]', "m")
    actual = []
    requests = []

    def models(route):
        requests.append(route.request.method)
        row = rows[len(requests)-1]
        route.fulfill(status=row["status"], body=row["body"], content_type="application/json",
                      headers={"Access-Control-Allow-Origin": row["cors"]})
    p.route("https://worker.test/models", models)
    for status in [200, 401, 503]:
        with p.expect_response("https://worker.test/models"):
            p.click('[data-act="test-api"]')
        settle(p)
        actual.append(p.inner_text("#api-status"))
        print("upstream", status, "page", actual[-1])
    assert requests == ["GET"] * 3
    for row, status in zip(rows, [200, 401, 503, 201, 405]):
        assert row["status"] == status and row["cors"] == "*"
        if status == 405:
            assert not row["calls"]
            continue
        path = "chat/completions" if status == 201 else "models"
        assert row["calls"] == [["https://upstream.test/v1/" + path,
                                 "POST" if status == 201 else "GET", "{}" if status == 201 else None]]
        assert row["body"] == row["expected"]
    assert "连接成功，模型列表可用" in actual[0] and "有效的模型钥匙" in actual[1]
    assert "服务暂不可用" in actual[2] and "503" in actual[2]


@case("FE12", "guide", "readme")
def wording(s, variant):
    if variant == "readme":
        line = next(x for x in (ROOT / "README.md").read_text(encoding="utf8").splitlines() if "浏览记录包括" in x)
        print(line)
        assert "页面向 A7s 发出的浏览记录" in line
        return
    p = s.start()
    p.click('[data-view="2"]')
    p.click('[data-tab="2"]')
    label = p.inner_text("#api-form .inline-check").strip()
    guide = (ROOT / "docs/壳化-自带Token指南.md").read_text(encoding="utf8")
    print(label, "default", p.is_checked("[name=sessionOnly]"), "in guide", label in guide)
    assert p.is_checked("[name=sessionOnly]") and label in guide
    assert "回空列表" not in guide and "GET /models" in guide and "已存" in guide


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("ids", nargs="*")
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--calibrate", action="store_true")
    args = parser.parse_args()
    failures = runs = 0
    print(datetime.now().isoformat(), "v2", "calibrate", args.calibrate)
    for path in [ROOT / "index.html", *sorted((ROOT / "assets").glob("*.*"))]:
        print(path.name, hashlib.sha256(path.read_bytes()).hexdigest())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        print("Chrome", browser.version, "1366x900 unless specified", "local routes only")
        try:
            for name, variant, fn in CASES:
                if args.ids and name not in args.ids and fn.__name__ not in args.ids:
                    continue
                runs += 1
                site = Site(browser, variant if name == "FB5" else 390 if name == "FE9" else 1366)
                print("RUN", name, fn.__name__, variant, flush=True)
                try:
                    try:
                        fn(site, variant)
                    finally:
                        site.close()
                    assert not site.errors, site.errors
                    print("PASS", name, fn.__name__, variant)
                except Exception as e:
                    failures += 1
                    print("FAIL", name, fn.__name__, variant, str(e)[:250])
                    traceback.print_exc(file=sys.stdout)
        finally:
            browser.close()
    print("runs", runs, "failed", failures)
    sys.exit(int(not runs or failures > 0))
