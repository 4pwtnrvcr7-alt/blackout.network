"""X link-card pre-check (Dec 3 2026, Matt t442u: a @BLKOUTNTW post for /wire/h-a84fd26... showed no card).

An X link card is built by Twitterbot, which fetches the story page and then the og:image. If either is not ready at that moment the post
keeps a bare link. Anything that posts a /wire/<id> link calls card_ready(url) first and posts only on ok:

  * GET url with the Twitterbot user agent -> HTTP 200 (redirects are followed, the final URL must still be on blackout.network),
  * <meta name="twitter:card" content="summary_large_image">, and a twitter:image / og:image that is an absolute https URL,
  * the image is not the banned lowercase-b logo / og home fallback (topic_og.is_banned_share_url),
  * GET image -> HTTP 200, image/jpeg|png|webp, 0 < size <= 5 MB, answered within image_s seconds (a cold or slow card is retried: the
    first fetch also warms the in-memory cache on the web service, so the next one, and Twitterbot's, is fast).

wait_ready(url) retries with a short pause while the permalink or the card is still warming. Pure stdlib; `fetch` is injectable for tests.
The Wire X auto-poster (wire_x_poster) uploads its own 4096 px card as media and carries no link, and eq_x / ufo_x do the same, so none of
them has a link card to wait for; this check is for the link posts (headline + blackout.network/wire/<id>?s=x + hashtags).
"""
import re, time, urllib.request, urllib.error

UA = "Twitterbot/1.0"
SITE_HOST = "blackout.network"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
_META = re.compile(r"<meta\s+[^>]*>", re.I)
_ATTR = re.compile(r'([a-zA-Z:_-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')')


def meta_tags(html_text):
    """{name-or-property: content} for every <meta>; the first occurrence wins."""
    out = {}
    for m in _META.finditer(html_text or ""):
        a = {k.lower(): (v3 if v3 else v4) for k, _, v3, v4 in _ATTR.findall(m.group(0))}
        key = (a.get("name") or a.get("property") or "").lower()
        if key and "content" in a and key not in out:
            out[key] = a["content"]
    return out


def _default_fetch(url, ua=UA, timeout=8, max_bytes=2_500_000):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(max_bytes + 1)
            return {"status": r.status, "type": r.headers.get("Content-Type", ""), "body": body, "url": r.geturl(), "s": time.time() - t0}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "type": "", "body": b"", "url": url, "s": time.time() - t0}
    except Exception as e:
        return {"status": 0, "type": "", "body": b"", "url": url, "s": time.time() - t0, "error": str(e)[:120]}


def card_ready(url, fetch=None, image_s=4.0):
    """-> {"ok": bool, "reasons": [..], "image": url|None, "image_s": seconds|None}. Never raises."""
    fetch = fetch or _default_fetch
    why, img_url, img_s = [], None, None
    try:
        page = fetch(url)
        if page.get("status") != 200:
            return {"ok": False, "reasons": ["page HTTP %s" % page.get("status")], "image": None, "image_s": None}
        final = str(page.get("url") or url)
        if not re.match(r"^https://(?:www\.)?blackout\.network(?:/|$)", final):
            why.append("page redirected off the site")
        mt = meta_tags((page.get("body") or b"").decode("utf-8", "replace"))
        if (mt.get("twitter:card") or "").strip().lower() != "summary_large_image":
            why.append("twitter:card is not summary_large_image")
        img_url = (mt.get("twitter:image") or mt.get("og:image") or "").strip()
        if not img_url:
            why.append("no twitter:image / og:image")
        elif not re.match(r"^https://", img_url):
            why.append("image URL is not absolute https")
        else:
            try:
                import topic_og
                if topic_og.is_banned_share_url(img_url):
                    why.append("banned share image (logo / home fallback)")
            except Exception:
                pass
            im = fetch(img_url)
            img_s = im.get("s")
            ct = str(im.get("type") or "").lower()
            n = len(im.get("body") or b"")
            if im.get("status") != 200:
                why.append("image HTTP %s" % im.get("status"))
            elif not re.match(r"image/(jpeg|png|webp)", ct):
                why.append("image type %s" % (ct or "missing"))
            elif n <= 0 or n > MAX_IMAGE_BYTES:
                why.append("image size %d" % n)
            elif img_s is not None and img_s > image_s:
                why.append("image slow (%.1fs)" % img_s)
    except Exception as e:           # a checker bug must never post or crash the poster
        why.append("check error: %s" % str(e)[:80])
    return {"ok": not why, "reasons": why, "image": img_url, "image_s": img_s}


def wait_ready(url, tries=4, pause_s=3.0, fetch=None, sleep=time.sleep, image_s=4.0):
    """card_ready() with retries while the permalink / card warms. -> last result plus "tries"."""
    res = {"ok": False, "reasons": ["not checked"], "image": None, "image_s": None}
    for i in range(1, max(1, int(tries)) + 1):
        res = card_ready(url, fetch=fetch, image_s=image_s)
        res["tries"] = i
        if res["ok"]:
            return res
        if i < tries:
            sleep(pause_s)
    return res
