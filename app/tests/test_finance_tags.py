"""Finance / crypto hashtags + the ONE $CASHTAG on X posts (Matt pt320u-pt321u, Dec 2 2026).

Crypto: coin hashtag(s) + $TICKER + #Crypto #CryptoNews #Cryptocurrency, always. Stocks / banks / indices / macro: granular search tags.
X self-serve API: at most one cashtag per post, so exactly one $TICKER rides in the tag line and body cashtags become bare tickers.
"""
import json, os, re, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import finance_tags as FT
import x_tag_guard as XG
import wire_x_poster as W

NOW = 1795000000.0
SIGN = "Tracking this and more on Blackout Network."
CORE = ["#Crypto", "#CryptoNews", "#Cryptocurrency"]


def iso(ts): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def item(h, s="", d="", k="markets", loc="New York, United States", tg=None, i=1):
    return {"id": f"f-{i:04d}", "t": iso(NOW - 600), "fs": iso(NOW - 600), "h": h, "s": s, "d": d, "k": k, "r": 6, "loc": loc, "n": 3,
            "src": ["Reuters"], "l": [{"s": "x", "u": f"https://www.example.com/f/{i}"}],
            "tg": tg if tg is not None else ["#NewYork", "#USA", "#Markets", "#Finance", "#Investing", "#BreakingNews"], "g": "na"}


def cfg(**kw):
    env = {"WIRE_X_ENABLED": "1", "WIRE_X_AI": "0", "WIRE_X_STATE": os.path.join(tempfile.mkdtemp(), "s.json")}
    env.update(kw)
    return W.cfg(env)


def tokens(text):
    line = [l for l in text.split("\n\n") if l.startswith("#") or l.startswith("$")][-1]
    return line.split()


def cashtags(text):
    return sorted({m.group(0).upper() for m in W._CASH_ANY.finditer(text)})


