"""Finance / crypto hashtags + one $CASHTAG for X posts (Matt pt320u-pt321u, Dec 2 2026).

Crypto story (any /wire category):  coin hashtag(s) + its $TICKER + #Crypto #CryptoNews #Cryptocurrency, always.
Stock / bank / ETF / index / macro:  granular search-style tags (#Nvidia $NVDA #Stocks #Earnings, #JPMorgan $JPM #Banking,
                                     #FederalReserve #InterestRates, #OilPrices #Oil $USO ...).

X rule (docs.x.com, Manage Posts): self-serve API posts may carry AT MOST ONE cashtag; a second one gets the post refused (403).
So every plan carries exactly one primary $TICKER (the first-named coin, else crypto company, else stock/bank, else index or
commodity proxy); every other asset gets its hashtag only.

$0, no network: regex + tables. Case-sensitive patterns with word boundaries and context gates keep false positives out
("pineapple", "Big Apple", "the Amazon rainforest", "Nikola Tesla", "ETH Zurich", "DOGE" the agency, "snow avalanche", "visa
policy", "Harrison Ford", single-letter tickers only as an explicit $C / $F / $T or the full name: Citigroup, Ford Motor, AT&T).
Dollar amounts ($100, $5bn, US$500) are never cashtags.
"""
from __future__ import annotations
import re

CRYPTO_CORE = ["#Crypto", "#CryptoNews", "#Cryptocurrency"]
MAX_TOKENS = 8            # hashtags + the one cashtag
MAX_HASHTAGS = 7
MAX_COINS = 3

# X's own cashtag shape (twitter-text): $ + 1-6 letters, optional .X / _X class suffix, not glued to a word or a digit.
CASHTAG_ANY_RX = re.compile(r"(?<![\w$])\$([A-Za-z]{1,6})(?:[._][A-Za-z]{1,2})?(?![\w])")
CASHTAG_OK_RX = re.compile(r"^\$[A-Z]{1,6}$")

# ---------------------------------------------------------------------------------------------- context gates
_CRYPTO_CTX = re.compile(r"(?i)\b(?:crypto\w*|bitcoin|btc|blockchain|tokens?|stablecoins?|defi|web3|altcoins?|on-chain|onchain|"
                         r"staking|airdrop|memecoins?|nfts?|smart contracts?|dapps?|satoshi|halving|hodl|layer[- ]?[12])\b")
# strict finance context: gates ambiguous company names (Intel, Oracle, Nike, Dell ...) and equity tags outside the markets category
_FIN_STRICT = re.compile(r"(?i)\b(?:stocks?|shares|shareholders?|investors?|earnings|revenue|profits?|quarterly|ipo|nasdaq|nyse|"
                         r"wall street|market cap|market value|valuation|analysts?|upgrades?|downgrades?|dividends?|buybacks?|merger|"
                         r"acquisition|acquires|takeover|layoffs?|job cuts|banks?|banking|lenders?|deposits|loans|credit cards?|"
                         r"interest rates?|inflation|bonds?|yields|central bank|antitrust|stock market|sell-?off|price target|chipmaker|"
                         r"billion|trillion|ceo|chief executive|mortgages?|mortgage rates|housing market|home prices|tariffs?|recession|jobs report|"
                         r"unemployment|payrolls|gdp|federal reserve|treasury yields|exchange rates?)\b")
_AUTO_CTX = re.compile(r"(?i)\b(?:automaker|vehicles?|cars?|trucks?|ev|evs|recall|f-150|mustang|bronco|dealers?|shares|stock|"
                       r"earnings|plant|factory|uaw)\b")
_OIL_CTX = re.compile(r"(?i)\b(?:oil|crude|gas|petroleum|refiner\w*|lng|energy|shares|stock|drilling|barrels?|north sea|fuel)\b")
_PAY_CTX = re.compile(r"(?i)\b(?:mastercard|payments?|card|cards|cardholders?|network|transactions?|shares|stock|fees?|swipe|"
                      r"earnings|antitrust|fintech)\b")
_BANK_CTX = re.compile(r"(?i)\b(?:bank|banks|banking|card|cards|credit|account|accounts|customers|deposits?|loans?|mortgage|"
                       r"atm|branch|branches|ink|sapphire|freedom|shares|stock|earnings)\b")


def _rx(p):
    return re.compile(p)


