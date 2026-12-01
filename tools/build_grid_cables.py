#!/usr/bin/env python3
"""Build app/netmap_static/cables.json for The Grid undersea layer (Matt t137u / t146u).

Sources (commercial-safe only; TeleGeography CC BY-NC-SA is NOT used):
  - OpenStreetMap contributors, ODbL 1.0, via the Watchtower worldwide undersea
    extract (snapshot 2026-10-02): mapped seamark/communication submarine routes
    (submarine / location=underwater / seamark:type=cable_submarine).
  - NOAA Office for Coastal Management submarine cable areas (U.S. waters, public domain)
    already curated in the previous cables.json.
  - Cable metadata (length, RFS year, owners) matched from Wikidata (CC0) when a
    label aligns; landing towns snapped to a public gazetteer at build time.

Synthetic / Wikidata-approx straight landing-to-landing chords are NEVER drawn.
Every kept segment is audited against Natural Earth 10m land: the first/last ~20 km
may sit on a beach landing, but any interior run more than ~3 km inland is split out.

Usage (from repo root, inputs live on the build machine):
  python3 tools/build_grid_cables.py \
    /workspace/grid_cables_data/wt_undersea.geojson \
    /workspace/grid_cables_data/wt_landings.geojson \
    /workspace/grid_cables_data/wd_cables_terms.json \
    app/heatmap_data/cities.json \
    app/netmap_static/cables.json \
    /workspace/grid_cables_data/ne_10m_land/ne_10m_land.shp \
    > app/netmap_static/cables.json.tmp && mv app/netmap_static/cables.json.tmp app/netmap_static/cables.json
"""
from __future__ import annotations
import json, math, os, re, sys
from collections import defaultdict
import numpy as np
from scipy.spatial import cKDTree

RETIRED = re.compile(
    r"^(TAT|PTAT|CANTAT)[\s-]?\d|\bTAT\s?\d|\bPTAT\b|CANTAT|telegraph|atlantic telegraph",
    re.I,
)
GENERIC = re.compile(r"^(mapped telecom route|unnamed(?: cable)?|utility cables|multiple cables)$", re.I)
POWER = re.compile(r"\b(wind|energy|hvdc|power|electric|interconnector|transmission|hydrophone)\b", re.I)

