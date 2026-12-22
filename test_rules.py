import numpy as np
import pandas as pd

import contracts
import rules

S = dict(rules.DEFAULTS)


def prices(n=1200, seed=1):
    c = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0.0006, 0.015, n)))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.005, "Low": np.minimum(o, c) * 0.995, "Close": c},
                        index=pd.bdate_range(end="2026-12-03", periods=n))


def test_levels_math():
    L = rules.levels(rules.indicators(prices()).iloc[-1], S)
    assert L["stop"] < L["buy"] < L["sell"]
    assert abs((L["sell"] - L["buy"]) - 2 * (L["buy"] - L["stop"])) < 0.02
    assert L["shares"] * (L["buy"] - L["stop"]) <= 100.0001
    assert L["shares"] * L["buy"] <= 2500.0001


def test_no_lookahead():
    """Corrupting future prices must not change trades that were already closed."""
    df = prices()
    cut = df.index[-200]
    df2 = df.copy()
    df2.loc[df2.index > cut] *= 3
    a, b = (rules.backtest(rules.indicators(x), S)["log"] for x in (df, df2))
    a, b = (x[x["Exit date"] <= cut.date()] for x in (a, b))
    assert len(a) > 3
    pd.testing.assert_frame_equal(a, b)


def test_fills_are_on_the_bar():
    df = rules.indicators(prices())
    for t in rules.backtest(df, S)["log"].itertuples():
        bar = df.loc[pd.Timestamp(t[2])]
        assert bar.Low * 0.99 <= t.Exit <= bar.High


def test_company_names():
    assert contracts.norm("THE BOEING COMPANY") == contracts.norm("Boeing Company (The)")
    assert contracts.norm("LOCKHEED MARTIN CORP") == contracts.norm("Lockheed Martin Corporation")


def test_implied_vol_round_trip():
    import options
    price = options.BS(100, 95, 30 / 365, 0.04, 0.45).put_price()
    assert abs(options.implied_vol("put", price, 100, 95, 30 / 365, 0.04) - 0.45) < 1e-4


def test_expiry_ends_before_results():
    import datetime as d
    import options
    today = d.date(2026, 12, 7)
    dates = ["2026-12-18", "2027-01-08", "2027-01-15", "2027-02-19"]
    assert options.expiry(dates, d.date(2027, 2, 4), today) == d.date(2027, 1, 8)
    assert options.expiry(dates, d.date(2027, 1, 5), today) is None


def test_holding_verdicts():
    import advice
    df = rules.indicators(prices())
    L = rules.levels(df.iloc[-1], S)
    trail = advice.holding(df, 1, L, S)[2]
    at = lambda live, avg, sell=1e6: advice.holding(df.assign(SMA200=avg), live, {**L, "sell": sell}, S)
    assert at(99, 100)[0] == "SELL" and at(99, 100, sell=98)[0] == "SELL"
    assert at(trail + 1, trail - 5)[0] == "HOLD" and "Warning" not in at(trail + 1, trail - 5)[1]
    assert at(trail - 1, trail - 5)[0] == "HOLD" and "Warning" in at(trail - 1, trail - 5)[1]
    assert at(trail + 1, trail - 5, sell=trail)[0] == "TRIM"


def test_buy_checks_block_on_each_rule():
    import datetime as d
    import advice
    L = {"uptrend": True, "close": 100, "buy": 98, "stop": 90, "sell": 114, "shares": 5}
    bt, ok, day = {"return": 5, "trades": 9}, {"verdict": "new entry allowed"}, d.date(2026, 12, 7)
    news = lambda a: {"answer": a, "serious": [], "bad": ["recall"], "good": ["approval"], "sell": []}
    failed = lambda L=L, live=100, bt=bt, res=None, m=ok, n="quiet", y=5: [
        c for c, p, _ in advice.buy_checks(L, live, bt, res, m, S, news(n), {"year": y, "fund_year": 9}, day) if not p]
    assert all(failed(n=a) == ["News"] for a in ("serious", "bad", "unknown")) and failed(n="mixed") == failed(n="good") == []
    assert failed(y=-1) == failed(y=None) == ["Up over the past year"]
    assert failed() == []
    assert failed(res=d.date(2026, 12, 14)) == ["No results soon"] and failed(res=d.date(2026, 12, 15)) == []
    assert failed(m={"verdict": "reduce only"}) == failed(m=None) == ["Market allows new buys"]
    assert failed(live=89) == ["Above the stop"] and failed(bt={"return": 0, "trades": 0}) == ["Rule made money"]
    assert failed(L=None) == ["Stop price"]