# ---------------------------------------------------------------------------------------------- dictionaries
# (hashtag, ticker or None, [(pattern, gate)])  gate: None | "crypto" | "fin" | "auto" | "oil" | "pay" | "bank"
COINS = [
    ("#BitcoinCash", "BCH", [(r"\bBitcoin Cash\b", None), (r"\bBCH\b", "crypto")]),
    ("#Bitcoin", "BTC", [(r"\b[Bb]itcoins?\b(?! Cash)", None), (r"\bBTC\b", None)]),
    ("#Ethereum", "ETH", [(r"\bEthereum\b", None), (r"\bEther\b", "crypto"), (r"\bETH\b(?! Zurich| Z\u00fcrich)", "crypto")]),
    ("#Solana", "SOL", [(r"\bSolana\b", None)]),
    ("#XRP", "XRP", [(r"\bXRP\b", None), (r"\bRipple\b", "crypto")]),
    ("#Dogecoin", "DOGE", [(r"\b[Dd]ogecoin\b", None), (r"\$DOGE\b", None)]),          # never bare DOGE (the US agency)
    ("#Cardano", "ADA", [(r"\bCardano\b", None)]),
    ("#BNB", "BNB", [(r"\bBNB\b", None)]),
    ("#Tether", "USDT", [(r"\bUSDT\b", None), (r"\bTether\b", "crypto")]),
    ("#USDC", "USDC", [(r"\bUSDC\b", None), (r"\bUSD Coin\b", None)]),
    ("#Chainlink", "LINK", [(r"\bChainlink\b", None)]),
    ("#Avalanche", "AVAX", [(r"\bAVAX\b", None), (r"\bAvalanche\b", "crypto")]),
    ("#Litecoin", "LTC", [(r"\bLitecoin\b", None), (r"\bLTC\b", "crypto")]),
    ("#Polkadot", "DOT", [(r"\bPolkadot\b", None)]),
    ("#Sui", "SUI", [(r"\bSui\b", "crypto"), (r"\bSUI\b", "crypto")]),
    ("#Toncoin", "TON", [(r"\bToncoin\b", None), (r"\bTON\b", "crypto")]),
    ("#ShibaInu", "SHIB", [(r"\bSHIB\b", None), (r"\bShiba Inu\b", "crypto")]),
    ("#Tron", "TRX", [(r"\bTRX\b", None), (r"\bTron\b", "crypto")]),
    ("#Stellar", "XLM", [(r"\bXLM\b", None), (r"\bStellar\b", "crypto")]),
    ("#Monero", "XMR", [(r"\bMonero\b", None), (r"\bXMR\b", None)]),
    ("#Hyperliquid", "HYPE", [(r"\bHyperliquid\b", None)]),
    ("#Uniswap", "UNI", [(r"\bUniswap\b", None)]),
    ("#Aave", "AAVE", [(r"\bAave\b", None)]),
    ("#Arbitrum", "ARB", [(r"\bArbitrum\b", None)]),
    ("#Pepe", "PEPE", [(r"\$PEPE\b", None), (r"\bPEPE\b", "crypto")]),
]
# crypto-native companies: they make it a crypto story; ticker used only when no coin is named
CRYPTO_COS = [
    ("#Coinbase", "COIN", [(r"\bCoinbase\b", None)]),
    ("#Binance", None, [(r"\bBinance\b", None)]),
    ("#Kraken", None, [(r"\bKraken\b", "crypto")]),
    ("#MicroStrategy", "MSTR", [(r"\bMicroStrategy\b", None), (r"\bStrategy\b(?= Inc| \(MSTR\))", None)]),
    ("#Circle", "CRCL", [(r"\bCircle Internet\b", None), (r"\bCircle\b", "crypto")]),
    ("#Bybit", None, [(r"\bBybit\b", None)]),
    ("#OKX", None, [(r"\bOKX\b", None)]),
    ("#FTX", None, [(r"\bFTX\b", None)]),
    ("#Gemini", None, [(r"\bGemini\b(?= exchange| crypto)", None)]),
    ("#Bitfinex", None, [(r"\bBitfinex\b", None)]),
]
STOCKS = [
    ("#Apple", "AAPL", [(r"(?<!Big )\bApple\b(?!s|\s+(?:pie|juice|cider|orchards?|trees?|picking|harvest|growers?|farms?|festival|blossoms?|seeds?|sauce))", None)]),
    ("#Microsoft", "MSFT", [(r"\bMicrosoft\b", None)]),
    ("#Nvidia", "NVDA", [(r"\bNvidia\b|\bNVIDIA\b", None)]),
    ("#Amazon", "AMZN", [(r"(?<!the )(?<!The )\bAmazon\b(?!\s+(?:rainforest|River|river|basin|Basin|jungle|forest|region|tribes?|deforestation|fires?))", None)]),
    ("#Google", "GOOGL", [(r"\bGoogle\b|\bAlphabet\b", None)]),
    ("#Meta", "META", [(r"\bMeta Platforms\b|\bMeta\b(?![- ]analys)", None)]),
    ("#Tesla", "TSLA", [(r"(?<!Nikola )\bTesla\b", None)]),
    ("#Netflix", "NFLX", [(r"\bNetflix\b", None)]),
    ("#Broadcom", "AVGO", [(r"\bBroadcom\b", None)]),
    ("#AMD", "AMD", [(r"\bAMD\b|\bAdvanced Micro Devices\b", None)]),
    ("#Intel", "INTC", [(r"\bIntel Corp\b", None), (r"\bIntel\b(?!ligence)", "fin")]),
    ("#Oracle", "ORCL", [(r"\bOracle\b(?! of)", "fin")]),
    ("#Salesforce", "CRM", [(r"\bSalesforce\b", None)]),
    ("#Palantir", "PLTR", [(r"\bPalantir\b", None)]),
    ("#SuperMicro", "SMCI", [(r"\bSuper Micro\b|\bSupermicro\b", None)]),
    ("#TSMC", "TSM", [(r"\bTSMC\b|\bTaiwan Semiconductor\b", None)]),
    ("#IBM", "IBM", [(r"\bIBM\b", None)]),
    ("#Qualcomm", "QCOM", [(r"\bQualcomm\b", None)]),
    ("#Micron", "MU", [(r"\bMicron\b", "fin")]),
    ("#Adobe", "ADBE", [(r"\bAdobe\b", None)]),
    ("#Uber", "UBER", [(r"\bUber\b", None)]),
    ("#Airbnb", "ABNB", [(r"\bAirbnb\b", None)]),
    ("#Disney", "DIS", [(r"\bDisney\b", None)]),
    ("#Walmart", "WMT", [(r"\bWalmart\b", None)]),
    ("#Costco", "COST", [(r"\bCostco\b", None)]),
    ("#HomeDepot", "HD", [(r"\bHome Depot\b", None)]),
    ("#Nike", "NKE", [(r"\bNike\b", "fin")]),
    ("#Starbucks", "SBUX", [(r"\bStarbucks\b", None)]),
    ("#McDonalds", "MCD", [(r"\bMcDonald[\u2019']?s\b", None)]),
    ("#CocaCola", "KO", [(r"\bCoca-Cola\b|\bCoca Cola\b", None)]),
    ("#PepsiCo", "PEP", [(r"\bPepsiCo\b|\bPepsi\b", None)]),
    ("#Boeing", "BA", [(r"\bBoeing\b", None)]),
    ("#Lockheed", "LMT", [(r"\bLockheed Martin\b|\bLockheed\b", None)]),
    ("#Northrop", "NOC", [(r"\bNorthrop Grumman\b|\bNorthrop\b", None)]),
    ("#RTX", "RTX", [(r"\bRTX\b|\bRaytheon\b", None)]),
    ("#GEAerospace", "GE", [(r"\bGE Aerospace\b|\bGeneral Electric\b", None)]),
    ("#Ford", "F", [(r"\bFord Motor\b", None), (r"(?<![A-Z][a-z] )(?<![A-Z][a-z]{2} )(?<![A-Z][a-z]{3} )(?<![A-Z][a-z]{4} )(?<![A-Z][a-z]{5} )(?<![A-Z][a-z]{6} )(?<![A-Z][a-z]{7} )\bFord\b(?! Foundation| Island| Field| Theatre| Theater)", "auto")]),
    ("#GM", "GM", [(r"\bGeneral Motors\b", None), (r"\bGM\b", "auto")]),
    ("#Exxon", "XOM", [(r"\bExxonMobil\b|\bExxon Mobil\b|\bExxon\b", None)]),
    ("#Chevron", "CVX", [(r"\bChevron\b", None)]),
    ("#Shell", "SHEL", [(r"\bShell plc\b", None), (r"\bShell\b", "oil")]),
    ("#BP", "BP", [(r"\bBP\b(?! levels| readings?)", "oil")]),
    ("#Pfizer", "PFE", [(r"\bPfizer\b", None)]),
    ("#Moderna", "MRNA", [(r"\bModerna\b", None)]),
    ("#EliLilly", "LLY", [(r"\bEli Lilly\b", None)]),
    ("#NovoNordisk", "NVO", [(r"\bNovo Nordisk\b", None)]),
    ("#JNJ", "JNJ", [(r"\bJohnson & Johnson\b|\bJohnson and Johnson\b|\bJ&J\b", None)]),
    ("#UnitedHealth", "UNH", [(r"\bUnitedHealth\b", None)]),
    ("#ATT", "T", [(r"\bAT&T\b|\bAT&amp;T\b", None)]),
    ("#Verizon", "VZ", [(r"\bVerizon\b", None)]),
    ("#TMobile", "TMUS", [(r"\bT-Mobile\b", None)]),
    ("#Comcast", "CMCSA", [(r"\bComcast\b", None)]),
    ("#Visa", "V", [(r"\bVisa Inc\b", None), (r"\bVisa\b", "pay")]),
    ("#Mastercard", "MA", [(r"\bMastercard\b", None)]),
    ("#PayPal", "PYPL", [(r"\bPayPal\b", None)]),
    ("#SoFi", "SOFI", [(r"\bSoFi\b", None)]),
    ("#Robinhood", "HOOD", [(r"\bRobinhood\b", None)]),
    ("#PaloAlto", "PANW", [(r"\bPalo Alto Networks\b", None)]),
    ("#CrowdStrike", "CRWD", [(r"\bCrowdStrike\b", None)]),
    ("#Shopify", "SHOP", [(r"\bShopify\b", None)]),
    ("#Spotify", "SPOT", [(r"\bSpotify\b", None)]),
    ("#Dell", "DELL", [(r"\bDell Technologies\b", None), (r"\bDell\b", "fin")]),
    ("#Caterpillar", "CAT", [(r"\bCaterpillar\b", "fin")]),
    ("#FedEx", "FDX", [(r"\bFedEx\b", None)]),
    ("#Alibaba", "BABA", [(r"\bAlibaba\b", None)]),
    ("#Tencent", None, [(r"\bTencent\b", None)]),
    ("#Toyota", "TM", [(r"\bToyota\b", None)]),
    ("#Sony", "SONY", [(r"\bSony\b", None)]),
    ("#CoreWeave", "CRWV", [(r"\bCoreWeave\b", None)]),
    ("#BerkshireHathaway", None, [(r"\bBerkshire Hathaway\b", None)]),
    ("#TrumpMedia", "DJT", [(r"\bTrump Media\b", None)]),
    ("#BlackRock", "BLK", [(r"\bBlackRock\b", None)]),
    ("#Samsung", None, [(r"\bSamsung\b", None)]),
]
BANKS = [
    ("#JPMorgan", "JPM", [(r"\bJPMorgan\b|\bJP Morgan\b|\bJ\.P\. Morgan\b|\bJ\.P\.Morgan\b", None), (r"\bChase\b", "bank")]),
    ("#BankOfAmerica", "BAC", [(r"\bBank of America\b|\bBofA\b", None)]),
    ("#WellsFargo", "WFC", [(r"\bWells Fargo\b", None)]),
    ("#GoldmanSachs", "GS", [(r"\bGoldman Sachs\b|\bGoldman\b", None)]),
    ("#MorganStanley", "MS", [(r"\bMorgan Stanley\b", None)]),
    ("#Citigroup", "C", [(r"\bCitigroup\b|\bCitibank\b", None), (r"\bCiti\b", "bank")]),
    ("#USBank", "USB", [(r"\bU\.?S\.? Bancorp\b", None)]),
    ("#PNC", "PNC", [(r"\bPNC\b", None)]),
    ("#Truist", "TFC", [(r"\bTruist\b", None)]),
    ("#CapitalOne", "COF", [(r"\bCapital One\b", None)]),
    ("#Schwab", "SCHW", [(r"\bCharles Schwab\b", None), (r"(?<!Klaus )\bSchwab\b", "fin")]),
    ("#AmericanExpress", "AXP", [(r"\bAmerican Express\b|\bAmex\b", None)]),
    ("#StateStreet", "STT", [(r"\bState Street\b", "fin")]),
    ("#BNYMellon", "BK", [(r"\bBNY Mellon\b|\bBNY\b", None)]),
    ("#HSBC", "HSBC", [(r"\bHSBC\b", None)]),
    ("#Barclays", "BCS", [(r"\bBarclays\b", None)]),
    ("#UBS", "UBS", [(r"\bUBS\b", None)]),
    ("#DeutscheBank", "DB", [(r"\bDeutsche Bank\b", None)]),
    ("#Santander", "SAN", [(r"\bSantander\b", "fin")]),
    ("#Jefferies", "JEF", [(r"\bJefferies\b", None)]),
    ("#CreditSuisse", None, [(r"\bCredit Suisse\b", None)]),
    ("#BNPParibas", None, [(r"\bBNP Paribas\b", None)]),
    ("#Lloyds", None, [(r"\bLloyds Banking\b|\bLloyds Bank\b", None)]),
    ("#NatWest", None, [(r"\bNatWest\b", None)]),
    ("#SVB", None, [(r"\bSilicon Valley Bank\b|\bSVB\b", None)]),
    ("#WesternAlliance", "WAL", [(r"\bWestern Alliance\b", None)]),
    ("#Zions", "ZION", [(r"\bZions\b", None)]),
    ("#KeyBank", "KEY", [(r"\bKeyCorp\b|\bKeyBank\b", None)]),
    ("#FifthThird", "FITB", [(r"\bFifth Third\b", None)]),
    ("#AllyFinancial", "ALLY", [(r"\bAlly Financial\b|\bAlly Bank\b", None)]),
]
CENTRAL = [
    ("#FederalReserve", [(r"\bFederal Reserve\b|\bFOMC\b", None), (r"\bFed\b", "fin"), (r"\bPowell\b", "fin")], ["#Fed", "#InterestRates"]),
    ("#ECB", [(r"\bECB\b|\bEuropean Central Bank\b", None)], ["#InterestRates", "#Euro"]),
    ("#BankOfEngland", [(r"\bBank of England\b|\bBoE\b", None)], ["#InterestRates", "#UKEconomy"]),
    ("#BankOfJapan", [(r"\bBank of Japan\b|\bBoJ\b", None)], ["#Yen", "#InterestRates"]),
]
# (hashtags, proxy ticker, pattern) - indices and commodities; proxy cashtag only when no company/coin is the subject
PROXIES = [
    (["#SP500", "#StockMarket"], "SPY", r"\bS&P 500\b|\bS&amp;P 500\b|\bS&P\b(?! Global)"),
    (["#Nasdaq", "#TechStocks"], "QQQ", r"\bNasdaq\b(?!\s*:)(?! listing)"),
    (["#DowJones", "#StockMarket"], "DIA", r"\bDow Jones\b|\bthe Dow\b|\bThe Dow\b"),
    (["#Russell2000", "#SmallCaps"], "IWM", r"\bRussell 2000\b"),
    (["#Gold", "#GoldPrice"], "GLD", r"(?i)\bgold prices?\b|\bprice of gold\b|\bgold futures\b|\bspot gold\b|\bbullion\b|\bgold (?:hits|rises|falls|jumps|slips|climbs|record)"),
    (["#Silver", "#Commodities"], "SLV", r"(?i)\bsilver prices?\b|\bspot silver\b|\bsilver futures\b"),
    (["#OilPrices", "#Oil"], "USO", r"(?i)\boil prices?\b|\bcrude (?:oil )?(?:prices?|futures|rises|falls|jumps|slips|climbs|gains|drops|inventor\w+)\b|\bBrent\b|\bWTI\b|\bOPEC\+?|\boil futures\b|\bprice of oil\b"),
    (["#NaturalGas", "#Energy"], "UNG", r"(?i)\bnatural gas prices?\b|\bgas futures\b|\bHenry Hub\b"),
    (["#StockMarket", "#WallStreet"], "SPY", r"\bWall Street\b(?! Journal)|(?i:\bstock market\b|\bU\.?S\.? (?:stocks|shares|equities)\b|\bstocks (?:fell|rose|rallied|slid|tumbled|surged|opened|closed|sank|jumped)\b)"),
    (["#Bonds", "#Treasury"], "TLT", r"(?i)\btreasury yields?\b|\bbond yields?\b|\b10-year (?:yield|treasury|note)\b|\btreasuries\b"),
]
# (hashtag, pattern) topic tags matching the story's actual angle
ANGLES_FIN = [
    ("#Earnings", r"(?i)\bearnings\b|\bquarterly (?:results|profit|revenue)\b|\bEPS\b|\bbeats? estimates\b|\bmiss(?:es|ed)? estimates\b|\b(?:earnings|revenue|profit|full-year) guidance\b"),
    ("#IPO", r"\bIPO\b|(?i:\bgoes public\b|\binitial public offering\b)"),
    ("#Merger", r"(?i)\bmergers?\b|(?<!land )(?<!Land )\bacquisition (?:of|deal|talks|bid)\b|\bacquires\b|\bto acquire\b|\btakeover (?:bid|offer|deal|talks|battle|approach)\b|\bhostile takeover\b|\bbuyout\b"),
    ("#Layoffs", r"(?i)\blayoffs?\b|\bjob cuts\b|\bcut(?:s|ting)? \d[\d,]* jobs\b"),
    ("#InterestRates", r"(?i)\binterest rates?\b|\brate cuts?\b|\brate hikes?\b"),
    ("#Inflation", r"(?i)\binflation\b|\bconsumer prices\b|\bCPI\b"),
    ("#Recession", r"(?i)\brecession\b"),
    ("#Jobs", r"(?i)\bjobs report\b|\bpayrolls\b|\bunemployment\b|\bjob openings\b|\bjobless\b"),
    ("#MortgageRates", r"(?i)\bmortgage rates?\b"),
    ("#HousingMarket", r"(?i)\bhousing market\b|\bhome sales\b|\bhome prices\b|\bhousing starts\b"),
    ("#RealEstate", r"(?i)\breal estate\b|\bcommercial property\b"),
    ("#Tariffs", r"(?i)\btariffs?\b"),
    ("#BankRun", r"(?i)\bbank run\b|\brun on the bank\b|\bdeposit flight\b"),
    ("#BankFailure", r"(?i)\bbank (?:failure|collapse)\b|\bfailed bank\b|\bseized by (?:the )?FDIC\b"),
    ("#CreditCrisis", r"(?i)\bcredit (?:crisis|crunch)\b|\bdebt crisis\b"),
    ("#Debt", r"(?i)\bsovereign debt\b|\bdebt market\b|\bEurobonds?\b|\bdebt default\b|\bdefaulted on\b|\bsovereign default\b"),
    ("#Dividends", r"(?i)\bdividends?\b"),
    ("#Buyback", r"(?i)\bbuybacks?\b|\bshare repurchase\b"),
    ("#Antitrust", r"(?i)\bantitrust\b"),
    ("#Forex", r"(?i)\bforex\b|\bexchange rates?\b|\bthe dollar\b|\bthe yen\b|\bthe euro\b"),
    ("#ETF", r"\bETFs?\b"),
    ("#AIStocks", r"(?i)\bAI (?:stocks?|trade|rally|rebound|bubble)\b"),
]
ANGLES_CRYPTO = [
    ("#BitcoinETF", r"(?i)\b(?:spot )?bitcoin ETFs?\b"),
    ("#CryptoHack", r"(?i)\bhack(?:ed|ers?|s)?\b|\bexploit(?:ed|s)?\b|\bstolen\b|\bdrained\b|\bheist\b"),
    ("#CryptoRegulation", r"(?i)\bregulat\w*\b|\bSEC\b|\bbill\b|\blaw\b|\bban(?:s|ned)?\b|\blicen[cs]\w*\b|\boversight\b|\btracking\b|\bcompliance\b|\bsanction\w*\b"),
    ("#CryptoMining", r"(?i)\bmining\b|\bminers?\b|\bcrypto mine\b|\bhash ?rate\b"),
    ("#Stablecoins", r"(?i)\bstablecoins?\b"),
    ("#DeFi", r"\bDeFi\b|(?i:\bdecentrali[sz]ed finance\b)"),
    ("#Web3", r"(?i)\bweb3\b"),
    ("#NFT", r"\bNFTs?\b"),
    ("#CryptoMarket", r"(?i)\bsurg\w+|\brall\w+|\bplung\w+|\bcrash\w*|\ball-time high\b|\brecord high\b|\bsell-?off\b|\bprice\b"),
]
_CRYPTO_GENERIC = re.compile(r"(?i)\bcrypto(?:currency|currencies|s)?\b|\bstablecoins?\b|\bDeFi\b|\bweb3\b|\baltcoins?\b|\bmemecoins?\b")
# sector tags
TECH = {"#Apple", "#Microsoft", "#Nvidia", "#Amazon", "#Google", "#Meta", "#Tesla", "#Netflix", "#Broadcom", "#AMD", "#Intel", "#Oracle",
        "#Salesforce", "#Palantir", "#SuperMicro", "#TSMC", "#IBM", "#Qualcomm", "#Micron", "#Adobe", "#CoreWeave", "#Dell", "#Samsung"}
