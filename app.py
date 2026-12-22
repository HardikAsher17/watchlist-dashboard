"""Watchlist dashboard. Read-only: it has no broker connection and cannot place orders."""
import datetime as dt
import re
import sys
import threading
import time
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots


@st.cache_resource(show_spinner=False)
def import_lock():
    return threading.RLock()


# After a push, Streamlit Cloud can run the new app.py with old copies of these files still in memory. Drop them if they changed.
# One visitor at a time, or two pages opening together could drop each other's files halfway through loading.
with import_lock():
    OWN = {f.stem: f.stat().st_mtime for f in Path(__file__).parent.glob("*.py") if f.stem != "app"}
    if any(getattr(sys.modules[n], "file_time", None) != t for n, t in OWN.items() if n in sys.modules):
        for n in OWN:
            sys.modules.pop(n, None)
    import accounts
    import advice
    import background
    import contracts
    import holdings
    import info
    import market
    import newscheck
    import options
    import report
    import rules
    import statement
    import symbols
    import track
    import ui
    for n, t in OWN.items():
        if n in sys.modules:
            sys.modules[n].file_time = t

REFRESH = 900  # seconds
st.set_page_config("AnalystIQ", str(Path(__file__).parent / "assets/logo.png"), layout="wide")
dark = st.context.theme.type == "dark"
st.html(ui.css(dark))
TABS = ["Today's 10", "Watchlist", "My holdings", "Search", "Options", "Track record", "Government contracts"]


st.session_state.setdefault("visit", 0)


def go_home():
    st.session_state.tab = TABS[0]


def jump_to(name):
    st.session_state.tab = name
    st.session_state.jumps = st.session_state.get("jumps", 0) + 1  # a new key below, so the list closes
    st.session_state.to_top = True


bar = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", key="topbar")
left = bar.container(horizontal=True, vertical_alignment="center", width="content", key="barleft")
# An arrow that lists the tabs. It slides in from the left of the logo once the tab bar has scrolled away.
with left.container(key="jump", width="content"):
    with st.popover("Switch tab", icon=":material/keyboard_arrow_down:", key=f"jumplist_{st.session_state.get('jumps', 0)}"):
        for i, name in enumerate(TABS):
            st.button(name, key=f"jumpto_{i}", width="stretch", on_click=jump_to, args=(name,),
                      type="primary" if name == st.session_state.get("tab", TABS[0]) else "secondary")
left.button("Analyst**IQ**", key="home", on_click=go_home)
right = bar.container(horizontal=True, horizontal_alignment="right", vertical_alignment="center", width="content")
local = (st.context.headers.get("Host") or "localhost").split(":")[0] in ("localhost", "127.0.0.1")
for k in ("t", "cost", "shares"):  # older links kept the search here; a refresh now clears it
    st.query_params.pop(k, None)

if st.session_state.pop("reload_account", False):
    for k in ("account", "own", "watchlist", "watchlist_saved", "lots_start"):
        st.session_state.pop(k, None)
    st.session_state.lots_version = st.session_state.get("lots_version", 0) + 1
user = accounts.user()
if accounts.configured() and not user and "guest" not in st.query_params:
    with st.container(border=True, key="welcome"):
        st.html(ui.welcome())
        if st.button("Sign in with Google", icon=":material/login:", type="primary", width="stretch"):
            st.login()
        if st.button("Continue as a guest", icon=":material/person:", width="stretch"):
            st.query_params["guest"] = "1"  # in the link, so a refresh doesn't ask again
            st.rerun()
        st.caption("Signing in saves your holdings, watchlist and risk settings on every device. "
                   + ("As a guest, they're saved only on this computer." if local else "As a guest you can use everything, but your holdings aren't saved."))
    st.html(ui.footer(report.NOTE))
    st.stop()
if user:
    st.query_params.pop("guest", None)
if user and "account" not in st.session_state:
    try:
        with st.spinner("Loading your saved stocks"):
            st.session_state.account = accounts.load(user["id"])
    except accounts.Unavailable:
        st.session_state.account = None
account = st.session_state.get("account") if user else None
# Where changes are saved: the signed-in account, a file on your own computer, or nowhere (this browser session only).
place = "account" if account else "session" if user or not local else "file"


def save_account(**parts):
    """Save some of the signed-in person's data. If another tab or device saved first, load theirs instead of overwriting it."""
    data, version = st.session_state.account
    try:
        new = accounts.save(user["id"], {**data, **parts}, version)
    except accounts.Unavailable:
        st.toast("That change couldn't be saved. Try again in a minute.", icon=":material/error:")
        return False
    if new is None:
        st.session_state.reload_account = True
        st.session_state.note = "Your stocks were changed in another tab or on another device, so the latest version was loaded. Make your last change again."
        st.rerun()
    st.session_state.account = ({**data, **parts}, new)
    return True


if accounts.configured():
    right.html(f"<span class='who'>{escape(user['email']) if user else 'Guest'}</span>")
# Settings are saved with the account, or in a file on your own computer. For guests on a hosted copy they live in the page's link.
if account and "settings" in account[0]:
    saved = {**rules.DEFAULTS, **account[0]["settings"]}
elif local:
    saved = rules.load_settings()
else:
    saved = {**rules.DEFAULTS, **{k: float(v) for k, v in st.query_params.items() if k in rules.DEFAULTS}}
# The word is hidden on screen but still read out by screen readers. The rest of the menu is filled in once the stocks are loaded.
menu = right.popover("Menu", icon=":material/menu:", key="menu")
menu_top = menu.container()
with menu.expander("Risk settings", icon=":material/tune:"):
    s = {
        "account": st.number_input("Account size ($)", 100.0, value=saved["account"], step=500.0),
        "risk_pct": st.number_input("Risk per trade (%)", 0.1, 10.0, saved["risk_pct"], 0.1),
        "reward_risk": st.number_input("Reward/risk ratio", 0.5, 10.0, saved["reward_risk"], 0.5),
        "atr_mult": st.number_input("Stop distance (× ATR)", 0.5, 6.0, saved["atr_mult"], 0.5),
        "min_target_pct": st.number_input("Smallest target gain (%)", 0.0, 100.0, saved["min_target_pct"], 1.0),
        "max_position_pct": st.number_input("Max position (% of account)", 1.0, 100.0, saved["max_position_pct"], 5.0),
        "cash_buffer_pct": st.number_input("Cash buffer (% of account)", 0.0, 90.0, saved["cash_buffer_pct"], 5.0),
        "max_sector": st.number_input("Most stocks from one sector", 1, report.MAX_PICKS, int(saved["max_sector"])),
    }
    if s != saved:
        if place == "account":
            save_account(settings=s)
        if local:  # the daily report reads this file
            rules.save_settings(s)
        elif place != "account":
            keep = {k: v for k, v in st.query_params.items() if k not in rules.DEFAULTS}
            st.query_params.from_dict(keep | {k: v for k, v in s.items() if v != rules.DEFAULTS[k]})
