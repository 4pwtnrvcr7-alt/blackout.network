"""CD-111 (Matt, Dec 5 2026): off-topic stories and false category tags never reach /wire, the map or X.
Live examples from the Dec 5 2026 audit of the regular wire path.
Run: cd app && NEWSLETTER_NO_WORKER=1 python3 -m unittest tests.test_wire_strict -v
"""
import json, os, sqlite3, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_strict as W

# (headline, stored key, source) seen live on /wire or the map from the regular wire feed
OFF_TOPIC = [
    ("More than 150 garden gnomes stolen from Derbyshire roundabout and dumped in bins, leaving residents baffled", "crime", "Times of India"),
    ("Rugby club plans £1.5m rebuild after fire", "hazard", "BBC News"),
    ("Cyber smart, ethically strong", "cyber", "Times of India"),
    ("MACT orders scooter owner to pay nearly Rs 1 crore after fake insurance policy voids insurer liability", "weather", "Times of India"),
    ("'Slopaganda' is Oxford's word of the year, reflecting concern about flood of AI-generated content", "weather", "WATE"),
    ("Producers exploit veteran actors, says guild chief", "cyber", "Punch Nigeria"),
    ("Lidl lures middle class shoppers as supermarket price war erupts", "quake", "Daily Mail"),
    ("Dear Abby: My husband refuses to talk about his family", "other", "NJ.com"),
    ("Pope Francis' private diary revealed", "faith", "Daily Mail"),
    ("The protein-boosting breakfast hack that experts say will transform your day", "cyber", "The Age"),
    ("Patriots activate receiver Romeo Doubs from injured reserve as playoff push continues", "crime", "Winnipeg Free Press"),
    ("Bryant retains lead in Sun City despite 1-shot penalty during round 3, DeChambeau 5 shots back", "crime", "Winnipeg Free Press"),
    ("A second-half explosion boosts Abington to D-VI Super Bowl title", "wreck", "MassLive"),
    ("Albuquerque Fire Rescue saves orange tabby stuck in storm drain", "hazard", "KRQE"),
    ("Wildfire deployment revenue to help fund design of future Strathmore fire hall", "weather", "Hamilton Spectator"),
    ("Woke NY mayor sings Antifa's Communist anthem", "conflict", "Daily Mail"),
    ("India's drone makers race to build a home-grown attack fleet", "conflict", "South China Morning Post"),
    ("IRGC unveils upgraded Paveh cruise missile with swarm-attack capability", "conflict", "Tehran Times"),
    ("Columbia family hosts fish fry to help cover funeral expenses for teen killed in a fatal collision", "wreck", "WIS"),
    ("A woman pays for man's groceries at Kroger, he then gets arrested", "crime", "FOX 2 Detroit"),
    ("North Carolina homeowner spent $12,000 on dirt to fight flooding, then faced a $3,047.50 fine", "weather", "Times of India"),
    ("HT morning brief Dec 5: 13 states to ratify expansion bill cleared by parliament", "wreck", "Hindustan Times"),
    ("Trump's border wall puts access to a Texas Rangers massacre site in doubt", "politics", "Axios"),
    ("Albuquerque Fire Rescue saves orange tabby stuck in storm drain", "weather", "KRQE"),
    ("Red Cross, emergency agencies hold flood drill to boost Lagos readiness", "weather", "Punch Nigeria"),
    ("Heavy rain, thunderstorms expected overnight", "weather", "FOX 2"),
    ("Rubio is right to back Poland on Russian missiles", "conflict", "Washington Post"),
]

