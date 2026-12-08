"""Watchlist dashboard. Read-only: it has no broker connection and cannot place orders."""
import datetime as dt
import time
from html import escape
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import contracts
import info
import market
import options
import report
import rules

REFRESH = 900  # seconds
st.set_page_config("Watchlist", layout="wide")
st.html("""<style>
.st-key-narrow, .st-key-narrow_news, .st-key-narrow_put, .st-key-narrow_call {display: none}
.card {border: 1px solid #8884; border-radius: 10px; padding: 12px 14px; margin-bottom: 10px}
.card .top {display: flex; justify-content: space-between; font-size: 1.15rem; font-weight: 600}
.card .grid {display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; margin: 10px 0}
.card span {display: block; font-size: .75rem; opacity: .7}
.card .more {font-size: .85rem; opacity: .8}
@media (max-width: 640px) {
  .st-key-wide, .st-key-wide_news, .st-key-wide_put, .st-key-wide_call {display: none}
  .st-key-narrow, .st-key-narrow_news, .st-key-narrow_put, .st-key-narrow_call {display: block}
  .stMainBlockContainer {padding: 3.5rem 1rem 2rem}
  h1 {font-size: 1.7rem !important}
}
</style>""")
# On your own computer the settings are saved to a file. On a hosted copy they live in each visitor's own link.
local = (st.context.headers.get("Host") or "localhost").split(":")[0] in ("localhost", "127.0.0.1")
saved = rules.load_settings()
if not local:
    saved = {**rules.DEFAULTS, **{k: float(v) for k, v in st.query_params.items() if k in rules.DEFAULTS}}
with st.sidebar:
    st.header("Your risk settings")
    s = {
        "account": st.number_input("Account size ($)", 100.0, value=saved["account"], step=500.0),
        "risk_pct": st.number_input("Risk per trade (%)", 0.1, 10.0, saved["risk_pct"], 0.1),
        "reward_risk": st.number_input("Reward/risk ratio", 0.5, 10.0, saved["reward_risk"], 0.5),
        "atr_mult": st.number_input("Stop distance (× ATR)", 0.5, 6.0, saved["atr_mult"], 0.5),
        "min_target_pct": st.number_input("Smallest target gain (%)", 0.0, 100.0, saved["min_target_pct"], 1.0),
        "max_position_pct": st.number_input("Max position (% of account)", 1.0, 100.0, saved["max_position_pct"], 5.0),
        "cash_buffer_pct": st.number_input("Cash buffer (% of account)", 0.0, 90.0, saved["cash_buffer_pct"], 5.0),
    }
    if s != saved:
        if local:
            rules.save_settings(s)
        else:
            st.query_params.from_dict({k: v for k, v in s.items() if v != rules.DEFAULTS[k]})
    st.caption("Edit watchlist.csv to change tickers." + ("" if local else " Bookmark this page to keep your settings."))


@st.cache_resource(ttl=3600, show_spinner="Updating market data. This takes about a minute.")
def update_data():
    """Runs at most once an hour for all visitors, and only when nothing else has refreshed the files."""
    return report.refresh(rules.DEFAULTS) if market.age() > 3600 else ""


warning = update_data()
if warning:
    st.warning(warning)

fetch = st.cache_data(ttl=REFRESH, show_spinner="Getting prices")(rules.fetch)
facts = st.cache_data(ttl=6 * 3600, show_spinner="Checking results dates")(info.facts)
headlines = st.cache_data(ttl=REFRESH, show_spinner="Getting headlines")(info.headlines)
st.session_state.loaded = time.time()


@st.fragment(run_every=60)
def auto_refresh():
    if time.time() - st.session_state.loaded > REFRESH:
        st.rerun()


auto_refresh()
wl = rules.load_watchlist()
con, as_of = report.load_contracts()
cands = contracts.candidates(con).ticker.tolist() if con is not None else []
scr = report.load_screen()
prices = fetch(list(dict.fromkeys(wl + cands + scr["tickers"])))
if not prices:
    st.error("No price data came back. Check your connection.")
    st.stop()
missing = [t for t in wl if t not in prices]
if missing:
    st.warning("No price data, or under 200 days of it: " + ", ".join(missing))
P, skipped = report.choose(wl, con, scr["tickers"], prices, s, facts)

