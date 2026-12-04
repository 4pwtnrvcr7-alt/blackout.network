#!/usr/bin/env python3
"""Pull the live map feeds and run the headline gate over every row: python3 tools/check_live_titles.py [https://blackout.network]
Exit 1 when any row fails (a place / source / bare label / thin headline). Uses a browser User-Agent (the bot shield blocks curl's)."""
import json, os, sys, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import headline_gate as G

UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1"


def pull(base, path):
    req = urllib.request.Request(base + path, headers={"User-Agent": UA})
    return json.load(urllib.request.urlopen(req, timeout=90))


def main():
    base = (sys.argv[1] if len(sys.argv) > 1 else "https://blackout.network").rstrip("/")
    bad_total = 0
    for path in ("/api/signal/map3", "/api/signal/map3?live=1"):
        d = pull(base, path); c = d["cols"]; ix = {k: i for i, k in enumerate(c)}
        rows = d["rows"]; bad = [r for r in rows if G.why_bad(r[ix["h"]], r[ix["loc"]], r[ix["src"]])]
        short = [r for r in rows if len(G.words(r[ix["h"]])) <= 3]
        print(f"{path}: rows={len(rows)} failing={len(bad)} three_words_or_fewer={len(short)}")
        for r in bad[:25]:
            print("  FAIL", G.why_bad(r[ix["h"]], r[ix["loc"]], r[ix["src"]]), "|", r[ix["h"]], "|", r[ix["loc"]], "|", r[ix["src"]])
        bad_total += len(bad)
    sys.exit(1 if bad_total else 0)


if __name__ == "__main__":
    main()
