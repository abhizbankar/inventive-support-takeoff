"""Retakes the screenshots in docs/images from a real check, with names redacted.

Start a test copy first, then run this with Playwright installed (it is not in requirements.txt):

    python tools/take_screenshots.py <client list.xlsx> <folder of DWGs> [more DWG folders]

The redaction rules are the client's own names, so they live in the git-ignored
support_takeoff/tests/fixtures/samples.json:

    "redact": {"tag": "<regex for a tag number>", "names": {"<regex>": "<neutral text>"}}

Look at every screenshot before committing it.
"""
import json
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
out = ROOT / "docs" / "images"
xlsx = Path(sys.argv[1])
dwgs = [d for folder in sys.argv[2:] for d in sorted(Path(folder).glob("*.dwg"))[:12]]
BASE = "http://127.0.0.1:8799"
rules = json.loads((ROOT / "support_takeoff" / "tests" / "fixtures" / "samples.json").read_text(encoding="utf-8"))["redact"]

# Every text node, input value and title on every page, rewritten as it appears: real tags become TAG-0001…,
# and each listed name its neutral text.
REDACT = r"""
(() => {
  const ids = new Map();
  const tag = (t) => { const k = t.toUpperCase(); if (!ids.has(k)) ids.set(k, "TAG-" + String(ids.size + 1).padStart(4, "0")); return ids.get(k); };
  const given = __RULES__;
  const rules = [[new RegExp(given.tag, "gi"), tag],
                 ...Object.entries(given.names).map(([re, text]) => [new RegExp(re, "gi"), () => text])];
  const fix = (s) => rules.reduce((v, [re, f]) => v.replace(re, f), s);
  const walk = (root) => {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n = w.nextNode(); n; n = w.nextNode()) { const v = fix(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; }
    root.querySelectorAll?.("input, option, [title], [aria-label]").forEach((e) => {
      if (e.value && typeof e.value === "string" && e.type !== "file") { const v = fix(e.value); if (v !== e.value) e.value = v; }
      for (const a of ["title", "aria-label"]) if (e.hasAttribute(a)) { const v = fix(e.getAttribute(a)); if (v !== e.getAttribute(a)) e.setAttribute(a, v); }
    });
  };
  window.__redact = () => { if (document.body) walk(document.body); document.title = fix(document.title); };
  let queued = false;
  new MutationObserver(() => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; window.__redact(); }); } })
    .observe(document, { subtree: true, childList: true, characterData: true });
})();
"""


def snap(page, name, selector=None):
    page.evaluate("window.__redact && window.__redact()")
    page.wait_for_timeout(300)
    (page.locator(selector) if selector else page).screenshot(path=str(out / f"{name}.png"))
    print("saved", name)


def api(path, body=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
    return json.loads(urllib.request.urlopen(req).read())


with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge")
    ctx = b.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    ctx.add_init_script(REDACT.replace("__RULES__", json.dumps(rules)))
    ctx.add_init_script("try { localStorage.removeItem('support-takeoff:sheet-turn') } catch {}")
    page = ctx.new_page()
    page.goto(BASE + "/"); page.wait_for_timeout(1500)
    page.set_input_files("#client-input", str(xlsx)); page.wait_for_timeout(1500)
    page.set_input_files("#dwg-files-input", [str(d) for d in dwgs]); page.wait_for_timeout(800)
    snap(page, "01-start")
    page.click("#run")
    page.wait_for_selector("#review-panel:not([hidden]) .rv-group", timeout=400000); page.wait_for_timeout(1200)
    snap(page, "02-results")
    page.locator("#grid-body tr").first.click()
    page.wait_for_selector("#detail[open]"); page.wait_for_selector("#d-svg svg", timeout=60000); page.wait_for_timeout(1200)
    snap(page, "03-tag-detail")
    page.keyboard.press("Escape"); page.wait_for_timeout(300)

    job_id = page.evaluate("state.job.id")
    groups = api(f"/api/jobs/{job_id}/review")["groups"]
    g = max(groups, key=lambda g: len(g["tags"]))
    rp = ctx.new_page()
    rp.goto(f"{BASE}/review?job={job_id}&group={urllib.request.quote(g['id'])}")
    rp.wait_for_selector("#cards .rv-card .rv-thumb svg", timeout=60000); rp.wait_for_timeout(2500)
    snap(rp, "04-review-group")
    rp.locator("#cards .rv-fix").first.click()
    rp.wait_for_selector("#mk-pdf svg", timeout=60000); rp.wait_for_timeout(1500)
    rp.locator(".mk-chip").first.hover(); rp.wait_for_timeout(800)
    snap(rp, "05-mark-the-sides")
    rp.locator("#mk-pdf .zoom-turn button[data-turn='90']").click(); rp.wait_for_timeout(1500)
    rp.locator(".mk-chip").first.hover(); rp.wait_for_timeout(800)
    snap(rp, "07-sheet-turned")
    rp.locator("#mk-pdf .zoom-turn-reset").click(); rp.wait_for_timeout(500)

    api(f"/api/jobs/{job_id}/confirm-rest", {"type": g["type"], "tags": g["tags"][:-1], "group": g["id"]})
    rp.reload(); rp.wait_for_selector("#rv-tabs:not([hidden])", timeout=60000)
    rp.click("#rv-tabs button[data-view=auto]")
    rp.wait_for_selector("#cards .rv-card.auto .rv-thumb svg", timeout=60000); rp.wait_for_timeout(2500)
    snap(rp, "06-auto-confirmed")

    tp = ctx.new_page()
    tp.goto(f"{BASE}/types"); tp.wait_for_timeout(4000)
    snap(tp, "08-type-sheets")
    b.close()
