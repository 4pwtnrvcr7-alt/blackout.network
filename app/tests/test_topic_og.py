"""Approved topic-catalog OG cards for /wire stories (Matt, Dec 2 2026 t360u-t363u).

Every one of the 20 Wire types maps to a catalog image served as HTTP 200
image/jpeg 1200x630 (1.91:1, full-bleed, no margins) under 500 KB. /wire/<id> HTML emits summary_large_image and
the matching topic URL in og:image, twitter:image and JSON-LD image. No sharing
page or template in app/ uses share-logo-1200.png or the b logo for OG/Twitter tags.

Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_topic_og -v
"""
from __future__ import annotations

import io, os, re, unittest
from pathlib import Path

from PIL import Image

import topic_og
import og
import og_images
import site_page

APP = Path(__file__).resolve().parents[1]
MAX = topic_og.MAX_BYTES
TOPICS = topic_og.TOPICS
ALIASES = {
    "earthquake": "quake", "earthquakes": "quake", "ufo": "uap", "ufo/uap": "uap",
    "finance": "markets", "financial": "markets", "war/conflict": "conflict",
    "war & conflict": "conflict", "political": "politics", "obituaries": "deaths",
    "infrastructure": "infra", "religion": "faith", "space weather": "space",
}


def _jpeg(body):
    im = Image.open(io.BytesIO(body))
    self_fmt = im.format
    size = im.size
    return self_fmt, size, im.mode