def test_tax_note():
    import datetime as d
    import advice
    n = advice.tax_note(10, 5, 1000, d.date(2026, 12, 4))
    assert "$5,000 loss" in n and "$660" in n and "carries forward" in n and "January 4, 2027" in n
    assert advice.tax_note(5, 10, 100) is None


def test_saved_data_falls_back_to_starter_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(rules, "HERE", tmp_path)
    (tmp_path / "seed").mkdir()
    (tmp_path / "seed" / "x.json").write_text('{"from": "seed"}')
    assert rules.load_data("x.json") == {"from": "seed"} and rules.load_data("y.json") is None
    rules.save_data("x.json", {"from": "data"})
    assert rules.load_data("x.json") == {"from": "data"} and len(list((tmp_path / "data").iterdir())) == 1


def test_old_market_check_is_not_used(monkeypatch):
    import datetime as d
    import market
    for age, usable in ((0, True), (4, True), (5, False)):
        monkeypatch.setattr(market, "load", lambda: {"date": str(d.date.today() - d.timedelta(days=age))})
        assert bool(market.current()) == usable


def frame_with_live(seed=1, live=None):
    df = rules.indicators(prices(seed=seed))
    df.attrs["live"] = live or float(df.Close.iloc[-1])
    return df


def test_holdings_review_and_cleaning():
    import datetime as d
    import holdings as h
    df = frame_with_live()
    live, day = df.attrs["live"], d.date(2026, 12, 22)
    raw = [["abc", 10, live + 5, "2025-01-02", True], ["ABC", 1, live - 5, "2026-12-10", True], ["ABC", 2, live + 5, None, False],
           ["ABC", 1, df.High.max() * 10, None, True], ["bad ticker!", 1, 1, None, True], ["ABC", None, 3, None, True], [None, None, None, None, None]]
    lots, bad = h.clean(h.frame(raw))
    assert len(lots) == 4 and bad == 2 and lots[0]["Ticker"] == "ABC"
    R = h.review(lots, {"ABC": df}, S, day)
    assert abs(R["Gain or loss"][0] + 50) < 1e-6 and R["Rebuy from"][0] == d.date(2027, 1, 22) and R.Held[0] == "over a year"
    assert "last 30 days" in R.Note[0] and R.Held[1] == "a year or less"
    assert R["Rebuy from"][1] is None and R["Rebuy from"][2] is None  # a gain, and a loss in an IRA
    assert "total you paid" in R.Note[3]


def test_tax_use():
    import holdings as h
    assert h.tax_use(5000, 1000, 22) == {"offset": 1000, "other": 3000, "saves": 660, "carry": 1000}
    assert h.tax_use(500, 0, 22) == {"offset": 0, "other": 500, "saves": 110, "carry": 0}
    assert h.tax_use(500, -3000, 22) == {"offset": 0, "other": 0, "saves": 0, "carry": 500}


def test_track_record():
    import datetime as d
    import track
    hist = {"2026-06-01": ["A"], "2026-06-02": ["A", "B"], "2026-09-01": ["A"]}
    assert track.picks(hist) == [(d.date(2026, 6, 1), "A"), (d.date(2026, 6, 2), "B"), (d.date(2026, 9, 1), "A")]
    a, b, f = frame_with_live(1), frame_with_live(2), frame_with_live(3)
    R = track.record(hist, {"A": a, "B": b, "SPY": f}, S, d.date(2026, 12, 3))
    x = R.iloc[0]
    assert len(R) == 3 and abs(x["Stock %"] - (a.attrs["live"] / a.Close["2026-06-01"] - 1) * 100) < 1e-9
    assert abs(x["S&P 500 fund %"] - (f.attrs["live"] / f.Close["2026-06-01"] - 1) * 100) < 1e-9
    i = a.index.get_loc("2026-06-01")
    L, later = rules.levels(a.iloc[i], S), a.iloc[i + 1:]
    drop, jump = later.copy(), later.copy()
    drop.iloc[0, :4] = L["stop"] * 0.9
    assert track.trade(pd.concat([a.iloc[:i + 1], drop]), i, S)[0] == "Stopped out"
    jump.iloc[:, :4] = L["sell"] * 2
    assert track.trade(pd.concat([a.iloc[:i + 1], jump]), i, S) == ("Never filled", None)
    jump.iloc[0, :4] = L["buy"] * 0.999
    assert track.trade(pd.concat([a.iloc[:i + 1], jump]), i, S)[0] == "Hit target"