REAL = [
    ("Two killed in head-on crash near Zimmerman, Minn.", "wreck"),
    ("Man arrested for shooting, killing man near Portland Cinco De Mayo festival", "crime"),
    ("Woman stabbed to death in home on Central Coast of NSW", "crime"),
    ("Fire breaks out at factory in Abu Dhabi", "hazard"),
    ("Second child passes away after apartment fire in Orlando", "hazard"),
    ("JFD responds to house fire on Main Street, two residents hospitalized", "hazard"),
    ("Tornado Watch for eastern South Plains until 8 p.m.; strong winds and colder temperatures Sunday", "weather"),
    ("Wildfire Near Bogotá Sends Smoke Over City", "weather"),
    ("Flooding keeps parts of State Road 50, State Road 46 closed in Central Florida", "weather"),
    ("Ukraine downs 25 Russian cruise missiles and 92 drones in overnight barrage", "conflict"),
    ("Israeli army gunfire injures five Palestinians, including children in central Gaza", "conflict"),
    ("Eight civilians killed in Pakistan mine attack, including three foreigners", "conflict"),
    ("Russians attack Zakarpattia Oblast with drones", "conflict"),
    ("Ransomware attack knocks hospital network offline in Ohio", "cyber"),
    ("Hackers breach telecom provider, leak data of 2 million customers", "cyber"),
    ("Wisconsin reports nearly 300 additional measles cases", "disease"),
    ("Indiana reports state's first measles-related death amid ongoing outbreak", "disease"),
    ("Protesters clash with police in Belgrade, tear gas fired", "unrest"),
    ("Gunman kills 3 at mall in Texas", "crime"),
    ("73-year-old man charged in 1992 homicide", "crime"),
    ("Three bodies discovered around San Diego in just 24 hours as police probe mysterious deaths", "crime"),
    ("Veldfire deaths double despite decline in fires, EMA warns", "hazard"),
    ("Gas leak in Leesburg prompts evacuations near Sycolin Road", "wreck"),
    ("Four rescued after boat capsizes on Lake Michigan near Holland", "wreck"),
    ("Alligator found under truck in downtown Sanford amid Lake Monroe flooding", "weather"),
    ("Alligator sneaks under truck to escape Florida flooding", "weather"),
    ("Video shows horse rescued after falling into septic tank pit during Southern California storm", "weather"),
    ("Flagler County deputies rescue dog trapped in flooded woods", "hazard"),
    ("Surprise animal sanctuary seeks help after worst flooding in nearly 10 years", "weather"),
    ("When it rains and floods: Perak shelters 338 evacuees at relief centres, Selangor 129 and Terengganu 55", "weather"),
    ("Settlers invaded a Palestinian family's home. Then they casually opened fire", "conflict"),
    ("Florida dog sitter mauled to death by dogs she was looking after on Thanksgiving", "hazard"),
    ("Father of accused among 32 dead in Odisha hooch tragedy", "hazard"),
    ("Girl who died crossing Channel was 11 and Turkish", "hazard"),
    ("Inmate found dead in a bathroom at Santa Martha Acatitla prison: 7 cases in 2026", "crime"),
    ("Uncle in wheelchair accused of shooting self and niece over dog", "crime"),
    ("Polish boxer dies after collapsing during fight", "deaths"),
    ("\u2018I am not Jadon Demal Neston:\u2019 Murder defendant Jadon Demal Neston removed from court", "crime"),
    ("Marlyne Barrett, 'Chicago Med' actress, dies at 48", "deaths"),
    ("Tsunami Information Statement Number 1: 25 miles SW of Haines, Alaska", "quake"),
    ("Back-burning planned for Tasmanian bushfire ahead of severe winds", "weather"),
    ("Dow falls 600 points as bank stocks sell off on rate fears", "markets"),
    ("Former Allahabad High Court judge hammered to death in Lucknow home, son arrested", "crime"),
]

RETAG = [
    ("Teenage thug locked up after boy, 14, seriously injured in 'vicious' Rochdale attack", "conflict", "crime"),
    ("Three killed as SUV crushed between two container trucks on Pune-Nashik highway", "conflict", "wreck"),
    ("Attack with explosive device left ONE dead in a bar in Mazatlán, Sinaloa", "wreck", "crime"),
]