# ISO 3166-1 alpha-2 -> short English name (gazetteer country codes).
CC = {
    "AD":"Andorra","AE":"United Arab Emirates","AL":"Albania","AM":"Armenia","AO":"Angola",
    "AR":"Argentina","AS":"American Samoa","AT":"Austria","AU":"Australia","AW":"Aruba",
    "AZ":"Azerbaijan","BA":"Bosnia and Herzegovina","BB":"Barbados","BD":"Bangladesh","BE":"Belgium",
    "BF":"Burkina Faso","BG":"Bulgaria","BH":"Bahrain","BI":"Burundi","BJ":"Benin","BM":"Bermuda",
    "BN":"Brunei","BO":"Bolivia","BR":"Brazil","BS":"Bahamas","BT":"Bhutan","BW":"Botswana",
    "BY":"Belarus","BZ":"Belize","CA":"Canada","CD":"DR Congo","CF":"Central African Republic",
    "CG":"Republic of the Congo","CH":"Switzerland","CI":"Côte d'Ivoire","CK":"Cook Islands",
    "CL":"Chile","CM":"Cameroon","CN":"China","CO":"Colombia","CR":"Costa Rica","CU":"Cuba",
    "CV":"Cabo Verde","CW":"Curaçao","CY":"Cyprus","CZ":"Czechia","DE":"Germany","DJ":"Djibouti",
    "DK":"Denmark","DM":"Dominica","DO":"Dominican Republic","DZ":"Algeria","EC":"Ecuador",
    "EE":"Estonia","EG":"Egypt","ER":"Eritrea","ES":"Spain","ET":"Ethiopia","FI":"Finland",
    "FJ":"Fiji","FK":"Falkland Islands","FM":"Micronesia","FO":"Faroe Islands","FR":"France",
    "GA":"Gabon","GB":"United Kingdom","GD":"Grenada","GE":"Georgia","GF":"French Guiana",
    "GG":"Guernsey","GH":"Ghana","GI":"Gibraltar","GL":"Greenland","GM":"Gambia","GN":"Guinea",
    "GP":"Guadeloupe","GQ":"Equatorial Guinea","GR":"Greece","GT":"Guatemala","GU":"Guam",
    "GW":"Guinea-Bissau","GY":"Guyana","HK":"Hong Kong","HN":"Honduras","HR":"Croatia",
    "HT":"Haiti","HU":"Hungary","ID":"Indonesia","IE":"Ireland","IL":"Israel","IM":"Isle of Man",
    "IN":"India","IQ":"Iraq","IR":"Iran","IS":"Iceland","IT":"Italy","JE":"Jersey","JM":"Jamaica",
    "JO":"Jordan","JP":"Japan","KE":"Kenya","KG":"Kyrgyzstan","KH":"Cambodia","KI":"Kiribati",
    "KM":"Comoros","KN":"Saint Kitts and Nevis","KR":"South Korea","KW":"Kuwait","KY":"Cayman Islands",
    "KZ":"Kazakhstan","LA":"Laos","LB":"Lebanon","LC":"Saint Lucia","LK":"Sri Lanka","LR":"Liberia",
    "LS":"Lesotho","LT":"Lithuania","LU":"Luxembourg","LV":"Latvia","LY":"Libya","MA":"Morocco",
    "MC":"Monaco","MD":"Moldova","ME":"Montenegro","MF":"Saint Martin","MG":"Madagascar",
    "MH":"Marshall Islands","MK":"North Macedonia","ML":"Mali","MM":"Myanmar","MN":"Mongolia",
    "MO":"Macau","MP":"Northern Mariana Islands","MQ":"Martinique","MR":"Mauritania","MS":"Montserrat",
    "MT":"Malta","MU":"Mauritius","MV":"Maldives","MW":"Malawi","MX":"Mexico","MY":"Malaysia",
    "MZ":"Mozambique","NA":"Namibia","NC":"New Caledonia","NE":"Niger","NF":"Norfolk Island",
    "NG":"Nigeria","NI":"Nicaragua","NL":"Netherlands","NO":"Norway","NP":"Nepal","NR":"Nauru",
    "NU":"Niue","NZ":"New Zealand","OM":"Oman","PA":"Panama","PE":"Peru","PF":"French Polynesia",
    "PG":"Papua New Guinea","PH":"Philippines","PK":"Pakistan","PL":"Poland","PR":"Puerto Rico",
    "PS":"Palestine","PT":"Portugal","PW":"Palau","PY":"Paraguay","QA":"Qatar","RE":"Réunion",
    "RO":"Romania","RS":"Serbia","RU":"Russia","RW":"Rwanda","SA":"Saudi Arabia","SB":"Solomon Islands",
    "SC":"Seychelles","SD":"Sudan","SE":"Sweden","SG":"Singapore","SI":"Slovenia","SJ":"Svalbard",
    "SK":"Slovakia","SL":"Sierra Leone","SM":"San Marino","SN":"Senegal","SO":"Somalia",
    "SR":"Suriname","SS":"South Sudan","ST":"São Tomé and Príncipe","SV":"El Salvador",
    "SX":"Sint Maarten","SY":"Syria","SZ":"Eswatini","TC":"Turks and Caicos","TD":"Chad",
    "TG":"Togo","TH":"Thailand","TJ":"Tajikistan","TL":"Timor-Leste","TM":"Turkmenistan",
    "TN":"Tunisia","TO":"Tonga","TR":"Turkey","TT":"Trinidad and Tobago","TV":"Tuvalu",
    "TW":"Taiwan","TZ":"Tanzania","UA":"Ukraine","UG":"Uganda","US":"United States",
    "UY":"Uruguay","UZ":"Uzbekistan","VC":"Saint Vincent and the Grenadines","VE":"Venezuela",
    "VG":"British Virgin Islands","VI":"U.S. Virgin Islands","VN":"Vietnam","VU":"Vanuatu",
    "WF":"Wallis and Futuna","WS":"Samoa","XK":"Kosovo","YE":"Yemen","YT":"Mayotte",
    "ZA":"South Africa","ZM":"Zambia","ZW":"Zimbabwe",
}

# Region labels used in the card, from endpoint / midpoint geography.
def region_of(lon, lat):
    if 26 <= lat <= 72 and -12 <= lon <= 32: return "Europe"
    if 24 <= lat <= 50 and -30 <= lon <= 42 and lon >= 32 or (30 <= lat <= 45 and 26 <= lon <= 45):
        if 30 <= lat <= 46 and 25 <= lon <= 45: return "Eastern Mediterranean"
    if 12 <= lat <= 32 and 32 <= lon <= 44: return "Red Sea"
    if 10 <= lat <= 32 and 44 <= lon <= 66: return "Middle East"
    if 5 <= lat <= 30 and 60 <= lon <= 78: return "South Asia"
    if -10 <= lat <= 25 and 78 <= lon <= 100: return "Bay of Bengal"
    if -10 <= lat <= 10 and 95 <= lon <= 108: return "Strait of Malacca"
    if -12 <= lat <= 25 and 100 <= lon <= 125: return "Southeast Asia"
    if 15 <= lat <= 42 and 108 <= lon <= 130: return "East Asia"
    if 20 <= lat <= 50 and 120 <= lon <= 150: return "Western Pacific"
    if 10 <= lat <= 25 and 140 <= lon <= 150: return "Guam and Marianas"
    if -50 <= lat <= 0 and 110 <= lon <= 180: return "Oceania"
    if -50 <= lat <= 0 and -180 <= lon <= -150: return "Oceania"
    if 15 <= lat <= 65 and -170 <= lon <= -50: return "North America"
    if 10 <= lat <= 28 and -90 <= lon <= -58: return "Caribbean"
    if -56 <= lat <= 15 and -82 <= lon <= -34: return "South America"
    if -36 <= lat <= 38 and -20 <= lon <= 52:
        if lat < 15: return "Africa"
    if 0 <= lat <= 38 and -20 <= lon <= 20: return "West Africa" if lat < 32 else "Europe"
    if 35 <= lat <= 60 and -80 <= lon <= -5: return "North Atlantic"
    if -40 <= lat <= 10 and 30 <= lon <= 55: return "East Africa"
    if 50 <= lat <= 80 and -40 <= lon <= 50: return "North Atlantic"
    if 20 <= lat <= 60 and 150 <= lon <= 180 or (20 <= lat <= 60 and -180 <= lon <= -120): return "North Pacific"
    if -40 <= lat <= 15 and -30 <= lon <= 20: return "South Atlantic"
    return None

