"""Wire relevance gate (preview, Nov 30 2026): off-topic items from the wire engine's broad feed list never reach the Wire."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import wire_relevance as R

class Relevance(unittest.TestCase):
    def setUp(self):
        self._e = os.environ.get("BN_WIRE_RELEVANCE"); os.environ["BN_WIRE_RELEVANCE"] = "1"
    def tearDown(self):
        if self._e is None: os.environ.pop("BN_WIRE_RELEVANCE", None)
        else: os.environ["BN_WIRE_RELEVANCE"] = self._e

    def test_matt_screenshot_items_are_off(self):
        for t, k in [("Why Productivity Hacks Fail and Systems Win Every Time", "cyber"),
                     ("First Star Wars: Starfighter Trailer Reveals Ryan Gosling's New Character", "other"),
                     ("How Poor Representation Can Cause Reputational Costs for US Media Companies", "other"),
                     ("Recensione Warhammer 40.000 Dawn of War IV, l'atteso ritorno?", "conflict"),
                     ("Cyber Monday shopping? Some things you should not buy online", "cyber"),
                     ("Klaus Flugge obituary in United Kingdom", "deaths"),
                     ("Guidance: Chickerell firing times", "other"),
                     ("No injuries after vehicle breaches roadblock protecting B.C. town tree lighting", "cyber"),
                     ("RocketPlay Casino: Quick Sessions, Fast Choices for Impatient Players", "other"),
                     ("Cyber Crime Shocking Truth: AI fraud and phone hacking", "cyber"),
                     ("Drones et lutte anti-drone : structurer une filière d'avenir", "conflict")]:
            self.assertTrue(R.offtopic(t, k, 3, ["example.com"]), t)

    def test_real_threat_news_stays(self):
        for t, k in [("Hackers used AI to breach U.K. pension agency, prime minister says", "cyber"),
                     ("Hong Kong jeweller Luk Fook probes dark web data threat as clinic operator hit by breach", "cyber"),
                     ("Magnitude 6.8 earthquake shakes southern Mexico", "quake"),
                     ("Satna Bus Accident: 26 Killed as Dumper Overturns Onto Bus in Madhya Pradesh", "wreck"),
                     ("Houthis say they targeted Saudi gas facilities and port of Jeddah", "conflict"),
                     ("Pakistan's troop deployment to Saudi Arabia signals deterrence", "conflict"),
                     ("Emitida una alerta de tsunami tras un terremoto de magnitud 7,4", "quake"),
                     ("Telegram advierte que están hackeando iPhones en forma masiva", "cyber"),
                     ("Martial law declared in Bolivia", "unrest"),
                     ("Retail sales fall 2% as oil prices drop $5", "markets"),
                     ("Ransomware attack halts hospital in Ohio", "cyber")]:
            self.assertIsNone(R.offtopic(t, k, 3, ["example.com"]), t)

    def test_agency_feeds_and_rank7_pass(self):
        self.assertIsNone(R.offtopic("Atlantic Tropical Weather Outlook", "weather", 1, ["www.nhc.noaa.gov"]))
        self.assertIsNone(R.offtopic("SPC MD 2475", "weather", 1, ["api.weather.gov"]))
        self.assertIsNone(R.offtopic("Some unusual headline", "other", 7, ["example.com"]))

    def test_features_roundups_labour_off(self):
        for t, k, h in [("Wikipedia current events for October 28, 2024", "other", ["en.wikipedia.org"]),
                        ("Hannah Fry reveals she\u2019s prepping for a cyberattack: \u2018It\u2019s not inconceivable\u2019", "cyber", ["www.the-independent.com"]),
                        ("Underbelly of Kazakhstan\u2019s drive for a digital economy could be a paradise for cyber criminals", "cyber", ["www.intellinews.com"]),
                        ("Medical, Dental association threatens nationwide strike over unimplemented govt agreements", "other", ["x.ng"]),
                        ("Pakistan's troop deployment to Saudi Arabia signals deterrence: Analysis", "conflict", ["www.ft.com"])]:
            self.assertTrue(R.offtopic(t, k, 2, h), t)
        self.assertTrue(R.archive_off("Wikipedia current events for October 24, 2024"))
        self.assertFalse(R.archive_off("M5.0 earthquake in the Kermadec Islands region"))
        for t in ("Union calls general strike as protests turn deadly", "Israel launches strikes on Gaza",
                  "Hospital workers strike over unpaid wages after hospital fire"):
            self.assertIsNone(R.offtopic(t, "unrest", 3, ["x.com"]), t)

    def test_kill_switch(self):
        os.environ["BN_WIRE_RELEVANCE"] = "0"
        self.assertIsNone(R.offtopic("Why Productivity Hacks Fail", "cyber", 3, []))

    def test_hosts_of(self):
        self.assertEqual(R.hosts_of('[{"source": "x", "url": "https://www.weather.gov/a"}, {"u": "https://b.com/x"}, "https://c.org/"]'),
                         ["www.weather.gov", "b.com", "c.org"])

if __name__ == "__main__":
    unittest.main()