def test_sector_limit():
    import report
    P = {}
    for seed in range(1, 100):
        x = frame_with_live(seed)
        L = report.plan(["X"], {"X": x}, S).get("X")
        if not L or rules.problem(L, S):
            continue
        rules.risk_check({"X": L}, S)
        if L["status"] == "BUY LIMIT" and rules.backtest(x, S)["return"] > 0 and x.attrs["live"] > L["stop"]:
            P["T" + chr(65 + len(P))] = x
    assert len(P) >= 3
    facts = lambda ts: {t: {"results": None, "sector": "Energy", "name": t} for t in ts}
    picks, skipped = report.choose([], None, list(P), P, {**S, "max_sector": 2}, facts)
    assert len(picks) == 2 and all("already has 2 from Energy" in w for w in skipped.values())
    unknown = lambda ts: {t: {"results": None, "sector": None, "name": t} for t in ts}
    assert len(report.choose([], None, list(P), P, {**S, "max_sector": 2}, unknown)[0]) == min(10, len(P))


def test_backup_facts_when_yahoo_refuses(monkeypatch):
    import datetime as d
    import info
    class No:
        def __init__(self, t): pass
        def __getattr__(self, n): raise RuntimeError("401")
    monkeypatch.setattr(info.yf, "Ticker", No)
    monkeypatch.setattr(info, "nasdaq_calendar", lambda *a: {})
    monkeypatch.setattr(info, "fmp_key", lambda: None)
    soon, past = str(d.date.today() + d.timedelta(days=5)), str(d.date.today() - d.timedelta(days=5))
    assert str(info.facts("X", {"results": soon, "sector": "Energy", "name": "X Co"})["results"]) == soon
    f = info.facts("X", {"results": past, "sector": "Energy", "name": "X Co"})
    assert f == {"results": None, "sector": "Energy", "name": "X Co"} and info.status["Yahoo company details"][0] is False


def page(text):
    """A statement page as the PDF reader gives it, with every character 6 points wide."""
    import re
    out = []
    for k, row in enumerate(text.strip("\n").split("\n")):
        words = [{"text": m.group(), "x0": m.start() * 6, "x1": m.end() * 6} for m in re.finditer(r"\S+", row)]
        if words:
            out.append({"mid": k * 12.0, "height": 9.0, "words": words, "text": " ".join(w["text"] for w in words)})
    return out


def test_statement_reader():
    import statement
    rows = statement.parse([page("""
Symbol    Description                  Quantity      Price     Market Value     Cost Basis     Gain/Loss
ACHR      ARCHER AVIATION                   300       7.50         2,250.00       1,836.00        414.00
APLD      APPLIED DIGITAL                    10      10.53           105.30         161.70       (56.40)
SWVXX     SCHWAB MONEY FUND                 100       1.00           100.00         100.00          0.00
AAPL      01/15/2027 Call 350                 1       4.00           400.00         300.00        100.00
Total                                                              2,855.30       2,397.70

Date        Symbol    Quantity      Price      Settle Amount
12/01/2026  MSFT             5     400.00         (2,000.00)
"""), page("""
Description                    Quantity        Price       Ending Value      Average Cost     Total Cost
                               Nov 30, 2026
APPLE INC (AAPL)                     10       341.00           3,410.00            200.00       2,000.00
NVIDIA CORP                           4       180.00             720.00            100.00         999.00
APPLIED DIGITAL (APLD)               10        10.53             105.30             16.17         161.70
""")], lambda: {"NVIDIA": "NVDA"})
    assert [(r["Ticker"], r["Shares"], r["Paid per share"]) for r in rows] == [
        ("ACHR", 300, 6.12), ("APLD", 10, 16.17), ("AAPL", 10, 200), ("NVDA", 4, 100)]
    assert "Check this" in rows[3]["How it was read"]


def test_statement_without_cost_or_text():
    import io
    import pypdfium2
    import pytest
    import statement
    rows = statement.parse([page("""
Securities Held     Symbol   Qty      Price      Mkt Value
Archer Aviation     ACHR     300      $7.50      $2,250.00
""")])
    assert rows[0]["Ticker"] == "ACHR" and rows[0]["Paid per share"] is None and "Type it in" in rows[0]["How it was read"]
    blank, f = pypdfium2.PdfDocument.new(), io.BytesIO()
    blank.new_page(600, 800)
    blank.save(f)
    for data, why in ((f.getvalue(), "scan"), (b"not a pdf", "couldn't be read")):
        with pytest.raises(statement.Unreadable, match=why):
            statement.read(data)


