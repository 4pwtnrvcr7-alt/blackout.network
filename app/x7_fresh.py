"""Dec 5 2026 (Matt 60 s rule, t625): the fresh rank 7+ feed for the x7 poster, plus the per-story release trace.

When the hub releases a rank >= 7 story, on_release() (1) re-reads it through wire_timeline.hub_item (the same public gates and serializer
as /api/wire_tl, so a story the Wire would hide is never offered), (2) pre-builds its /wire/<id> page and the crawler page so the link card
exists before x7 asks, and (3) appends it to an in-memory ring. The scanner-signed route POST /internal/x7/fresh returns the ring since a
timestamp, uncached (no page cache, no snapshot, no pool): x7 sees the story one request after the release instead of after the next list
rebuild. Every entry carries a trace (accepted, released, item built, page built, listed) in epoch seconds, so identify-to-post splits into
real stages. Nothing here publishes or posts; x7 still runs every one of its own gates. BN_X7_FRESH=0 turns it off.
"""
import os, threading, time

RING = []            # newest last: {"id", "item", "tr": {...}}
_LK = threading.Lock()
_CV = threading.Condition(_LK)
MAX = 40
MIN_RANK = int(os.environ.get("BN_X7_FRESH_RANK", "7"))
PAGE_BUDGET_S = float(os.environ.get("BN_X7_FRESH_PAGE_S", "10"))

def on():
    return os.environ.get("BN_X7_FRESH", "1") != "0"

def _prewarm(cid):
    """Build /wire/<id> (story_v4 page cache) and the crawler page. Returns (ok, seconds)."""
    t0 = time.time(); ok = False
    try:
        import story_v4
        r = story_v4.live(cid, {}, {})
        ok = bool(r and r[0] == 200 and "<article class=\"s4\"" in str(r[1])[:400000])
    except Exception:
        ok = False
    try:
        import wire_v2
        wire_v2.warm_share(cid)
    except Exception:
        pass
    return ok, time.time() - t0

def _work(cid, t_acc, t_rel):
    tr = {"accepted": t_acc, "released": t_rel}
    try:
        import wire_timeline as WT
        item = WT.hub_item(cid)
        tr["item"] = time.time()
        if not item or int(item.get("r") or 0) < MIN_RANK:
            return
        box = {}
        th = threading.Thread(target=lambda: box.update(zip(("ok", "s"), _prewarm(cid))), daemon=True)
        th.start(); th.join(PAGE_BUDGET_S)       # a slow page never holds the story back: x7 still waits for its own page check
        tr["page"] = time.time(); tr["page_ok"] = bool(box.get("ok"))
        tr["listed"] = time.time()
        with _CV:
            RING.append({"id": cid, "item": item, "tr": tr})
            del RING[:-MAX]
            _CV.notify_all()
        print("x7_fresh: %s rank=%s accepted->released=%.1fs released->listed=%.1fs page_ok=%s" % (
            cid, item.get("r"), (t_rel - t_acc) if t_acc else -1, tr["listed"] - t_rel, tr["page_ok"]), flush=True)
    except Exception as ex:
        print("x7_fresh: %s failed: %s" % (cid, str(ex)[:160]), flush=True)

def on_release(ids, accepted=None, now=None):
    """Called by wire_hub after a release (any lane). Cheap and non-blocking: one daemon thread per released id."""
    if not on():
        return
    now = now or time.time()
    for cid in ids or []:
        threading.Thread(target=_work, args=(cid, (accepted or {}).get(cid), now), daemon=True).start()

def since(ts, wait=0.0):
    """Ring entries listed after `ts` (epoch). wait > 0 long-polls up to that many seconds for a new one."""
    end = time.time() + max(0.0, min(float(wait or 0), 20.0))
    with _CV:
        while True:
            out = [e for e in RING if e["tr"].get("listed", 0) > ts]
            if out or time.time() >= end:
                return [{"id": e["id"], "item": e["item"], "tr": e["tr"]} for e in out]
            _CV.wait(max(0.05, end - time.time()))

def handle(payload):
    """POST /internal/x7/fresh {"since": epoch, "wait": s} -> (200, {"now", "items": [...]})."""
    if not on():
        return 200, {"now": time.time(), "items": [], "off": True}
    p = payload or {}
    try: ts = float(p.get("since") or 0)
    except Exception: ts = 0.0
    items = since(ts, p.get("wait") or 0)
    return 200, {"now": time.time(), "items": items}