class OffTopic(unittest.TestCase):
    def test_station_self_promotion_is_vetoed_and_real_incidents_stay(self):
        leaks = [
            "FOX 10 Phoenix publishes FOX 10 Talks, Payson, AZ, USA",
            "ABC 7 Chicago launches ABC 7 Podcast",
            "NBC 4 presents NBC 4 Special",
            "WESH 2 publishes WESH 2 Talks",
            "CNN launches CNN Tonight podcast",
        ]
        for h in leaks:
            ok, _k, why = W.verdict(h, "", "crime", 4, ["FOX 10 Phoenix"], ["www.fox10phoenix.com"])
            self.assertFalse(ok, h)
            self.assertIn("self-promotion", why or "")
        stays = [
            ("FOX 10 Phoenix publishes report that a well-known Payson elk was illegally killed", "crime"),
            ("CBS New York presents new video of the subway stabbing that left 2 wounded", "crime"),
            ("ABC 7 launches coverage as 3 are shot in Englewood", "crime"),
            ("Two killed in head-on crash near Zimmerman, Minn. as car crosses median", "wreck"),
            ("12-year-old DeLand boy dies after accidental shooting at Deltona home, deputies say", "crime"),
        ]
        for h, k in stays:
            ok, nk, why = W.verdict(h, "", k, 4, ["Some Outlet"], ["example.com"])
            self.assertTrue(ok, (h, why))

    def test_off_topic_never_publishes(self):
        for t, k, src in OFF_TOPIC:
            ok, nk, why = W.verdict(t, "", k, 3, [src], ["example.com"])
            self.assertFalse(ok, (t, nk, why))
            self.assertTrue(why)

    def test_real_threats_stay(self):
        for t, k in REAL:
            ok, nk, why = W.verdict(t, "", k, 3, ["Some Outlet"], ["example.com"])
            self.assertTrue(ok, (t, k, why))
            self.assertEqual(nk, k, t)          # a correct tag is never changed

    def test_wrong_tag_is_replaced(self):
        for t, k, want in RETAG:
            ok, nk, why = W.verdict(t, "", k, 3, ["Some Outlet"], ["example.com"])
            self.assertTrue(ok, (t, why))
            self.assertEqual(nk, want, t)
            self.assertEqual(W.fix_key(t, k), want)

    def test_real_local_hazard_incidents_keep_the_weather_tag(self):
        for t in ("Alligator found under truck in downtown Sanford amid Lake Monroe flooding",
                  "Flooding keeps parts of State Road 50, State Road 46 closed in Central Florida",
                  "Seminole County crews rescue 3 stranded drivers as flooding closes roads in Sanford"):
            ok, nk, why = W.verdict(t, "", "weather", 3, ["FOX 35 Orlando"], ["fox35orlando.com"])
            self.assertTrue(ok, (t, why))
            self.assertEqual(nk, "weather")
        self.assertTrue(W.hazard_incident("Alligator found under truck in downtown Sanford amid Lake Monroe flooding"))
        self.assertFalse(W.hazard_incident("Flood drill planned for next week"))
        self.assertFalse(W.hazard_incident("Heavy rain, thunderstorms expected overnight"))

    def test_unsure_does_not_publish(self):
        for t in ("Statement on the matter", "Warm, humid with showers ahead of tonight's storms", "Council approves plan for new library"):
            self.assertFalse(W.verdict(t, "", "other", 3, ["Some Outlet"], [])[0], t)

    def test_collisions_are_not_incidents(self):
        for t in ("Cyber Monday deals: best laptops this year", "Political earthquake as party loses seat", "Firestorm of criticism over budget",
                  "Marchand on fire, Douglass dominant as records set in Beijing pool", "Team fires coach after losing streak"):
            self.assertFalse(W.verdict(t, "", "crime", 3, ["Some Outlet"], [])[0], t)

    def test_official_and_structured_feeds_exempt(self):
        self.assertTrue(W.verdict("M3.1 earthquake near Stanton, Texas", "", "quake", 2, ["earthquake.usgs.gov"], [])[0])
        self.assertTrue(W.verdict("Tornado Warning issued for Harris County", "", "weather", 5, ["NWS Houston"], ["api.weather.gov"])[0])
        self.assertTrue(W.verdict("Outbreak news", "", "disease", 5, ["WHO Disease Outbreak News"], [])[0])

    def test_opinion_source_vetoed(self):
        self.assertFalse(W.verdict("Gunman kills 3 at mall in Texas", "", "crime", 3, ["Opinion | The Daily"], [])[0])

    def test_kill_switch(self):
        os.environ["BN_WIRE_STRICT"] = "0"
        try:
            self.assertTrue(W.verdict("More than 150 garden gnomes stolen from roundabout", "", "crime", 3, [], [])[0])
            self.assertEqual(W.fix_key("Lidl price war erupts", "quake"), "quake")
        finally:
            os.environ.pop("BN_WIRE_STRICT", None)
        self.assertFalse(W.verdict("More than 150 garden gnomes stolen from roundabout", "", "crime", 3, [], [])[0])

    def test_headline_never_modified(self):
        t = "Man arrested for shooting, killing man near Portland Cinco De Mayo festival and a very long tail of words that must never be cut"
        self.assertEqual(len(t), len(t.strip()))
        ok, nk, why = W.verdict(t, "", "crime", 3, [], [])
        self.assertTrue(ok)


