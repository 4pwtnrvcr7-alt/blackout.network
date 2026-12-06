"""Unique newsletter images (Matt pt647u, Dec 5 2026): no image is ever used twice, across newsletters, @BLKOUTNTW posts and share cards.

Every picture in a brief (topic dividers, the weather/crime section headers, the Earth-from-orbit hero still) is chosen here, in this order:
  1. the lead story's own card, /og/card/<id>.jpg (og_lite, one picture per story), when that card is not already another story's picture;
  2. an unused catalog photo (newsletter_pool.json / newsletter_sections_pool.json): never one the image ledger holds for anything else
     (same URL, same file bytes, or a near-duplicate by perceptual hash), so the six SARS-CoV-2 pictures count as one;
  3. no image at all.
Everything sent is recorded (commit, after the email is accepted) in the persistent ledger (/var/data/image_ledger.db on the web disk, the same one the X poster and /wire cards
use). The ledger key for a brief image is "nl:<slot_key>:<slot>", so every subscriber of one brief sees the same picture, and a re-render of
the same brief is stable. Rendering never writes the ledger; only commit() does, and not in a dry run (probe_subscriber, previews, tests).
"""
import hashlib, json, os, re, threading
from datetime import datetime

_TL = threading.local()
_HASH = {}          # catalog file name -> (sha, dh, ph)
SEED_SRC = "newsletter_seed"


def dry(on=None):
    """Get (no argument) or set the thread's dry-run flag. A dry run never writes the ledger."""
    if on is not None: _TL.dry = bool(on)
    return bool(getattr(_TL, "dry", False))


class DryRun:
    def __enter__(self): self.prev = dry(); dry(True); return self
    def __exit__(self, *a): dry(self.prev)


def _load_seeded():
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "nl_images_seeded.json")) as f: return set(json.load(f).get("names") or [])
    except Exception:
        return set()


SEEDED = _load_seeded()   # catalog pictures that predate the ledger: treated as already used
_SEEDED_DB = {"done": False}


def ensure_seed(base="https://blackout.network"):
    """Write the pre-ledger catalog into the persistent ledger once per process (idempotent) so the X poster and /wire cards never reuse a newsletter picture either.
    Never in a dry run. -> rows written."""
    if dry() or _SEEDED_DB["done"]: return 0
    IL = _il()
    if IL is None: return 0
    n = 0
    for name in sorted(SEEDED):
        try:
            sha, dh, ph = _file_hashes(name)
            if IL.owner(f"{base}/bnt/media/{name}") is None and IL.add(f"{base}/bnt/media/{name}", sha or "", f"nl:seed:{name}", dh, ph, SEED_SRC): n += 1
        except Exception:
            continue
    _SEEDED_DB["done"] = True
    return n


def _il():
    try:
        import image_ledger as IL
        return IL
    except Exception:
        return None


def issue_key(issue):
    """Stable key of one brief: <ET date>@<slot>."""
    end = issue.get("end")
    try: d = end.astimezone(__import__("zoneinfo").ZoneInfo("America/New_York")).strftime("%Y-%m-%d") if isinstance(end, datetime) else str(end)[:10]
    except Exception: d = str(end)[:10]
    return f"{d}@{issue.get('slot') or 'brief'}"


def _file_hashes(name):
    if name in _HASH: return _HASH[name]
    sha = dh = ph = None
    try:
        import theme
        b = theme._media_bytes(name)
        if b:
            IL = _il(); sha = hashlib.sha256(b).hexdigest()
            if IL: dh, ph = IL.hashes(b)
    except Exception:
        pass
    _HASH[name] = (sha, dh, ph)
    return _HASH[name]


def _used_here(issue):
    return issue.setdefault("_nl_img_used", set())