class CatalogAndEndpoint(unittest.TestCase):
    def test_catalog_is_complete(self):
        self.assertTrue(topic_og.catalog_ready())
        for k in TOPICS:
            n = topic_og.variant_count(k)
            want = 5 if k == "quake" else 10
            self.assertEqual(n, want, k)

    def test_all_20_topics_serve_1200x630_jpeg_under_500kb(self):
        for k in TOPICS:
            with self.subTest(topic=k):
                n = topic_og.variant_count(k)
                # first and last variant, plus a mid one, to keep the suite reasonably fast
                for i in sorted({1, (n + 1) // 2, n}):
                    code, body, ct = topic_og.handle_get(f"/og/topic/{k}/{i:02d}.jpg")
                    self.assertEqual(code, 200, (k, i, ct))
                    self.assertEqual(ct, "image/jpeg")
                    self.assertTrue(body[:2] == b"\xff\xd8", (k, i))
                    self.assertLessEqual(len(body), MAX, (k, i, len(body)))
                    fmt, size, mode = _jpeg(body)
                    self.assertEqual(fmt, "JPEG")
                    self.assertEqual(size, (1200, 630))
                    self.assertEqual(mode, "RGB")

    def test_topic_cards_are_full_bleed_rect(self):
        """Matt t381u: X center-crops a square to 1.91:1 and sliced the headline, so story
        cards are a true full-bleed 1200x630 (no bars, no margins) cut top-aware."""
        self.assertEqual(topic_og.WIDTH, 1200)
        self.assertEqual(topic_og.HEIGHT, 630)
        self.assertEqual(topic_og.VERSION, "20261202-rect2")
        code, body, ct = topic_og.handle_get("/og/topic/scandal/01.jpg")
        self.assertEqual(code, 200)
        self.assertEqual(ct, "image/jpeg")
        self.assertLessEqual(len(body), MAX)
        im = Image.open(io.BytesIO(body))
        self.assertEqual(im.format, "JPEG")
        self.assertEqual(im.size, (1200, 630))
        self.assertEqual(im.mode, "RGB")
        url = topic_og.image_url("crime", 1)
        self.assertIn("v=20261202-rect2", url)
        out = Path("/tmp/live_qa_og_map/topic_scandal_01_rect.jpg")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(body)
        html = og.tags(title="Crime reported", desc="d",
                       url="https://blackout.network/wire/h-efce6c7b70e539",
                       story_id="h-efce6c7b70e539", category="crime", og_type="article")
        self.assertIn('property="og:image:width" content="1200"', html)
        self.assertIn('property="og:image:height" content="630"', html)
        self.assertIn("/og/topic/crime/", html)
        self.assertRegex(html, r"v=(20261202-rect2|2026\d{4}-sub\d+)")   # crime now rides the subcategory art (topic_sub)
        meta = topic_og.jpeg_meta(url, "alt")
        self.assertIn('property="og:image:height" content="630"', meta)
        page = og.tags(title="The Wire | BLACKOUT.NETWORK", desc="Live.",
                       url="https://blackout.network/wire", key="wire")
        self.assertIn('property="og:image:height" content="630"', page)
        self.assertIn("/static/og/wire-02.jpg", page)

    def test_rect_crop_keeps_headline_clear_of_top_and_bottom_strip(self):
        """Top-aware crop: the dot and two-line headline of every template card sit inside the
        window with 30+ px above and the X ~65 px bottom strip clear, so no letter clips."""
        import numpy as np
        top = topic_og.CROP_TOP
        self.assertGreaterEqual(148 - top, 30)          # dot top (~y=148 of the 1200 square)
        self.assertLessEqual(148 - top, 60)
        # headline of the audited template spans ~y=245..391 of the square
        self.assertLessEqual(391 - top, topic_og.HEIGHT - topic_og.X_TITLE_STRIP - 100)
        for k, i in (("scandal", 1), ("crime", 8), ("quake", 1), ("uap", 1), ("other", 1)):
            code, body, ct = topic_og.handle_get(f"/og/topic/{k}/{i:02d}.jpg")
            im = Image.open(io.BytesIO(body))
            self.assertEqual(im.size, (1200, 630), (k, i))
            g = np.asarray(im.convert("L")).astype(int)
            ys, xs = np.where(g[0:300, 90:760] > 200)
            if len(ys):
                self.assertGreaterEqual(int(ys.min()), 40, (k, i))   # headline not hugging/clipped by the top
                self.assertLessEqual(int(ys.max()), 630 - topic_og.X_TITLE_STRIP - 100, (k, i))

    def test_every_variant_of_each_topic_is_200(self):

        # Full sweep: 18*10 + 5 + 10 = 195 cards. Cached after the first decode.
        failures = []
        for k in TOPICS:
            for i in range(1, topic_og.variant_count(k) + 1):
                code, body, ct = topic_og.handle_get(f"/og/topic/{k}/{i:02d}.jpg")
                if code != 200 or ct != "image/jpeg" or not body or len(body) > MAX or body[:2] != b"\xff\xd8":
                    failures.append((k, i, code, ct, len(body or b"")))
                    continue
                im = Image.open(io.BytesIO(body))
                if im.size != (1200, 630) or im.format != "JPEG":
                    failures.append((k, i, im.size, im.format))
        self.assertEqual(failures, [])

    def test_unknown_topic_or_variant_is_404(self):
        for path in ("/og/topic/nope/01.jpg", "/og/topic/crime/00.jpg",
                     "/og/topic/crime/11.jpg", "/og/topic/../crime/01.jpg",
                     "/og/topic/crime/01.png", "/og/topic/CRIME/01.jpg"):
            # CRIME lowercases and should actually 200 — skip if so
            if path.endswith("CRIME/01.jpg"):
                code, body, ct = topic_og.handle_get(path)
                self.assertEqual(code, 200, path)
                continue
            code, body, ct = topic_og.handle_get(path)
            self.assertEqual(code, 404, path)

    def test_cache_returns_same_bytes(self):
        a = topic_og.handle_get("/og/topic/crime/01.jpg")[1]
        b = topic_og.handle_get("/og/topic/crime/01.jpg")[1]
        self.assertEqual(a, b)
        self.assertGreater(len(a), 8000)


class Mapping(unittest.TestCase):
    def test_direct_keys(self):
        for k in TOPICS:
            self.assertEqual(topic_og.resolve_topic(k), k)

    def test_aliases(self):
        for raw, want in ALIASES.items():
            self.assertEqual(topic_og.resolve_topic(raw), want, raw)

    def test_title_corrects_quake_mislabeled_as_conflict(self):
        k = topic_og.resolve_topic("war/conflict", "USGS: M 6.4 earthquake near Tokyo")
        self.assertEqual(k, "quake")

    def test_unknown_falls_back_to_other_topic(self):
        """Stories with no recognizable type use /og/topic/other/, never a page card."""
        url = topic_og.story_image_url("abc", category="not-a-real-category-zzzz", title="")
        self.assertRegex(url, r"^https://blackout\.network/og/topic/other/\d{2}\.jpg")
        self.assertNotIn("/static/og/", url)
        self.assertNotIn("wire-02", url)
        self.assertNotIn("share-logo", url)
        self.assertEqual(topic_og.fallback_url("wire").startswith("https://blackout.network/og/topic/other/"), True)

    def test_story_url_is_stable_and_varies_across_ids(self):
        a = topic_og.story_image_url("e2ca47e325c5b8e1", category="crime")
        b = topic_og.story_image_url("e2ca47e325c5b8e1", category="crime")
        self.assertEqual(a, b)
        self.assertGreater(len({topic_og.story_image_url(f"{i:016x}", category="crime") for i in range(40)}), 1)
        self.assertRegex(a, r"https://blackout\.network/og/topic/crime/(?:[a-z0-9]+/)?\d{2}\.jpg\?v=")
        self.assertNotIn("share-logo", a)


class StoryHtml(unittest.TestCase):
    def test_og_tags_use_topic_catalog(self):
        cid = "e2ca47e325c5b8e1"
        html = og.tags(title="Downtown shooting reported", desc="d",
                       url="https://blackout.network/wire/" + cid,
                       story_id=cid, category="crime", rank=7, og_type="article")
        want = topic_og.story_image_url(cid, category="crime", title="Downtown shooting reported")
        self.assertIn(f'property="og:image" content="{want}"', html)
        self.assertIn(f'property="og:image:secure_url" content="{want}"', html)
        self.assertIn('property="og:image:type" content="image/jpeg"', html)
        self.assertIn('property="og:image:width" content="1200"', html)
        self.assertIn('property="og:image:height" content="630"', html)
        self.assertIn('name="twitter:card" content="summary_large_image"', html)
        self.assertIn(f'name="twitter:image" content="{want}"', html)
        self.assertNotIn("share-logo", html)
        self.assertNotIn("/og/home.png", html)
        self.assertNotIn("/og/wire/", html)
        self.assertIn("/og/topic/crime/", html)

    def test_each_topic_emits_its_catalog_url(self):
        cid = "0123456789abcdef"
        for k in TOPICS:
            html = og.tags(title="A headline", desc="d",
                           url="https://blackout.network/wire/" + cid,
                           story_id=cid, category=k, og_type="article")
            self.assertIn(f"/og/topic/{k}/", html, k)
            self.assertIn("summary_large_image", html, k)
            self.assertNotIn("share-logo", html, k)

    def test_site_page_wire_uses_topic_not_logo(self):
        cid = "e2ca47e325c5b8e1"
        html = site_page.page("Downtown shooting reported", "d", "<p>x</p>",
                              f"/wire/{cid}", category="crime").decode()
        want = topic_og.story_image_url(cid, category="crime", title="Downtown shooting reported")
        self.assertIn(f'property="og:image" content="{want}"', html)
        self.assertIn(f'name="twitter:image" content="{want}"', html)
        self.assertIn('name="twitter:card" content="summary_large_image"', html)
        self.assertNotIn("share-logo", html)
        self.assertNotIn("/og/wire/", html)

    def test_story_jsonld_uses_topic_url(self):
        # Build just the JSON-LD helper path via _topic_og_url
        import story
        url = story._topic_og_url("e2ca47e325c5b8e1", "uap", "Lights over the desert")
        self.assertIn("/og/topic/uap/", url)
        self.assertTrue(url.startswith("https://blackout.network/"))
        self.assertNotIn("share-logo", url)
        self.assertNotIn("/og/home.png", url)

    def test_non_story_pages_use_core_or_default_card(self):
        h = og.tags(title="The Wire | BLACKOUT.NETWORK", desc="Live.",
                    url="https://blackout.network/wire", key="wire")
        self.assertIn(og_images.card_url("wire"), h)
        self.assertIn("summary_large_image", h)
        self.assertNotIn("share-logo", h)
        h2 = og.tags(title="Credits", desc="d", url="https://blackout.network/credits", key="credits")
        self.assertIn(og_images.card_url("default"), h2)
        self.assertNotIn("share-logo", h2)



    def test_h_prefix_permalinks_use_topic_catalog(self):
        """Live Wire permalinks are /wire/h-<hex> (story.PATH_RE). site_page must
        pass that id into og.tags so share tags are the topic catalog, not wire-02."""
        cid = "h-b4bb63f073cfaf"
        want = topic_og.story_image_url(cid, category="crime", title="Downtown shooting reported")
        self.assertIn("/og/topic/crime/", want)
        html = site_page.page("Downtown shooting reported", "d", "<p>x</p>",
                              f"/wire/{cid}", category="crime").decode()
        self.assertIn(f'property="og:image" content="{want}"', html)
        self.assertIn(f'name="twitter:image" content="{want}"', html)
        self.assertIn('name="twitter:card" content="summary_large_image"', html)
        self.assertNotIn("share-logo-1200", html)
        self.assertNotIn("wire-02", html)
        self.assertNotIn("/static/og/", html)
        # 16-char hex ids must keep working too
        cid16 = "e2ca47e325c5b8e1"
        want16 = topic_og.story_image_url(cid16, category="politics", title="Senate votes")
        html16 = site_page.page("Senate votes", "d", "<p>x</p>",
                                f"/wire/{cid16}", category="politics").decode()
        self.assertIn(f'property="og:image" content="{want16}"', html16)
        self.assertNotIn("wire-02", html16)
        self.assertNotIn("/static/og/", html16)

    def test_story_pages_never_emit_page_cards(self):
        """Stories always get /og/topic/<type>/<nn>.jpg in og:image, twitter:image,
        and JSON-LD image. They never emit wire-02 or any /static/og/ page card.
        Covers live h-* cloud-hub ids, 16-hex DB ids, and unknown types."""
        import json, re
        import story as story_mod
        cases = [
            ("h-efce6c7abcdef1", "crime", "He won the lottery in Massachusetts"),
            ("h-b4bb63f073cfaf", "politics", "UK imposes sanctions"),
            ("e2ca47e325c5b8e1", "weather", "Blizzard warning issued"),
            ("h-0123456789abcd", "not-a-real-type-zzzz", "A generic unmapped headline"),
        ]
        for cid, cat, title in cases:
            want = topic_og.story_image_url(cid, category=cat, title=title)
            self.assertRegex(want, r"^https://blackout\.network/og/topic/[a-z]+/(?:[a-z0-9]+/)?\d{2}\.jpg", want)
            self.assertNotIn("/static/og/", want)
            self.assertNotIn("wire-02", want)
            if cat == "crime":
                self.assertIn("/og/topic/crime/", want)
            if cat == "not-a-real-type-zzzz":
                self.assertIn("/og/topic/other/", want)
            ld = {"@context": "https://schema.org", "@type": "NewsArticle",
                  "headline": title, "image": [want]}
            html = site_page.page(title, "d", "<p>x</p>", f"/wire/{cid}",
                                  category=cat, jsonld=ld).decode()
            self.assertIn(f'property="og:image" content="{want}"', html, cid)
            self.assertIn(f'name="twitter:image" content="{want}"', html, cid)
            self.assertIn('name="twitter:card" content="summary_large_image"', html, cid)
            # JSON-LD NewsArticle.image matches the topic URL
            raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.I | re.S)
            self.assertIsNotNone(raw, cid)
            data = json.loads(raw.group(1))
            nodes = data.get("@graph") if isinstance(data, dict) and "@graph" in data else [data]
            images = []
            for n in nodes:
                if isinstance(n, dict) and (n.get("@type") == "NewsArticle" or "image" in n):
                    im = n.get("image")
                    images.append(im[0] if isinstance(im, list) else im)
            self.assertIn(want, images, cid)
            self.assertNotIn("wire-02", html)
            self.assertNotIn("/static/og/", html)
            self.assertNotIn("share-logo", html)
            # helper used by story.py JSON-LD stays on the topic catalog too
            self.assertEqual(story_mod._topic_og_url(cid, cat, title), want)

class NoBLogoInSharingPages(unittest.TestCase):
    """Zero og:image / twitter:image / JSON-LD image references to the b logo in app/."""

    SKIP_DIRS = {"tests", "__pycache__", "static", "eq_x_assets", "ufo_x_assets", "wire_x_assets"}
    SKIP_FILES = {
        "install_white_b_icons.py",  # generates favicon / historic logos, not share tags
    }
    # Mentions in comments / legacy constants are ok; tag attribute assignments are not.
    TAG_RE = re.compile(
        r'(?:og:image|twitter:image|["\']image["\']\s*:)\s*[^\\n]{0,200}share-logo-1200',
        re.I,
    )

    def test_no_share_logo_in_sharing_tags(self):
        hits = []
        for dirpath, dirnames, filenames in os.walk(APP):
            dirnames[:] = [d for d in dirnames if d not in self.SKIP_DIRS and not d.startswith(".")]
            for name in filenames:
                if name in self.SKIP_FILES:
                    continue
                if not name.endswith((".py", ".html", ".js", ".css")):
                    continue
                path = Path(dirpath) / name
                rel = path.relative_to(APP)
                # skip this test file and modules that only mention the ban
                if str(rel).startswith("tests/"):
                    continue
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    continue
                # Ignore comment-only / constant definitions of the historic URL
                # by requiring an og/twitter/json-ld tag nearby.
                for i, line in enumerate(text.splitlines(), 1):
                    if "share-logo-1200" not in line:
                        continue
                    # Legacy URL constants kept for the favicon/logo generator tests
                    if rel.name == "og.py" and ("STORY_SHARE" in line or "share-logo-1200-yellow" in line
                                                or "share-logo-1200-orange" in line or "share-logo-1200-red" in line
                                                or "STORY_SHARE_IMAGE" in line or "never share-logo" in line
                                                or "never the lowercase" in line or "share-logo-1200.png" in line and "never" in line):
                        continue
                    if "never" in line.lower() and "share-logo" in line:
                        continue
                    if "is_banned_share_url" in text and ("share-logo-1200" in line) and rel.name == "topic_og.py":
                        continue
                    # An actual tag
                    if self.TAG_RE.search(line) or ('content="' in line and "share-logo-1200" in line) \
                            or ("content='" in line and "share-logo-1200" in line):
                        hits.append(f"{rel}:{i}:{line.strip()[:180]}")
        self.assertEqual(hits, [])

    def test_addons_registers_topic_route_ahead_of_og(self):
        import addons
        self.assertEqual(addons.ROUTES.get("/og/topic"), "topic_og")
        keys = list(addons.ROUTES)
        self.assertLess(keys.index("/og/topic"), keys.index("/og"))


if __name__ == "__main__":
    unittest.main()