class ReadTimeAndIngest(unittest.TestCase):
    def _row(self, cid, title, cat, rank, source):
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE t (id TEXT, title TEXT, category TEXT, rank INT, links TEXT, n_items INT)")
        c.execute("INSERT INTO t VALUES (?,?,?,?,?,1)", (cid, title, cat, rank, json.dumps([{"url": "https://example.com/a", "source": source}])))
        return c.execute("SELECT * FROM t").fetchone()

    def test_hide_judges_the_rebuilt_headline(self):
        import wire_timeline as WT
        row = self._row("s-20", "Elk illegally killed in Payson, Arizona", "Crime", 4, "FOX 10 Phoenix")
        self.assertFalse(WT._strict_hide(row))
        orig = WT._gate_h
        WT._gate_h = lambda h, k, loc, src, s: "FOX 10 Phoenix publishes FOX 10 Talks, Payson, AZ, USA"
        try:
            self.assertTrue(WT._strict_hide(self._row("s-21", "Elk illegally killed in Payson, Arizona", "Crime", 4, "FOX 10 Phoenix")))
        finally:
            WT._gate_h = orig

    def test_read_time_hide(self):
        import wire_timeline as WT
        self.assertTrue(WT._strict_hide(self._row("s-1", "More than 150 garden gnomes stolen from Derbyshire roundabout", "Crime", 3, "Times of India")))
        self.assertTrue(WT._strict_hide(self._row("s-2", "MACT orders scooter owner to pay Rs 1 crore after fake insurance policy", "Weather", 3, "Times of India")))
        self.assertFalse(WT._strict_hide(self._row("s-3", "Two killed in head-on crash near Zimmerman, Minn.", "Wreck", 3, "Star Tribune")))
        self.assertFalse(WT._strict_hide(self._row("s-4", "M3.1 earthquake near Stanton, Texas", "Earthquake", 2, "earthquake.usgs.gov")))

    def test_cat_key_fixes_tag_but_not_archive(self):
        import wire_timeline as WT
        t = "Teenage thug locked up after boy, 14, seriously injured in 'vicious' Rochdale attack"
        self.assertEqual(WT.cat_key("conflict", t, False), "crime")
        self.assertEqual(WT.cat_key("conflict", t, True), WT._cat_key_base("conflict", t, True))

    def test_item_key_gets_the_strict_gate_last_word(self):
        import wire_timeline as WT
        t = "Three killed as SUV crushed between two container trucks on Pune-Nashik highway"
        self.assertEqual(WT.cat_key("conflict", t, False), "wreck")

    def test_political_and_uap_beats_are_not_exempt_at_read_time(self):
        import wire_timeline as WT
        self.assertTrue(WT._strict_hide(self._row("s-5", "Letter: why I will not vote for the mayor again", "Political", 3, "Some Outlet")))
        self.assertTrue(WT._strict_hide(self._row("s-6", "Are the New Jersey drones back?", "UFO/UAP", 3, "Some Outlet")))
        self.assertFalse(WT._strict_hide(self._row("s-7", "Marlyne Barrett, 'Chicago Med' actress, dies at 48", "Obituary", 3, "Some Outlet")))

    def test_ingest_gate(self):
        import wire_hub as H
        why = H._reject("More than 150 garden gnomes stolen from Derbyshire roundabout and dumped in bins", "Crime", 3, ["timesofindia.indiatimes.com"], False, "Times of India")
        self.assertTrue(why)
        self.assertIsNone(H._reject("Two killed in head-on crash near Zimmerman, Minn. as car crosses median", "Wreck", 4, ["startribune.com"], False, "Star Tribune"))