# The Watchlist tab edits this list. It is read and saved here because everything below depends on it.
if "watchlist" not in st.session_state:
    st.session_state.watchlist = (
        account[0]["watchlist"] if account and "watchlist" in account[0] else rules.load_watchlist() if local or "w" not in st.query_params
        else [t for t in map(rules.ticker, st.query_params["w"].split(",")) if t])
typed = st.session_state.watchlist
wl = list(dict.fromkeys(filter(None, map(rules.ticker, typed))))
# Save only what was changed here, so an older browser tab can't overwrite newer changes.
if place != "session" and wl != st.session_state.setdefault("watchlist_saved", wl):
    if place == "file" or save_account(watchlist=wl):
        if local:  # the daily report reads this file
            rules.save_data("watchlist.json", wl)
        st.session_state.watchlist_saved = wl
elif place == "session" and not local and wl != (st.query_params["w"].split(",") if "w" in st.query_params else rules.load_watchlist()):
    st.query_params["w"] = ",".join(wl)


background.start_if_old()
if background.warning():
    st.warning(background.warning())

fetch = st.cache_data(ttl=REFRESH, show_spinner="Getting prices")(rules.fetch)
facts = st.cache_data(ttl=6 * 3600, show_spinner="Checking results dates")(info.facts)
facts_for = st.cache_data(ttl=6 * 3600, show_spinner="Checking results dates")(info.facts_for)
headlines_for = st.cache_data(ttl=REFRESH, show_spinner="Getting headlines")(info.headlines_for)
st.session_state.loaded = time.time()


@st.fragment(run_every=60)
def auto_refresh():
    if time.time() - st.session_state.loaded > REFRESH:
        st.rerun()


@st.fragment(run_every=3)
def show_new_data(version):
    """Runs only while the background refresh does, and reloads the page as each part arrives."""
    if background.version() != version or not background.running():
        st.rerun()


auto_refresh()
updating, data_version = background.running(), background.version()
if "own" not in st.session_state:
    empty = {"lots": [], "gains": 0.0, "rate": 22}
    st.session_state.own = holdings.load() if place == "file" else {**empty, **account[0].get("holdings", {})} if account else empty
own = st.session_state.own
if place == "file" and holdings.load()["lots"] != own["lots"]:  # changed in another browser tab
    own.update(holdings.load())
    st.session_state.lots_start = holdings.frame(own["lots"])
    st.session_state.lots_version = st.session_state.get("lots_version", 0) + 1
mine = list(dict.fromkeys(x["Ticker"] for x in own["lots"]))
con, as_of = report.load_contracts()
cands = contracts.candidates(con).ticker.tolist() if con is not None else []
scr = report.load_screen()
prices = fetch(list(dict.fromkeys(wl + cands + scr["tickers"] + mine)))
info.mark("Yahoo prices", bool(prices))
if not prices:
    st.error("No price data came back. Check your connection.")
    st.stop()
missing = [t for t in wl if t not in prices]
if missing:
    st.warning("No price data, or under 200 days of it: " + ", ".join(missing))
with st.spinner("Checking the news"):
    P, skipped = report.choose(wl, con, scr["tickers"], prices, s, facts_for, newscheck.check_many)
if mine:
    held = facts_for(tuple(mine))
    for t, L in P.items():
        same = [x for x in mine if x != t and L["sector"] and held[x]["sector"] == L["sector"]]
        L["owned"] = "You already own this" if t in mine else f"You own {', '.join(same)} in {L['sector']} too" if same else ""

MONEY = {c: st.column_config.NumberColumn(format="$%.2f") for c in ("Price now", "Buy limit", "Stop", "Sell limit")}
PCT = {c: st.column_config.NumberColumn(format="%.1f%%") for c in
       ("Target %", "Win rate %", "Return %", "Max drawdown %", "Contracts / revenue", "Growth / revenue")}


def show(df):
    st.dataframe(df, hide_index=True, width="stretch", column_config={**MONEY, **PCT})


NAMES = st.cache_data(ttl=86400, show_spinner=False)(symbols.load)()
# Each stock is listed by ticker and again by name. Matching from the start of the text puts an exact ticker first: "F" finds Ford.
LABELS = symbols.labels(NAMES)


def label(t):
    return f"{t} · {NAMES[t]}" if t in NAMES else t


def chosen(text):
    """The ticker for what was picked or typed in a stock box, or None."""
    return LABELS.get(text) or symbols.find(text or "", NAMES) or None


def open_search(t):
    """Show a stock in Search. If you own it, fill in your shares and average cost."""
    v, lots = st.session_state.visit, [x for x in own["lots"] if x["Ticker"] == t]
    st.session_state.tab, st.session_state[f"search_{v}"] = "Search", label(t)
    st.session_state.to_top = True
    if lots:
        n = sum(x["Shares"] for x in lots)
        st.session_state[f"shares_{t}_{v}"] = n
        st.session_state[f"cost_{t}_{v}"] = sum(x["Shares"] * x["Paid per share"] for x in lots) / n


def open_picked(key):
    t, st.session_state[key] = st.session_state[key], None
    if t:
        open_search(t)


def search_links(tickers, key):
    st.pills("Open in Search for the news, chart and checks", list(dict.fromkeys(tickers)), key=key, on_change=open_picked, args=(key,))


def cards(picks):
    with st.container(key="cardgrid"):
        for t, L in picks.items():
            with st.container(border=True, key=f"card_{t}"):
                st.html(ui.stock_card(t, L, rules.target_pct(L)))
                st.button("Chart and details", key=f"open_{t}", width="stretch", on_click=open_search, args=(t,))


SORTS = {
    "The list's own order": None,
    "Closest to the buy limit": lambda L: abs(L["live"] / L["buy"] - 1),
    "Biggest target": lambda L: -rules.target_pct(L),
    "Best backtest return": lambda L: -L["backtest"]["return"],
    "Soonest results": lambda L: L["results"] or dt.date.max,
}
RANGES = {"3M": 63, "6M": 126, "1Y": 252, "3Y": 756}


