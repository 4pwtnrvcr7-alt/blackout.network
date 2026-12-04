"""Server-side source/headline blocklist for the Wire (Dec 1 2026, Matt t104u).

Times Now World (and the YouTube LIVE: Times Now channel) livestreams are too
hyperbolic. If the story title or primary source is Times Now World, the whole
story is kept off /wire. If it only appears as a secondary source chip on
another story, that chip is stripped.

Applied in the timeline query/merge/cache and in cloud hub ingestion. Older
Mac-pushed rows in blackout.db are never rewritten (that file stays read-only);
they are filtered out when the Wire reads them. Kill switch: BN_WIRE_BLOCK=0.
"""
from __future__ import annotations

import json
import os
import re

def on():
    return os.environ.get("BN_WIRE_BLOCK", "1") != "0"

# Title patterns: the live-stream house style Matt circled, plus "Times Now World:" leads.
_TITLE_RX = re.compile(
    r"\[\s*LIVE\s*\]\s*Times\s+Now(?:\s+World)?\b"
    r"|Times\s+Now\s+World\s*:",
    re.I,
)

def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()

def source_blocked(name):
    """True when a source/outlet label is Times Now World or YouTube LIVE: Times Now."""
    if not on():
        return False
    n = _norm(name)
    if not n:
        return False
    if "times now world" in n:
        return True
    if "times now" in n and ("youtube" in n or n == "times now" or n.startswith("times now ")):
        return True
    return False

def title_blocked(title):
    if not on():
        return False
    if title and _TITLE_RX.search(title):
        return True
    try:    # Dec 3 2026 (Matt t442u): games / music licensing / film / TV / celebrity / sports scores are not threat news (wire_qa_gate)
        import wire_qa_gate as QG
        return bool(title and QG.entertainment_reason(title))
    except Exception:
        return False

def _names(sources=None, links=None):
    names = []
    for s in sources or []:
        if isinstance(s, str) and s.strip():
            names.append(s)
    for l in links or []:
        if isinstance(l, dict):
            v = l.get("s") or l.get("source") or ""
            if v:
                names.append(v)
        elif isinstance(l, str) and l.strip():
            names.append(l)
    return names

_PR_MEMO = {}
_MISS = object()

def press_release_reason(title=None, summary="", sources=None, links=None):
    """Dec 4 2026 (Matt t527u/t528u): wire-service press releases (PR Newswire, Business Wire, GlobeNewswire, Accesswire ...) and promo /
    advice copy stay off the Wire, map, newsletter and x7 unless they are a genuine threat or emergency (official recall, agency release)."""
    try:
        import press_release as PR
    except Exception:
        return None
    # memoised: the Wire pool filter calls this for every item on every request (a rule pass over the whole pool starved /wire on Dec 4)
    try:
        key = (title or "", (summary or "")[:240], tuple(sources) if sources else (),
               tuple((l.get("s") or l.get("source") or "", l.get("u") or l.get("url") or "") if isinstance(l, dict) else str(l) for l in links) if links else ())
        hit = _PR_MEMO.get(key, _MISS)
        if hit is not _MISS:
            return hit
    except Exception:
        key = None
    try:
        why = PR.reason(title or "", summary or "", sources, links)
    except Exception:
        return None
    if key is not None:
        if len(_PR_MEMO) > 40000:
            _PR_MEMO.clear()
        _PR_MEMO[key] = why
    return why

def story_blocked(title=None, sources=None, links=None, summary=""):
    """Hide the story when the title or the primary (or only) source is blocked, or it is a press release / promo piece."""
    if not on():
        return False
    if title_blocked(title):
        return True
    if press_release_reason(title, summary, sources, links):
        return True
    names = _names(sources, links)
    if names and source_blocked(names[0]):
        return True
    live = [n for n in names if n]
    if live and all(source_blocked(n) for n in live):
        return True
    return False

def strip_sources(sources=None, links=None):
    """Drop blocked chips from a secondary source list. Returns (sources, links)."""
    srcs = list(sources or [])
    lks = list(links or [])
    if not on():
        return srcs, lks
    srcs = [s for s in srcs if not (isinstance(s, str) and source_blocked(s))]
    out_l = []
    for l in lks:
        if isinstance(l, dict) and source_blocked(l.get("s") or l.get("source") or ""):
            continue
        if isinstance(l, str) and source_blocked(l):
            continue
        out_l.append(l)
    return srcs, out_l

def _row_get(r, key, default=None):
    try:
        if hasattr(r, "keys") and key in r.keys():
            return r[key]
        if isinstance(r, dict):
            return r.get(key, default)
    except Exception:
        pass
    return default

def _parse_links(raw):
    if not raw:
        return []
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        try:
            v = json.loads(raw)
            return v if isinstance(v, list) else []
        except Exception:
            return []
    return []

def row_blocked(r):
    """True when a clusters/stories SQLite row or item-shaped dict should be hidden."""
    if r is None or not on():
        return False
    title = _row_get(r, "title") or _row_get(r, "h") or ""
    links = _parse_links(_row_get(r, "links") or _row_get(r, "l"))
    sources = _row_get(r, "sources") or _row_get(r, "src") or []
    if isinstance(sources, str):
        try:
            sources = json.loads(sources)
        except Exception:
            sources = [sources] if sources else []
    summary = _row_get(r, "brief") or _row_get(r, "d") or _row_get(r, "s") or ""
    return story_blocked(title, sources, links, str(summary)[:1200])