def test_headlines_are_read_correctly():
    import newscheck as n
    cases = [  # real headlines from December 2026, and made-up ones for the rare serious events
        ("NVDA", "NVIDIA Corporation", "S&P cuts Nvidia\u2019s credit rating, warns of another downgrade over China risks", "bad"),
        ("F", "Ford Motor Company", "Ford recalls over 340,000 US Mustangs over faulty passenger airbags", "bad"),
        ("INTC", "Intel Corporation", "Wells Fargo Just Cut Its Intel Target From $80 to $50", "bad"),
        ("UNH", "UnitedHealth Group", "UnitedHealth wins dismissal of DOJ Medicare fraud case", "good"),
        ("AMTM", "Amentum Holdings, Inc.", "Amentum surges on earnings beat and buyback program", "good"),
        ("LCID", "Lucid Group, Inc.", "Lucid Diagnostics (LUCD) Upgraded to Buy: Here's What You Should Know", "note"),
        ("APLD", "Applied Digital Corporation", "Applied Digital sues rival Nscale\u2019s CRO over alleged trade secret theft, FT says", "note"),
        ("PFE", "Pfizer, Inc.", "Is There A Risk Pfizer Stock Holders Are Missing?", "note"),
        ("ACHR", "Archer Aviation Inc.", "Archer Aviation Sinks 8%, Joby Down 7% as Air Taxi Selloff Deepens", "note"),
        ("XYZ", "Acme Corp", "Acme files for Chapter 11 bankruptcy protection", "serious"),
        ("XYZ", "Acme Corp", "Acme to restate 2025 financial results after audit", "serious"),
        ("XYZ", "Acme Corp", "SEC charges Acme and its former CFO", "serious")]
    for t, name, title, want in cases:
        assert n.judge(title, n.names(t, name), t)[0] == want, title
    assert not n.names("AMAT", "Applied Materials, Inc.").search("Applied Digital Raises Outlook")
    assert not n.names("SMCI", "Super Micro Computer, Inc.").search("Super Bowl ads")


def test_news_answer():
    import datetime as d
    import advice
    import newscheck as n
    x = lambda level, topic, **k: {"level": level, "topic": topic, "date": d.date(2026, 12, 1), "title": "", **k}
    ans = lambda s, f=(), seen=50: n.combine(s, list(f), d.date(2026, 11, 1), seen)["answer"]
    assert ans([x("bad", "recall")] * 5 + [x("good", "a"), x("good", "b")]) == "mixed"  # five stories, one event
    assert ans([x("bad", "recall")]) == "bad" and ans([x("bad", "recall"), x("good", "a")]) == "mixed"
    assert ans([x("serious", "fraud"), x("good", "a"), x("good", "b")]) == "serious"
    assert ans([]) == "quiet" and ans([], seen=0) == ans(None, seen=0) == "unknown"
    filed = [x("serious", "bankruptcy", item="1.03")]
    assert ans(None, filed) == "serious"
    assert advice.with_news("HOLD", "why", n.combine([], filed, None, 50))[0] == "SELL"
    v, why = advice.with_news("HOLD", "why", n.combine([x("serious", "fraud")], [], None, 50))
    assert v == "HOLD" and "Read the news first" in why
    assert "couldn't be checked" in advice.with_news("HOLD", "why", n.combine(None, None))[1]


def test_past_performance():
    import advice
    a, b = frame_with_live(1), frame_with_live(2)
    h = advice.history(a, b)
    then = a.Close[:a.index[-1] - pd.DateOffset(years=1)].iloc[-1]
    assert abs(h["year"] - (a.attrs["live"] / then - 1) * 100) < 1e-9 and h["worst"] < 0
    young = a.iloc[-220:]
    young.attrs["live"] = 1.0
    assert advice.history(young, None)["year"] is None