# Strategic corridors: id, display name, polygon (lon,lat rings).
CORRIDORS = [
    ("redsea", "Red Sea / Bab el-Mandeb",
     [[32.55,29.95],[32.7,28.5],[33.6,27.0],[34.3,25.8],[35.2,24.0],[35.8,22.8],[36.9,21.5],[37.3,19.5],[38.5,18.0],[39.6,16.0],[40.8,14.8],[42.5,13.0],[43.2,11.9],[43.8,11.4],[44.4,11.8],[43.7,12.6],[43.4,12.9],[42.8,14.5],[42.6,15.5],[41.8,17.0],[40.6,19.0],[39.2,21.4],[38.4,23.5],[37.2,25.0],[36.0,26.8],[35.0,28.0],[33.6,28.0],[32.8,29.6]]),
    ("suez", "Suez and Eastern Mediterranean",
     [[29.5,29.8],[32.8,29.8],[35.0,31.2],[36.2,33.5],[36.0,36.5],[32.0,36.2],[28.5,33.8],[28.8,31.0]]),
    ("malacca", "Strait of Malacca",
     [[98.5,-1.5],[99.2,1.0],[100.5,3.2],[103.0,4.8],[105.2,3.0],[104.4,0.8],[103.2,-0.8],[101.0,-2.0],[99.0,-2.2]]),
    ("luzon", "Luzon Strait",
     [[118.5,18.5],[120.0,18.2],[122.2,18.8],[123.0,21.2],[122.0,22.8],[120.2,23.2],[118.8,21.8]]),
    ("taiwan", "Taiwan Strait",
     [[117.6,23.3],[118.6,24.6],[119.4,26.0],[120.1,26.7],[121.0,26.6],[121.9,25.4],[121.2,24.9],[120.6,24.1],[120.2,22.9],[120.4,21.9],[119.4,21.9],[118.0,22.6]]),
    ("guam", "Guam / Western Pacific",
     [[140,10],[148,10],[148,22],[140,22]]),
    ("hormuz", "Gulf of Oman / Strait of Hormuz",
     [[55.5,24.0],[57.2,24.0],[61.5,22.5],[61.2,26.2],[56.4,27.2],[55.0,26.2]]),
    ("channel", "English Channel / North Sea",
     [[-6.2,48.5],[-1.5,48.5],[3.5,50.5],[8.0,53.0],[8.0,56.5],[4.5,56.5],[1.0,54.2],[-3.0,53.5],[-6.5,51.5]]),
    ("baltic", "Baltic Sea and Gulf of Finland",
     [[10.2,54.2],[12.5,54.0],[14.3,53.9],[18.5,54.5],[21.0,55.2],[21.0,56.9],[23.5,57.4],[24.3,59.3],[28.0,59.5],[30.2,59.9],[28.0,60.5],[25.0,60.3],[22.5,60.0],[19.5,60.3],[18.8,59.4],[17.0,57.5],[16.2,56.2],[14.3,55.4],[12.8,55.5],[10.8,55.2]]),
    ("scs", "South China Sea",
     [[104,1],[109,1],[119,10],[121,18],[114,22],[106,12]]),
    ("natl", "North Atlantic",
     [[-80,35],[-60,35],[-10,45],[-5,55],[-30,62],[-70,50],[-80,42]]),
    ("satl", "South Atlantic",
     [[-45,-40],[-5,-40],[-5,5],[-40,5]]),
    ("npac", "North Pacific / Trans-Pacific",
     [[140,25],[180,25],[180,50],[140,50]]),
    ("npac2", "North Pacific / Trans-Pacific",
     [[-180,25],[-120,25],[-120,50],[-180,50]]),
    ("med", "Mediterranean Sea",
     [[-6,35],[-1,35],[10,36],[20,31],[36,31],[36,41],[10,45],[-1,43],[-6,37]]),
    ("carib", "Caribbean / Gulf of Mexico",
     [[-98,18],[-80,18],[-59,10],[-59,27],[-82,32],[-98,30]]),
    ("waf", "Europe–West Africa",
     [[-20,0],[-5,0],[-5,32],[-20,32]]),
    ("eaf", "East Africa / Mozambique Channel",
     [[30,-30],[50,-30],[50,0],[30,0]]),
    ("tasman", "Tasman Sea",
     [[140,-48],[175,-48],[175,-30],[140,-30]]),
]

