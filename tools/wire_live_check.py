#!/usr/bin/env python3
"""Live check for the public Wire. Run before a push (against the current live site) and after each deploy.
  python3 tools/wire_live_check.py [https://blackout.network] [--pages 3] [--json]
Loads /wire (SSR HTML), the first pages of /api/wire_tl and the strip feed /api/wire_tl/scan (strip + ticker headlines).
Fails (exit 1) on: deal/promo rows, other non-news (how-to, listicle, review, [LIVE], hashtag stubs), raw NWS/FAA/MeteoAlarm-style titles, ellipsis or link
text in a title, an empty page, the boot panel, a missing strip, or a Cleared / On Wire figure that does not match its source. Uses no credentials."""
import json, re, sys, time, urllib.request
from datetime import datetime, timezone

BASE = "https://blackout.network"; PAGES = 3; AS_JSON = False
for a in sys.argv[1:]:
    if a.startswith("http"): BASE = a.rstrip("/")
    elif a == "--json": AS_JSON = True
    elif a.startswith("--pages"): PAGES = int(a.split("=")[1]) if "=" in a else PAGES
UA = {"User-Agent": "bn-wire-live-check/1", "Cache-Control": "no-cache"}

def get(path, tries=3):
    err = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(BASE + path, headers=UA), timeout=40) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except Exception as e:
            err = e; time.sleep(2)
    return 0, str(err)

PRICE = re.compile(r"\$\s?\d")
DEALW = re.compile(r"\b(deals?|sale|% off|only \$|save \$?\d|discount|coupon|promo code|black friday|cyber monday|prime day|best buys?|gift guide|where to buy)\b", re.I)
NEWS_OK = re.compile(r"\b(retail sales|oil prices?|stocks?|inflation|tariffs?|prices? (?:fall|drop|rise|jump)|shopping (?:surge|season) (?:data|sales))\b", re.I)
NONNEWS = re.compile("|".join([
    r"^\W*(?:how to|why you should|what to know|here'?s (?:why|how|what)|everything you need to know|opinion|explainer)\b",
    r"^\W*(?:the\s+)?\d{1,2}\s+(?:best|ways|things|tips|reasons|signs|mistakes)\b", r"^\W*review\s*[:\-\u2013\u2014]", r"\bbuying guide\b",
    r"^\W*\[LIVE\]|\bBREAKING News LIVE\b", r"^\W*APOD\b", r"^\W*#\w+\s+#\w+", r"^RE:\s", r"^\W*best\s+[\w &'-]{2,40}\s+(?:of|for)\s+20\d\d\b"]), re.I)
RAW_ALERT = re.compile(r"\bissued\s+\w+\s+\d{1,2}\s+at\s+\d|\bby NWS\b|^FAA (?:Ground|Delay)|\bairport volume\)|^(?:Yellow|Orange|Red)\s+\w[\w ]*\s+Warning issued for\b|, (?:yellow|orange|red) level,", re.I)
ELLIPSIS = re.compile(r"…|\.\.\.")
LINKY = re.compile(r"https?://|\bwww\.|\byoutu\.be/|\bt\.co/", re.I)

fails = []; notes = []
def fail(msg): fails.append(msg)
def row_bad(h, urls):
    out = []
    if PRICE.search(h) and DEALW.search(h) and not NEWS_OK.search(h): out.append("deal")
    if any(re.search(r"/(deals?|coupons?|shop(?:ping)?|sales?)/", u or "", re.I) for u in urls) and DEALW.search(h): out.append("deal-url")
    if NONNEWS.search(h): out.append("non-news")
    if RAW_ALERT.search(h): out.append("raw-alert")
    if ELLIPSIS.search(h): out.append("ellipsis")
    if LINKY.search(h): out.append("link-in-title")
    return out

# 1. /wire HTML
code, html = get("/wire")
if code != 200: fail("GET /wire -> %s" % code)
else:
    if 'id="tl_boot"' in html or 'class="tl-boot"' in html or "tb-dl" in html: fail("boot panel markup present on /wire")
    if 'id="tl_pipe"' not in html: fail("strip (#tl_pipe) missing on /wire")
    for lab in ("Scanned", "Review", "Writing", "Cleared", "On Wire"):
        if ">%s<" % lab not in html: fail("strip label %r missing" % lab)
    for old in (">Passed<", ">Posted<"):
        if old in html: fail("old strip label %s still present" % old)
    ssr_rows = len(re.findall(r'class="tl-row\b', html)) or len(re.findall(r'data-id="', html))
    notes.append("SSR rows in /wire HTML: %d" % ssr_rows)
    if ssr_rows == 0: fail("/wire HTML has no rows (empty page)")