# explicit listing tickers written in the story: "(NYSE: JPM)", "Inc. (BDC)", "plc (JAZZ)"
_LISTED_RX = re.compile(r"\((?:NYSE|NASDAQ|Nasdaq|NYSE American|AMEX|TSX|LSE|OTC|OTCQX|CBOE)\s*:\s*([A-Z]{1,5})\)|"
                        r"(?:\bInc\.?|\bplc|\bPLC|\bN\.V\.)\s*\(([A-Z]{1,5})\)")
_NOT_TICKERS = {"CEO", "CFO", "USA", "US", "UK", "EU", "UN", "AI", "GDP", "SEC", "FBI", "IPO", "ETF", "LLC", "INC", "PLC", "LTD", "THE",
                "NEW", "AND", "FOR", "USD", "EUR", "GBP", "NATO", "WHO", "IMF", "OPEC", "FDIC", "FOMC", "ECB", "BOE", "BOJ", "CPI", "PCE"}

ALL_ENTITY_TAGS = {t for t, *_ in COINS + CRYPTO_COS + STOCKS + BANKS} | {c[0] for c in CENTRAL}
GENERIC_FIN_TAGS = {"#Crypto", "#CryptoNews", "#Cryptocurrency", "#StockMarket", "#Stocks", "#Investing", "#WallStreet", "#Banking",
                    "#Banks", "#Finance", "#Economy", "#Fed", "#Markets", "#CentralBank", "#TechStocks", "#Euro", "#Yen", "#UKEconomy",
                    "#Commodities", "#Energy", "#Treasury", "#Bonds", "#Gold", "#Oil", "#Silver", "#SmallCaps"}