MONEY = {c: st.column_config.NumberColumn(format="$%.2f") for c in ("Price now", "Buy limit", "Stop", "Sell limit")}
PCT = {c: st.column_config.NumberColumn(format="%.1f%%") for c in
       ("Target %", "Win rate %", "Return %", "Max drawdown %", "Contracts / revenue", "Growth / revenue")}


def show(df):
    st.dataframe(df, hide_index=True, width="stretch", column_config={**MONEY, **PCT})


def cards(picks):
    """The same list as the table, one card per stock, for phones."""
    def card(t, L):
        cells = "".join(f"<div><span>{k}</span>{v}</div>" for k, v in (
            ("Buy", f"${L['buy']:,.2f}"), ("Stop", f"${L['stop']:,.2f}"), ("Sell", f"${L['sell']:,.2f}"), ("Shares", L["shares"])))
        when = f"{L['results']:%b %-d}" if L["results"] else "unknown"
        return (f"<div class='card'><div class='top'><div>{t}</div><div>${L['live']:,.2f}</div></div><div class='grid'>{cells}</div>"
                f"<div class='more'>Target +{rules.target_pct(L):.0f}% · Results {when} · Backtest {L['backtest']['return']:+.1f}%, "
                f"{L['backtest']['win_rate']:.0f}% wins</div></div>")
    st.html("".join(card(t, L) for t, L in picks.items()))


def chart(df, L):
    dark = st.context.theme.type == "dark"
    ink, muted, grid, bg = ("#efefef", "#9c9c9c", "#333333", "#191919") if dark else ("#191919", "#666666", "#e6e6e6", "#ffffff")
    colors = ("#338ced", "#e76624", "#00a888") if dark else ("#257de0", "#f47230", "#00b894")
    d = df.iloc[-252:]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.78, 0.22], vertical_spacing=0.06,
                        subplot_titles=("Price and moving averages", "ATR (14 days, $)"))
    for name, col, c in [("Close", "Close", ink)] + [(f"{n}-day average", f"SMA{n}", k) for n, k in zip((20, 50, 200), colors)]:
        fig.add_scatter(x=d.index, y=d[col], name=name, line=dict(color=c, width=2), hovertemplate="$%{y:.2f}", row=1, col=1)
    fig.add_scatter(x=d.index, y=d.ATR, name="ATR", line=dict(color=muted, width=2), showlegend=False,
                    hovertemplate="$%{y:.2f}", row=2, col=1)
    for label, v in (("Sell limit", L["sell"]), ("Buy limit", L["buy"]), ("Stop", L["stop"])):
        fig.add_hline(y=v, line=dict(color=muted, width=1, dash="dash"), row=1, col=1)
        fig.add_annotation(x=0.01, xref="paper", y=v, yref="y", text=f"{label} ${v:,.2f}", showarrow=False,
                           xanchor="left", font=dict(color=ink, size=12), bgcolor=bg)
    fig.update_layout(height=560, hovermode="x unified", paper_bgcolor=bg, plot_bgcolor=bg, font=dict(color=ink),
                      margin=dict(l=45, r=10, t=95, b=35), legend=dict(orientation="h", y=1.08, yanchor="bottom", x=0), dragmode=False)
    fig.update_xaxes(gridcolor=grid, showgrid=False)
    fig.update_yaxes(gridcolor=grid, zeroline=False, tickprefix="$")
    st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False})


st.title("Stocks to buy on a limit")
st.caption(f"Updated {dt.datetime.now(ZoneInfo(st.context.timezone or 'America/New_York')):%-I:%M %p}, refreshes every 15 minutes. Levels use closes through "
           f"{max(p.index[-1] for p in prices.values()):%B %d, %Y}. " + report.NOTE)
today, detail, opts, gov = st.tabs(["Today's 10", "Ticker detail", "Options", "Government contracts"])