def chart(df, lines, key):
    with st.container(horizontal=True, horizontal_alignment="distribute"):
        span = st.segmented_control("Time range", list(RANGES), default="1Y", required=True, key=f"range_{key}")
        shown = st.pills("Moving averages", [20, 50, 200], selection_mode="multi", default=[20, 50, 200],
                         format_func=lambda n: f"{n}-day", key=f"averages_{key}")
    c = ui.DARK if dark else ui.LIGHT
    ink, muted, grid, bg = c["ink"], c["soft"], c["track"], c["surface"]
    colors = ("#338ced", "#e76624", "#00a888") if dark else ("#257de0", "#f47230", "#00b894")
    d = df.iloc[-RANGES[span]:]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.78, 0.22], vertical_spacing=0.06,
                        subplot_titles=("Price and moving averages", "ATR (14 days, $)"))
    for name, col, c in [("Close", "Close", ink)] + [(f"{n}-day average", f"SMA{n}", k) for n, k in zip((20, 50, 200), colors) if n in shown]:
        fig.add_scatter(x=d.index, y=d[col], name=name, line=dict(color=c, width=2), hovertemplate="$%{y:.2f}", row=1, col=1)
    fig.add_scatter(x=d.index, y=d.ATR, name="ATR", line=dict(color=muted, width=2), showlegend=False,
                    hovertemplate="$%{y:.2f}", row=2, col=1)
    for label, v in lines:
        fig.add_hline(y=v, line=dict(color=muted, width=1, dash="dash"), row=1, col=1)
        fig.add_annotation(x=0.01, xref="paper", y=v, yref="y", text=f"{label} ${v:,.2f}", showarrow=False,
                           xanchor="left", font=dict(color=ink, size=12), bgcolor=bg)
    fig.update_layout(height=560, hovermode="x unified", paper_bgcolor=bg, plot_bgcolor=bg, font=dict(color=ink),
                      margin=dict(l=45, r=10, t=95, b=35), legend=dict(orientation="h", y=1.08, yanchor="bottom", x=0), dragmode=False)
    fig.update_xaxes(gridcolor=grid, showgrid=False)
    fig.update_yaxes(gridcolor=grid, zeroline=False, tickprefix="$")
    st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False}, key=key)


def levels_on(L):
    return [("Sell limit", L["sell"]), ("Buy limit", L["buy"]), ("Stop", L["stop"])]


def level_metrics(L, key):
    metrics([("Price now", f"${L['live']:,.2f}"), ("Buy limit", f"${L['buy']:,.2f}"), ("Sell limit", f"${L['sell']:,.2f}"),
             ("Stop", f"${L['stop']:,.2f}"), ("Shares", str(L["shares"]))], key)


def metrics(items, key):
    with st.container(horizontal=True, key=f"metrics_{key}"):
        for k, v in items:
            st.metric(k, v, width="content", border=True)


def formula_table(rows):
    st.subheader("How each number is calculated")
    st.table(pd.DataFrame(rows, columns=["Number", "Value", "Formula", "Today's numbers"]).set_index("Number"))


def backtest_tables(b):
    st.subheader(f"Same rule over the last {rules.BACKTEST_YEARS} years")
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


def sign_in(key):
    if st.button("Sign in with Google", icon=":material/login:", key=f"login_{key}", type="primary"):
        st.login()
    st.caption("Your first sign-in creates your account. Google checks your password; this app never sees it. Only your holdings, watchlist "
               "and risk settings are saved, without your name or email.")


@st.dialog("Delete your saved data?")
def delete_account():
    st.write("This deletes the holdings, watchlist and risk settings saved in your account. It can't be undone. Your Google account isn't affected.")
    if st.button("Delete my saved data", type="primary"):
        try:
            accounts.delete(user["id"])
        except accounts.Unavailable:
            st.error("The database didn't answer, so nothing was deleted. Try again in a minute.")
            return
        st.logout()


m = market.load()
with menu_top:
    if user:
        st.caption(f"Signed in as {user['email']}")
        if st.button("Sign out", icon=":material/logout:", width="stretch"):
            st.logout()
        if account and st.button("Delete my saved data", icon=":material/delete:", width="stretch"):
            delete_account()
    elif accounts.configured():
        sign_in("menu")
    if st.button("Refresh prices", icon=":material/refresh:", width="stretch"):
        fetch.clear()
        st.rerun()
    if P:
        st.download_button("Download today's list", report.table(P).to_csv(index=False), f"watchlist-{dt.date.today()}.csv", "text/csv",
                           icon=":material/download:", width="stretch")
with menu:
    st.markdown("**Data sources**")
    for name, (ok, when) in sorted(info.status.items()):
        st.caption(f"{':material/check_circle:' if ok else ':material/error:'} {name}: {'working' if ok else 'not answering'}, "
                   f"{when.astimezone(ZoneInfo(st.context.timezone or 'America/New_York')):%-I:%M %p}")
    if not all(ok for ok, _ in info.status.values()):
        st.caption("Results dates and company details use backups or the last saved copy when a source fails. Headlines and option prices have no backup.")
if "note" in st.session_state:
    st.info(st.session_state.pop("note"))
if user and not account:
    st.error("Your saved stocks couldn't be loaded. They haven't been changed. Anything you add now won't be saved.")
    if st.button("Try again"):
        st.session_state.reload_account = True
        st.rerun()
if m:
    st.html(ui.tiles([
        ("Market check", m["verdict"].capitalize(), f"{m['confidence']} confidence, {m['date']}"),
        ("Most to hold in stocks", f"{m['ceiling']}%", f"${s['account'] * m['ceiling'] / 100:,.0f} of your account", m["ceiling"]),
        ("Market breadth", f"{m['breadth']:.0f} of 100", "how many stocks are taking part", m["breadth"]),
        ("Uptrend score", f"{m['uptrend']:.0f} of 100", "how healthy the uptrends are", m["uptrend"]),
    ]))
st.caption(f"Updated {dt.datetime.now(ZoneInfo(st.context.timezone or 'America/New_York')):%-I:%M %p}, refreshes every 15 minutes. "
           f"Levels use closes through {max(p.index[-1] for p in prices.values()):%B %-d, %Y}.")