GENERIC_FIN_TAGS |= {a for a, _ in ANGLES_FIN + ANGLES_CRYPTO} | {t for p in PROXIES for t in p[0]}
# every tag here is legal in x_tag_guard even when it joins 2-3 words (#BankOfAmerica, #CryptoNews, #InterestRates)
FINANCE_TAG_ALLOW = {t.lstrip("#") for t in ALL_ENTITY_TAGS | GENERIC_FIN_TAGS}
KNOWN_TICKERS = {tk for _, tk, _ in COINS + CRYPTO_COS + STOCKS + BANKS if tk} | {p[1] for p in PROXIES}

_COMPILED = {}


def _c(p):
    r = _COMPILED.get(p)
    if r is None:
        r = _COMPILED[p] = re.compile(p)
    return r


def _gate_ok(gate, text):
    if gate is None: return True
    return bool({"crypto": _CRYPTO_CTX, "fin": _FIN_STRICT, "auto": _AUTO_CTX, "oil": _OIL_CTX, "pay": _PAY_CTX, "bank": _BANK_CTX}[gate].search(text))


def _first_pos(pats, text):
    best = None
    for p, gate in pats:
        m = _c(p).search(text)
        if m and _gate_ok(gate, text) and (best is None or m.start() < best):
            best = m.start()
    return best


