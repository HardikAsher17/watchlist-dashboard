"""The trading rule. The dashboard, the backtest and the daily report all call levels()."""
import datetime as dt
import importlib.util
import json
import math
import threading
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

HERE = Path(__file__).parent
SKILLS = HERE / "skills"  # copied from the skill repos, see skills/licenses


def _load(name, path):
    """Import a script that ships inside a skill folder."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


sizer = _load("position_sizer", SKILLS / "position-sizer/scripts/position_sizer.py")
evaluator = _load("evaluate_backtest", SKILLS / "backtest-expert/scripts/evaluate_backtest.py")
risk = _load("trader_risk_check", SKILLS / "trader-risk/check.py")

DEFAULTS = {
    "account": 10000.0,        # account size, $
    "risk_pct": 1.0,           # % of account lost if the stop is hit
    "reward_risk": 2.0,        # target distance / stop distance
    "atr_mult": 2.0,           # stop distance in ATRs
    "min_target_pct": 10.0,    # smallest gain from buy limit to sell limit worth listing
    "max_position_pct": 25.0,  # trader-risk default
    "cash_buffer_pct": 10.0,   # trader-risk default
    "max_sector": 3,           # most stocks from one sector in the daily list
}
DOWNLOAD = threading.Lock()  # yfinance mixes up results when two downloads overlap
SLIPPAGE = 0.001   # 0.10% worse than the quoted price on every backtest fill
BACKTEST_YEARS = 3


def save_data(name, obj):
    """Write data/name in one step, so a page that is loading never reads half a file."""
    f = HERE / "data" / name
    f.parent.mkdir(exist_ok=True)
    tmp = f.with_name(f"{name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj))
    os.replace(tmp, f)


def load_data(name):
    """The latest saved copy, or the starter copy that ships with the code. None if there is neither."""
    for f in (HERE / "data" / name, HERE / "seed" / name):
        if f.exists():
            return json.loads(f.read_text())


def load_settings():
    f = HERE / "settings.json"
    return {**DEFAULTS, **(json.loads(f.read_text()) if f.exists() else {})}


def save_settings(s):
    (HERE / "settings.json").write_text(json.dumps(s, indent=2))


def ticker(text):
    """A US ticker as Yahoo writes it, or None."""
    t = str(text).strip().upper().replace(".", "-")
    return t if re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", t) else None


def load_watchlist():
    """The list you edited in the app, otherwise the starter list in watchlist.csv."""
    mine = load_data("watchlist.json")
    raw = mine if mine is not None else pd.read_csv(HERE / "watchlist.csv")["ticker"].dropna()
    return list(dict.fromkeys(filter(None, map(ticker, raw))))


def fetch(tickers):
    """Daily bars, split-adjusted but not dividend-adjusted, so levels match a normal price chart."""
    with DOWNLOAD:
        raw = yf.download(tickers, period="5y", auto_adjust=False, group_by="ticker", progress=False)
    now = dt.datetime.now(ZoneInfo("America/New_York"))
    out = {}
    for t in tickers:
        if t not in raw.columns.get_level_values(0):
            continue
        df = raw[t][["Open", "High", "Low", "Close"]].dropna()
        live = float(df.Close.iloc[-1]) if len(df) else None  # latest price, up to about 15 minutes old
        # An unfinished trading day would move the averages, so leave it out.
        if len(df) and df.index[-1].date() == now.date() and now.time() < dt.time(16, 15):
            df = df.iloc[:-1]
        if len(df) >= 200:
            out[t] = indicators(df)
            out[t].attrs["live"] = live
    return out


def indicators(df):
    df = df.copy()
    for n in (20, 50, 200):
        df[f"SMA{n}"] = df.Close.rolling(n).mean()
    prev = df.Close.shift()
    tr = pd.concat([df.High - df.Low, (df.High - prev).abs(), (df.Low - prev).abs()], axis=1).max(axis=1)
    df["ATR"] = tr.ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    df["Low20"] = df.Low.rolling(20).min()
    return df


def levels(row, s, account=None, fractional=False):
    """Buy limit, stop, sell limit and share count from one finished day's bar."""
    above20 = row.Close > row.SMA20
    buy = round(float(row.SMA20 if above20 else row.Low20), 2)
    p = sizer.SizingParameters(
        account_size=float(account or s["account"]), entry_price=buy, atr=float(row.ATR),
        atr_multiplier=s["atr_mult"], risk_pct=s["risk_pct"],
        max_position_pct=s["max_position_pct"], fractional_shares=fractional)
    r = sizer.calculate_position(p)
    stop = r["parameters"]["stop_price"]
    return {
        "close": float(row.Close), "atr": float(row.ATR), "uptrend": bool(row.Close > row.SMA200),
        "buy": buy, "buy_rule": "20-day average pullback" if above20 else "20-day low (support)",
        "stop": stop, "sell": round(buy + s["reward_risk"] * (buy - stop), 2),
        "shares": r["final_recommended_shares"], "capped": r["binding_constraint"] is not None,
    }