# Refreshing on the Search tab comes back to Search. Decided once, or the tab would jump while you use the page.
st.session_state.setdefault("tab", "Search" if st.query_params.get("tab") == "search" else TABS[0])
if updating:
    st.info(f"Showing saved market data from {m['date'] if m else 'earlier'} while new data loads. Prices are current. This page updates itself.",
            icon=":material/sync:")
    show_new_data(data_version)
elif not market.current():
    st.warning(f"The market data is from {m['date'] if m else 'an unknown date'} and couldn't be updated. The page tries again every hour.")
with st.container(key="scripts"):  # takes no space
    st.html(ui.watch_scroll(), unsafe_allow_javascript=True)
    if st.session_state.pop("to_top", False):
        st.html(ui.scroll_to_tabs(time.time()), unsafe_allow_javascript=True)
today, watch, hold, find, opts, record, gov = st.tabs(TABS, key="tab", on_change="rerun")
if find.open:
    st.query_params["tab"] = "search"
else:
    st.query_params.pop("tab", None)
st.html(ui.footer(report.NOTE))  # below every tab

with today:
    st.subheader("Stocks to buy on a limit")
    if m:
        extra = f" The limit is stricter than usual because {len(m['missing'])} of its inputs weren't available." if m["missing"] else ""
        (st.info if m["verdict"] == "new entry allowed" else st.warning)(f"**Market check: {m['verdict']}.** {m['why']}{extra}".replace("$", "\\$"))
    else:
        st.warning("No market check yet.")
    if P:
        with st.container(horizontal=True, vertical_alignment="bottom"):
            view = st.segmented_control("View", ["Cards", "Table"], default="Cards", required=True, key="view")
            sources = st.pills("From", list(dict.fromkeys(L["source"] for L in P.values())), selection_mode="multi", key="sources")
            with st.popover("Filter and sort", icon=":material/tune:"):
                order = st.selectbox("Sort by", list(SORTS), key="order")
                sectors = st.multiselect("Sectors", sorted({L["sector"] for L in P.values() if L["sector"]}), key="sectors", placeholder="All sectors")
        shown = {t: L for t, L in P.items() if (not sources or L["source"] in sources) and (not sectors or L["sector"] in sectors)}
        if SORTS[order]:
            shown = dict(sorted(shown.items(), key=lambda x: SORTS[order](x[1])))
        if not shown:
            st.write("No stocks match these filters.")
        elif view == "Table":
            show(report.table(shown))
            search_links(shown, "open_today")
        else:
            cards(shown)
            st.caption("On each card, the dot is the price now, on a line from the stop to the sell limit. The tick is the buy limit.")
        st.caption(report.cash_note(P, s).replace("$", "\\$") + " Every stock here is above its 200-day average, has a big enough target, made money "
                   f"in the backtest, has no results due within {report.RESULTS_DAYS} days and doesn't have more bad news than good.")
    else:
        st.write("Nothing qualifies right now.")
    reasons = {}
    for t, why in skipped.items():
        reasons.setdefault(why, []).append(t)
    if reasons:
        with st.expander(f"{len(skipped)} left out"):
            for why, ts in reasons.items():
                st.caption(f"{', '.join(ts)}: {why}.")
    st.caption(report.ODDS + " That test didn't include the news check.")
    news = headlines_for(tuple((t, L.get("name")) for t, L in P.items()))
    st.subheader("Latest headlines")
    if news:
        with st.container(key="wide_news"):
            st.dataframe(pd.DataFrame(news).sort_values("Date", ascending=False), hide_index=True, width="stretch",
                         column_config={"Link": st.column_config.LinkColumn(display_text="Open"),
                                        "Headline": st.column_config.TextColumn(width="large")})
        with st.container(key="narrow_news"):
            st.html("".join(f"<p><b>{h['Ticker']}</b> <a href='{escape(h['Link'] or '')}' target='_blank'>{escape(h['Headline'])}</a>"
                            f"<br><small>{h['Date']:%b %-d} · {escape(h['Source'])}</small></p>" for h in news))
        st.caption("Stocks with serious news, or more bad news than good, are left off the list. That check only matches words, so read the story before you buy.")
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
    # Option prices take a few seconds, so they load only when this tab is open.
    O = {t: option_ideas(t, L["buy"], L["sell"], L["live"], L.get("results"), s["account"], s["max_position_pct"]) for t, L in P.items()} if opts.open else {}
    side = st.segmented_control("Trade", ["put", "call"], default="put", required=True, key="side",
                                format_func={"put": "Sell a put (cash-secured)", "call": "Sell a call (covered)"}.get)
    df = {"put": options.puts_table, "call": options.calls_table}[side](O)
    if df.empty:
        st.write("None available.")
    else:
        with st.container(key="wide_opt"):
            st.dataframe(df, hide_index=True, width="stretch", column_config={**OPT_MONEY, **OPT_PCT})
        with st.container(key="narrow_opt"):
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

def set_lots(lots, reset=False):
    if place == "file":
        own.update(holdings.load())
    if place == "account" and not save_account(holdings={**own, "lots": lots}):
        return
    own["lots"] = lots
    if reset:  # start the table again from these rows
        st.session_state.lots_start = holdings.frame(lots)
        st.session_state.lots_version = st.session_state.get("lots_version", 0) + 1
    if place == "file":
        holdings.save(own)