def _find(table, text):
    """[(pos, hashtag, ticker)] sorted by first mention."""
    out = []
    for tag, tk, pats in table:
        pos = _first_pos(pats, text)
        if pos is not None:
            out.append((pos, tag, tk))
    return sorted(out)


def clean_source_text(s):
    """Drop outlet credits ('via Bitcoin Magazine') so an outlet name never makes a story look like a crypto story."""
    s = re.sub(r"(?:^|\s)(?:via|Courtesy of)\s+[A-Z][\w .&'\u2019-]{0,48}[.]?\s*$", "", str(s or ""))
    return re.sub(r"\s*\|\s*via\s+.*$", "", s)


def is_cashtag(tok):
    return bool(CASHTAG_OK_RX.match(tok or ""))


def explicit_cashtags(text):
    """Uppercase $TICKER cashtags written in the story itself (never $100, never US$5)."""
    return [m.group(1) for m in CASHTAG_ANY_RX.finditer(text or "") if m.group(1).isupper() and m.group(0).count(".") == 0]


def listed_tickers(text):
    out = []
    for m in _LISTED_RX.finditer(text or ""):
        t = m.group(1) or m.group(2)
        if t and t not in _NOT_TICKERS and t not in out:
            out.append(t)
    return out


def strip_cashtags(text):
    """Body text: every cashtag becomes a bare ticker ('$BTC' -> 'BTC'), so the post's ONE cashtag lives in the tag line."""
    return CASHTAG_ANY_RX.sub(lambda m: m.group(0)[1:], str(text or ""))