def rdp(pts, eps):
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = (dx * dx + dy * dy) or 1e-12
    i, dm = 0, -1
    for k in range(1, len(pts) - 1):
        p = pts[k]
        t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L))
        qx, qy = a[0] + t * dx - p[0], a[1] + t * dy - p[1]
        d = qx * qx + qy * qy
        if d > dm:
            i, dm = k, d
    if dm ** 0.5 <= eps:
        return [a, b]
    return rdp(pts[: i + 1], eps)[:-1] + rdp(pts[i:], eps)

def r3(p):
    return [round(float(p[0]), 3), round(float(p[1]), 3)]

def r4(p):
    return [round(float(p[0]), 4), round(float(p[1]), 4)]

def haversine_km(a, b):
    r = 6371.0
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * r * math.asin(min(1, math.sqrt(h)))

def path_km(coords):
    return sum(haversine_km(coords[i], coords[i + 1]) for i in range(len(coords) - 1)) if len(coords) >= 2 else 0

def simplify(coords):
    if len(coords) < 2:
        return []
    # Dedup exact consecutives, then a tight RDP so curves stay on the marine path
    # (coarse tolerances cut across peninsulas such as Malaya, the Horn, and Namibia).
    out = [coords[0]]
    for p in coords[1:]:
        if p != out[-1]:
            out.append(p)
    eps = 0.002  # ~220 m at the equator
    out = [r4(p) for p in rdp(out, eps)]
    if len(out) >= 2 and out[0] == out[-1] and len(out) == 2:
        return []
    return out if len(out) >= 2 else []

# Natural Earth 10m land mask (build-time only).
_LAND = None  # {"polys", "tree", "prepped"}

def load_land(path):
    """Load Natural Earth land polygons into an STRtree for inland tests."""
    import shapefile
    from shapely.geometry import shape
    from shapely.prepared import prep
    from shapely.strtree import STRtree
    sf = shapefile.Reader(path)
    polys = []
    for sr in sf.shapes():
        g = shape(sr.__geo_interface__)
        if not g.is_valid:
            g = g.buffer(0)
        if g.is_empty:
            continue
        if g.geom_type == "Polygon":
            polys.append(g)
        else:
            polys.extend(list(g.geoms))
    return {"polys": polys, "tree": STRtree(polys), "prepped": [prep(p) for p in polys]}

def _containing_land(lon, lat):
    from shapely.geometry import Point
    pt = Point(lon, lat)
    idxs = _LAND["tree"].query(pt)
    for i in np.asarray(idxs).ravel():
        i = int(i)
        if _LAND["prepped"][i].contains(pt):
            return _LAND["polys"][i], pt
    return None, pt

def inland_km(lon, lat):
    """Distance in km from (lon, lat) to the coast, or 0 if the point is in the water."""
    poly, pt = _containing_land(lon, lat)
    if poly is None:
        return 0.0
    ddeg = poly.exterior.distance(pt)
    lat_km = ddeg * 111.32
    lon_km = ddeg * 111.32 * max(0.2, abs(math.cos(math.radians(lat))))
    return min(lat_km, lon_km) if lon_km else lat_km

def densify(coords, step_km=5.0):
    out = [list(coords[0])]
    along = [0.0]
    for i in range(len(coords) - 1):
        a, b = coords[i], coords[i + 1]
        d = haversine_km(a, b)
        if d <= 1e-6:
            continue
        if d <= step_km:
            out.append(list(b))
            along.append(along[-1] + d)
            continue
        n = int(math.ceil(d / step_km))
        for k in range(1, n + 1):
            t = k / n
            out.append([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])])
            along.append(along[-1] + d / n)
    return out, along

def interior_inland(coords, end_km=20.0, interior_max_km=3.0, sample_km=5.0):
    """True if the line's interior (not the ~20 km beach-landing ends) crosses inland land."""
    if not _LAND or len(coords) < 2:
        return False
    pts, along = densify(coords, sample_km)
    total = along[-1] or 0
    for p, s in zip(pts, along):
        if s <= end_km or (total - s) <= end_km:
            continue
        if inland_km(p[0], p[1]) > interior_max_km:
            return True
    return False

def _point_at(coords, along_orig, s):
    """Interpolate a point at path-distance s along original vertices."""
    if s <= 0:
        return list(coords[0])
    if s >= along_orig[-1]:
        return list(coords[-1])
    for i in range(len(coords) - 1):
        a, b = along_orig[i], along_orig[i + 1]
        if s <= b or i == len(coords) - 2:
            span = b - a
            t = 0 if span <= 1e-9 else (s - a) / span
            p, q = coords[i], coords[i + 1]
            return [p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])]
    return list(coords[-1])