def formulas(row, L, s):
    """Every number on the ticker page: name, value, formula, formula with today's numbers."""
    d = L["buy"] - L["stop"]
    budget = s["account"] * s["risk_pct"] / 100
    by_risk = math.floor(budget / d + 1e-9)
    by_cap = math.floor(s["account"] * s["max_position_pct"] / 100 / L["buy"] + 1e-9)
    above = row.Close > row.SMA20
    return [
        ("Trend", "Up" if L["uptrend"] else "Down", "close > 200-day average", f"{row.Close:.2f} vs {row.SMA200:.2f}"),
        ("ATR (14)", f"${row.ATR:.2f}", "Wilder average of the daily true range, 14 days",
         "true range = max(high − low, |high − prior close|, |low − prior close|)"),
        ("Buy limit", f"${L['buy']:.2f}", "20-day average if close is above it, otherwise the 20-day low",
         f"close {row.Close:.2f} {'>' if above else '≤'} average {row.SMA20:.2f} → {L['buy']:.2f}"),
        ("Stop", f"${L['stop']:.2f}", "buy limit − ATR multiple × ATR", f"{L['buy']:.2f} − {s['atr_mult']:g} × {row.ATR:.2f}"),
        ("Sell limit", f"${L['sell']:.2f}", "buy limit + reward/risk × (buy limit − stop)",
         f"{L['buy']:.2f} + {s['reward_risk']:g} × {d:.2f}"),
        ("Target gain", f"{target_pct(L):.1f}%", "sell limit ÷ buy limit − 1", f"{L['sell']:.2f} ÷ {L['buy']:.2f} − 1"),
        ("Shares", f"{L['shares']}", "smaller of (account × risk % ÷ risk per share) and (account × max position % ÷ buy limit), rounded down",
         f"min({budget:.2f} ÷ {d:.2f} = {by_risk}, {s['account'] * s['max_position_pct'] / 100:.2f} ÷ {L['buy']:.2f} = {by_cap})"),
        ("Loss if stopped", f"${L['shares'] * d:.2f}", "shares × (buy limit − stop)", f"{L['shares']} × {d:.2f}"),
        ("Gain at target", f"${L['shares'] * (L['sell'] - L['buy']):.2f}", "shares × (sell limit − buy limit)",
         f"{L['shares']} × {L['sell'] - L['buy']:.2f}"),
    ]


def target_pct(L):
    return (L["sell"] / L["buy"] - 1) * 100


def problem(L, s):
    """Why this setup can't be a buy today, or None."""
    if not L["uptrend"]:
        return "below its 200-day average"
    if target_pct(L) < s["min_target_pct"]:
        return f"target is under {s['min_target_pct']:g}%"
    if L["shares"] == 0:
        return "one share is more than your limits allow"