def from_pdf():
    """Read a broker's statement, let the user correct what was found, then add it. Nothing is saved until they press the button."""
    v = st.session_state.setdefault("pdf_version", 0)
    st.caption("Upload a statement or positions page from your broker. You check what was found before it's added. Options, cash and money market funds are skipped. "
               + ("The file is read on this computer and isn't kept." if local else
                  "The file goes to the server running this app, is read in memory and isn't kept. To keep it on your own computer, use the local version."))
    up = st.file_uploader("PDF statement", "pdf", key=f"pdf_{v}", max_upload_size=statement.MAX_MB)
    if not up:
        return
    password = st.session_state.get(f"pdf_pw_{v}", "")
    # Once a file has been read, keep the result: the password box goes away and Streamlit then forgets what was typed.
    seen, result = st.session_state.get("pdf_read", (None, None))
    if seen != (up.file_id, password) and not (seen and seen[0] == up.file_id and not isinstance(result, str)):
        with st.spinner("Reading the statement"):
            try:
                result = statement.read(up.getvalue(), password, ticker_names)
            except statement.Unreadable as e:
                result = str(e)
        st.session_state.pdf_read = ((up.file_id, password), result)
    result = st.session_state.pdf_read[1]
    if isinstance(result, str):
        st.error(result)
        if "password" in result:
            st.text_input("PDF password", type="password", key=f"pdf_pw_{v}")
        return
    rows, retirement = result
    if not rows:
        st.error("No table of holdings was found. Try a monthly statement or a positions page, or add your stocks by hand.")
        return
    have = {(x["Ticker"], x["Shares"]) for x in own["lots"]}
    start = pd.DataFrame(rows)
    start.insert(0, "Add", [(r["Ticker"], r["Shares"]) not in have for r in rows])
    start["Taxable"], start["Bought"] = not retirement, pd.to_datetime(start.Bought)
    start = start.astype({"Ticker": "object", "Paid per share": "float"})[["Add", "Ticker", "Shares", "Paid per share", "Bought", "Taxable", "Name", "How it was read"]]
    st.write(f"**Found {len(rows)}.** Check each row against your statement and fix anything that's wrong.")
    if retirement:
        st.caption("This looks like a retirement account, so Taxable is unticked. Losses there don't count for tax.")
    if not start.Add.all():
        st.caption("Stocks already in your list with the same number of shares are unticked.")
    df = st.data_editor(start, hide_index=True, width="stretch", key=f"pdf_rows_{v}_{up.file_id}", disabled=["Name", "How it was read"], column_config={
        "Shares": st.column_config.NumberColumn(min_value=0.0, format="%g"), "Paid per share": st.column_config.NumberColumn(min_value=0.0, format="$%.2f"),
        "Bought": st.column_config.DateColumn(format="MMM D, YYYY"), "Taxable": st.column_config.CheckboxColumn("Taxable account")})
    for i in df.index[df.Add & start["How it was read"].str.contains("Check this")]:
        st.warning(f"**{df.Ticker[i] or start.Name[i]}:** {start['How it was read'][i]}.".replace("$", "\\$"))
    got, bad = holdings.clean(df[df.Add][holdings.COLUMNS])
    if bad:
        st.warning(f"{bad} ticked row{'s need' if bad > 1 else ' needs'} a ticker or what you paid. Fill in the blanks, or untick "
                   f"{'them' if bad > 1 else 'it'}.")
    if st.button(f"Add {len(got)} to my holdings", type="primary", disabled=not got or bad > 0, key="pdf_add"):
        set_lots(own["lots"] + got, reset=True)
        st.session_state.pdf_version = v + 1
        st.session_state.pop("pdf_read", None)
        st.rerun()


ticker_names = st.cache_data(ttl=86400, show_spinner=False)(contracts.ticker_names)


