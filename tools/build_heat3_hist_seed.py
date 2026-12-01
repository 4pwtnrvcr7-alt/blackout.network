#!/usr/bin/env python3
"""Build app/heat3_hist_seed.json.gz.b64: older (> 7 days) Wire stories that carry real source coordinates, for the preview Heat Map backfill.

Reads the live site's public Wire timeline (/api/wire_tl). Samples rank 7+ stories of any age plus one 200-story page per quarter from 2000 to 2014
(older archive items are dense there), keeps rows that pass heat3.located + the country-centre check, then keeps at most MAX rows:
every rank 7+ row first, then the highest ranks spread over the years. Re-run any time; commit the result.
  cd app && python3 ../tools/build_heat3_hist_seed.py [out.b64]"""
import base64, collections, datetime as dt, gzip, json, os, sys, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import heat3, heat3_hist as H
B = "https://blackout.network/api/wire_tl"; MAX = 5000
def get(q):
    try: return json.load(urllib.request.urlopen(urllib.request.Request(f"{B}?{q}", headers={"User-Agent": H.UA}), timeout=40))
    except Exception as e: print("skip", q, e, file=sys.stderr); return None
def main(out_path, raw=None):
    got = {}
    def take(its):
        for it in its:
            r = H.row_from_tl(it)
            if r: got[r[0]] = r
    now = dt.datetime.now(dt.timezone.utc)
    if raw:                      # offline: items already saved from /api/wire_tl (a JSON list)
        take(json.load(open(raw)))
        return finish(got, now, out_path)
    cur = None
    while True:
        d = get("limit=200&sev=hi" + (f"&before={cur}" if cur else ""))
        if not d: break
        take(d["items"])
        if d.get("end") or not d.get("next"): break
        cur = d["next"]
    starts = [now - dt.timedelta(days=7)] + [dt.datetime(y, m, dd, 23, 59, 59, tzinfo=dt.timezone.utc) for y in range(2014, 1999, -1) for m, dd in ((12, 31), (9, 30), (6, 30), (3, 31))]
    for s in starts:
        d = get("limit=200&before=" + s.strftime("%Y-%m-%dT%H:%M:%SZ"))
        if d: take(d["items"]); time.sleep(0.5)      # be gentle: this is the live site
    finish(got, now, out_path)

def finish(got, now, out_path):
    cut = (now - dt.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [r for r in got.values() if r[6] < cut]
    ix = {c: i for i, c in enumerate(heat3.COLS)}
    rows.sort(key=lambda r: (-r[ix["r"]], r[ix["t"]]))
    keep = [r for r in rows if r[ix["r"]] >= 7]
    rest = [r for r in rows if r[ix["r"]] < 7]
    by_year = collections.defaultdict(list)
    for r in rest: by_year[r[ix["t"]][:4]].append(r)
    i = 0
    while len(keep) < MAX and any(by_year.values()):
        for y in sorted(by_year, reverse=True):
            if by_year[y] and len(keep) < MAX: keep.append(by_year[y].pop(0))
    blob = json.dumps({"cols": heat3.COLS, "built": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": keep}, separators=(",", ":")).encode()
    open(out_path, "wb").write(base64.b64encode(gzip.compress(blob, 9)))
    print("rows", len(keep), "years", len(by_year), "bytes", os.path.getsize(out_path))
if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--raw=")]
    raw = next((x[6:] for x in sys.argv[1:] if x.startswith("--raw=")), None)
    main(a[0] if a else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "heat3_hist_seed.json.gz.b64"), raw)
