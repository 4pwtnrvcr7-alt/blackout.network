"""Web-node half of the rank 7+ X poster (x7_poster.py runs on the scanner worker).

POST /internal/x7/event (scanner-signed with BN_WORKER_SECRET, verified by render_app.verify_worker):
  {"kind": "log",  "rec": {...}}   -> one JSON line appended to /var/data/x7_log.jsonl (persistent disk; local fallback)
  {"kind": "hold", "hold": {...}}  -> HOLD email to X7_HOLD_TO through the newsletter sender (Resend), plus a log line

The recipient lives only in the X7_HOLD_TO env var on the web service. It is never committed and never echoed back."""
import base64, html, json, os, re, time

LOG_DIRS = ("/var/data", os.path.dirname(os.path.abspath(__file__)))
MAX_LOG = 20_000_000


def _log_path():
    for d in LOG_DIRS:
        if os.path.isdir(d) and os.access(d, os.W_OK): return os.path.join(d, "x7_log.jsonl")
    return None


def append_log(rec):
    p = _log_path()
    if not p: return False
    try:
        if os.path.exists(p) and os.path.getsize(p) > MAX_LOG: os.replace(p, p + ".1")
        with open(p, "a") as f: f.write(json.dumps(rec, separators=(",", ":"))[:20000] + "\n")
        return True
    except OSError:
        return False


def recent(n=50):
    p = _log_path()
    try:
        with open(p) as f: lines = f.readlines()[-n:]
        return [json.loads(l) for l in lines if l.strip()]
    except Exception:
        return []


_E = lambda s: html.escape(str(s if s is not None else ""))


def hold_email(h):
    """(subject, html, text). Every value is escaped; links are only the scanner's signed approve / skip URLs and our own pages."""
    sc = h.get("scores") or {}
    parts = sc.get("parts") or {}
    rows = "".join(f"<tr><td style='padding:2px 10px 2px 0;color:#9aa3b2'>{_E(k)}</td><td>{_E(v)}</td></tr>" for k, v in parts.items())
    reasons = "".join(f"<li>{_E(r)}</li>" for r in (h.get("reasons") or []))
    srcs = "".join(f"<li>{_E(s.get('what'))} ({_E(s.get('license'))}, {_E(s.get('time'))})</li>" for s in (h.get("sources") or []))
    subj = f"HOLD x7: rank {h.get('rank')} - {str(h.get('headline') or '')[:80]} (confidence {h.get('confidence')})"
    btn = "display:inline-block;padding:12px 20px;border-radius:999px;font:600 16px system-ui;text-decoration:none;margin-right:10px"
    body = (f"<div style='font:15px/1.45 system-ui;color:#111;max-width:640px'>"
            f"<p><b>Rank {_E(h.get('rank'))} story held below the image gate.</b> Nothing has been posted. "
            f"Approve posts this exact text and image; Skip drops it. The links expire at {_E(h.get('expires_et'))}, then it is skipped.</p>"
            f"<pre style='white-space:pre-wrap;background:#0b0d12;color:#f2f4f8;padding:14px;border-radius:10px;font:14px/1.4 ui-monospace,monospace'>{_E(h.get('text'))}</pre>"
            f"<p><img src='{_E(h.get('image_url'))}' width='600' style='max-width:100%;border-radius:8px' alt='draft image'></p>"
            f"<p><a href='{_E(h.get('approve'))}' style='{btn};background:#111;color:#fff'>Approve</a>"
            f"<a href='{_E(h.get('skip'))}' style='{btn};border:1px solid #111;color:#111'>Skip</a></p>"
            f"<p>Confidence <b>{_E(h.get('confidence'))}</b> (gate 80). Programmatic {_E(sc.get('programmatic'))}, vision {_E(sc.get('vision'))}.</p>"
            f"<table style='font:14px system-ui'>{rows}</table>"
            f"<p>Why it is held:</p><ul>{reasons or '<li>below the gate</li>'}</ul>"
            f"<p>Image sources (all public domain):</p><ul>{srcs}</ul>"
            f"<p><a href='{_E(h.get('story'))}'>Story page</a> · <a href='{_E(h.get('map'))}'>Map link</a></p></div>")
    text = (f"Rank {h.get('rank')} story held below the image gate. Nothing has been posted.\n\n{h.get('text')}\n\n"
            f"Approve: {h.get('approve')}\nSkip: {h.get('skip')}\nExpires {h.get('expires_et')}.\n\nConfidence {h.get('confidence')} (gate 80).\n"
            f"Image: {h.get('image_url')}\nStory: {h.get('story')}\n")
    return subj, body, text


def handle(payload):
    """(code, dict). Never returns the recipient address."""
    kind = (payload or {}).get("kind")
    if kind == "log":
        rec = payload.get("rec") or {}
        if not isinstance(rec, dict): return 400, {"error": "bad rec"}
        rec["node_ts"] = int(time.time())
        return 200, {"ok": append_log(rec)}
    if kind == "hold":
        h = payload.get("hold") or {}
        if not isinstance(h, dict) or not h.get("approve") or not h.get("text"): return 400, {"error": "bad hold"}
        for k in ("approve", "skip", "image_url"):
            if not re.match(r"^https://[a-z0-9.-]+\.onrender\.com/x7/", str(h.get(k) or "")): return 400, {"error": "bad link"}
        to = (os.environ.get("X7_HOLD_TO") or "").strip()
        mail = "no recipient set"
        if to:
            try:
                import newsletter as NL
                subj, body, text = hold_email(h)
                msg = NL.build_mime(to, subj, body, text, None, "x7_hold")
                msg["X-BN-Idem"] = "x7-hold-" + re.sub(r"[^a-z0-9]", "", str(h.get("hid") or ""))[:24]
                ok, mode, f, err = NL.deliver(msg, "x7_hold")
                mail = (mode if ok else f"failed ({str(err)[:80]})")
            except Exception as ex:
                mail = f"failed ({type(ex).__name__})"
        append_log({"event": "hold_mail", "id": h.get("id"), "hid": h.get("hid"), "mail": mail, "ts": int(time.time())})
        return 200, {"ok": True, "mail": mail}
    return 400, {"error": "unknown kind"}


def handle_image(payload):
    """POST /internal/x7/image: {"id", "sha", "jpg_b64", "credits": [...], "alt", "meta", "image_kind"}. The exact bytes x7 will upload to X.
    story_image.register gates them again (same thresholds), stores them on the persistent disk, and from then on /wire/<id> serves them as its hero and
    og:image / twitter:image (/og/story/<id>.jpg?v=<sha10>). (code, dict)"""
    import story_image as SI
    p = payload or {}
    try: jpg = base64.b64decode(str(p.get("jpg_b64") or ""), validate=True)
    except Exception: return 400, {"error": "bad image encoding"}
    meta = p.get("meta") if isinstance(p.get("meta"), dict) else {}
    code, out = SI.register(str(p.get("id") or ""), jpg, p.get("credits") if isinstance(p.get("credits"), list) else [], meta, alt=p.get("alt") or "",
                            kind=p.get("image_kind") or "", sha=str(p.get("sha") or "") or None)
    append_log({"event": "image_registered" if code == 200 else "image_refused", "id": p.get("id"), "code": code, "sha": out.get("sha"), "reasons": out.get("reasons"),
                "ts": int(time.time())})
    return code, out