def mask_marine(coords, end_km=20.0, interior_max_km=3.0, sample_km=5.0, min_keep_km=8.0):
    """Split a linestring into marine runs, keeping original vertices.

    Beach-landing ends may sit on land; interior inland crossings are dropped.
    Land-only leftover stubs (the ends of a rejected overland chord) are discarded.
    """
    if not _LAND or len(coords) < 2:
        return [coords] if len(coords) >= 2 else []
    # Along-path distances of the source vertices.
    along_orig = [0.0]
    for i in range(len(coords) - 1):
        along_orig.append(along_orig[-1] + haversine_km(coords[i], coords[i + 1]))
    total = along_orig[-1] or 0
    pts, along = densify(coords, sample_km)
    flags = []
    for p, s in zip(pts, along):
        ik = inland_km(p[0], p[1])
        near_end = s <= end_km or (total - s) <= end_km
        if ik <= interior_max_km:
            flags.append("water")
        elif near_end:
            flags.append("end_land")
        else:
            flags.append("inland")
    # Marine along-path intervals (inclusive).
    intervals, start = [], None
    for s, flag in zip(along, flags):
        if flag == "inland":
            if start is not None:
                intervals.append((start, prev_s))
                start = None
        else:
            if start is None:
                start = s
        prev_s = s
    if start is not None:
        intervals.append((start, prev_s))
    kept = []
    for s0, s1 in intervals:
        if s1 - s0 < 1e-6:
            continue
        run = [_point_at(coords, along_orig, s0)]
        for i, s in enumerate(along_orig):
            if s0 < s < s1:
                run.append(list(coords[i]))
        end = _point_at(coords, along_orig, s1)
        if end != run[-1]:
            run.append(end)
        # Drop leftover stubs that exist only because of the end-allowance.
        samples, _al = densify(run, sample_km)
        water = sum(1 for q in samples if inland_km(q[0], q[1]) <= interior_max_km)
        if water == 0:
            continue
        if path_km(run) < min_keep_km and water < max(2, len(samples) * 0.4):
            continue
        if len(run) >= 2:
            kept.append(run)
    return kept
def _norm(s):
    s = re.sub(r"\s*seg(?:ment)?\.?\s*[\w.\-]+", " ", s or "", flags=re.I)
    s = re.sub(r"\s*\(([^)]*)\)\s*", r" \1 ", s)
    s = re.sub(r"\s*(cable system|submarine cable system|submarine cable|system)\s*", " ", s, flags=re.I)
    return re.sub(r"[^a-z0-9]+", "", s.lower())

def _base(n):
    n = re.sub(r"\s*seg(?:ment)?\.?\s*[\w.\-]+", "", n or "", flags=re.I).strip()
    return n or (n or "").strip()

def in_poly(lon, lat, poly):
    inside, n, j = False, len(poly), len(poly) - 1
    for i in range(n):
        xi, yi = poly[i]; xj, yj = poly[j]
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside

def corridors_for(coords):
    hit = []
    if not coords:
        return hit
    step = max(1, len(coords) // 40)
    samples = coords[::step] + [coords[-1]]
    seen = set()
    for cid, name, poly in CORRIDORS:
        if cid in seen:
            continue
        if any(in_poly(p[0], p[1], poly) for p in samples):
            # npac / npac2 share a display name
            key = name
            if key not in seen:
                hit.append((cid, name))
                seen.add(cid); seen.add(key)
    return hit

def xyz(pts):
    a = np.radians(np.asarray(pts, float))
    lo, la = a[:, 0], a[:, 1]
    return np.c_[np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)]

def load_cities(path):
    rows = json.load(open(path))
    pts, meta = [], []
    for r in rows:
        try:
            lat, lon, pop = float(r[2]), float(r[3]), int(r[6] or 0)
        except Exception:
            continue
        if pop < 1500:
            continue
        name, cc = (r[0] or r[1] or "").strip(), (r[4] or "").strip().upper()
        if not name or not cc:
            continue
        pts.append((lon, lat)); meta.append((name, cc, pop))
    tree = cKDTree(xyz(pts))
    return tree, meta

def nearest_city(tree, meta, lon, lat, max_km=45):
    d, i = tree.query(xyz([[lon, lat]])[0])
    km = float(d) * 6371.0
    if km > max_km:
        return None
    name, cc, _ = meta[int(i)]
    country = CC.get(cc, cc)
    label = f"{name}, {country}"
    return label, cc, country

def parse_wd(path):
    d = json.load(open(path))
    out = {}
    for row in d.get("results", {}).get("bindings", []):
        def v(k):
            return row[k]["value"] if k in row else None
        label = v("cableLabel") or ""
        if not label or label.startswith("Q"):
            continue
        key = _norm(label)
        rec = out.setdefault(key, {"n": label, "km": None, "yr": None, "ow": [], "op": [], "lp": []})
        length = v("length")
        if length:
            try:
                rec["km"] = int(round(float(length)))
            except Exception:
                pass
        for t in (v("start"), v("inception")):
            if t and not rec["yr"]:
                m = re.match(r"^(\d{4})", t)
                if m:
                    rec["yr"] = int(m.group(1))
        for fld, key2 in (("operatorLabel", "op"), ("ownerLabel", "ow")):
            val = v(fld)
            if val and val not in rec[key2] and not val.startswith("Q"):
                rec[key2].append(val)
        term, coord, country = v("termLabel"), v("tcoord"), v("tcountryLabel")
        if term and coord and "Point(" in coord:
            if re.search(r"(sea|gulf|ocean|strait|channel|basin|ridge|trench|plateau|rise)", term or "", re.I):
                continue
            m = re.search(r"Point\(\s*([-\d.]+)\s+([-\d.]+)", coord)
            if m and term and not term.startswith("Q"):
                lab = f"{term}, {country}" if country and country not in term else term
                if lab not in rec["lp"]:
                    rec["lp"].append(lab)
    return out

