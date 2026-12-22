"""BUY or WAIT for a stock you're considering; HOLD, TRIM or SELL for one you own. Rules only, no forecasts."""
import datetime as dt

import rules

RESULTS_DAYS = 7     # same as Today's 10
TRAIL_DAYS = 20      # the trailing stop hangs from the highest close of this many days
TAX_RATE = 22        # % federal rate used for the tax example
LOSS_LIMIT = 3000    # most net loss that can offset ordinary income in one year
# 170 S&P 500 members that joined before 2007, checked weekly from October 2006 to September 2026, default settings,
# price change over the next 63 trading days. Companies that later left the index are missing.
RECORD = ("SELL limits your risk; it doesn't predict a fall. In a 2006–2026 test of 170 large stocks, 6% were down 20% or more three "
          "months after dropping below their 200-day average, against 3% of those above it. But 30% were up 10% or more, against 23%. "
          "The test leaves out companies that dropped out of the S&P 500, so the real risk is higher, especially for small companies.")


def buy_checks(L, live, backtest, results, market, s, today=None):
    """[(check, passed, detail)]. Every one must pass for BUY."""
    if L is None:
        return [("Stop price", False, "it moves so much that the stop would be at or below $0")]
    days = (results - (today or dt.date.today())).days if results else None
    return [
        ("Uptrend", L["uptrend"], f"last close ${L['close']:,.2f} is {'above' if L['uptrend'] else 'below'} its 200-day average"),
        ("Big enough target", rules.target_pct(L) >= s["min_target_pct"],
         f"sell limit is {rules.target_pct(L):.1f}% above the buy limit; you asked for {s['min_target_pct']:g}%"),
        ("Fits your account", L["shares"] > 0, f"your risk settings allow {L['shares']} shares"),
        ("Above the stop", live > L["stop"], f"price now ${live:,.2f}, stop ${L['stop']:,.2f}"),
        ("Rule made money", backtest["return"] > 0,
         f"{backtest['return']:+.1f}% over {rules.BACKTEST_YEARS} years, {backtest['trades']} trades"),
        ("No results soon", days is None or days > RESULTS_DAYS,
         f"next results {results:%b %-d, %Y}" if results else "no date found, so check before you buy"),
        ("Market allows new buys", bool(market) and market["verdict"] == "new entry allowed",
         f"exposure-coach says {market['verdict']}" if market else "no up-to-date market check yet"),
    ]


def holding(df, live, L, s):
    """(verdict, reason, trailing stop) for a stock you own. Your cost isn't used: it doesn't change what the stock does next."""
    row = df.iloc[-1]
    trail = float(df.Close.iloc[-TRAIL_DAYS:].max() - s["atr_mult"] * row.ATR)
    if live < row.SMA200:
        return "SELL", f"the price is below its 200-day average of ${row.SMA200:,.2f}", trail
    if L and live >= L["sell"]:
        return "TRIM", f"the price has reached the sell limit of ${L['sell']:,.2f}, so consider selling part", trail
    if live < trail:
        return "HOLD", (f"the price is still above its 200-day average of ${row.SMA200:,.2f}. Warning: it has fallen below its trailing "
                        f"stop of ${trail:,.2f}, so watch it closely"), trail
    return "HOLD", f"the price is above its 200-day average. Sell if it falls below ${row.SMA200:,.2f}", trail


def holding_formulas(df, live, L, s, trail):
    row, top = df.iloc[-1], df.Close.iloc[-TRAIL_DAYS:].max()
    out = [("Trailing stop", f"${trail:,.2f}", f"warning below this: highest close of the last {TRAIL_DAYS} days − ATR multiple × ATR",
            f"{top:,.2f} − {s['atr_mult']:g} × {row.ATR:.2f}"),
           ("50-day average", f"${row.SMA50:,.2f}", "for reference; not used in the verdict", f"price now {live:,.2f}"),
           ("200-day average", f"${row.SMA200:,.2f}", "SELL if the price is below this", f"price now {live:,.2f}")]
    if L:
        out.append(("Sell limit", f"${L['sell']:,.2f}", "TRIM at or above this: buy limit + reward/risk × (buy limit − stop)",
                    f"{L['buy']:,.2f} + {s['reward_risk']:g} × {L['buy'] - L['stop']:,.2f}"))
    return out


def tax_note(cost, live, shares, today=None):
    """What selling a losing position could do for this year's US federal tax. None without a loss."""
    if live >= cost:
        return None
    today = today or dt.date.today()
    t = "In a regular taxable account, selling locks in the loss for tax. "
    if shares:
        loss = (cost - live) * shares
        t += f"Your ${loss:,.0f} loss first offsets any gains you took this year"
        t += (f". With no gains, it could cut your federal tax by about ${min(loss, LOSS_LIMIT) * TAX_RATE / 100:,.0f} "
              f"if you're in the {TAX_RATE}% bracket" + (f"; only ${LOSS_LIMIT:,} counts each year and the rest carries forward. "
                                                       if loss > LOSS_LIMIT else ". "))
    return t + (f"Sell by December 31 for it to count in {today.year}. To keep the deduction, don't buy the stock in any account, "
                f"IRAs and your spouse's included, for 30 days before or after. If you sell today, wait until "
                f"{today + dt.timedelta(days=31):%B %-d, %Y}.")