def my_holdings():
    if "lots_start" not in st.session_state:
        st.session_state.lots_start = holdings.frame(own["lots"])
    lots = own["lots"]
    if accounts.configured() and not user:
        with st.container(border=True):
            st.write("**Sign in to save your holdings, watchlist and risk settings** and see them on any device.")
            sign_in("holdings")
    if account and local and account[1] == 0 and holdings.load()["lots"]:
        if st.button(f"Copy the {len(holdings.load()['lots'])} purchases saved on this computer into your account", icon=":material/upload:"):
            if save_account(holdings=holdings.load(), watchlist=wl, settings=s):
                st.session_state.reload_account = True
                st.rerun()
    if lots:
        # Checked only while this tab is open, so it doesn't slow down the others.
        with st.spinner("Checking the news"):
            news = newscheck.check_many(tuple((t, held[t]["name"]) for t in mine)) if hold.open else None
        R = holdings.review(lots, prices, s, news=news)
        gone = [t for t in mine if t not in prices]
        if gone:
            st.warning(f"No prices, or under 200 days of them, for {', '.join(gone)}. The totals leave them out.")
        if len(R):
            worth, gain = R.Value.sum(), R["Gain or loss"].sum()
            taxable = R[R.Taxable & (R["Gain or loss"] < 0)]
            loss, selling = -taxable["Gain or loss"].sum(), -taxable[taxable.Verdict == "SELL"]["Gain or loss"].sum()
            money = lambda v: f"{'-' if v < 0 else ''}${abs(v):,.0f}"
            st.html(ui.tiles([("Worth now", money(worth), f"{len(R)} purchase{'s' * (len(R) != 1)}, {R.Ticker.nunique()} stock{'s' * (R.Ticker.nunique() != 1)}"),
                              ("Total gain or loss", money(gain), f"{gain / (worth - gain) * 100:+.1f}% on what you paid"),
                              ("Tax losses you could take", money(loss), f"{money(selling)} of it is in stocks marked SELL"),
                              ("Marked SELL", str(R[R.Verdict == "SELL"].Ticker.nunique()), "stocks to review first")]))
            R = R.sort_values("Gain or loss")
            with st.container(key="wide_hold"):
                st.dataframe(R.drop(columns="Taxable"), hide_index=True, width="stretch", column_config={
                    **{c: st.column_config.NumberColumn(format="$%.2f") for c in ("Paid", "Price now")},
                    **{c: st.column_config.NumberColumn(format="$%,.0f") for c in ("Value", "Gain or loss")},
                    "Gain %": st.column_config.NumberColumn(format="%.1f%%"), "Why": st.column_config.TextColumn(width="medium")})
            with st.container(key="narrow_hold"):
                st.html("".join(ui.holding_card(r) for r in R.to_dict("records")))
            for note in R.Note[R.Note != ""].index:
                st.container(key=f"wide_note_{note}").warning(f"**{R.Ticker[note]}:** {R.Note[note]}".replace("$", "\\$"))
            search_links(R.Ticker, "open_hold")
            st.caption(advice.RECORD)
            if loss > 0:
                st.subheader("If you sold every losing stock in taxable accounts")
                a, b = st.columns(2)
                before = own["gains"], own["rate"]
                own["gains"] = a.number_input("Gains you've already taken this year ($, negative for a loss)", value=float(own["gains"]), step=100.0, key="gains")
                rates = [10, 12, 22, 24, 32, 35, 37]
                own["rate"] = b.selectbox("Your federal tax bracket (%)", rates, index=rates.index(own["rate"]), key="rate")
                if (own["gains"], own["rate"]) != before:
                    if place == "account":
                        save_account(holdings=dict(own))
                    elif place == "file":
                        holdings.save({**holdings.load(), "gains": own["gains"], "rate": own["rate"]})
                u, year = holdings.tax_use(loss, own["gains"], own["rate"]), dt.date.today().year
                st.html(ui.tiles([("Cancels out gains", money(u["offset"]), "you'd owe no tax on these gains"),
                                  ("Comes off other income", money(u["other"]), f"at most ${advice.LOSS_LIMIT:,} a year"),
                                  ("Tax saved on that income", f"about {money(u['saves'])}", f"at {own['rate']}%, federal only"),
                                  ("Carries to next year", money(u["carry"]), "no limit on how long")]))
                st.caption(f"Sell by December 31 for a loss to count in {year}. To keep it, don't buy the same stock in any account, IRAs and your "
                           "spouse's included, for 30 days before or after. \"Rebuy from\" is the first safe day if you sell today. This is an "
                           "estimate, not tax advice.")
    else:
        st.write("Add the stocks you own to see HOLD, TRIM or SELL for each, and the tax losses you could take.")
    with st.popover("Add a stock", icon=":material/add:"):
        with st.form("add", clear_on_submit=True, border=False):
            t = st.selectbox("Ticker or company", list(LABELS), index=None, accept_new_options=True, filter_mode="prefix", placeholder="Such as AAPL or Apple")
            n = st.number_input("Shares", 0.0, value=None, format="%g")
            paid = st.number_input("Paid per share ($)", 0.0, value=None, format="%.2f")
            when = st.date_input("Date you bought it (optional)", None, min_value=dt.date(1980, 1, 1), max_value=dt.date.today())
            tax = st.checkbox("In a regular taxable account", True, help="Untick for an IRA, 401(k) or similar. Losses there don't count for tax.")
            if st.form_submit_button("Add", type="primary"):
                got, bad = holdings.clean(holdings.frame([[chosen(t), n, paid, when, tax]]))
                if got:
                    set_lots(lots + got, reset=True)
                    st.rerun()
                st.error("Pick a stock, then enter the number of shares and what you paid per share.")
    with st.expander("Add from a PDF statement"):
        from_pdf()
    with st.expander("Edit or remove stocks", expanded=False):
        df = st.data_editor(st.session_state.lots_start, num_rows="dynamic", hide_index=True, width="stretch",
                            key=f"lots_{st.session_state.get('lots_version', 0)}", column_config={
                                "Shares": st.column_config.NumberColumn(min_value=0.0, format="%g"),
                                "Paid per share": st.column_config.NumberColumn(min_value=0.0, format="$%.2f"),
                                "Bought": st.column_config.DateColumn(format="MMM D, YYYY"),
                                "Taxable": st.column_config.CheckboxColumn("Taxable account", default=True)})
        new, bad = holdings.clean(df)
        if bad:
            st.caption(f"{bad} unfinished row{'s' if bad > 1 else ''} not counted: each needs a ticker, shares and price.")
        if new != lots:
            set_lots(new)
            st.rerun()
        st.caption("Add one row per purchase. To remove one, tick its row and use the bin icon.")
        st.download_button("Download as a file", holdings.frame(lots).to_csv(index=False), "holdings.csv", "text/csv", icon=":material/download:")
        up = st.file_uploader("Load from a file", "csv", key=f"upload_{st.session_state.get('lots_version', 0)}")
        if up:
            try:
                got, bad = holdings.clean(holdings.frame(pd.read_csv(up)[holdings.COLUMNS]))
            except Exception:
                got = None
            if got:
                set_lots(got, reset=True)
                st.rerun()
            st.error(f"That file needs these columns: {', '.join(holdings.COLUMNS)}.")
    st.caption({"file": "Saved only on this computer, in a file that is never sent to GitHub.",
                "account": "Saved to your account, in the app's private database. It's never sent to GitHub.",
                "session": "Not saved: your holdings disappear when you close this page. "
                           + ("Sign in to save them." if accounts.configured() and not user else "Download the file to load it again next time.")}[place])


def why_not(t):
    """Why a watchlist stock is or isn't in Today's 10."""
    if t in P:
        return "In today's list"
    if t in skipped:
        return skipped[t]
    if t not in prices:
        return "no prices, or under 200 days of them"
    L = report.plan([t], prices, s).get(t)
    if not L:
        return "it moves so much that the stop would be at or below $0"
    if rules.problem(L, s):
        return rules.problem(L, s)
    rules.risk_check({t: L}, s)
    if L["status"] != "BUY LIMIT":
        return L["why"]
    return "the rule lost money on it in the backtest" if rules.backtest(prices[t], s)["return"] <= 0 else "today's list is full"


def add_watch():
    text, st.session_state.watch_add = st.session_state.watch_add, None
    t = chosen(text)
    if t and (t in NAMES or (not NAMES and rules.ticker(t))):
        if t not in wl:
            st.session_state.watchlist = [*st.session_state.watchlist, t]
    elif text:
        st.session_state.watch_bad = text


def my_watchlist():
    st.subheader("Your watchlist")
    st.selectbox("Add a stock", list(LABELS), index=None, key="watch_add", accept_new_options=True, filter_mode="prefix",
                 placeholder="Start typing, such as AAPL or Apple", on_change=add_watch)
    if "watch_bad" in st.session_state:
        st.caption(f"No US stock matches “{st.session_state.pop('watch_bad')}”.")
    st.multiselect("Your stocks", st.session_state.watchlist, key="watchlist", placeholder="None yet")
    st.caption("These are checked first for Today's 10." + {
        "file": "", "account": " Saved to your account.",
        "session": " Bookmark this page to keep your settings and watchlist."}[place])
    if not wl:
        st.write("Your watchlist is empty. Add a stock above.")
        return
    rows = []
    for t in wl:
        L = report.plan([t], prices, s).get(t) if t in prices else None
        reason = why_not(t)
        rows.append({"Ticker": t, "Price now": prices[t].attrs["live"] if t in prices else None, "In Today's 10": "Yes" if t in P else "No",
                     "Why": reason[0].upper() + reason[1:], "Buy limit": L and L["buy"], "Stop": L and L["stop"], "Sell limit": L and L["sell"]})
    with st.container(key="wide_watch"):
        show(pd.DataFrame(rows))
    with st.container(key="narrow_watch"):
        st.html("".join(ui.watch_card(r) for r in rows))
    search_links(wl, "open_watch")
    st.caption("The levels are worked out for every stock, including ones that fail the checks.")


with watch:
    my_watchlist()

with hold:
    my_holdings()