def year_of(s):
    m = re.search(r"(19|20)\d{2}", s or "")
    return int(m.group(0)) if m else None

def display_name(n):
    n = (n or "").strip()
    if not n or GENERIC.search(n):
        return ""
    return _base(n) or n

def impact_for(name, regs, corridor, n_alt, n_lp, countries):
    regs = [r for r in regs if r]
    who = " and ".join(regs[:4]) if regs else "the connected landings"
    if corridor:
        corridor_bit = f"the {corridor} corridor"
    else:
        corridor_bit = "parallel submarine systems on this route"
    if n_alt <= 1:
        red = "Few other mapped systems follow this path, so a cut would leave the connected landings with limited immediate fibre backup."
    elif n_alt <= 4:
        red = "Only a handful of other mapped systems share this corridor, so remaining capacity could saturate and latency would rise until the fibre is spliced."
    else:
        red = "Several other mapped systems follow this corridor, so traffic can usually reroute, at the cost of added latency and congestion on the remaining paths."
    if corridor == "Red Sea / Bab el-Mandeb":
        red = "The Red Sea / Bab el-Mandeb corridor carries a large share of Europe–Asia traffic on a small number of parallel systems, so a cut here has outsized rerouting impact across those regions."
    elif corridor == "Strait of Malacca":
        red = "The Strait of Malacca is a concentrated Europe–Asia and intra-Asia corridor; a cut forces traffic onto remaining Singapore and Sumatra approaches and raises latency."
    elif corridor == "Luzon Strait":
        red = "The Luzon Strait is a primary east–west path between the South China Sea and the trans-Pacific systems; a cut would push traffic onto remaining Taiwan and Manila routes."
    elif corridor == "North Atlantic":
        red = "Trans-Atlantic systems have more redundancy than most corridors, but a cut still adds latency as traffic shifts onto remaining North Atlantic or Arctic-adjacent routes."
    elif corridor == "North Pacific / Trans-Pacific":
        red = "Trans-Pacific capacity is concentrated on a few great-circle corridors via Japan, Guam or Hawaii; a cut increases load and latency on the remaining Pacific systems."
    if name and countries and len(set(countries)) <= 2 and n_lp <= 2:
        red = "This route has few landings, so a cut can isolate or severely constrain the connected countries until a repair ship can splice the fibre."
    subj = f"the {name} system" if name else "this mapped submarine route"
    return (
        f"If {subj} is severed, traffic between {who} must reroute onto {corridor_bit}. {red} "
        "Repair typically takes days to weeks."
    )

def feature_line(coords, props):
    return {"type": "Feature", "geometry": {"type": "LineString", "coordinates": coords}, "properties": props}

def feature_point(xy, props):
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": r3(xy)}, "properties": props}

