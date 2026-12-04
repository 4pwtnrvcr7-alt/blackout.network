"""Fast-path request guards for blackout.network (Matt t250u, t251u).

The public site is a BaseHTTPRequestHandler stack (render_app.RH / server.H),
not Flask. This module is the origin equivalent of a Flask before_request hook:
enforce() runs at the very top of do_GET/do_POST, before routing, DB, or
templates, so scanner probes cost almost no CPU.

Cloudflare WAF Custom Rules / IP Access Rules / Bot Fight Mode could not be
written: the available token has zone, DNS, SSL, page_shield, and zone_settings
scopes only (no rulesets, firewall, or bot_management). Apex + www are proxied,
so CF-IPCountry and CF-Connecting-IP are present and are used here.

Toggles (instant rollback on Render, no code change):
  BN_GEO_BLOCK=0          disable country block (default: on)
  BN_BLOCKED_COUNTRIES    comma list (default: CN,RU,KP,IR)
  BN_BOT_SHIELD=0         disable probe / scraper / /api rate-limit (default: on)
  BN_API_RATE_PER_MIN     sliding-window cap on /api/* (default: 120)
  BN_API_RATE_SITE_PER_MIN  separate, higher cap for /api/* calls our own pages make (Origin/Referer is blackout.network; default: 600)

Geo-blocking uses IP geolocation. A VPN or mis-located IP can bypass it.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections import deque
from urllib.parse import unquote, urlparse

log = logging.getLogger("bot_shield")

# Default blocked ISO 3166-1 alpha-2 codes (Cloudflare CF-IPCountry).
DEFAULT_COUNTRIES = ("CN", "RU", "KP", "IR")

# Search / social preview bots we must never block (SEO + X/Facebook cards).
GOOD_BOTS = (
    "Googlebot",
    "Bingbot",
    "DuckDuckBot",
    "Applebot",
    "Twitterbot",
    "facebookexternalhit",
    "LinkedInBot",
    "Discordbot",
    "Slackbot",
)

# AI / bulk scrapers: blocked on public pages and APIs.
SCRAPER_BOTS = (
    "GPTBot",
    "CCBot",
    "Bytespider",
    "ClaudeBot",
    "Amazonbot",
    "Scrapy",
    "AhrefsBot",
    "SemrushBot",
    "MJ12bot",
    "DotBot",
    "PetalBot",
    "BLEXBot",
    "DataForSeoBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "PerplexityBot",
    "Google-Extended",
    "Applebot-Extended",
)

# CLI / library clients: blocked only on public /api/* without a site Origin/Referer.
CLI_AGENTS = (
    "Go-http-client",
    "python-requests",
    "curl/",
    "wget/",
    "Wget/",
    "libwww-perl",
    "httpx",
    "aiohttp",
)

# Our own workers — never treat as scrapers.
INTERNAL_UA = (
    "blackout-scanner-worker",
    "blackout-handoff/",
    "blackout-story-writer",
    "BLACKOUT.NETWORK",
)

PROBE_PATH_NEEDLES = (
    "/.env",
    "/.git",
    "/wp-admin",
    "/wp-login",
    "/wp-content",
    "/wp-includes",
    "/xmlrpc.php",
    "/phpmyadmin",
    "/cgi-bin/",
    ".php",
    "/actuator",
    "../",
    "..%2f",
    "..%2e",
    "%2e%2e",
)
PROBE_QUERY_NEEDLES = (
    "union select",
    "<script",
    "%3cscript",
)

GEO_BODY = "Access unavailable in your region"
DENY_BODY = "Access denied"
RATE_BODY = "Too many requests"
_WINDOW = 60.0

_lock = threading.Lock()
_buckets: dict[str, deque] = {}
_last_sweep = 0.0


def _on(name, default="1"):
    return (os.environ.get(name, default) or default).strip().lower() not in ("0", "false", "off", "no")


def blocked_countries():
    raw = (os.environ.get("BN_BLOCKED_COUNTRIES") or "CN,RU,KP,IR").strip()
    return {p.strip().upper() for p in raw.split(",") if p.strip()}


def _headers(headers):
    out = {}
    if not headers:
        return out
    items = headers.items() if hasattr(headers, "items") else []
    for k, v in items:
        if k is None:
            continue
        out[str(k).lower()] = "" if v is None else str(v)
    return out


def _h(hdrs, name):
    return (hdrs.get(name.lower()) or "").strip()


def client_ip(headers, client_address=None):
    hdrs = headers if isinstance(headers, dict) and headers and all(isinstance(k, str) and k.islower() for k in headers) else _headers(headers)
    ip = _h(hdrs, "CF-Connecting-IP")
    if not ip:
        xff = _h(hdrs, "X-Forwarded-For")
        if xff:
            ip = xff.split(",", 1)[0].strip()
    if not ip and client_address:
        ip = client_address[0] if isinstance(client_address, (tuple, list)) else str(client_address)
    return ip or ""


def from_cloudflare(headers):
    """True when the request carries real Cloudflare edge headers (apex+www are proxied).

    A client that hits the origin directly can spoof CF-Connecting-IP; that is not
    enough on its own. Cloudflare always sets CF-Ray as <hex>-<IATA> (e.g. 8c3d2f1a2b3c4d5e-MIA)
    together with CF-Connecting-IP.
    """
    hdrs = headers if isinstance(headers, dict) and headers and all(isinstance(k, str) and k.islower() for k in headers) else _headers(headers)
    ip = _h(hdrs, "CF-Connecting-IP")
    ray = _h(hdrs, "CF-Ray")
    if not ip or not ray or "-" not in ray:
        return False
    left, _, right = ray.rpartition("-")
    if len(left) < 8 or len(right) != 3:
        return False
    if not left.isalnum() or not right.isalpha():
        return False
    return True


def trusted_cf_connecting_ip(headers):
    """Visitor IP from CF-Connecting-IP only when the request came through Cloudflare."""
    if not from_cloudflare(headers):
        return ""
    hdrs = headers if isinstance(headers, dict) and headers and all(isinstance(k, str) and k.islower() for k in headers) else _headers(headers)
    return _h(hdrs, "CF-Connecting-IP")


def _ua(hdrs):
    return _h(hdrs, "User-Agent")


def _is_healthz(path):
    return (path or "").split("?", 1)[0] == "/healthz"


def _is_internal_path(path):
    p = (path or "").split("?", 1)[0]
    return p == "/internal" or p.startswith("/internal/")


def _internal_ua(ua):
    return any(s.lower() in ua.lower() for s in INTERNAL_UA) if ua else False


def _good_bot(ua):
    """True for verified SEO/social bots. Applebot-Extended is a training crawler, not Applebot."""
    if not ua:
        return False
    lower = ua.lower()
    if "applebot-extended" in lower or "google-extended" in lower:
        return False
    return any(bot.lower() in lower for bot in GOOD_BOTS)


def _scraper_bot(ua):
    if not ua or _good_bot(ua) or _internal_ua(ua):
        return False
    lower = ua.lower()
    return any(bot.lower() in lower for bot in SCRAPER_BOTS)


def _cli_agent(ua):
    if not ua or _good_bot(ua) or _internal_ua(ua):
        return False
    lower = ua.lower()
    # Anchored-ish: require the distinctive tokens (curl/ wget/ etc.) so we do not
    # match a random browser UA that happens to mention "curl" in a comment.
    for tok in CLI_AGENTS:
        if tok.lower() in lower:
            return True
    return False


def _from_site(hdrs):
    for key in ("origin", "referer"):
        v = _h(hdrs, key)
        if not v:
            continue
        try:
            host = (urlparse(v).hostname or "").lower().rstrip(".")
        except Exception:
            host = ""
        if host in ("blackout.network", "www.blackout.network"):
            return True
    return False


def _has_internal_token(hdrs):
    want = (os.environ.get("BN_INTERNAL_TOKEN") or "").strip()
    if not want:
        return False
    got = _h(hdrs, "X-BN-Internal")
    if not got or len(got) != len(want):
        return False
    # Constant-time compare without importing hmac for the common miss.
    acc = 0
    for a, b in zip(got.encode("utf-8"), want.encode("utf-8")):
        acc |= a ^ b
    return acc == 0


def _is_probe(path, query):
    raw = (path or "") + (("?" + query) if query else "")
    check = raw.lower()
    try:
        decoded = unquote(raw).lower()
    except Exception:
        decoded = check
    for needle in PROBE_PATH_NEEDLES:
        n = needle.lower()
        if n in check or n in decoded:
            return True
    q = (query or "").lower()
    try:
        qd = unquote(query or "").lower()
    except Exception:
        qd = q
    for needle in PROBE_QUERY_NEEDLES:
        if needle in q or needle in qd:
            return True
    return False


def reset_limiter():
    """Test helper: drop all sliding windows."""
    global _last_sweep
    with _lock:
        _buckets.clear()
        _last_sweep = 0.0


def _rate_limited(ip, now=None, site=False):
    # Dec 4 2026 (site stability): one open /wire or /map tab makes 70-80 /api calls a minute on its own (the /api/wire_tl/pipe progress poll alone
    # is 24-41 a minute), so a phone + laptop + iPad behind one home IP went over 120 and got 429 on the page's own data calls (~9% of all
    # origin responses today were 429). Calls our own pages make now count in their own, higher bucket; everything else keeps the 120 cap.
    env, dflt = ("BN_API_RATE_SITE_PER_MIN", "600") if site else ("BN_API_RATE_PER_MIN", "120")
    try:
        limit = int(os.environ.get(env) or dflt)
    except ValueError:
        limit = int(dflt)
    if limit <= 0:
        return False
    now = time.monotonic() if now is None else now
    key = ("site:" + ip) if site else (ip or "unknown")
    if site and not ip:
        key = "site:unknown"
    global _last_sweep
    with _lock:
        q = _buckets.get(key)
        if q is None:
            q = deque()
            _buckets[key] = q
        while q and (now - q[0]) >= _WINDOW:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(now)
        if now - _last_sweep > 30:
            stale = [k for k, dq in _buckets.items() if not dq or (now - dq[-1]) >= _WINDOW]
            for k in stale:
                _buckets.pop(k, None)
            _last_sweep = now
        return False


def decide(path, query="", headers=None, ip=""):
    """Return a deny dict {status, body, ctype, retry_after?, reason} or None to allow."""
    hdrs = _headers(headers)
    path = path or "/"
    path_only = path.split("?", 1)[0] or "/"
    if query is None:
        query = ""

    # /healthz is never blocked (Render + peer handoff).
    if _is_healthz(path_only):
        return None

    # HMAC-protected box sync / handoff / admin-sync paths: never geo or bot-block.
    if _is_internal_path(path_only) or _internal_ua(_ua(hdrs)) or _has_internal_token(hdrs):
        return None

    if _on("BN_GEO_BLOCK", "1"):
        cc = _h(hdrs, "CF-IPCountry").upper()
        if cc in blocked_countries():
            return {"status": 403, "body": GEO_BODY, "ctype": "text/plain; charset=utf-8", "reason": "geo"}

    if not _on("BN_BOT_SHIELD", "1"):
        return None

    ua = _ua(hdrs)

    if _is_probe(path_only, query):
        return {"status": 403, "body": DENY_BODY, "ctype": "text/plain; charset=utf-8", "reason": "probe"}

    if not _good_bot(ua) and _scraper_bot(ua):
        return {"status": 403, "body": DENY_BODY, "ctype": "text/plain; charset=utf-8", "reason": "scraper"}

    api = path_only == "/api" or path_only.startswith("/api/")
    if api and _cli_agent(ua) and not _from_site(hdrs):
        return {"status": 403, "body": DENY_BODY, "ctype": "text/plain; charset=utf-8", "reason": "cli_api"}

    if api and not _good_bot(ua):
        if _rate_limited(ip or client_ip(hdrs), site=_from_site(hdrs)):
            return {
                "status": 429,
                "body": RATE_BODY,
                "ctype": "text/plain; charset=utf-8",
                "retry_after": 60,
                "reason": "rate",
            }
    return None


def _record_block(decision, path, headers, ip, method):
    """Log the block (no raw IP) and fire-and-forget a GA4 security_block when a
    dedicated security property is configured. Never raises, never delays the response."""
    try:
        import ga4_security_telemetry as GT
        hdrs = _headers(headers)
        city = _h(hdrs, "CF-IPCity")
        region = _h(hdrs, "CF-Region")
        continent = _h(hdrs, "CF-IPContinent")
        cc = _h(hdrs, "CF-IPCountry") or "unknown"
        ua = _ua(hdrs)
        status = int(decision.get("status") or 403)
        reason = decision.get("reason") or "unknown"
        try:
            log.info("blocked %s %s reason=%s country=%s status=%s", method, path or "/", reason, cc, status)
        except Exception:
            pass
        GT.record_security_block(
            block_reason=decision.get("reason") or "",
            country_code=cc,
            geo_region="",
            device_type="",
            referrer_url=_h(hdrs, "Referer") or _h(hdrs, "Referrer"),
            target_path=path or "/",
            http_method=method,
            action_taken="rate_limited_429" if status == 429 else "blocked_403",
            attempt_count=None,
            client_ip=ip,
            user_agent=ua,
            city=city,
            region=region,
            region_id=_h(hdrs, "CF-Region-Code"),
            continent=continent,
        )
    except Exception:
        return


def enforce(handler):
    """Send a 403/429 and return True if the request is blocked; otherwise return False.

    Unexpected errors fail open so a shield bug cannot take the site down.
    """
    if getattr(handler, "_bn_shield_done", False):
        return False
    try:
        handler._bn_shield_done = True
        raw = getattr(handler, "path", "/") or "/"
        if "?" in raw:
            path_only, query = raw.split("?", 1)
        else:
            path_only, query = raw, ""
        headers = getattr(handler, "headers", None)
        ip = client_ip(headers, getattr(handler, "client_address", None))
        decision = decide(path_only, query, headers, ip)
        if not decision:
            return False
        extra = {}
        if decision.get("retry_after"):
            extra["Retry-After"] = str(decision["retry_after"])
        handler.send(
            decision["status"],
            decision["body"],
            decision.get("ctype") or "text/plain; charset=utf-8",
            headers=extra or None,
        )
        _record_block(decision, path_only, headers, ip, getattr(handler, "command", "GET") or "GET")
        return True
    except Exception:
        return False