class HandLabelled20261205(unittest.TestCase):
    """The Dec 5 2026 second-pass audit: 286 hand-labelled leaks stay hidden, 14 hand-labelled gate false positives (real incidents) show,
    and 89 stories carry the category a person would give them. Fixture: fixtures/wire_strict_labels_20261205.json."""
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(os.path.dirname(__file__), "fixtures", "wire_strict_labels_20261205.json"), encoding="utf-8") as f:
            cls.D = json.load(f)

    def _v(self, x):
        return W.verdict(x["h"], "", x["k"], x["r"], x["src"], x["hosts"])

    def test_every_hand_labelled_leak_stays_hidden(self):
        bad = [x["h"] for x in self.D["leaks"] if self._v(x)[0]]
        self.assertEqual(bad, [])

    def test_every_hand_labelled_real_incident_shows(self):
        for x in self.D["incidents"]:
            ok, nk, why = self._v(x)
            self.assertTrue(ok, (x["h"], why))
            self.assertIn(nk, x["keys"], x["h"])

    def test_retags(self):
        for x in self.D["retags"]:
            ok, nk, why = self._v(x)
            if not x["keys"]:
                self.assertFalse(ok, x["h"])
            else:
                self.assertTrue(ok, (x["h"], why))
                self.assertIn(nk, x["keys"], x["h"])

    def test_incident_outranks_sport_entertainment_lifestyle(self):
        for t in ("Career criminal accused of shooting rapper inside NYC barbershop: cops",
                  "Man stabbed outside Premier League stadium after match, police say",
                  "NFL player arrested after crash that killed two",
                  "Actor charged with assault after bar fight in Los Angeles"):
            self.assertTrue(W.verdict(t, "", "crime", 3, ["Some Outlet"], [])[0], t)
        for t in ("NBA: Warriors shooting woes continue in loss to Lakers", "Chiefs dead in the water after 3rd straight loss",
                  "Rapper announces new album and tour dates", "Golfer wins by 3 shots at the Masters"):
            self.assertFalse(W.verdict(t, "", "crime", 3, ["Some Outlet"], [])[0], t)

    def test_plain_english_headlines_are_judged(self):
        # the old "<= 1 English stopword" rule called these foreign, so they skipped the gate and leaked
        for t in ("Nathan Lyon hammered as Australia take control in Adelaide", "Former Prime Minister Brown backs new medal to recognise magistrates",
                  "Volunteers pack Christmas boxes for veterans"):
            self.assertTrue(W.is_english(t), t)
        for t in ("Ukraine strikes key Russian explosives factory, ammunition depot, General Staff confirms",
                  "Orlando weather: Warm weekend ahead, river flooding remains major concern",
                  "Alessandra Rojo de la Vega alerts for fire in Santa Mar\u00eda Insurgentes winery",
                  "Abelardo De La Espriella issues a warning to the Clan del Golfo after a military operation"):
            self.assertTrue(W.is_english(t), t)        # telegraphic English and Spanish names are English headlines
        for t in ("Se registra incendio en el mercado de la ciudad", "Une explosion dans une usine de Lyon fait trois morts",
                  "T\u00f6dlicher Unfall auf der A7 bei Hamburg", "Vijf gemaskerde criminelen overvallen koppel in garage en rukken sieraden af"):
            self.assertFalse(W.is_english(t), t)       # foreign headlines wait for their English translation

    def test_government_press_release_hosts_are_not_exempt(self):
        t = "New medal to recognise magistrates and judges for long service"
        self.assertFalse(W.verdict(t, "", "politics", 3, ["GOV.UK"], ["www.gov.uk"])[0])
        self.assertTrue(W.verdict("Tornado Warning issued for Harris County", "", "weather", 5, ["NWS Houston"], ["api.weather.gov"])[0])
        self.assertTrue(W.verdict("SFPD dispatch: Person with a gun reported in Potrero Hill, San Francisco", "", "crime", 3, ["SFPD dispatch"], [])[0])

    def test_political_and_uap_beats_are_gated(self):
        for t, k in (("Letter: why I will not vote for the mayor again", "politics"), ("Are the New Jersey drones back?", "uap"),
                     ("When a call for help became a lifeline", "politics")):
            self.assertFalse(W.verdict(t, "", k, 3, ["Some Outlet"], [])[0], t)
        self.assertTrue(W.verdict("Senate passes bill to fund government through January", "", "politics", 3, ["Some Outlet"], [])[0])
        self.assertTrue(W.verdict("Government could hold records on bizarre egg-shaped UFO, lawmaker says", "", "uap", 3, ["Some Outlet"], [])[0])

    def test_animal_attacks_are_hazards_and_animal_only_items_hide(self):
        self.assertEqual(W.verdict("Lioness kills woman working at mango orchard in Gujarat village, captured", "", "crime", 3, [], [])[1], "hazard")
        self.assertFalse(W.verdict("Female tiger cub killed in suspected territorial conflict in Nagarjunasagar Tiger Reserve", "", "conflict", 3, [], [])[0])
        self.assertEqual(W.verdict("Alligator sneaks under truck to escape Florida flooding", "", "weather", 3, [], [])[1], "weather")

    def test_vehicle_fire_and_road_accident_are_wrecks(self):
        self.assertEqual(W.fix_key("At least 22 dead after a truck catches fire inside a tunnel in China", "other"), "wreck")
        self.assertEqual(W.fix_key("Kyrgyz citizen dies, another seriously injured in road accident in South Korea", "wreck"), "wreck")
        self.assertEqual(W.fix_key("Woman, baby escape fire at Spring Lake Apartments", "hazard"), "hazard")