# 2. API pages
items = []; cur = None
for p in range(PAGES):
    code, body = get("/api/wire_tl?limit=100" + ("&before=" + cur if cur else ""))
    if code != 200: fail("GET /api/wire_tl page %d -> %s" % (p + 1, code)); break
    try: j = json.loads(body)
    except Exception: fail("page %d is not JSON" % (p + 1)); break
    items += j.get("items") or []; cur = j.get("next")
    if not cur: break
notes.append("API rows checked (first %d pages): %d" % (PAGES, len(items)))
if not items: fail("API returned an empty Wire")
bad = []
for it in items:
    h = it.get("h") or ""; urls = [(l or {}).get("u") or "" for l in (it.get("l") or [])]
    why = row_bad(h, urls)
    if why: bad.append((why, it.get("k"), h[:120]))
for why, k, h in bad: fail("row [%s] %s: %s" % (",".join(why), k, h))
crime = sum(1 for it in items if it.get("k") in ("crime", "deaths"))
notes.append("categories in those rows: " + ", ".join("%s %d" % (k, n) for k, n in sorted(
    ((k, sum(1 for it in items if it.get("k") == k)) for k in {it.get("k") for it in items}), key=lambda x: -x[1])[:10]))
notes.append("crime+deaths rows: %d" % crime)

# 3. strip / ticker
code, body = get("/api/wire_tl/scan")
st = {}
if code != 200: fail("GET /api/wire_tl/scan -> %s" % code)
else:
    try: st = json.loads(body)
    except Exception: fail("scan feed is not JSON")
if st:
    for k in ("new_items", "in_review", "writing", "cleared", "on_wire", "fill", "headlines", "last_scan_age_s"):
        if k not in st: fail("scan feed missing %r" % k)
    cl, ow = st.get("cleared"), st.get("on_wire")
    if isinstance(cl, int) and isinstance(ow, int):
        if ow > cl: fail("On Wire %d > Cleared %d" % (ow, cl))
        if st.get("passed") != cl: fail("Cleared %s != passed %s" % (cl, st.get("passed")))
        cut = datetime.fromtimestamp(time.time() - 3600, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        first = items[:100]
        served = sum(1 for it in first if (it.get("fs") or it.get("t") or "") >= cut)
        notes.append("strip: scanned %s review %s writing %s cleared %s on_wire %s (served rows first-seen <1h on page 1: %d)" % (
            st.get("new_items"), st.get("in_review"), st.get("writing"), cl, ow, served))
        if served < 100 and abs(served - ow) > 4: fail("On Wire %d does not match rows served in the last hour (%d)" % (ow, served))
    f = st.get("fill") or {}
    if f.get("scanned") is not None: fail("Scanned must not have a percentage fill (got %r)" % f.get("scanned"))
    for k, v in f.items():
        if v is not None and not (0 <= float(v) <= 1): fail("fill %s out of range: %r" % (k, v))
    notes.append("fills: " + json.dumps(f) + " stage=%s scan_active=%s waiting=%s" % (st.get("write_stage"), st.get("scan_active"), st.get("waiting")))
    hl = st.get("headlines") or []
    notes.append("ticker headlines: %d" % len(hl))
    for x in hl:
        why = row_bad(x.get("h") or "", [])
        if why: fail("ticker [%s]: %s" % (",".join(why), (x.get("h") or "")[:120]))
        if not x.get("h"): fail("ticker has an empty headline")

res = {"base": BASE, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "ok": not fails, "fails": fails, "notes": notes}
if AS_JSON: print(json.dumps(res, indent=1))
else:
    print("wire_live_check %s @ %s" % (BASE, res["at"]))
    for n in notes: print("  . " + n)
    for f_ in fails: print("  FAIL " + f_)
    print("RESULT: " + ("PASS" if not fails else "FAIL (%d)" % len(fails)))
sys.exit(1 if fails else 0)