def main(wt_path, land_path, wd_path, cities_path, prev_path, ne_land_path=None):
    global _LAND
    if not ne_land_path:
        ne_land_path = os.environ.get("NE_LAND") or "/workspace/grid_cables_data/ne_10m_land/ne_10m_land.shp"
    if not os.path.isfile(ne_land_path):
        raise SystemExit(f"Natural Earth land shapefile not found: {ne_land_path}")
    print(f"# loading land mask {ne_land_path}", file=sys.stderr)
    _LAND = load_land(ne_land_path)
    print(f"# land polygons={len(_LAND['polys'])}", file=sys.stderr)

    tree, meta = load_cities(cities_path)
    wd = parse_wd(wd_path)
    prev = json.load(open(prev_path))
    lines, points = [], []
    used_ids = set()
    # Track systems already drawn from OSM so NOAA duplicates can be skipped.
    osm_keys = set()
    dropped_inland = 0

    def add_line(coords, props):
        nonlocal dropped_inland
        # Mask first on the faithful source geometry, then lightly simplify,
        # then mask again so a tight RDP step cannot chord across a cape.
        pieces = mask_marine(coords)
        if not pieces and len(coords) >= 2:
            dropped_inland += 1
            return
        for piece in pieces:
            piece = simplify(piece)
            for marine in mask_marine(piece):
                if len(marine) < 2:
                    continue
                if interior_inland(marine):
                    dropped_inland += 1
                    continue
                pr = dict(props)
                fid = pr.get("id") or f"c{len(lines)}"
                if fid in used_ids:
                    fid = f"{fid}-{len(lines)}"
                used_ids.add(fid)
                pr["id"] = fid
                lines.append(feature_line(marine, pr))

    # Watchtower OSM undersea routes
    wt = json.load(open(wt_path))["features"]
    for f in wt:
        p = f.get("properties") or {}
        if (p.get("lifecycle") or "") in ("disused", "abandoned", "construction"):
            continue
        raw = (p.get("name") or "").strip()
        if raw and (RETIRED.search(raw) or POWER.search(raw)):
            continue
        geom = (f.get("geometry") or {}).get("coordinates") or []
        if len(geom) < 2:
            continue
        n = display_name(raw)
        sid = (p.get("sourceId") or "").replace("way/", "w").replace("relation/", "r") or f"osm{len(lines)}"
        op = (p.get("operator") or "").strip()[:80]
        props = {"n": n, "op": op, "s": "osm", "id": sid}
        if n:
            osm_keys.add(_norm(n))
        add_line(geom, props)

    # Previous NOAA + approx + leftover OSM (AAE-1 stub, systems WT missed)
    for f in prev.get("features") or []:
        g = f.get("geometry") or {}
        p = dict(f.get("properties") or {})
        if g.get("type") == "Point":
            points.append(feature_point(g["coordinates"], {"n": (p.get("n") or "Cable landing station")[:80], "op": (p.get("op") or "")[:60], "s": p.get("s") or "osm", "id": p.get("id") or f"p{len(points)}"}))
            continue
        if g.get("type") != "LineString":
            continue
        src = p.get("s") or ""
        n = display_name(p.get("n") or "")
        key = _norm(n) if n else ""
        if src == "approx":
            # t146u: never draw synthetic landing-to-landing chords.
            continue
        if src == "noaa":
            if key and key in osm_keys:
                continue
            p["n"] = n or (p.get("n") or "")
            add_line(g["coordinates"], p)
            continue
        if src == "osm":
            # Keep OSM features the Watchtower extract does not already carry (e.g. AAE-1 HK approach).
            if key and key in osm_keys:
                continue
            p["n"] = n or (p.get("n") or "")
            add_line(g["coordinates"], p)
            if n:
                osm_keys.add(key)

    # Watchtower landing stations
    for f in json.load(open(land_path)).get("features") or []:
        g = f.get("geometry") or {}
        if g.get("type") != "Point":
            continue
        p = f.get("properties") or {}
        points.append(feature_point(g["coordinates"], {"n": (p.get("name") or "Cable landing station")[:80], "op": (p.get("operator") or "")[:60], "s": "osm", "id": (p.get("sourceId") or "").replace("node/", "n").replace("way/", "w") or f"lp{len(points)}"}))

    # Dedupe landing points within ~8 km
    kept_pts = []
    if points:
        xy = [pt["geometry"]["coordinates"] for pt in points]
        tr = cKDTree(xyz(xy))
        drop = set()
        lim = 8.0 / 6371.0
        for i in range(len(points)):
            if i in drop:
                continue
            for j in tr.query_ball_point(xyz([xy[i]])[0], lim):
                if j > i:
                    drop.add(j)
        kept_pts = [pt for i, pt in enumerate(points) if i not in drop]
        for i, pt in enumerate(kept_pts):
            pt["properties"]["id"] = pt["properties"].get("id") or f"p{i}"
    points = kept_pts

    # Per-system aggregates for metadata / impact
    by = defaultdict(list)
    for i, f in enumerate(lines):
        n = f["properties"].get("n") or ""
        by[_norm(n) if n else f"__unnamed_{i}"].append(f)

    alt_by_corridor = defaultdict(int)
    sys_meta = {}
    for key, feats in by.items():
        coords_all = []
        names = []
        ops = []
        srcs = set()
        for f in feats:
            coords_all.append(f["geometry"]["coordinates"])
            if f["properties"].get("n"):
                names.append(f["properties"]["n"])
            if f["properties"].get("op"):
                ops.append(f["properties"]["op"])
            srcs.add(f["properties"].get("s"))
        name = names[0] if names else ""
        km = int(round(sum(path_km(c) for c in coords_all)))
        ck = []
        for c in coords_all:
            ck.extend(corridors_for(c))
        # unique corridors; prefer strategic chokepoints over local seas
        RANK = ["redsea","malacca","luzon","suez","hormuz","taiwan","guam","scs","natl","npac","npac2","satl","waf","eaf","carib","med","tasman","baltic","channel"]
        seen_ck, prim = set(), None
        ranked = sorted(ck, key=lambda x: RANK.index(x[0]) if x[0] in RANK else 99)
        for cid, cname in ranked:
            if cname in seen_ck:
                continue
            seen_ck.add(cname)
            if prim is None:
                prim = (cid, cname)
        if prim:
            alt_by_corridor[prim[1]] += 1 if name else 0
        # landings from endpoints
        ends = []
        for c in coords_all:
            ends.append(c[0]); ends.append(c[-1])
        lps, ccs, countries, regs = [], [], [], []
        for lon, lat in ends:
            hit = nearest_city(tree, meta, lon, lat, max_km=28)
            if hit:
                lab, cc, country = hit
                if lab not in lps:
                    lps.append(lab)
                if cc not in ccs:
                    ccs.append(cc); countries.append(country)
            r = region_of(lon, lat)
            if r and r not in regs:
                regs.append(r)
            mid = None
        # midpoints for region fill
        for c in coords_all:
            mid = c[len(c) // 2]
            r = region_of(mid[0], mid[1])
            if r and r not in regs:
                regs.append(r)
        wdrec = wd.get(_norm(name), {}) if name else {}
        WATER = re.compile(r"\b(sea|gulf|ocean|strait|channel|basin|ridge|trench|plateau|rise)\b", re.I)
        if wdrec.get("lp"):
            for lab in wdrec["lp"]:
                if lab not in lps and not WATER.search(lab):
                    lps.append(lab)
        lps = [lab for lab in lps if not WATER.search(lab)]
        if wdrec.get("km"):
            # Prefer stated length when our stitched length is a clearly short fragment
            if km < 0.4 * wdrec["km"] or km == 0:
                km = wdrec["km"]
        owners = []
        for src in (wdrec.get("ow") or []) + (wdrec.get("op") or []) + ops:
            if src and src not in owners:
                owners.append(src)
        yr = wdrec.get("yr")
        sys_meta[key] = dict(name=name, km=km or None, yr=yr, owners=owners[:8], lp=lps[:12],
                             regs=regs[:6], ck=prim[1] if prim else None, ckid=prim[0] if prim else None,
                             cc=ccs, nseg=len(feats))

    # Second pass: attach compact props + impact (need corridor counts)
    for key, feats in by.items():
        md = sys_meta[key]
        n_alt = alt_by_corridor.get(md["ck"] or "", 0)
        im = impact_for(md["name"], md["regs"], md["ck"], n_alt, len(md["lp"]), md["cc"])
        for f in feats:
            p = f["properties"]
            if md["km"]:
                p["km"] = md["km"]
            if md["yr"]:
                p["yr"] = md["yr"]
            if md["owners"] and not p.get("op"):
                p["op"] = md["owners"][0][:80]
            if md["owners"]:
                p["ow"] = "; ".join(md["owners"][:6])[:200]
            if md["lp"]:
                p["lp"] = md["lp"]
            if md["regs"]:
                p["rg"] = md["regs"]
            if md["ck"]:
                p["ck"] = md["ck"]
                p["ckid"] = md["ckid"]
            p["im"] = im

    # names list: every drawn name plus de-segmented bases and common aliases (test: names > unique drawn)
    drawn = sorted({f["properties"]["n"] for f in lines if f["properties"].get("n")})
    names = set(drawn)
    for n in list(drawn):
        b = _base(n)
        if b:
            names.add(b)
        m = re.search(r"sea[\s\-]*me[\s\-]*we[\s\-]*(\d+)", n, re.I) or re.search(r"\bsmw[\s\-]*(\d+)", n, re.I)
        if m:
            names.add("SMW" + m.group(1))
            names.add("SEA-ME-WE " + m.group(1))
            names.add("SEA-ME-WE" + m.group(1))
        if re.search(r"aae[\s\-]*1", n, re.I):
            names.add("AAE-1"); names.add("Asia-Africa-Europe 1")
        if re.search(r"2africa", n, re.I):
            names.add("2Africa")
        if re.search(r"peace", n, re.I):
            names.add("PEACE Cable")
    names = sorted(names, key=lambda x: (x.lower(), x))

    named_systems = len({_norm(n) for n in drawn})
    bad = sum(1 for f in lines if interior_inland(f["geometry"]["coordinates"]))
    if bad:
        raise SystemExit(f"land-mask audit failed: {bad} segments still cross inland land")

    credit = (
        "Routes and landing stations © OpenStreetMap contributors (ODbL); "
        "U.S. cable areas: NOAA Office for Coastal Management; "
        "ready-for-service years, stated lengths and owners are matched from Wikidata (CC0) when a label aligns. "
        "Only mapped marine and undersea geometries are drawn; segments that cross inland land are rejected."
    )
    note = (
        f"{named_systems} named systems and {len(lines)} curved route segments from mapped OpenStreetMap and NOAA "
        "marine charts. Routes follow mapped undersea geometry only, not straight landing-to-landing chords. "
        "Status is inferred from public fault reports. Operators publish no live feed. "
        "Cut-impact notes describe likely rerouting and latency effects; they are not official operator assessments."
    )
    out = {
        "type": "FeatureCollection",
        "credit": credit,
        "note": note,
        "names": names,
        "systems": named_systems,
        "segments": len(lines),
        "features": lines + points,
    }
    json.dump(out, sys.stdout, separators=(",", ":"), ensure_ascii=False)
    print(
        f"\n# systems={named_systems} segments={len(lines)} landings={len(points)} names={len(names)} "
        f"dropped_inland={dropped_inland} audit_fail={bad}",
        file=sys.stderr,
    )

if __name__ == "__main__":
    if len(sys.argv) < 6:
        sys.exit("usage: build_grid_cables.py wt_undersea.geojson wt_landings.geojson wd_cables_terms.json cities.json prev_cables.json [ne_10m_land.shp]")
    main(*sys.argv[1:7])