def track_record():
    hist = rules.load_data("history.json") or {}
    names = tuple(dict.fromkeys([track.FUND] + [t for _, t in track.picks(hist)]))
    got = fetch(list(names))
    R = track.record(hist, got, s) if track.FUND in got else pd.DataFrame()
    if R.empty:
        st.write("Nothing to show yet. Each day's list is saved, and results appear from the next day.")
        return
    x = track.summary(R)
    st.html(ui.tiles([("Stocks listed so far", str(x["n"]), f"since {R.Listed.min():%B %-d, %Y}"),
                      ("Average stock", f"{x['stock']:+.1f}%", "since the day it was first listed"),
                      ("S&P 500 fund", f"{x['fund']:+.1f}%", "over the same days"),
                      ("Beat the fund", f"{x['beat']:.0f}%", "of the stocks", x["beat"])]))
    if x["old"] < track.ENOUGH:
        st.info(f"Too early to judge. Only {x['old']} of these picks are at least three months old, and you'd want {track.ENOUGH} or more. "
                "Until then, these numbers are mostly luck.")
    st.write(f"**If you had placed every order:** {x['filled']} of {x['n']} filled. {x['targets']} hit the sell limit and {x['stops']} hit the stop"
             + (f", averaging {x['closed']:+.1f}% on those closed trades." if x["closed"] is not None else "."))
    st.dataframe(R.sort_values(["Listed", "Ticker"], ascending=[False, True]), hide_index=True, width="stretch", column_config={
        **{c: st.column_config.NumberColumn(format="$%.2f") for c in ("Price then", "Price now")},
        **{c: st.column_config.NumberColumn(format="%.1f%%") for c in ("Stock %", "S&P 500 fund %", "Difference", "Order result %")}})
    st.caption(f"Each stock counts once, from the close on the day it first appeared, or again after more than {track.GAP} days off the list. "
               f"The fund is {track.FUND}. Orders use that day's levels with your current settings, stay open {track.ORDER_DAYS} trading days and "
               "follow the same fill rules as the backtest. Dividends are left out of both. Since December 22, 2026 the list also leaves out "
               "stocks with bad news.")
    if not local:
        st.caption(f"The hosted app only has the lists saved up to {max(hist)}. Your own computer keeps the full record.")


with record:
    if record.open:
        track_record()


with gov:
    if con is not None:
        a, mid, z = contracts.windows(pd.Timestamp(as_of).date())
        st.write(f"Contract dollars from usaspending.gov, scanned {as_of}. Latest year is {mid:%b %Y} to {z - dt.timedelta(days=1):%b %Y}, "
                 "because defense contracts are published about 90 days late.")
        st.caption("Contracts / revenue = latest year of contracts ÷ annual revenue. Growth / revenue = (latest year − prior year) ÷ annual revenue. "
                   "A candidate has contracts of at least 5% of revenue and positive growth. Growth is blank when the prior year looks "
                   "incomplete, which usually means the company changed its government ID. Contract dollars are booked when "
                   "awarded, so they can exceed a year's revenue.")
        if "older_revenue" in con and (n := int(con["older_revenue"].eq(True).sum())):
            st.caption(f"Yahoo gave no revenue for {n} of these companies in the latest scan, so an earlier figure is used.")
        g = con.assign(boost=con.boost.where(~con.suspect), cand=con.ticker.isin(cands)).sort_values("boost", ascending=False)
        g["latest"], g["prior"] = g.latest / 1e6, g.prior / 1e6
        g = g[["ticker", "company", "cand", "latest", "prior", "share", "boost"]]
        g.columns = ["Ticker", "Company", "Candidate", "Latest year ($M)", "Prior year ($M)", "Contracts / revenue", "Growth / revenue"]
        with st.container(horizontal=True, vertical_alignment="bottom"):
            word = st.text_input("Find a company or ticker", key="gov_find", width=320).strip()
            only = st.toggle("Candidates only", key="gov_only")
        if word:
            g = g[g.Company.str.contains(word, case=False, regex=False) | g.Ticker.str.contains(word, case=False, regex=False)]
        if only:
            g = g[g.Candidate]
        st.caption(f"Showing {len(g)} companies.")
        with st.container(key="wide_gov"):
            st.dataframe(g, hide_index=True, width="stretch", column_config={**PCT, **{c: st.column_config.NumberColumn(format="%,.0f")
                         for c in ("Latest year ($M)", "Prior year ($M)")}})
        with st.container(key="narrow_gov"):
            st.html("".join(ui.contract_card(r) for r in g.to_dict("records")) or "<p>No companies match.</p>")


check_news = st.cache_data(ttl=REFRESH, show_spinner="Checking the news")(newscheck.check)


def show_news(t, n):
    st.subheader("News")
    box = {"serious": st.error, "bad": st.warning, "mixed": st.info, "unknown": st.warning, "good": st.success}.get(n["answer"], st.info)
    text = newscheck.sentence(n)
    box(f"{text[0].upper()}{text[1:]}.".replace("$", "\\$"))
    label = {"serious": "Serious", "bad": "Bad", "good": "Good", "note": "Not counted"}
    counted = [x for x in n["items"] if x["level"] != "note"]
    rest = sorted((x for x in n["items"] if x["level"] == "note"), key=lambda x: x["date"], reverse=True)

    def listing(items, key):
        with st.container(key=f"wide_{key}"):
            st.dataframe(pd.DataFrame([{"Date": x["date"], "Read as": label[x["level"]], "About": x["topic"], "Headline": x["title"], "Source": x["source"],
                                        "Link": x["link"]} for x in items]), hide_index=True, width="stretch",
                         column_config={"Link": st.column_config.LinkColumn(display_text="Open"), "Headline": st.column_config.TextColumn(width="large")})
        with st.container(key=f"narrow_{key}"):
            st.html("".join(f"<p><b>{label[x['level']]}</b> <a href='{escape(x['link'] or '')}' target='_blank'>{escape(x['title'])}</a>"
                            f"<br><small>{x['date']:%b %-d} · {escape(x['source'])}</small></p>" for x in items))
    if counted:
        listing(counted, "searchnews")
    if rest:
        with st.expander(f"{len(rest)} more that didn't count"):
            listing(rest[:40], "searchrest")
    since = max(n["oldest"], dt.date.today() - dt.timedelta(days=newscheck.DAYS)) if n["oldest"] else None
    st.caption((f"Read {n['headlines']} headlines naming the company since {since:%B %-d}" if n["answer"] != "unknown" else "Yahoo returned no headlines")
               + (f", and its SEC filings from the last {newscheck.FILING_DAYS} days. " if n["filings"] else ". Its SEC filings couldn't be checked. ")
               + "This matches words in headlines, so it can miss or misread a story. Several stories on one event count once. Opinion pieces, "
                 "questions and price moves don't count. Open the ones that matter before you decide.")


