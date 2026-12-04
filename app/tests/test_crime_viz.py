"""Dec 3 2026 (Matt t468u): /crime draws its charts natively (inline SVG from crime_static/charts.js); the server emits one JSON block of real
figures, a slot per module that has data, no chart boxes, full-pill buttons, and keeps the /crime?place= contract."""
import os, sys, json, re, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import crime

def _bundle_only():
    old = (crime.DB, dict(crime._FALLBACK)); crime.DB = "/nonexistent/crime.db"; crime._FALLBACK["path"] = None; crime._FALLBACK["failed_at"] = 0.0; crime._C.clear()
    return old
def _undo(old): crime.DB = old[0]; crime._FALLBACK.update(old[1]); crime._C.clear()
def _viz(html):
    return [json.loads(m) for m in re.findall(r'<script type="application/json" class="cv-json">(.*?)</script>', html, re.S)]

class CrimeVizTest(unittest.TestCase):
    def setUp(self):
        self.old = _bundle_only(); self.addCleanup(_undo, self.old)
        if not crime._rates_fallback(): self.skipTest("no bundled rates")

    def test_zip_page_has_every_us_module_from_real_figures(self):
        d = crime.lookup("32771"); self.assertTrue(d["ok"]); v = _viz(d["html"])[0]
        self.assertEqual([l["id"] for l in v["trend"]["lines"]], ["place", "state", "us"])
        main = v["trend"]["lines"][0]["pts"]; self.assertGreaterEqual(len(main), 3)
        # figures come straight from crime.db: Seminole 2025 = 953 violent / 452,299 covered residents
        self.assertAlmostEqual(main[-1][1], 953 / 452299 * 1e5, delta=0.06)
        names = [r["name"] for r in v["compare"]["rows"]]; self.assertEqual(names[-1], "United States"); self.assertTrue(v["compare"]["rows"][0]["hi"])
        o = v["offense"]; self.assertEqual(o["name"], "Florida"); self.assertGreaterEqual(len(o["items"]), 6)
        self.assertTrue(all(i["count"] and i["rate"] for i in o["items"]))
        for slot in ("trend", "compare", "offense"): self.assertIn(f'data-v="{slot}"', d["html"])
        self.assertNotIn("<!--cr-news-->", d["html"])

    def test_change_is_withheld_when_coverage_changed(self):
        fl = crime.state("FL"); rows = {y["year"]: y for y in fl["full"]}
        self.assertLess(rows[2021]["cov"], 0.6)                       # the NIBRS transition year
        self.assertIsNone(crime._delta([rows[2021], rows[2022]]))     # never a change figure across a coverage gap
        self.assertIsNotNone(crime._delta([rows[2023], rows[2024]]))

    def test_modules_without_data_are_not_emitted(self):
        d = crime.lookup("Canada"); h = d["html"]; v = _viz(h)[0]
        self.assertIn("country", v); self.assertNotIn('data-v="offense"', h); self.assertNotIn('data-v="daily"', h); self.assertNotIn("cr-heat", h)
        page = crime.render_page("32771").decode()
        self.assertNotIn("cr-cities", page); self.assertNotIn("0</b> cities", page)   # no live feeds on the public node: no empty cities section

    def test_no_boxed_charts_and_pill_buttons(self):
        css = open(os.path.join(os.path.dirname(crime.__file__), "crime_static", "charts.css")).read()
        for pat in (r"\.cv-svg\{[^}]*border:", r"\.cv-dsvg\{[^}]*border:", r"\.cv-bars\{[^}]*border:", r"\.cv-viz\{[^}]*(border|background)"): self.assertIsNone(re.search(pat, css), pat)
        self.assertIn("border-radius:9999px", css)
        body = crime.lookup("32771")["html"]
        self.assertFalse("<iframe" in body or "<canvas" in body or "<embed" in body)   # charts are inline SVG drawn by charts.js

    def test_keep_going_zone_links_and_place_contract(self):
        page = crime.render_page("32771").decode()
        for href in ('href="/map"', 'href="/wire"', 'data-focus="cr-q"', "/newsletter?utm_source=crime"): self.assertIn(href, page)
        self.assertIn("charts.js", page); self.assertIn("charts.css", page)
        self.assertEqual(crime.handle_get("/crime", {"place": ["32771"]})[0], 200)
        self.assertIn("In Seminole County, FL", page)

    def test_warm_once_never_raises_and_primes_caches(self):
        crime.warm_once(); self.assertTrue(crime._FALLBACK["path"] or os.path.exists(crime.DB))

if __name__ == "__main__": unittest.main()