def test_symbol_search():
    import symbols
    text = """Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares
AAPL|Apple Inc. - Common Stock|Q|N|N|100|N|N
ACHRW|Archer Aviation Inc. - Warrants|Q|N|N|100|N|N
ZTEST|Test Stock|Q|Y|N|100|N|N
APLE|Apple Hospitality REIT, Inc. Common Shares|Q|N|N|100|N|N
F|Ford Motor Company Common Stock|Q|N|N|100|N|N
File Creation Time: 1222202612:00|||||||"""
    names = symbols.parse(text, 6, 3)
    assert names == {"AAPL": "Apple Inc.", "APLE": "Apple Hospitality REIT, Inc.", "F": "Ford Motor Company"}
    found = symbols.labels(names)
    assert found["F · Ford Motor Company"] == found["Ford Motor Company · F"] == "F"
    assert symbols.find("f", names) == "F" and symbols.find("apple", names) == "AAPL" and symbols.find("brk.b", names) == "BRK-B"


def test_accounts_off_without_secrets():
    import accounts
    assert not accounts.configured() and accounts.user() is None


def test_bad_news_keeps_a_stock_off_the_list():
    import report
    P = {}
    for seed in range(1, 100):
        x = frame_with_live(seed)
        L = report.plan(["X"], {"X": x}, S).get("X")
        if L and not rules.problem(L, S) and rules.backtest(x, S)["return"] > 0 and x.attrs["live"] > L["stop"]:
            P["T" + chr(65 + len(P))] = x
    assert len(P) >= 3
    facts = lambda ts: {t: {"results": None, "sector": None, "name": t} for t in ts}
    say = {"TA": "bad", "TB": "unknown"}
    news = lambda pairs: {t: {"answer": say.get(t, "quiet"), "serious": [], "bad": ["recall"], "good": []} for t, _ in pairs}
    picks, skipped = report.choose([], None, list(P), P, S, facts, news)
    assert "recall" in skipped["TA"] and "TA" not in picks and "couldn't be checked" in picks["TB"]["news"]
    assert "TA" in report.choose([], None, list(P), P, S, facts)[0]


def test_news_answers_are_reused(monkeypatch, tmp_path):
    import datetime as d
    import newscheck as n
    monkeypatch.setattr(rules, "HERE", tmp_path)
    calls = []
    sell = [{"level": "serious", "topic": "bankruptcy", "date": d.date(2026, 12, 1), "item": "1.03", "title": ""}]

    def one(t, name, today):
        calls.append(t)
        if t == "DOWN":
            raise OSError
        return [], today, 5
    monkeypatch.setattr(n, "headlines", one)
    monkeypatch.setattr(n, "filings", lambda t, today: sell if t == "SELL" else [])
    pairs = (("OK", "Ok"), ("SELL", "Sell"), ("DOWN", "Down"))
    first, again = n.check_many(pairs), n.check_many(pairs)
    assert again["OK"]["answer"] == "quiet" and again["SELL"]["sell"][0]["date"] == d.date(2026, 12, 1)
    assert first["DOWN"]["answer"] == "unknown" and calls.count("DOWN") == 2 and calls.count("OK") == 1  # a failure is tried again


def test_holdings_use_the_news():
    import datetime as d
    import holdings as h
    df = frame_with_live(1)
    df["SMA200"] = df.attrs["live"] / 2
    lots = [{"Ticker": "ABC", "Shares": 1.0, "Paid per share": 1.0, "Bought": None, "Taxable": True}]
    bad = {"answer": "bad", "serious": [], "bad": ["recall"], "good": [], "sell": []}
    R = h.review(lots, {"ABC": df}, S, news={"ABC": bad})
    assert R.Verdict[0] in ("HOLD", "TRIM") and "Read the news first" in R.Why[0]
    R = h.review(lots, {"ABC": df}, S, news={"ABC": {**bad, "sell": [{"date": d.date(2026, 12, 1), "topic": "bankruptcy"}]}})
    assert R.Verdict[0] == "SELL" and h.review(lots, {"ABC": df}, S).News[0] == ""


def test_missing_revenue_uses_the_last_known():
    import contracts as c
    row = lambda t, rev: {"ticker": t, "latest": 30.0, "prior": 20.0, "revenue": rev, "share": rev and 3000 / rev, "boost": rev and 1000 / rev, "suspect": False}
    got = c.fill_revenue([row("A", None), row("B", 200.0), row("C", None)], [row("A", 100.0), row("B", 999.0)], [row("A", 50.0)])
    assert got[0]["revenue"] == 100 and got[0]["share"] == 30 and got[0]["boost"] == 10 and got[0]["older_revenue"]
    assert got[1] == row("B", 200.0) and got[2]["revenue"] is None
    assert c.candidates(pd.DataFrame(got)).ticker.tolist() == ["A", "B"]
