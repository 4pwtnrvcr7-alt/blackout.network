"""Wire pulse (preview, Nov 30 2026, Matt): the status line at the top of /wire.

Measures, from what the public Wire actually serves (the cached first page, same gate visitors get):
  landed      the first moment this service saw a story on the public Wire (sampled every 15 s, so within 15 s)
  last ingest the newest finished intake (cloud hub cycle, or the scanner's last scan row)
Counts only stories that landed after measuring began; stories already on the Wire when measuring began are
recorded as a baseline and never counted. Landing times persist in wire_lastgood.db (Render-owned, handed to
the next deploy), so a restart keeps the history. GET /api/wire_tl/pulse returns the JSON; the page paints it.
Red when no new story for > 3 min or the intake is older than 5 min. Kill switch BN_WIRE_PULSE=0.
"""
import os, sqlite3, threading, time
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
_DB = os.path.join(BASE, "wire_lastgood.db")
STORY_RED_S = int(os.environ.get("BN_WIRE_PULSE_RED_S") or 120)    # Nov 30 8:50 PM ET: target 2/min, red after 2 min with no story
TARGET = max(1, int(os.environ.get("BN_WIRE_TARGET") or 2))       # stories per minute a minute must reach to count as "met"
INGEST_RED_S = 300
TICK_S = 15.0
_ST = {"thread": None, "since": None, "landed": {}, "seeded": False, "loaded": False, "err": None, "ticks": 0, "last_tick": 0.0}
_LK = threading.Lock()

def on():
    """Testing strip: on only on the token-gated preview unless BN_WIRE_PULSE says otherwise (never on the live site by default)."""
    v = os.environ.get("BN_WIRE_PULSE")
    if v is not None and v != "":
        return v != "0"
    return bool(os.environ.get("BN_PREVIEW_TOKEN"))

