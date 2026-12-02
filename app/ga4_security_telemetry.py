"""Server-side GA4 Measurement Protocol reporter (CD-32, CD-34).

Fire-and-forget: record_* never blocks a request. Events go on a bounded
queue (max 512); a daemon worker posts them to GA4. If the queue is full
or the matching API secret is unset, the call is a clean no-op.

security_block events are never sent to the main property (GA4_MEASUREMENT_ID /
G-KND6CPBB1X). They go to a dedicated property only when both
GA4_SECURITY_MEASUREMENT_ID and GA4_SECURITY_MP_API_SECRET are set.
record_newsletter_event still uses the main property.

Never logs the API secret or raw IP. client_id is a daily salted SHA-256
of ip+ua, not the raw values. ip_override is sent to GA4 only (so Realtime
can plot location) and is not written to our logs.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

log = logging.getLogger("ga4_security_telemetry")

MP_URL = "https://www.google-analytics.com/mp/collect"
QUEUE_MAX = 512
_ATTEMPT_WINDOW = 60.0

_REASON = {
    "geo": "geo_block",
    "geo_block": "geo_block",
    "probe": "hack_probe",
    "hack_probe": "hack_probe",
    "scraper": "scraper_bot",
    "scraper_bot": "scraper_bot",
    "cli_api": "scraper_bot",
    "rate": "rate_limit",
    "rate_limit": "rate_limit",
}
_NL_EVENTS = frozenset(("newsletter_open", "newsletter_click", "newsletter_subscribe"))

_q: queue.Queue | None = None
_worker_started = False
_start_lock = threading.Lock()
_logged_noop = False
_attempt_lock = threading.Lock()
_attempts: dict[str, list[float]] = {}


def _meas_id():
    return (os.environ.get("GA4_MEASUREMENT_ID") or "G-KND6CPBB1X").strip()


def _secret():
    return (os.environ.get("GA4_MP_API_SECRET") or "").strip()


def _security_meas_id():
    return (os.environ.get("GA4_SECURITY_MEASUREMENT_ID") or "").strip()


def _security_secret():
    return (os.environ.get("GA4_SECURITY_MP_API_SECRET") or "").strip()


def enabled():
    """True when the main property can receive newsletter (human) events."""
    return bool(_secret() and _meas_id())


def security_enabled():
    """True when a dedicated security property is configured. Never falls back to the main property."""
    return bool(_security_meas_id() and _security_secret())


_logged_security_noop = False


def _log_noop_once():
    global _logged_noop
    if _logged_noop:
        return
    _logged_noop = True
    log.info("GA4 Measurement Protocol disabled (GA4_MP_API_SECRET not set); newsletter events are a no-op")


def _log_security_noop_once():
    global _logged_security_noop
    if _logged_security_noop:
        return
    _logged_security_noop = True
    log.info(
        "GA4 security_block MP disabled (GA4_SECURITY_MEASUREMENT_ID / GA4_SECURITY_MP_API_SECRET not set); "
        "blocks are not sent to the main property"
    )


def _clip(v, n=100):
    s = "" if v is None else str(v).strip()
    if len(s) > n:
        s = s[:n]
    return s


def _sanitize_text(v, n=100):
    s = _clip(v, n)
    if not s:
        return ""
    # Never send emails, long digit runs, or raw query tokens that look like PII.
    if "@" in s or re.search(r"\d{9,}", s):
        return ""
    return s


def device_type(ua=""):
    u = (ua or "").lower()
    fam = "other"
    if "gptbot" in u or "chatgpt" in u:
        fam = "GPTBot"
    elif "claudebot" in u or "claude" in u:
        fam = "ClaudeBot"
    elif "bytespider" in u:
        fam = "Bytespider"
    elif "ccbot" in u:
        fam = "CCBot"
    elif "curl/" in u:
        fam = "curl"
    elif "wget" in u:
        fam = "wget"
    elif "python-requests" in u or "httpx" in u or "aiohttp" in u:
        fam = "python"
    elif "go-http-client" in u:
        fam = "go"
    elif "edg/" in u or "edge/" in u:
        fam = "Edge"
    elif "firefox/" in u:
        fam = "Firefox"
    elif "chrome/" in u or "crios/" in u:
        fam = "Chrome"
    elif "safari/" in u:
        fam = "Safari"
    bot_fams = {"GPTBot", "ClaudeBot", "Bytespider", "CCBot"}
    if fam in bot_fams or any(b in u for b in ("bot", "crawler", "spider", "scrapy")):
        kind = "bot"
        if fam in ("other", "Chrome", "Safari"):
            fam = "bot"
    elif fam in ("curl", "wget", "python", "go") or "libwww-perl" in u:
        kind = "cli"
    elif "ipad" in u or "tablet" in u:
        kind = "tablet"
    elif "iphone" in u or "android" in u or "mobile" in u:
        kind = "mobile"
    else:
        kind = "desktop"
    return _clip(f"{kind} {fam}", 80)


def _geo_region(city="", region="", continent=""):
    parts = [p for p in (_clip(city, 80), _clip(region, 80), _clip(continent, 16)) if p]
    return ", ".join(parts) if parts else "unknown"


def bump_attempt(ip=""):
    """Return the number of recorded attempts from this IP in the current 60s window."""
    key = (ip or "unknown").strip() or "unknown"
    now = time.monotonic()
    with _attempt_lock:
        q = _attempts.get(key) or []
        q = [t for t in q if (now - t) < _ATTEMPT_WINDOW]
        q.append(now)
        _attempts[key] = q
        # occasional sweep
        if len(_attempts) > 4000:
            stale = [k for k, ts in _attempts.items() if not ts or (now - ts[-1]) >= _ATTEMPT_WINDOW]
            for k in stale:
                _attempts.pop(k, None)
        return len(q)


def reset_attempts():
    with _attempt_lock:
        _attempts.clear()


def client_id(ip="", ua="", when=None):
    """Privacy-safe GA4 client_id: daily salted SHA-256 of ip+ua, formatted as xxxxxxxx.yyyyyyyy."""
    day = (when or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    salt_src = _secret() or "bn-ga4-unconfigured"
    digest = hashlib.sha256(f"{salt_src}|{day}|{ip or ''}|{ua or ''}".encode("utf-8", "replace")).hexdigest()
    # GA4 accepts a dotted numeric-ish id; hex is fine and not reversible without the salt.
    return f"{int(digest[:16], 16)}.{int(digest[16:32], 16)}"


def _user_location(country_code="", city="", region="", region_id=""):
    loc = {}
    cc = _clip(country_code, 8).upper()
    if cc and cc not in ("XX", "T1", "UNKNOWN", ""):
        loc["country_id"] = cc
    city = _sanitize_text(city, 80)
    if city:
        loc["city"] = city
    rid = _clip(region_id, 16).upper()
    if rid:
        loc["region_id"] = rid
    elif cc and cc not in ("XX", "T1") and _clip(region, 8) and re.fullmatch(r"[A-Z0-9]{1,6}", _clip(region, 8).upper()):
        loc["region_id"] = f"{cc}-{_clip(region, 8).upper()}"
    return loc or None


def build_mp_payload(event_name, params, *, ip="", ua="", country_code="", city="", region="", region_id=""):
    """Build a GA4 MP collect body. Does not include the API secret."""
    ev_params = dict(params or {})
    ev_params.setdefault("engagement_time_msec", 1)
    ev_params.setdefault("session_engaged", "1")
    body = {
        "client_id": client_id(ip, ua),
        "events": [{"name": str(event_name)[:40], "params": ev_params}],
    }
    loc = _user_location(country_code, city, region, region_id)
    if loc:
        body["user_location"] = loc
    if ip and re.fullmatch(r"[0-9a-fA-F:.]+", ip.strip()) and len(ip.strip()) <= 64:
        body["ip_override"] = ip.strip()
    if ua:
        body["user_agent"] = _clip(ua, 300)
    return body


def _collect_url(dest="main"):
    # Caller must never log this URL (it contains the secret).
    if dest == "security":
        mid, sec = _security_meas_id(), _security_secret()
    else:
        mid, sec = _meas_id(), _secret()
    q = urllib.parse.urlencode({"measurement_id": mid, "api_secret": sec})
    return f"{MP_URL}?{q}"


def _post(body, dest="main"):
    if dest == "security":
        if not security_enabled():
            return
    elif not enabled():
        return
    data = json.dumps(body, separators=(",", ":")).encode("utf-8")
    req = urllib.request.Request(
        _collect_url(dest),
        data=data,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=2) as resp:
            resp.read()
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        log.warning("GA4 MP send failed (%s)", type(exc).__name__)
    except Exception:
        log.warning("GA4 MP send failed")


def _worker():
    while True:
        try:
            item = _q.get()
            if item is None:
                continue
            if isinstance(item, tuple):
                body = item[0]
                dest = item[1] if len(item) > 1 else "main"
            else:
                body, dest = item, "main"
            _post(body, dest)
        except Exception:
            pass


def _ensure_worker():
    global _q, _worker_started
    with _start_lock:
        if _worker_started:
            return
        _q = queue.Queue(maxsize=QUEUE_MAX)
        t = threading.Thread(target=_worker, name="ga4-mp", daemon=True)
        t.start()
        _worker_started = True


def enqueue(body, dest="main"):
    """Non-blocking put. Returns True if queued, False if dropped or disabled.

    dest='main' uses GA4_MEASUREMENT_ID (newsletter). dest='security' uses the
    dedicated security property and never the main one.
    """
    if body is None:
        return False
    if dest == "security":
        if not security_enabled():
            _log_security_noop_once()
            return False
    elif not enabled():
        _log_noop_once()
        return False
    _ensure_worker()
    try:
        _q.put_nowait((body, dest))
        return True
    except queue.Full:
        return False


def record_security_block(
    block_reason="",
    country_code="",
    geo_region="",
    device_type="",  # noqa: F811 — same name as helper; empty means derive from user_agent
    referrer_url="",
    target_path="",
    http_method="",
    action_taken="",
    attempt_count=None,
    client_ip="",
    user_agent="",
    city="",
    region="",
    region_id="",
    continent="",
):
    """Queue a security_block event to the dedicated security property only.

    Always returns immediately. Never sends to the main GA4 property.
    """
    try:
        if not security_enabled():
            _log_security_noop_once()
            return False
        reason = _REASON.get((block_reason or "").strip().lower(), "") or _clip(block_reason, 40) or "unknown"
        path = _clip(target_path, 100) or "/"
        ref = _sanitize_text(referrer_url, 100) or "direct"
        if ref.startswith("http"):
            try:
                p = urllib.parse.urlparse(ref)
                ref = _clip((p.netloc + p.path), 100) or "direct"
            except Exception:
                ref = _clip(ref, 100)
        dev = device_type if device_type else globals()["device_type"](user_agent)
        geo = geo_region or _geo_region(city, region, continent)
        action = action_taken or ("rate_limited_429" if reason == "rate_limit" else "blocked_403")
        count = int(attempt_count) if attempt_count is not None else bump_attempt(client_ip)
        params = {
            "block_reason": _clip(reason, 40),
            "country_code": _clip(country_code or "unknown", 8).upper() or "UNKNOWN",
            "geo_region": _clip(geo, 100) or "unknown",
            "device_type": _clip(dev, 80),
            "referrer_url": ref,
            "target_path": path,
            "http_method": _clip((http_method or "GET").upper(), 12),
            "action_taken": _clip(action, 40),
            "attempt_count": max(1, count),
        }
        body = build_mp_payload(
            "security_block",
            params,
            ip=client_ip,
            ua=user_agent,
            country_code=country_code,
            city=city,
            region=region,
            region_id=region_id,
        )
        return enqueue(body, dest="security")
    except Exception:
        return False


def record_newsletter_event(
    event_name="",
    campaign="",
    edition="",
    target_url="",
    country_code="",
    city="",
    region="",
    client_ip="",
    user_agent="",
    region_id="",
):
    """Queue newsletter_open, newsletter_click, or newsletter_subscribe. Always returns immediately."""
    try:
        if not enabled():
            _log_noop_once()
            return False
        name = (event_name or "").strip()
        if name not in _NL_EVENTS:
            return False
        try:
            import usage_stats
            if usage_stats.is_internal_ip(client_ip):
                return False
            if usage_stats.INTERNAL_UA.lower() in (user_agent or "").lower():
                return False
        except Exception:
            pass
        params = {}
        if campaign:
            params["campaign"] = _sanitize_text(campaign, 80)
        if edition:
            params["edition"] = _sanitize_text(edition, 80)
        if target_url:
            params["target_url"] = _sanitize_text(target_url, 100)
        if country_code:
            params["country_code"] = _clip(country_code, 8).upper()
        body = build_mp_payload(
            name,
            params,
            ip=client_ip,
            ua=user_agent,
            country_code=country_code,
            city=city,
            region=region,
            region_id=region_id,
        )
        return enqueue(body)
    except Exception:
        return False


def reset_for_tests():
    """Drop queued work and attempt counters. Does not stop the daemon thread."""
    global _logged_noop, _logged_security_noop
    reset_attempts()
    _logged_noop = False
    _logged_security_noop = False
    if _q is not None:
        while True:
            try:
                _q.get_nowait()
            except queue.Empty:
                break