def risk_check(plans, s):
    """Run trader-risk's checks on {ticker: levels}, in order, as if each earlier buy had filled."""
    todo = [(t, L) for t, L in plans.items() if not problem(L, s)]
    orders = [{"symbol": t, "side": "buy", "qty": str(L["shares"]), "type": "limit",
               "time_in_force": "day", "limit_price": str(L["buy"])} for t, L in todo]
    cfg = {"budget": s["account"], "cash_buffer_pct": s["cash_buffer_pct"],
           "max_position_pct": s["max_position_pct"], "max_order_usd": 0, "max_orders_per_day": 0}
    res = risk.check(orders, cfg)["results"] if orders else []
    verdict = {r["symbol"]: r for r in res}
    for t, L in plans.items():
        r = verdict.get(t)
        if problem(L, s):
            L["status"], L["why"] = "WAIT", problem(L, s)
        elif r["verdict"] == "BLOCK":
            L["status"], L["why"] = "BLOCKED", "; ".join(r["reasons"])
        else:
            L["status"], L["why"] = "BUY LIMIT", L["buy_rule"]
    return plans


def drawdown(x):
    return float(-(x / x.cummax() - 1).min() * 100)


def backtest(df, s):
    """Yesterday's levels() placed as today's order. One position at a time, pessimistic fills."""
    start = df.index[-1] - pd.DateOffset(years=BACKTEST_YEARS)
    first = max(int(df.index.searchsorted(start)), 200)
    cash, pos, trades, curve = float(s["account"]), None, [], []
    rows = list(df.itertuples())
    for i in range(first, len(rows)):
        bar, prev = rows[i], rows[i - 1]
        entered = False
        if pos is None and prev.Close > prev.SMA200:
            try:
                L = levels(prev, s, account=cash, fractional=True)
            except ValueError:
                L = None
            if L and L["shares"] > 0 and bar.Low < L["buy"]:
                px = min(bar.Open, L["buy"]) * (1 + SLIPPAGE)
                pos = {"date": bar.Index, "px": px, "n": L["shares"], "stop": L["stop"], "sell": L["sell"]}
                cash -= px * pos["n"]
                entered = True
        if pos:
            out = None
            # Stop and target on the same day counts as a stop. No target on the entry day.
            if bar.Low <= pos["stop"]:
                out, why = min(pos["stop"], bar.Open), "stop"
            elif not entered and bar.High > pos["sell"]:
                out, why = max(pos["sell"], bar.Open), "target"
            if out is not None:
                out *= 1 - SLIPPAGE
                cash += out * pos["n"]
                trades.append({"Entry date": pos["date"].date(), "Exit date": bar.Index.date(), "Entry": pos["px"],
                               "Exit": out, "Exit reason": why, "Return %": (out / pos["px"] - 1) * 100})
                pos = None
        curve.append(cash + (pos["n"] * bar.Close if pos else 0))
    eq = pd.Series(curve, index=df.index[first:])
    start_eq = pd.concat([pd.Series([float(s["account"])]), eq])
    T = pd.DataFrame(trades)
    r = T["Return %"] if len(T) else pd.Series(dtype=float)
    wins, losses = r[r > 0], r[r <= 0]
    hold = df.Close.iloc[first:]
    out = {
        "trades": len(T), "wins": len(wins), "win_rate": 100 * len(wins) / len(T) if len(T) else None,
        "max_dd": drawdown(start_eq), "return": (eq.iloc[-1] / s["account"] - 1) * 100,
        "hold_return": (hold.iloc[-1] / hold.iloc[0] - 1) * 100, "hold_dd": drawdown(hold),
        "open": pos is not None, "equity": eq, "log": T,
    }
    out["eval"] = evaluator.evaluate(
        total_trades=len(T), win_rate=out["win_rate"] or 0.0, avg_win_pct=float(wins.mean()) if len(wins) else 0.0,
        avg_loss_pct=float(-losses.mean()) if len(losses) else 0.0, max_drawdown_pct=out["max_dd"],
        years_tested=BACKTEST_YEARS, num_parameters=6, slippage_tested=True)
    return out