class Plan(unittest.TestCase):
    def tags(self, h, s="", k="markets"):
        return W.tag_plan(item(h, s, k=k))

    # ---------------------------------------------------------------- crypto
    def test_bitcoin_story_has_trio_coin_and_cashtag(self):
        tags, keep = self.tags("Bitcoin tops $100,000 as ETF inflows surge")
        for t in ["#Bitcoin", "$BTC"] + CORE: self.assertIn(t, tags[:keep])
        self.assertEqual(tags[:2], ["#Bitcoin", "$BTC"])
        self.assertNotIn("$100", tags)

    def test_each_named_coin_gets_hashtag_and_first_gets_cashtag(self):
        tags, keep = self.tags("Ethereum and Solana rally while XRP slips after SEC ruling")
        req = tags[:keep]
        for t in ["#Ethereum", "#Solana", "#XRP", "$ETH"] + CORE: self.assertIn(t, req)
        self.assertEqual(sum(t.startswith("$") for t in tags), 1)

    def test_coin_dictionary(self):
        cases = {"Dogecoin jumps 20%": ("#Dogecoin", "$DOGE"), "Cardano upgrade goes live": ("#Cardano", "$ADA"),
                 "BNB Chain halts bridge": ("#BNB", "$BNB"), "Chainlink oracle network expands": ("#Chainlink", "$LINK"),
                 "Litecoin halving nears": ("#Litecoin", "$LTC"), "Polkadot parachain auction": ("#Polkadot", "$DOT"),
                 "Toncoin surges on Telegram deal": ("#Toncoin", "$TON"), "Tether mints $1bn USDT": ("#Tether", "$USDT"),
                 "Circle's USDC supply hits record": ("#USDC", "$USDC"), "Avalanche token AVAX climbs": ("#Avalanche", "$AVAX"),
                 "Sui network outage hits crypto traders": ("#Sui", "$SUI"), "Shiba Inu crypto token burns rise": ("#ShibaInu", "$SHIB")}
        for h, (tag, ct) in cases.items():
            tags, keep = self.tags(h)
            self.assertIn(tag, tags[:keep], h); self.assertIn(ct, tags[:keep], h)
            for c in CORE: self.assertIn(c, tags[:keep], h)

    def test_generic_crypto_story_names_bitcoin(self):
        tags, keep = self.tags("Kneehill County residents oppose crypto mine re-zoning")
        for t in ["#Bitcoin", "$BTC", "#CryptoMining"] + CORE: self.assertIn(t, tags)

    def test_crypto_company_without_coin_uses_its_ticker(self):
        tags, keep = self.tags("Coinbase hit with outage as customers report losses")
        self.assertIn("$COIN", tags[:keep]); self.assertIn("#Coinbase", tags)
        for c in CORE: self.assertIn(c, tags[:keep])

    def test_crypto_in_any_category(self):
        tags, keep = self.tags("Hackers drain $40 million in Ethereum from DeFi bridge", k="cyber")
        for t in ["#Ethereum", "$ETH"] + CORE: self.assertIn(t, tags[:keep])
        self.assertIn("#CryptoHack", tags)

    def test_stablecoin_story(self):
        tags, _ = self.tags("EBA report finds most EU-licensed stablecoins show little activity")
        for t in CORE + ["#Stablecoins", "$BTC"]: self.assertIn(t, tags)

    def test_outlet_credit_is_not_a_crypto_story(self):
        self.assertIsNone(FT.plan("Ceasefire talks stall in Doha", "Talks stalled. via Bitcoin Magazine", "conflict"))

    # ---------------------------------------------------------------- stocks / banks
    def test_stock_story_granular(self):
        tags, keep = self.tags("Nvidia shares jump after record quarterly earnings beat estimates")
        self.assertEqual(tags[:2], ["#Nvidia", "$NVDA"])
        for t in ["#TechStocks", "#Earnings"]: self.assertIn(t, tags[:keep])
        self.assertIn("#StockMarket", tags)

    def test_bank_story_granular(self):
        tags, keep = self.tags("JPMorgan profit rises as Wall Street banks beat on trading revenue")
        self.assertEqual(tags[:2], ["#JPMorgan", "$JPM"])
        self.assertIn("#Banking", tags[:keep])
        self.assertTrue({"#Banks", "#WallStreet"} & set(tags))

    def test_bank_dictionary(self):
        cases = {"Bank of America to cut 2,000 jobs": ("#BankOfAmerica", "$BAC"), "Wells Fargo asset cap lifted": ("#WellsFargo", "$WFC"),
                 "Goldman Sachs trims bonus pool": ("#GoldmanSachs", "$GS"), "Morgan Stanley wealth unit grows": ("#MorganStanley", "$MS"),
                 "Citigroup fined over data controls": ("#Citigroup", "$C"), "Charles Schwab deposits fall": ("#Schwab", "$SCHW"),
                 "HSBC profit beats forecasts": ("#HSBC", "$HSBC"), "Capital One closes Discover deal": ("#CapitalOne", "$COF")}
        for h, (tag, ct) in cases.items():
            tags, keep = self.tags(h)
            self.assertIn(tag, tags[:keep], h); self.assertIn(ct, tags[:keep], h)

    def test_stock_dictionary(self):
        cases = {"Apple unveils buyback after iPhone sales beat": ("#Apple", "$AAPL"), "Tesla deliveries miss estimates": ("#Tesla", "$TSLA"),
                 "Microsoft cloud revenue surges": ("#Microsoft", "$MSFT"), "Amazon announces layoffs in AWS": ("#Amazon", "$AMZN"),
                 "Meta Platforms stock falls on capex": ("#Meta", "$META"), "Alphabet beats on ad revenue": ("#Google", "$GOOGL"),
                 "Ford Motor recalls 700,000 SUVs": ("#Ford", "$F"), "AT&T raises dividend": ("#ATT", "$T"),
                 "Robinhood shares surge on crypto trading": ("#Robinhood", "$HOOD"), "MicroStrategy buys more bitcoin": ("#Bitcoin", "$BTC"),
                 "Boeing shares fall after 737 MAX delivery halt": ("#Boeing", "$BA"), "Visa and Mastercard settle swipe-fee antitrust case": ("#Visa", "$V")}
        for h, (tag, ct) in cases.items():
            tags, keep = self.tags(h)
            self.assertIn(tag, tags[:keep], h); self.assertIn(ct, tags[:keep], h)

    def test_listed_ticker_written_in_story_is_the_cashtag(self):
        tags, keep = self.tags("Belden Inc. (BDC) presents at Goldman Sachs industrials conference")
        self.assertIn("$BDC", tags[:keep]); self.assertEqual(sum(t.startswith("$") for t in tags), 1)
        tags, keep = self.tags("Lifetime Brands posts results (NASDAQ: LCUT) as investors weigh demand")
        self.assertIn("$LCUT", tags)

    def test_agency_acronym_in_parentheses_is_not_a_ticker(self):
        tags, _ = self.tags("Nigeria Deposit Insurance Corporation (NDIC) speeds failed bank payouts")
        self.assertNotIn("$NDIC", tags)

    # ---------------------------------------------------------------- macro
    def test_fed_story(self):
        tags, keep = self.tags("Federal Reserve holds interest rates steady as inflation cools")
        for t in ["#FederalReserve", "#Fed", "#InterestRates"]: self.assertIn(t, tags)
        self.assertIn("#Inflation", tags)

    def test_index_and_commodity_proxies(self):
        for h, (tag, ct) in {"S&P 500 closes at record high": ("#SP500", "$SPY"), "Nasdaq falls 2% as chip stocks slide": ("#Nasdaq", "$QQQ"),
                             "Gold prices hit record as dollar weakens": ("#Gold", "$GLD"), "Oil prices climb after OPEC+ cut": ("#OilPrices", "$USO"),
                             "Treasury yields jump after jobs report": ("#Bonds", "$TLT"), "Dow Jones jumps 500 points": ("#DowJones", "$DIA"),
                             "Wall Street opens mixed as AI rebound loses steam": ("#StockMarket", "$SPY")}.items():
            tags, keep = self.tags(h)
            self.assertIn(tag, tags[:keep], h); self.assertIn(ct, tags[:keep], h)

    def test_housing_and_bank_run(self):
        tags, _ = self.tags("Mortgage rates rise again, cooling the housing market")
        self.assertIn("#MortgageRates", tags); self.assertIn("#HousingMarket", tags)
        tags, _ = self.tags("Regional lender hit by bank run as deposits flee", k="markets")
        self.assertIn("#BankRun", tags)

    # ---------------------------------------------------------------- false positives
    def test_no_false_positives(self):
        quiet = [("Pineapple and apple harvest hit by frost", "weather"), ("Big Apple braces for snowstorm", "weather"),
                 ("Fires spread across the Amazon rainforest", "weather"), ("Nikola Tesla museum reopens in Belgrade", "other"),
                 ("ETH Zurich researchers map glacier loss", "other"), ("DOGE cuts 2,000 federal jobs", "politics"),
                 ("Avalanche kills three skiers near Zermatt", "weather"), ("Avalanche traps miners at Chilean copper mine", "wreck"),
                 ("US tightens visa rules for students", "politics"), ("Harrison Ford honored at film festival", "people"),
                 ("Klaus Schwab steps down from WEF board", "people"), ("Military intel suggests a buildup near the border", "conflict"),
                 ("Police chase ends in crash on I-95", "crime"), ("Car driving test guidance updated", "wreck"),
                 ("Militants used crude bombs in attack on checkpoint", "conflict"), ("Register of merged charities published", "scandal"),
                 ("HPE patches flaws that could allow full appliance takeover", "cyber"), ("Shell fragments found after strike on Kharkiv", "conflict")]
        for h, k in quiet:
            self.assertIsNone(FT.plan(h, "", k), h)

    def test_single_letter_tickers_only_when_explicit(self):
        self.assertIsNone(FT.plan("C section rates rise in rural hospitals", "", "disease"))
        tags, _ = W.tag_plan(item("Citigroup to cut 20,000 jobs"))
        self.assertIn("$C", tags)
        tags, _ = W.tag_plan(item("Traders pile into $F ahead of earnings as Ford Motor shares rise"))
        self.assertIn("$F", tags)

    def test_dollar_amounts_are_never_cashtags(self):
        self.assertEqual(FT.explicit_cashtags("raised $100 million, US$500 and $5bn, then $BTC"), ["BTC"])
        for bad in ("$100", "$5bn", "US$500", "$BRK.B", "$btc", "reuters.com", "$TOOLONGX"):
            self.assertFalse(XG.ok_cashtag(bad), bad)
        for good in ("$BTC", "$ETH", "$AAPL", "$JPM", "$SPY", "$C"):
            self.assertTrue(XG.ok_cashtag(good), good)
        self.assertEqual(XG.normalize_cashtag("btc"), "$BTC"); self.assertIsNone(XG.normalize_cashtag("$100"))

    def test_finance_tags_pass_the_hard_guard(self):
        for t in FT.FINANCE_TAG_ALLOW:
            self.assertTrue(XG.ok_tag(t), t); self.assertLessEqual(len(t), 18, t)
        self.assertTrue(XG.ok_tag("BankOfAmerica")); self.assertTrue(XG.ok_tag("CryptoNews"))
        self.assertFalse(XG.ok_tag("latest")); self.assertFalse(XG.ok_tag("WesternUSArcticOffshore"))

    # ---------------------------------------------------------------- model suggestions
    def test_llm_cashtag_kept_only_when_grounded(self):
        fin = FT.plan("Ironwood Pharmaceuticals (IRWD) gains 16% on upgrade", "Analysts raised targets.", "markets", ["#Biotech", "#Stocks"], "$IRWD")
        self.assertEqual(fin["cashtag"], "$IRWD")
        fin = FT.plan("Regional retailer shares slide on weak outlook", "Investors sold the stock.", "markets", ["#Retail"], "$ZZZZ")
        self.assertTrue(fin is None or fin["cashtag"] != "$ZZZZ")
        fin = FT.plan("Bitcoin rises", "", "markets", ["#Bitcoin", "#MadeUpThing", "#Sports"], "$100")
        self.assertEqual(fin["cashtag"], "$BTC")
        self.assertNotIn("#MadeUpThing", fin["required"] + fin["extra"])