class MapScrub(unittest.TestCase):
    def _row(self, cid, h, k="crime", r=3, src="Some Outlet", u="https://example.com/a"):
        import heat3
        row = {c: "" for c in heat3.COLS}
        row.update(id=cid, lat=28.8, lon=-81.3, r=r, k=k, g="", t="2026-12-05T20:00:00Z", h=h, loc="Sanford, FL", src=src, u=u, prec="exact", fs="", s="")
        return [row[c] for c in heat3.COLS]

    def test_off_topic_rows_leave_the_map_and_real_incidents_stay(self):
        import heat3
        keep = [self._row("m-1", "Two killed in head-on crash near Zimmerman, Minn.", "wreck"),
                self._row("m-2", "Alligator found under truck in downtown Sanford amid Lake Monroe flooding", "weather"),
                self._row("m-3", "Career criminal accused of shooting rapper inside NYC barbershop: cops"),
                self._row("m-4", "M3.1 earthquake near Stanton, Texas", "quake", 2, "earthquake.usgs.gov", "https://earthquake.usgs.gov/x")]
        drop = [self._row("m-5", "Marchand on fire, Douglass dominant as records set in Beijing pool", "crime"),
                self._row("m-6", "More than 150 garden gnomes stolen from Derbyshire roundabout", "crime"),
                self._row("m-7", "Why I will not move to Florida", "crime")]
        out = heat3._strict_scrub({"cols": heat3.COLS, "rows": keep + drop})
        self.assertEqual([r[0] for r in out["rows"]], ["m-1", "m-2", "m-3", "m-4"])
        again = heat3._strict_scrub(out)           # nothing to drop: the same body comes back
        self.assertIs(again, out)

    def test_map_rows_carry_the_category_the_headline_supports(self):
        import heat3
        body = {"cols": heat3.COLS, "rows": [self._row("m-20", "Three killed as SUV crushed between two container trucks on Pune-Nashik highway", "conflict")]}
        out = heat3._scrub(body)
        self.assertEqual(out["rows"][0][heat3.COLS.index("k")], "wreck")

    def test_cluster_rows_are_judged_on_the_maps_own_key(self):
        import heat3, types
        c = sqlite3.connect(":memory:"); c.row_factory = sqlite3.Row
        c.execute("CREATE TABLE clusters (cluster_id TEXT, category TEXT)")
        c.executemany("INSERT INTO clusters VALUES (?,?)", [("m-30", "other"), ("m-31", "spiritual/religious")])
        wt = types.SimpleNamespace(_ro=lambda db: c, DB="x", _LIVE_COLS="cluster_id AS id, category", _strict_hide=lambda r: False,
                                   _SXH_DEDICATED=("spiritual/religious",), _cat_key_base=lambda k, t, a: k)
        old = heat3._wt; heat3._wt = lambda: wt
        try:
            body = {"cols": heat3.COLS, "rows": [self._row("m-30", "Plymouth judge's warning over inevitable trial delays", "politics"),
                                                 self._row("m-31", "His county said he couldn\u2019t bring a firearm to synagogue", "faith")]}
            out = heat3._strict_scrub(body)
        finally:
            heat3._wt = old
        self.assertEqual([r[0] for r in out["rows"]], ["m-31"])      # dedicated beat feed stays, the stored-category loophole closes

    def test_kill_switch(self):
        import heat3
        body = {"cols": heat3.COLS, "rows": [self._row("m-9", "More than 150 garden gnomes stolen from Derbyshire roundabout", "crime")]}
        os.environ["BN_MAP_STRICT"] = "0"
        try:
            self.assertIs(heat3._strict_scrub(body), body)
        finally:
            os.environ.pop("BN_MAP_STRICT", None)
        self.assertEqual(heat3._strict_scrub(body)["rows"], [])

    def test_scrub_keeps_headline_gate_counts(self):
        import heat3
        body = {"cols": heat3.COLS, "rows": [self._row("m-1", "Two killed in head-on crash near Zimmerman, Minn.", "wreck")]}
        self.assertEqual(len(heat3._scrub(body)["rows"]), 1)


if __name__ == "__main__":
    unittest.main()