def show_history(h):
    st.subheader("Past performance")
    pct = lambda v: "n/a" if v is None else f"{v:+.1f}%"
    st.html(ui.tiles([("Past year", pct(h["year"]), "price change"), ("S&P 500 fund", pct(h["fund_year"]), "over the same year"),
                      ("Deepest fall", pct(h["worst"]), f"from a high, in {h['years']:.0f} years of prices"), ("Below its high", pct(h["from_high"]), "where it is now")]))
    st.dataframe(pd.DataFrame(h["rows"], columns=["Period", "This stock %", "S&P 500 fund %"]), hide_index=True, width="stretch",
                 column_config={c: st.column_config.NumberColumn(format="%.1f%%") for c in ("This stock %", "S&P 500 fund %")})
    st.caption(advice.HISTORY_RECORD + " Dividends are left out.")


def toggle_watch(t):
    """Runs before the page is redrawn, so the list is saved and everything that uses it is up to date."""
    listed = st.session_state.watchlist
    if t in wl:
        st.session_state.watchlist = [x for x in listed if rules.ticker(x) != t]
    else:
        st.session_state.watchlist = [*listed, t]


def search():
    # The search lives only in this page, so refreshing the browser clears it.
    a, b, c = st.columns([2, 1, 1])
    typed = a.selectbox("Ticker or company", list(LABELS), index=None, key=f"search_{st.session_state.visit}", accept_new_options=True, filter_mode="prefix", placeholder="Start typing, such as AAPL or Apple")
    t = chosen(typed)
    if not t:
        st.write("Pick any US stock to see BUY or WAIT. If you own it, add what you paid to see HOLD, TRIM or SELL.")
        if P:
            search_links(P, "pick")
        return
    if not re.fullmatch(r"[A-Z][A-Z0-9-]{0,9}", t):
        st.error("No match. Pick a stock from the list, or type its symbol, such as AAPL.")
        return

    cost = b.number_input("You paid per share ($)", 0.0001, help="Only if you own it.", value=None, format="%.2f", key=f"cost_{t}_{st.session_state.visit}")
    shares = c.number_input("Shares you own", 0.0001, help="Optional.", value=None, format="%g", key=f"shares_{t}_{st.session_state.visit}")

    got = fetch([track.FUND] if t in prices else [track.FUND, t])
    df, fund = prices.get(t, got.get(t)), got.get(track.FUND)
    if df is None:
        st.error(f"No prices for {t}, or under 200 days of them. Check the symbol.")
        return
    live, L, f = df.attrs["live"], report.plan([t], {t: df}, s).get(t), facts(t)
    test, news, past = rules.backtest(df, s), check_news(t, f["name"], dt.date.today()), advice.history(df, fund)
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", key="searchhead"):
        st.subheader(f"{f['name'] or t} ({t})", width="content")
        st.button("Remove from Watchlist" if t in wl else "Add to Watchlist", icon=":material/bookmark_remove:" if t in wl else ":material/bookmark_add:",
                  key="watch_toggle", on_click=toggle_watch, args=(t,))
    if cost:
        verdict, why, trail = advice.holding(df, live, L, s)
        verdict, why = advice.with_news(verdict, why, news)
        careful = live < trail or news["answer"] in ("serious", "bad", "unknown")
        box = {"SELL": st.error, "TRIM": st.warning}.get(verdict) or (st.warning if careful else st.success)
        box(f"**{verdict}**: {why}.".replace("$", "\\$"))
        gain = f"{(live / cost - 1) * 100:+.1f}%"
        if shares:
            gain = f"{'-' if live < cost else '+'}${abs(live - cost) * shares:,.0f} ({gain})"
        metrics([("Price now", f"${live:,.2f}"), ("You paid", f"${cost:,.2f}"), ("Gain or loss", gain), ("Trailing stop", f"${trail:,.2f}")]
                + ([("Sell limit", f"${L['sell']:,.2f}")] if L else []), "search")
        show_news(t, news)
        show_history(past)
        if f["results"]:
            st.write(f"Next results: {f['results']:%B %-d, %Y}. The price can jump past your stop that day.")
        st.caption(advice.RECORD)
        note = advice.tax_note(cost, live, shares)
        if note:
            st.info(note.replace("$", "\\$"))
        st.caption("What you paid doesn't change the verdict, only your gain or loss and the tax note. It isn't saved: "
                   "refreshing the page clears it. To keep it, add the stock in My holdings.")
        chart(df, [("You paid", cost), ("Trailing stop", trail)] + ([("Sell limit", L["sell"])] if L else []), f"search_{t}")
        formula_table(advice.holding_formulas(df, live, L, s, trail))
        return
    checks = advice.buy_checks(L, live, test, f["results"], market.current(), s, news, past)
    failed = [n for n, ok, _ in checks if not ok]
    if failed:
        lead = newscheck.sentence(news)
        lead = f"{lead[0].upper()}{lead[1:]}. " if "News" in failed else ""
        st.warning(f"**WAIT**: {lead}{len(failed)} of {len(checks)} checks failed ({', '.join(failed).lower()}).")
    else:
        st.success(f"**BUY** on a limit of \\${L['buy']:,.2f}, up to {L['shares']} shares. All {len(checks)} checks passed.")
    if L:
        level_metrics(L | {"live": live}, "search")
    show_news(t, news)
    show_history(past)
    st.subheader("All checks")
    st.table(pd.DataFrame([(n, "Pass" if ok else "Fail", d.replace("$", "\\$")) for n, ok, d in checks],
                          columns=["Check", "Result", "Detail"]).set_index("Check"))
    st.caption("Today's 10 checks the news too, but not the past year, and there a weak market is only a warning. So a stock on that list can still be WAIT here.")
    chart(df, levels_on(L) if L else [], f"search_{t}")
    if L:
        formula_table(rules.formulas(df.iloc[-1], L, s))
    backtest_tables(test)


with find:
    if find.open:
        search()
    else:  # new boxes on the next visit, so the tab always opens empty
        st.session_state.visit += 1