class Posts(unittest.TestCase):
    def compose(self, it, max_chars=None, **kw):
        c = cfg(**kw); st = W.new_state()
        return W.compose(it, c, st, max_chars=max_chars)

    def test_crypto_post_full_and_280(self):
        it = item("Bitcoin and Ethereum slide as $1.2 billion in crypto longs are liquidated overnight across major exchanges",
                  s="Bitcoin fell below $90,000 and Ethereum dropped 8% as leveraged traders were wiped out, according to data cited by Reuters. "
                    "Analysts said thin weekend liquidity amplified the moves across Binance and Coinbase.")
        for mc in (None, 280):
            text, how = self.compose(it, max_chars=mc)
            self.assertTrue(text, mc)
            self.assertLessEqual(W.x_len(text), mc or 600)
            tk = tokens(text)
            for t in ["#Bitcoin", "$BTC", "#Ethereum"] + CORE: self.assertIn(t, tk, (mc, text))
            self.assertEqual(cashtags(text), ["$BTC"])
            self.assertTrue(5 <= len(tk) <= 8, tk)
            self.assertFalse(W.has_link(text)); self.assertTrue(text.endswith(SIGN))

    def test_three_coins_still_fit_280_with_long_place(self):
        it = item("Solana, Cardano and Dogecoin lead a sharp altcoin rally after the SEC approves new crypto ETF listing rules for exchanges",
                  loc="Washington, District of Columbia, United States")
        text, _ = self.compose(it, max_chars=280)
        self.assertTrue(text); self.assertLessEqual(W.x_len(text), 280)
        for t in ["#Solana", "#Cardano", "#Dogecoin", "$SOL"] + CORE: self.assertIn(t, tokens(text))
        self.assertEqual(len(cashtags(text)), 1)

    def test_stock_bank_macro_posts(self):
        for it, must in ((item("Nvidia shares jump 6% after record quarterly earnings beat Wall Street estimates"), ["#Nvidia", "$NVDA", "#Earnings"]),
                         (item("Goldman Sachs and Morgan Stanley profits beat as trading revenue surges"), ["#GoldmanSachs", "$GS", "#MorganStanley", "#Banking"]),
                         (item("Federal Reserve cuts interest rates by a quarter point as inflation eases"), ["#FederalReserve", "#InterestRates"]),
                         (item("Gold prices hit a record high as investors seek safety"), ["#Gold", "$GLD"])):
            for mc in (None, 280):
                text, _ = self.compose(it, max_chars=mc)
                self.assertTrue(text, it["h"]); self.assertLessEqual(W.x_len(text), mc or 600)
                for t in must: self.assertIn(t, tokens(text), (it["h"], text))
                self.assertLessEqual(len(cashtags(text)), 1)

    def test_body_cashtags_are_demoted_to_plain_tickers(self):
        it = item("$TSLA and $NVDA lead a tech rally as Tesla and Nvidia shares climb", s="Shares of $TSLA rose 5% and $NVDA added 3%, Reuters reported.")
        text, _ = self.compose(it)
        self.assertEqual(len(cashtags(text)), 1, text)
        self.assertIn("$TSLA", tokens(text))
        body = text.split("\n\n")[1]
        self.assertNotIn("$", re.sub(r"\$\d", "", body))

    def test_text_ok_rules(self):
        base = "MARKETS UPDATE\n\nBitcoin rose.\n\n"
        self.assertTrue(W.text_ok(base + "#Bitcoin $BTC #Crypto #CryptoNews #Cryptocurrency\n\n" + SIGN, 280))
        self.assertFalse(W.text_ok(base + "#Bitcoin $BTC $ETH #Crypto #CryptoNews #Cryptocurrency\n\n" + SIGN, 280))      # X: one cashtag max
        self.assertFalse(W.text_ok(base + "#Bitcoin $btc #Crypto #CryptoNews #Cryptocurrency\n\n" + SIGN, 280))
        self.assertFalse(W.text_ok(base + "#A1 #Bitcoin $BTC #Crypto #CryptoNews #Cryptocurrency #X1 #Y1 #Z1\n\n" + SIGN, 600))  # 9 tokens
        self.assertFalse(W.text_ok("MARKETS UPDATE\n\nSee coindesk.com $BTC.\n\n#Bitcoin $BTC #Crypto #CryptoNews #Cryptocurrency\n\n" + SIGN, 600))
        self.assertTrue(W.text_ok("MARKETS UPDATE\n\nFund raised $100 million.\n\n#Bitcoin $BTC #Crypto #CryptoNews #Cryptocurrency\n\n" + SIGN, 280))

    def test_ai_finance_tags_and_cashtag_are_used(self):
        from tests.test_wire_x_poster import FakeOpener
        it = item("Ironwood Pharmaceuticals (IRWD) gains 16% on Jefferies upgrade", s="Ironwood shares rose 16% after Jefferies upgraded the stock to buy.")
        op = FakeOpener(body={"body": "Ironwood Pharmaceuticals shares rose 16% after Jefferies upgraded the stock to buy, according to the report.",
                              "entities": ["Jefferies"], "hashtags": ["#Biotech", "#Stocks"], "cashtag": "$IRWD"})
        c = cfg(WIRE_X_AI="1", XAI_API_KEY="k"); st = W.new_state()
        old = os.environ.get("XAI_API_KEY"); os.environ["XAI_API_KEY"] = "test-key"
        try:
            text, how = W.compose(it, c, st, opener=op)
        finally:
            if old is None: os.environ.pop("XAI_API_KEY", None)
            else: os.environ["XAI_API_KEY"] = old
        self.assertEqual(how, "ai")
        self.assertEqual(cashtags(text), ["$IRWD"])
        sysmsg = op.reqs[0]["messages"][0]["content"]
        self.assertIn("cashtag", sysmsg); self.assertIn("#CryptoNews", " ".join(CORE)); self.assertIn("$BTC", sysmsg)

    def test_non_finance_posts_unchanged(self):
        it = item("Over 700 killed, 50 villages destroyed in three months in Taraba region", k="conflict", loc="Taraba State, Nigeria",
                  tg=["#TarabaState", "#Nigeria", "#Conflict", "#WorldNews", "#Geopolitics", "#NationalSecurity"])
        tags, keep = W.tag_plan(it)
        self.assertEqual(keep, 0); self.assertFalse(any(t.startswith("$") for t in tags))
        self.assertEqual(tags, W._base_hashtags(it))

    def test_not_listed_location_never_becomes_a_tag(self):
        it = item("Regional fund flows steady", loc="Not listed", tg=["#Global", "#Markets", "#Economy", "#MarketAlert", "#Finance", "#Investing"])
        self.assertNotIn("#Listed", W._base_hashtags(it))

    def test_live_post_with_cashtag_goes_through_fake_x(self):
        from tests.test_wire_x_poster import FakeX
        d = tempfile.mkdtemp()
        env = {"WIRE_X_ENABLED": "1", "WIRE_X_AI": "0", "WIRE_X_STATE": os.path.join(d, "s.json"), "WIRE_X_IMAGE_DIR": d,
               "X_API_KEY": "a", "X_API_SECRET": "b", "X_ACCESS_TOKEN": "c", "X_ACCESS_TOKEN_SECRET": "e"}
        st = W.new_state(); st["seeded"] = True; W.save_state(env["WIRE_X_STATE"], st)
        fx = FakeX()
        out = W.poll_once(requests=fx, env=env, now=NOW, items=[item("Bitcoin tops $100,000 for the first time as ETF demand surges")])
        self.assertEqual(len(out["posted"]), 1, out)
        self.assertEqual(cashtags(fx.texts[0]), ["$BTC"])
        for t in CORE: self.assertIn(t, fx.texts[0])


if __name__ == "__main__":
    unittest.main()