with today:
    m = market.load()
    (st.info if m and m["verdict"] == "new entry allowed" else st.warning)(market.summary(m, s).replace("$", "\\$"))
    if P:
        with st.container(key="wide"):
            show(report.table(P))
        with st.container(key="narrow"):
            cards(P)
        st.caption(report.cash_note(P, s).replace("$", "\\$") + " Every stock here is above its 200-day average, has a big enough target, made money "
                   f"in the backtest and has no results due within {report.RESULTS_DAYS} days.")
    else:
        st.write("Nothing qualifies right now.")
    for t, why in skipped.items():
        st.caption(f"Left out {t}: {why}.")
    st.caption(report.ODDS)
    news = [h for t, L in P.items() for h in headlines(t, L.get("name"))]
    st.subheader("Latest headlines")
    if news:
        with st.container(key="wide_news"):
            st.dataframe(pd.DataFrame(news).sort_values("Date", ascending=False), hide_index=True, width="stretch",
                         column_config={"Link": st.column_config.LinkColumn(display_text="Open"),
                                        "Headline": st.column_config.TextColumn(width="large")})
        with st.container(key="narrow_news"):
            st.html("".join(f"<p><b>{h['Ticker']}</b> <a href='{escape(h['Link'] or '')}' target='_blank'>{escape(h['Headline'])}</a>"
                            f"<br><small>{h['Date']:%b %-d} · {escape(h['Source'])}</small></p>" for h in news))
        st.caption("Headlines don't change the list. Read the story before you buy, especially anything marked legal, risk, people or earnings.")
    else:
        st.write("No headlines in the last 7 days.")


@st.cache_data(ttl=REFRESH, show_spinner="Getting option prices")
def option_ideas(t, buy, sell, live, results, account, max_pos):
    return options.ideas(t, {"buy": buy, "sell": sell, "live": live, "results": results},
                         {"account": account, "max_position_pct": max_pos}, options.rate())


OPT_MONEY = {c: st.column_config.NumberColumn(format="$%.2f") for c in ("Strike", "Premium", "Net buy price")}
OPT_MONEY |= {c: st.column_config.NumberColumn(format="$%,.0f") for c in ("You get", "Cash held", "100 shares cost", "Gain if called")}
OPT_PCT = {c: st.column_config.NumberColumn(format="%.0f%%") for c in
           ("Chance of buying %", "Chance called away %", "Yearly return %", "Volatility %")}


def opt_cards(O, side):
    def card(t, o):
        q = o[side]
        if side == "put":
            body = (f"Sell the ${q['strike']:g} put, expires {o['expiry']:%b %-d}. You get ${q['income']:,.0f}; "
                    f"${q['collateral']:,.0f} held. If assigned you pay ${q['net_buy']:,.2f} a share. "
                    f"Chance of buying {q['chance']:.0%}.")
        else:
            body = (f"Sell the ${q['strike']:g} call, expires {o['expiry']:%b %-d}. You get ${q['income']:,.0f}. "
                    f"Gain if called ${q['if_called']:,.0f}. Chance called away {q['chance']:.0%}.")
        flag = options.note(q)
        return (f"<div class='card'><div class='top'><div>{t}</div><div>${q['price']:,.2f}</div></div>"
                f"<div class='more'>{body}{' · ' + flag if flag else ''}{'' if q['fits'] else ' · over your position limit'}</div></div>")
    st.html("".join(card(t, o) for t, o in O.items() if side in o))


with opts:
    st.write("Two ways to use options with today's levels. **Sell a put** at or below the buy limit: you're paid now, and if the price "
             "falls to the strike you buy 100 shares at it. **Sell a call** at or above the sell limit on 100 shares you own: you're paid "
             "now, and if the price rises past the strike your shares are sold at it.")
    O = {t: option_ideas(t, L["buy"], L["sell"], L["live"], L.get("results"), s["account"], s["max_position_pct"]) for t, L in P.items()}
    for side, title, tbl in (("put", "Sell a put (cash-secured)", options.puts_table), ("call", "Sell a call (covered)", options.calls_table)):
        st.subheader(title)
        df = tbl(O)
        if df.empty:
            st.write("None available.")
            continue
        with st.container(key=f"wide_{side}"):
            st.dataframe(df, hide_index=True, width="stretch", column_config={**OPT_MONEY, **OPT_PCT})
        with st.container(key=f"narrow_{side}"):
            opt_cards(O, side)
    for t, o in O.items():
        if "why" in o:
            st.caption(f"No idea for {t}: {o['why']}.")
    st.caption("Expiries are 3 to 8 weeks out and end before the next results date. One contract is 100 shares, so a put needs cash "
               "for 100 shares and a call needs 100 shares you own. Chances come from Black-Scholes and the option's own price; they "
               "assume no early assignment or dividends, and are estimates, not odds. Outside market hours the premium is the last "
               "trade, which may be out of date: check the live bid before selling. Your broker must approve you for options.")
    with st.expander("How each number is worked out"):
        st.dataframe(pd.DataFrame(options.FORMULAS, columns=["Number", "Formula", "Note"]), hide_index=True, width="stretch")