def count_cashtags(text):
    return len({m.group(0).upper() for m in CASHTAG_ANY_RX.finditer(str(text or ""))})


def _llm_tag_ok(tag, text, detected):
    """A model-suggested hashtag is kept only when it is finance vocabulary we know, an entity we detected, or its words are in the story."""
    t = "#" + str(tag or "").lstrip("#").strip()
    if not re.fullmatch(r"#[A-Za-z][A-Za-z0-9]{1,17}", t): return None
    canon = {x.lower(): x for x in GENERIC_FIN_TAGS | detected}
    if t.lower() in canon: return canon[t.lower()]
    words = re.findall(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+", t[1:])
    low = text.lower()
    if words and all(w.lower() in low for w in words) and len(words) <= 2:
        return t
    return None


def plan(headline, body="", cat="", llm_tags=(), llm_cashtag=None):
    """Finance tag plan for one story, or None when the story is not about crypto / stocks / banks / finance.

    Returns {"required": [...], "extra": [...], "cashtag": "$X" | None, "kind": "crypto" | "equity" | "macro", "primary": bool}.
    required is ordered for the tag line and already contains the cashtag (never trimmed); extra is in priority order.
    """
    h = clean_source_text(headline)
    b = clean_source_text(body)
    text = (h + " \n " + b).strip()
    if not text: return None
    coins = _find(COINS, text)
    ccos = _find(CRYPTO_COS, text)
    crypto = bool(coins or ccos or _CRYPTO_GENERIC.search(h) or len(_CRYPTO_GENERIC.findall(b)) >= 2)
    stocks = _find(STOCKS, text)
    banks = _find(BANKS, text)
    centrals = []
    for tag, pats, assoc in CENTRAL:
        pos = _first_pos(pats, text)
        if pos is not None: centrals.append((pos, tag, assoc))
    centrals.sort()
    proxies = []
    for tags, tk, p in PROXIES:
        m = _c(p).search(text)
        if m: proxies.append((m.start(), tags, tk))
    proxies.sort()
    fin_angles = [t for t, p in ANGLES_FIN if _c(p).search(text)]
    crypto_angles = [t for t, p in ANGLES_CRYPTO if _c(p).search(text)] if crypto else []
    explicit = [t for t in explicit_cashtags(h + " " + b)] + listed_tickers(text)
    fin_ctx = bool(_FIN_STRICT.search(text))
    in_head = lambda pats_hit: any(p < len(h) for p, *_ in pats_hit)

    detected = {x[1] for x in coins + ccos + stocks + banks} | {x[1] for x in centrals}
    llm = []
    for t in (llm_tags or [])[:6]:
        ok = _llm_tag_ok(t, text, detected)
        if ok and ok.lower() not in {x.lower() for x in llm}: llm.append(ok)
    llm_ct = None
    if llm_cashtag:
        c = "$" + str(llm_cashtag).strip().lstrip("$").upper()
        tk = c[1:]
        detected_tk = {x[2] for x in coins + ccos + stocks + banks if x[2]}
        written = len(tk) >= 2 and tk not in _NOT_TICKERS and re.search(r"(?<![A-Za-z$])\$?%s(?![A-Za-z])" % re.escape(tk), h + " " + b)
        if is_cashtag(c) and (tk in explicit or tk in detected_tk or written):
            llm_ct = c

    if crypto:
        req = []
        coin_list = coins[:MAX_COINS]
        if not coin_list:
            coin_list = [(0, "#Bitcoin", "BTC")]           # Matt: every crypto post names a coin; Bitcoin is the bellwether people search
        if coins:
            ticker = coins[0][2]
        else:                                               # no coin named: the crypto company / stock in the story, else Bitcoin
            ticker = (next((x[2] for x in ccos if x[2]), None) or next((x[2] for x in sorted(stocks + banks) if x[2] and x[0] < len(h)), None)
                      or "BTC")
            req += [x[1] for x in (ccos or [x for x in sorted(stocks + banks) if x[0] < len(h)])[:1]]
        if req:                                             # "#Coinbase $COIN #Bitcoin ...": the cashtag sits next to its own name
            req.append("$" + ticker)
        for i, (_, tag, tk) in enumerate(coin_list):
            req.append(tag)
            if i == 0 and len(req) == 1: req.append("$" + ticker)
        req += CRYPTO_CORE
        extra = [x[1] for x in ccos[:2]] + crypto_angles[:2] + llm + [x[1] for x in stocks[:1] + banks[:1]] + ["#Blockchain", "#Investing"]
        prim = cat == "markets" or in_head(coins + ccos) or bool(_CRYPTO_GENERIC.search(h))
        return {"required": _dedupe(req), "extra": [t for t in _dedupe(extra) if t.lower() not in {r.lower() for r in req}],
                "lead": crypto_angles[:1], "cashtag": "$" + ticker, "kind": "crypto", "primary": prim, "cat": cat}

    eq = sorted(stocks + banks)
    primary = cat == "markets" or in_head(eq) or in_head(proxies) or in_head(centrals) or any(_c(p).search(h) for t, p in ANGLES_FIN)
    if eq and (fin_ctx or cat == "markets"):
        names = [x[1] for x in eq[:2]]
        tk = next((x[2] for x in eq if x[2]), None)
        own = [t for t in explicit if t not in KNOWN_TICKERS]        # a ticker written in the story ("Belden Inc. (BDC)") is the subject
        if llm_ct and llm_ct[1:] not in KNOWN_TICKERS and llm_ct[1:] not in own:
            own.append(llm_ct[1:])                                   # grounded above: the model's ticker is written in the story
        if own and (not tk or own[0] != tk):
            tk = own[0]
        ct = "$" + tk if tk else llm_ct
        is_bank = any(x[1] == names[0] for x in banks) and not own
        sector = "#Banking" if is_bank else ("#TechStocks" if names[0] in TECH else "#Stocks")
        req = [names[0]] + ([ct] if ct else [])
        if primary:
            req += names[1:2] + [sector] + fin_angles[:1]
        extra = (["#Banks", "#WallStreet", "#Finance"] if is_bank else ["#StockMarket", "#WallStreet", "#Investing"])
        extra = fin_angles[1:3] + [t for _, tags, _ in proxies[:2] for t in tags[:1]] + llm + [x[1] for x in centrals[:1]] + extra + ["#Stocks", "#Markets"]
        if not primary: extra = names[1:2] + fin_angles[:1] + llm[:1]
        return {"required": _dedupe(req), "extra": [t for t in _dedupe(extra) if t.lower() not in {r.lower() for r in req}],
                "cashtag": ct, "kind": "equity", "primary": primary, "cat": cat}

    if cat != "markets":                    # outside the markets beat a macro tag needs the finance angle in the headline itself
        centrals = [x for x in centrals if x[0] < len(h)]
        proxies = [x for x in proxies if x[0] < len(h)]
        fin_angles = [t for t, p in ANGLES_FIN if _c(p).search(h)] if _FIN_STRICT.search(h) else []
    macro_tags = []
    for _, tag, assoc in centrals[:1]:
        macro_tags += [tag] + assoc
    for _, tags, _tk in proxies[:2]:
        macro_tags += tags
    macro_tags += fin_angles
    if explicit and cat == "markets" and fin_ctx:
        ct = "$" + explicit[0]
        req = [ct] + _dedupe(macro_tags)[:2] + ["#Stocks"]
        return {"required": _dedupe(req), "extra": llm + ["#StockMarket", "#Investing", "#WallStreet"], "cashtag": ct, "kind": "equity",
                "primary": True, "cat": cat}
    if not macro_tags or not (fin_ctx or proxies or centrals or cat == "markets"):
        if llm_ct and cat == "markets":
            return {"required": [llm_ct] + llm[:2], "extra": ["#Stocks", "#Investing"], "cashtag": llm_ct, "kind": "equity", "primary": True,
                    "cat": cat}
        return None
    ct = ("$" + proxies[0][2]) if proxies and not centrals else None
    macro_tags = _dedupe(macro_tags)
    req = macro_tags[:1] + ([ct] if ct else []) + macro_tags[1:3 if primary else 2]
    extra = macro_tags[3:] + llm + (["#Economy", "#Markets", "#Investing", "#Finance"] if primary else [])
    return {"required": _dedupe(req), "extra": [t for t in _dedupe(extra) if t.lower() not in {r.lower() for r in req}],
            "cashtag": ct, "kind": "macro", "primary": primary, "cat": cat}


def _dedupe(xs):
    out, seen = [], set()
    for x in xs:
        if x and x.lower() not in seen:
            seen.add(x.lower()); out.append(x)
    return out


def merge(fin, base, max_tokens=MAX_TOKENS, max_hashtags=MAX_HASHTAGS):
    """(tags, n_required): finance required first (with the one cashtag), then the story's first place tag, then finance extras,
    then the rest of the base tags. Never more than one cashtag, never more than max_hashtags hashtags."""
    req = list(fin["required"])
    out, seen = [], set()
    cash = 0
    def add(t):
        nonlocal cash
        if not t or t.lower() in seen: return
        if t.startswith("$"):
            if cash >= 1 or not is_cashtag(t): return
            cash += 1
        elif sum(1 for x in out if x.startswith("#")) >= max_hashtags:
            return
        if len(out) >= max_tokens: return
        seen.add(t.lower()); out.append(t)
    for t in req: add(t)
    n_req = len(out)
    for t in fin.get("lead") or []: add(t)                     # the story's crypto angle (#CryptoHack) right behind the required block
    base = [t for t in base if not t.startswith("$")]
    place = base[:1]
    generic = {"#breakingnews", "#worldnews", "#news", "#alert", "#headlines", "#marketalert", "#global"}
    if fin.get("primary"):
        for t in place:
            if t.lower() not in generic: add(t)
        if fin.get("cat") not in (None, "", "markets"):          # a cyber / scandal / crime story keeps its own beat tags too
            for t in [x for x in base[1:] if x.lower() not in generic][:2]: add(t)
        for t in fin["extra"]: add(t)
        for t in base: add(t) if t.lower() not in generic else None
    else:
        for t in base[:3]: add(t)
        for t in fin["extra"]: add(t)
        for t in base: add(t)
    for t in ("#Finance", "#Markets", "#Investing", "#BreakingNews", "#News"):
        if len(out) >= 5: break
        add(t)
    return out, n_req