def _iso_epoch(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None

def _conn():
    c = sqlite3.connect(_DB, timeout=3)
    c.execute("CREATE TABLE IF NOT EXISTS pulse_landed (id TEXT PRIMARY KEY, landed REAL NOT NULL, seed INTEGER NOT NULL DEFAULT 0, h TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS pulse_meta (k TEXT PRIMARY KEY, v TEXT)")
    return c

def _load():
    if _ST["loaded"]:
        return
    try:
        c = _conn()
        try:
            cut = time.time() - 6 * 3600
            for i, t, s, h in c.execute("SELECT id, landed, seed, h FROM pulse_landed WHERE landed >= ? OR seed=1", (cut,)):
                _ST["landed"][i] = (t, s, h or "")
            r = c.execute("SELECT v FROM pulse_meta WHERE k='since'").fetchone()
            if r:
                _ST["since"] = float(r[0]); _ST["seeded"] = True
        finally:
            c.close()
    except Exception as ex:
        _ST["err"] = "load: " + str(ex)[:120]
    _ST["loaded"] = True

def _save(rows, since=None):
    try:
        c = _conn()
        try:
            with c:
                c.executemany("INSERT OR IGNORE INTO pulse_landed (id, landed, seed, h) VALUES (?,?,?,?)", rows)
                if since is not None:
                    c.execute("INSERT OR REPLACE INTO pulse_meta (k, v) VALUES ('since', ?)", (str(since),))
                c.execute("DELETE FROM pulse_landed WHERE seed=0 AND landed < ?", (time.time() - 48 * 3600,))
        finally:
            c.close()
    except Exception as ex:
        _ST["err"] = "save: " + str(ex)[:120]

def _public_first_page():
    import wire_timeline as WT
    out = WT.page(limit=100)
    return [it for it in (out.get("items") or []) if not it.get("a") and it.get("id")]

def tick():
    """One observation of the public Wire. Returns the number of newly landed stories."""
    with _LK:
        _load()
        now = time.time()
        items = _public_first_page()
        new = []
        seed = not _ST["seeded"]
        for it in items:
            i = str(it["id"])
            if i in _ST["landed"]:
                continue
            h = " ".join(str(it.get("h") or "").split())[:200]
            _ST["landed"][i] = (now, 1 if seed else 0, h)
            new.append((i, now, 1 if seed else 0, h))
        if seed:
            _ST["since"] = now; _ST["seeded"] = True
        if new or seed:
            _save(new, _ST["since"] if seed else None)
        _ST["ticks"] += 1; _ST["last_tick"] = now
        return 0 if seed else len(new)

def _pulse_run():
    while True:
        try:
            if on():
                tick()
        except Exception as ex:
            _ST["err"] = "tick: " + str(ex)[:120]
        try:                                            # watchdog: restart a dead hub thread (only once render_app has started the hub)
            import wire_hub as H
            if H.ST.get("started"):
                H.start()
        except Exception:
            pass
        time.sleep(TICK_S)

def start():
    if not on():
        return
    t = _ST["thread"]
    if t and t.is_alive():
        return
    with _LK:
        t = _ST["thread"]
        if t and t.is_alive():
            return
        t = threading.Thread(target=_pulse_run, name="bn-wire-pulse", daemon=True)
        _ST["thread"] = t
        t.start()

def _last_ingest():
    """(epoch, label) of the newest finished intake: the cloud hub's last cycle if it runs here, else the scanner's last scan."""
    best = (None, None)
    try:
        import wire_hub as H
        t = H.last_ingest()
        if t:
            best = (t, "cloud hub")
    except Exception:
        pass
    try:
        import wire_timeline as WT
        ls = WT.scan_stats().get("last_scan")
        t = _iso_epoch(ls) if ls else None
        if t and (best[0] is None or t > best[0]):
            best = (t, "scanner")
    except Exception:
        pass
    return best

def status():
    start()
    _load()
    now = time.time()
    since = _ST["since"]
    counted = sorted((t, i, h) for i, (t, s, h) in list(_ST["landed"].items()) if not s)
    win = 3600.0 if since is None else min(3600.0, max(60.0, now - since))
    n60 = sum(1 for t, _, _ in counted if now - t <= 3600)
    last = counted[-1] if counted else None
    # consecutive whole clock minutes (newest first) with >= 1 landed story; the minute in progress counts once it has one
    mins = {}
    for t, _, _ in counted:
        m = int(t // 60); mins[m] = mins.get(m, 0) + 1
    cur = int(now // 60); m = cur if mins.get(cur) else cur - 1
    floor_m = int(since // 60) + 1 if since else cur
    streak = 0
    if m == cur and mins.get(cur, 0) < TARGET: m = cur - 1
    while m >= floor_m and mins.get(m, 0) >= TARGET:
        streak += 1; m -= 1
    best = 0; run = 0
    for mm in range(floor_m, cur):
        run = run + 1 if mins.get(mm, 0) >= TARGET else 0; best = max(best, run)
    full_mins = [mm for mm in range(max(floor_m, cur - 60), cur)]
    met = sum(1 for mm in full_mins if mins.get(mm, 0) >= TARGET)
    met1 = sum(1 for mm in full_mins if mins.get(mm))
    ing_t, ing_src = _last_ingest()
    story_age = (now - last[0]) if last else None
    ingest_age = (now - ing_t) if ing_t else None
    red = []
    if story_age is None or story_age > STORY_RED_S:
        red.append("story")
    if ingest_age is None or ingest_age > INGEST_RED_S:
        red.append("ingest")
    return {"ok": not red, "red": red, "now": now,
            "since": since, "window_s": int(win),
            "ingest_at": ing_t, "ingest_src": ing_src, "ingest_age_s": None if ingest_age is None else int(ingest_age),
            "last_at": last[0] if last else None, "last_id": last[1] if last else None, "last_h": last[2] if last else None,
            "last_age_s": None if story_age is None else int(story_age),
            "n60": n60, "per_min": round(n60 / (win / 60.0), 2),
            "streak_min": streak, "best_streak_min": best,
            "minutes_met_60": met, "minutes_with_any_60": met1, "target_per_min": TARGET, "minutes_measured_60": len(full_mins),
            "ticks": _ST["ticks"], "last_tick": _ST["last_tick"] or None, "err": _ST["err"],
            "thresholds": {"story_red_s": STORY_RED_S, "ingest_red_s": INGEST_RED_S}}

# ------------------------------------------------------------------ the status line (server-rendered, then live every 10 s)
_CSS = """<style>
.tl-pulse-w{padding:12px var(--w2-gut,16px) 12px;background:#000}
.tl-pulse{max-width:980px;margin:0 auto;box-sizing:border-box;padding:9px 12px;border:1px solid rgba(255,255,255,.14);font:500 12px/1.45 "JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,monospace;color:#8F959D;letter-spacing:.01em}
.tl-pulse b{font-weight:600;color:#fff}
.tl-pulse .p-row{display:flex;flex-wrap:wrap;gap:2px 14px;align-items:baseline}
.tl-pulse .p-st{display:inline-flex;align-items:center;gap:7px;font:700 11px/1 Inter,system-ui,sans-serif;letter-spacing:.14em;text-transform:uppercase;color:#fff}
.tl-pulse .p-dot{width:7px;height:7px;border-radius:50%;background:#fff;flex:none}
.tl-pulse .p-last{display:block;margin-top:5px;color:#C9CDD2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-decoration:none}
.tl-pulse a.p-last:active,.tl-pulse a.p-last:hover{color:#fff}
.tl-pulse .p-bad{color:#E5484D}
.tl-pulse.red{border-color:rgba(229,72,77,.65)}
.tl-pulse.red .p-st{color:#E5484D}.tl-pulse.red .p-dot{background:#E5484D}
@media (prefers-reduced-motion:no-preference){.tl-pulse:not(.red) .p-dot{animation:tlpulse 2s ease-in-out infinite}}
@keyframes tlpulse{50%{opacity:.25}}
</style>"""

def _ago(s):
    if s is None:
        return "none yet"
    s = int(s)
    if s < 60:
        return f"{s}s ago"
    m, ss = divmod(s, 60)
    if m < 60:
        return f"{m}m {ss:02d}s ago"
    h, mm = divmod(m, 60)
    return f"{h}h {mm}m ago"

def _et_clock(ep):
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(ep, ZoneInfo("America/New_York")).strftime("%-I:%M %p ET")
    except Exception:
        return ""

def _inner(d):
    import html as _h
    E = lambda s: _h.escape(str(s if s is not None else ""), quote=True)
    red = d["red"]
    st = "Stalled" if red else "Live"
    n_lab = "last 60 min" if d["window_s"] >= 3600 else ("since " + _et_clock(d["since"])) if d.get("since") else "last 60 min"
    sb = ' class="p-bad"' if "story" in red else ""
    ib = ' class="p-bad"' if "ingest" in red else ""
    rows = [f'<span class="p-st"><i class="p-dot" aria-hidden="true"></i>{st}</span>',
            f'<span{sb}>Last story <b data-p="last">{E(_ago(d["last_age_s"]))}</b></span>',
            f'<span><b>{d["n60"]}</b> {"story" if d["n60"] == 1 else "stories"} {E(n_lab)}</span>',
            f'<span><b>{d["per_min"]:.2f}</b>/min</span>']
    rows2 = [f'<span>Target {d.get("target_per_min", 1)}/min: met <b>{d["minutes_met_60"]}</b> of {d["minutes_measured_60"]} min</span>',
             f'<span>Streak <b>{d["streak_min"]}</b> min</span>',
             f'<span{ib}>Intake <b data-p="ing">{E(_ago(d["ingest_age_s"]))}</b></span>']
    last = ""
    if d.get("last_id"):
        if str(d["last_id"]).startswith("h-"):     # cloud-hub rows have no story page yet: plain text, no dead link
            last = f'<span class="p-last">Latest: {E(d.get("last_h") or "")}</span>'
        else:
            last = f'<a class="p-last" href="/wire/{E(d["last_id"])}">Latest: {E(d.get("last_h") or "")}</a>'
    return ('<div class="p-row">' + "".join(rows) + '</div><div class="p-row">' + "".join(rows2) + '</div>' + last)

def html():
    """Status line markup + its small poller. Empty string when off or broken (never breaks /wire)."""
    if not on():
        return ""
    try:
        d = status()
        inner = _inner(d)
        cls = "tl-pulse red" if d["red"] else "tl-pulse"
    except Exception:
        return ""
    js = """<script>(function(){var el=document.getElementById("tl_pulse");if(!el||!window.fetch)return;var base=0,d0=null;
function ago(s){if(s==null)return"none yet";s=Math.max(0,Math.floor(s));if(s<60)return s+"s ago";var m=Math.floor(s/60),ss=s%60;if(m<60)return m+"m "+(ss<10?"0":"")+ss+"s ago";return Math.floor(m/60)+"h "+(m%60)+"m ago"}
function tickAges(){if(!d0)return;var el2=el.querySelector('[data-p="last"]'),dt=(Date.now()-base)/1000;if(el2&&d0.last_age_s!=null)el2.textContent=ago(d0.last_age_s+dt);var e3=el.querySelector('[data-p="ing"]');if(e3&&d0.ingest_age_s!=null)e3.textContent=ago(d0.ingest_age_s+dt)}
function pull(){fetch("/api/wire_tl/pulse?h=1&_="+Date.now(),{credentials:"same-origin",cache:"no-store"}).then(function(r){return r.ok?r.json():null}).then(function(j){if(!j||!j.html)return;el.className=j.d.red&&j.d.red.length?"tl-pulse red":"tl-pulse";el.innerHTML=j.html;d0=j.d;base=Date.now()}).catch(function(){})}
setInterval(tickAges,1000);setInterval(pull,10000);pull()})();</script>"""
    return _CSS + f'<div class="tl-pulse-w"><div class="{cls}" id="tl_pulse" role="status" aria-live="off">{inner}</div></div>' + js

def api(want_html=False):
    d = status()
    out = dict(d)
    if want_html:
        return {"d": d, "html": _inner(d)}
    return out
