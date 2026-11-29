"""Location guards layered on geo.geocode (the Mac's geo.py is not modified). Found in the preview spot-check, Nov 29 2026:
  1. Google-News style titles end in " - Publisher"; the publisher's name is not the event's place
     ("... bank failure - The Washington Post" was pinned on Washington DC). Geocode with the suffix removed.
  2. "SPC MD 2475" is a Storm Prediction Center Mesoscale Discussion number, not Maryland -> unlocated (non-geographic title).
  3. Alaska zones that cross the 180th meridian (Aleutians: Atka, Adak, Shemya, Attu) averaged to a point near England -> unlocated
     unless the source had its own coordinates.
Every guard only removes or keeps a pin; none invents one."""
import re
PUB = re.compile(r"\s+[-\u2013\u2014|]\s+[^-\u2013\u2014|]{2,60}$")
SPC = re.compile(r"^\s*SPC\s+(MD|Mesoscale Discussion)\s*\d+", re.I)
def _strip(t): return PUB.sub("", t or "") if t and PUB.search(t) else t
def install(G):
    if getattr(G, "_bn_guarded", False): return
    orig = G.geocode
    def geocode(cl, members, budget):
        title = cl.get("title") or ""
        if SPC.match(title) and cl.get("lat") is None:
            out = orig(dict(cl, title="", location=None), [dict(m, title="", location=None) for m in members], 0)
            out.update(lat=None, lon=None, located=0, precision=None, method=None, confidence=None, place=None, country=None, admin1=None, admin1_code=None, city=None,
                       reason_code="non_geo", reason_unlocated="SPC mesoscale discussion number; the area is in the discussion text, not the title")
            return out
        st = _strip(title)
        cl2 = dict(cl, title=st) if st != title else cl
        m2 = [dict(m, title=_strip(m.get("title"))) for m in members]
        out = orig(cl2, m2, budget)
        if out.get("located") and out.get("method") != "source_coords" and out.get("lon") is not None:
            txt = " ".join([title, out.get("place") or "", cl.get("location") or ""])
            if re.search(r"\b(Alaska|Aleutian|Atka|Adak|Shemya|Attu|Bering)\b", txt, re.I) and -130 < out["lon"] < 172:
                if not (50 < out["lat"] < 72 and -170 < out["lon"] < -129):
                    out.update(lat=None, lon=None, located=0, reason_code="bad_centroid", reason_unlocated="Alaska zone centroid fell outside Alaska (180th meridian)")
        return out
    G.geocode = geocode; G._bn_guarded = True