with gov:
    if con is not None:
        a, mid, z = contracts.windows(pd.Timestamp(as_of).date())
        st.write(f"Contract dollars from usaspending.gov, scanned {as_of}. Latest year is {mid:%b %Y} to {z - dt.timedelta(days=1):%b %Y}, "
                 "because defense contracts are published about 90 days late.")
        st.caption("Contracts / revenue = latest year of contracts ÷ annual revenue. Growth / revenue = (latest year − prior year) ÷ annual revenue. "
                   "A candidate has contracts of at least 5% of revenue and positive growth. Growth is blank when the prior year looks "
                   "incomplete, which usually means the company changed its government ID. Contract dollars are booked when "
                   "awarded, so they can exceed a year's revenue.")
        g = con.assign(boost=con.boost.where(~con.suspect), cand=con.ticker.isin(cands)).sort_values("boost", ascending=False)
        g["latest"], g["prior"] = g.latest / 1e6, g.prior / 1e6
        g = g[["ticker", "company", "cand", "latest", "prior", "share", "boost"]]
        g.columns = ["Ticker", "Company", "Candidate", "Latest year ($M)", "Prior year ($M)", "Contracts / revenue", "Growth / revenue"]
        st.dataframe(g, hide_index=True, width="stretch", column_config={**PCT, **{c: st.column_config.NumberColumn(format="%,.0f")
                     for c in ("Latest year ($M)", "Prior year ($M)")}})

with detail:
    if not P:
        st.write("Nothing to show.")
        st.stop()
    t = st.selectbox("Ticker", list(P))
    L, df = P[t], prices[t]
    st.caption(f"Next results: {L['results'] or 'date unknown'}. Review the trade before then.")
    with st.container(horizontal=True):
        for k, v in [("Price now", f"${L['live']:,.2f}"), ("Buy limit", f"${L['buy']:,.2f}"), ("Sell limit", f"${L['sell']:,.2f}"),
                               ("Stop", f"${L['stop']:,.2f}"), ("Shares", str(L["shares"]))]:
            st.metric(k, v, width="content")
    chart(df, L)
    st.subheader("How each number is calculated")
    st.table(pd.DataFrame(rules.formulas(df.iloc[-1], L, s), columns=["Number", "Value", "Formula", "Today's numbers"]).set_index("Number"))

    st.subheader(f"Same rule over the last {rules.BACKTEST_YEARS} years")
    b = L["backtest"]
    e = b["eval"]
    n = b["trades"]
    res = [
        ("Win rate", f"{b['win_rate']:.0f}%" if n else "n/a", "winning trades ÷ closed trades", f"{b['wins']} ÷ {n}"),
        ("Max drawdown", f"{b['max_dd']:.1f}%", "largest fall in account value from its previous high", f"holding the stock instead: {b['hold_dd']:.1f}%"),
        ("Account return", f"{b['return']:.1f}%", "final account value ÷ starting value − 1", f"holding the stock instead: {b['hold_return']:.1f}%"),
        ("Average per trade", f"{e['expectancy']:.2f}%", "win rate × average win − loss rate × average loss", f"over {n} trades"),
        ("backtest-expert verdict", e["decision"], "that skill's pass/fail gates", ", ".join(e["blocking_reasons"]).replace("_", " ") or "no gate failed"),
    ]
    st.table(pd.DataFrame(res, columns=["Result", "Value", "Formula", "Detail"]).set_index("Result"))
    st.caption("Each day's order uses only the previous day's close. A fill needs the price to trade below the limit. Every fill is "
               "0.10% worse than quoted. If stop and target are hit on the same day, it counts as a stop. Dividends are left out. "
               "The test allows fractional shares, and only part of the account is invested, so compare returns with that in mind.")
    with st.expander(f"All {n} trades"):
        st.dataframe(b["log"], hide_index=True, width="stretch")
