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
    failed = lambda L=L, live=100, bt=bt, res=None, m=ok: [n for n, p, _ in advice.buy_checks(L, live, bt, res, m, S, day) if not p]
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