def _taken(url, sha, dh, ph, key):
    """The ledger row that forbids this picture for `key` (another story/brief already used it), else None."""
    IL = _il()
    if IL is None: return None
    own = IL.owner(url) if url else None
    if own is not None and own != key: return {"why": "url", "story": own}
    d = IL.find_dup(url=url, sha=sha or "", dh=dh, ph=ph, story=key)
    return d


def _record(url, sha, dh, ph, key):
    if dry(): return False
    IL = _il()
    if IL is None: return False
    try: return IL.add(url, sha or "", key, dh, ph, SEED_SRC)
    except Exception: return False


def story_card(cid, title, key, issue):
    """The lead story's own /og/card/<id>.jpg, or None (og_lite not shipped, no id, or that card is another story's picture)."""
    if not cid: return None
    try:
        import og_lite
        url = og_lite.url(cid, title)
    except Exception:
        return None
    if not url or url_key(url) in _used_here(issue): return None
    IL = _il()
    if IL is not None:
        own = IL.owner(url)
        if own is not None and own != cid and own != key: return None   # claimed for a different story
    return url


def url_key(u):
    IL = _il()
    return IL.url_key(u) if IL else str(u or "").split("?", 1)[0].lower()


def pick_catalog(images, base, key, issue, start=0):
    """First catalog image (rotating from `start`) the ledger does not hold for anything else. -> (url, name) or (None, None)."""
    n = len(images or [])
    for i in range(n):
        im = images[(start + i) % n]; name = im["name"]
        url = f"{base}/bnt/media/{name}"
        if name in SEEDED: continue                       # used before the ledger existed
        if url_key(url) in _used_here(issue): continue
        sha, dh, ph = _file_hashes(name)
        if _taken(url, sha, dh, ph, key): continue
        # another picture of this same brief (a near-duplicate of one already chosen) is a repeat too
        if any(_same(sha, dh, ph, o) for o in issue.setdefault("_nl_img_hashes", [])): continue
        return url, name
    return None, None


def _same(sha, dh, ph, o):
    IL = _il()
    if sha and o[0] and sha == o[0]: return True
    return bool(IL and IL.near(dh, ph, o[1], o[2]))


def choose(issue, slot, base, images=(), cid=None, title=None, start=0):
    """One unique picture for one slot of one brief. -> {"src","kind","name"} or None (never a repeat). Records what it returns."""
    key = f"nl:{issue_key(issue)}:{slot}"
    ensure_seed(base)
    cached = issue.setdefault("_nl_img_pick", {})
    if slot in cached: return cached[slot]
    out = None
    url = story_card(cid, title, key, issue)
    if url:
        out = {"src": url, "kind": "story_card", "name": None, "story": cid}
    else:
        url, name = pick_catalog(images, base, key, issue, start=start)
        if url:
            sha, dh, ph = _file_hashes(name)
            out = {"src": url, "kind": "catalog", "name": name, "key": key}
            issue["_nl_img_hashes"].append((sha, dh, ph))
    if out: _used_here(issue).add(url_key(out["src"]))
    cached[slot] = out
    return out


def commit(issue):
    """Record every picture this brief actually sent in the ledger (called once the email was accepted, never for a blocked or dry render).
    A story card is recorded for its own story; a catalog photo for the brief ("nl:<slot_key>:<slot>"). -> number of rows written."""
    if dry(): return 0
    n = 0
    for slot, v in (issue.get("_nl_img_pick") or {}).items():
        if not v: continue
        if v["kind"] == "story_card": n += bool(_record(v["src"], "", None, None, v.get("story") or ""))
        else:
            sha, dh, ph = _file_hashes(v["name"]); n += bool(_record(v["src"], sha, dh, ph, v.get("key") or f"nl:{issue_key(issue)}:{slot}"))
    return n


def report(issue):
    """What this brief used: [(slot, kind, src)], for tests, logs and the dry-run proof."""
    return [(s, (v or {}).get("kind"), (v or {}).get("src")) for s, v in (issue.get("_nl_img_pick") or {}).items()]
