"""Look and layout: the page's CSS and the small HTML pieces. No trading logic here."""
import base64
from html import escape
from pathlib import Path

LIGHT = dict(surface="#ffffff", line="#cfdedb", ink="#14211f", soft="#50625f", accent="#0b7a6b", on="#ffffff", track="#dbe7e5",
             good="#0b7a6b", mid="#a15c00", bad="#b3352c",
             page="linear-gradient(155deg, #d3f1e6 0%, #eaf4f7 38%, #dbe8fb 100%)")
DARK = dict(surface="#121d28", line="#2a3b49", ink="#e9f1f0", soft="#a3b5b7", accent="#35c2ac", on="#06201c", track="#263746",
            good="#35c2ac", mid="#e5a13c", bad="#f07f74",
            page="linear-gradient(155deg, #0b3a3a 0%, #0d1a27 42%, #14254a 100%)")


LOGO = Path(__file__).parent / "assets/logo.svg"


def css(dark):
    c = DARK if dark else LIGHT
    logo = "data:image/svg+xml;base64," + base64.b64encode(LOGO.read_bytes()).decode()
    bar = "#0b1a22" if dark else "#ffffff"
    return "<style>:root {" + "".join(f"--w-{k}: {v};" for k, v in c.items()) + f"--w-bar: {bar}; --w-logo: url({logo});" + "}" + """
.stApp {background: var(--w-page) fixed}
.stAppHeader, .stSidebar {background: transparent}
.stAppHeader, .stAppHeader * {pointer-events: none !important}
.stAppHeader, .stAppToolbar {height: 3.75rem !important; min-height: 0 !important; padding-top: 0 !important; padding-bottom: 0 !important; align-items: center}
.stAppHeader button, .stAppHeader button * {pointer-events: auto !important}
[data-testid=stToolbarActions], [data-testid=stAppDeployButton] {display: none}
.stMainBlockContainer > * {flex: 1 0 auto}
.stElementContainer:has(> * .footer), .stElementContainer:has(.footer) {margin-top: auto}
.stSidebar > div:first-child {background: color-mix(in srgb, var(--w-surface) 82%, transparent)}
.stMainBlockContainer {max-width: 1440px; padding: 0 clamp(1rem, 3vw, 3rem) 0; min-height: 100vh; display: flex; flex-direction: column}
h1 {font-size: clamp(1.7rem, 1.2rem + 1.8vw, 2.6rem) !important; padding: 0 !important}

/* rounded tabs, in a bar that scrolls sideways on small screens */
.stTabs [role=tablist] {gap: 4px; padding: 5px; border: 1px solid var(--w-line); border-radius: 999px; background: var(--w-surface);
  width: 100%; box-sizing: border-box; align-items: center; overflow-x: auto; scrollbar-width: none}
.stTabs [role=tab] {border-radius: 999px; padding: 0 18px; min-height: 42px; height: 42px; white-space: nowrap; flex: 1 0 auto; margin: 0 !important;
  display: flex; align-items: center; justify-content: center; color: var(--w-soft)}
.stTabs [role=tab]:hover {background: var(--w-track); color: var(--w-ink)}
.stTabs [role=tab][aria-selected=true] {background: var(--w-accent); color: var(--w-on)}
.stTabs [role=tab] p {font-weight: 600; margin: 0; line-height: 1}
.stTabs .react-aria-SelectionIndicator {display: none}
.stTabs [role=tablist]::before, .stTabs [role=tablist]::after {display: none !important}
.stTabs [role=tablist] {box-shadow: none !important}
.stTabs button[aria-hidden], .stTabs [data-testid*=Scroll] {border-radius: 999px; background: var(--w-surface) !important}

.tag {border-radius: 99px; padding: 2px 10px; font-size: .85rem; font-weight: 650; color: var(--w-surface)}

/* header bar: stays at the top, and its color runs the full width of the page */
[data-testid=stLayoutWrapper]:has(> .st-key-topbar), .st-key-topbar {position: sticky; top: 0; z-index: 90}
.st-key-topbar, .footer {background: var(--w-bar); box-shadow: 0 0 0 100vmax var(--w-bar); clip-path: inset(0 -100vmax)}
[data-testid=stLayoutWrapper]:has(> .st-key-topbar) {flex: none}
.st-key-topbar {height: 3.75rem; min-height: 3.75rem; box-sizing: border-box; flex-wrap: nowrap !important; align-items: center !important; padding-right: 2.6rem}
.st-key-topbar::after, .footer::before {content: ""; position: absolute; left: 0; right: 0; height: 1px;
  border-image: linear-gradient(var(--w-line), var(--w-line)) fill 0 / 0 / 0 100vmax} /* drawn past the edges without making the page wider */
[data-testid=stStatusWidget] {display: none} /* it covered the menu button; spinners already show loading */
.st-key-topbar::after {bottom: 0}
.footer::before {top: 0}
.stApp:has([data-testid=stExpandSidebarButton]) .st-key-topbar {padding-left: 2.4rem}
.st-key-home, .st-key-home > div {height: 44px !important; display: flex; align-items: center; margin: 0 !important}
.st-key-home button {border: 0 !important; background: none !important; padding: 0 6px 0 0; min-height: 44px; border-radius: 12px}
.st-key-home button::before {content: ""; width: 38px; height: 38px; flex: none; margin-right: 10px; background: var(--w-logo) center/contain no-repeat;
  transition: transform .2s}
.st-key-home button:hover::before {transform: rotate(-8deg) scale(1.06)}
.st-key-home button p {font-size: 1.35rem; font-weight: 600; letter-spacing: -.01em; color: var(--w-ink)}
.st-key-home button strong {font-weight: 800; color: var(--w-accent)}
.st-key-menu button[data-testid=stPopoverButton] {width: 44px; height: 44px; min-width: 0; padding: 0; justify-content: center;
  border: 0 !important; background: none !important; box-shadow: none !important}
.st-key-menu button[data-testid=stPopoverButton]:hover {color: var(--w-accent)}
.st-key-menu button[data-testid=stPopoverButton]:focus-visible {outline: 2px solid var(--w-accent) !important; border-radius: 10px}
.st-key-menu button[data-testid=stPopoverButton] [data-testid=stIconMaterial] {font-size: 1.6rem}
.st-key-menu button[data-testid=stPopoverButton] p {position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); margin: 0}
.st-key-menu button[data-testid=stPopoverButton] > div > :last-child:not(:first-child), .st-key-menu button[data-testid=stPopoverButton] > :last-child:not(:first-child) {display: none}
.who {font-size: .85rem; color: var(--w-soft); white-space: nowrap}
.footer {position: relative; margin-top: 28px; padding: 22px 0 26px; display: flex; flex-wrap: wrap; gap: 14px 40px; align-items: center;
  font-size: .85rem; color: var(--w-soft)}
.footer .brand {display: flex; align-items: center; gap: 10px; font-size: 1.05rem; font-weight: 600; color: var(--w-ink)}
.footer .brand i, .welcome i {display: block; width: 28px; height: 28px; background: var(--w-logo) center/contain no-repeat}
.footer .brand b, .welcome b {color: var(--w-accent)}
.footer p {margin: 0; flex: 1 1 320px; max-width: 760px; font-size: inherit}
.st-key-welcome {max-width: 460px; margin: 7vh auto 0; padding: 34px 30px !important; background: var(--w-surface); border-radius: 26px !important}
.welcome {text-align: center}
.welcome i {width: 108px; height: 108px; margin: 0 auto 10px}
.welcome h1 {font-size: 2.2rem !important}
.welcome p {color: var(--w-soft); margin: 8px 0 4px}
[data-testid=stMetricValue] {font-size: clamp(1.25rem, 1rem + .9vw, 1.8rem)}
[data-testid=stMetric] {background: var(--w-surface); border-radius: 14px}
@media (pointer: coarse) {[data-testid=stButtonGroup] button, .stPills button {min-height: 40px}}

/* tiles across the top */
.tilebox {container-type: inline-size}
.tiles {display: grid; grid-template-columns: 1fr 1fr; gap: 12px}
@container (min-width: 720px) {.tiles {grid-template-columns: repeat(4, 1fr)}}
.tile {background: var(--w-surface); border: 1px solid var(--w-line); border-radius: 18px; padding: 14px 18px}
.tile .k {font-size: .85rem; color: var(--w-soft)}
.tile .v {font-size: 1.5rem; font-weight: 650; line-height: 1.3; color: var(--w-ink)}
.tile .n {font-size: .82rem; color: var(--w-soft)}
.meter {height: 8px; border-radius: 99px; background: var(--w-track); margin: 8px 0 6px; overflow: hidden}
.meter i {display: block; height: 100%; border-radius: 99px}

/* stock cards: as many columns as fit */
.st-key-cardgrid {display: grid !important; grid-template-columns: repeat(auto-fill, minmax(min(100%, 285px), 1fr)); gap: 14px}
.st-key-cardgrid > div {width: 100% !important; min-width: 0}
[class*="st-key-card_"], .card, .stPlotlyChart, .stExpander details {background: var(--w-surface)}
[class*="st-key-card_"] {border-radius: 20px !important; transition: transform .15s, box-shadow .15s}
[class*="st-key-card_"]:hover {transform: translateY(-2px); box-shadow: 0 10px 26px #0000002b}
.stPlotlyChart {border-radius: 18px; overflow: hidden; border: 1px solid var(--w-line)}
.stTable table {background: var(--w-surface)}
.card {border: 1px solid var(--w-line); border-radius: 18px; padding: 14px 16px; margin-bottom: 10px}
.top {display: flex; justify-content: space-between; align-items: baseline; gap: 8px; font-size: 1.25rem; font-weight: 650}
.more {font-size: .86rem; color: var(--w-soft)}
.nums {display: grid; grid-template-columns: repeat(4, auto); justify-content: space-between; gap: 6px; margin-top: 12px; font-weight: 600}
.nums span {display: block; font-size: .76rem; font-weight: 400; color: var(--w-soft)}
.range {position: relative; height: 8px; border-radius: 99px; background: var(--w-track); margin: 20px 6px 8px}
.range b {position: absolute; top: -4px; width: 2px; height: 16px; background: var(--w-soft)}
.range i {position: absolute; top: -4px; width: 16px; height: 16px; margin-left: -8px; border-radius: 50%; background: var(--w-accent);
  border: 3px solid var(--w-surface); box-sizing: border-box}

/* an arrow that lists the tabs. watch_scroll() marks the page once the tab bar is out of sight, and it slides in from the left of the logo. */
[data-testid=stLayoutWrapper]:has(> .st-key-scripts) {display: none}
.st-key-barleft {flex-wrap: nowrap !important; gap: 0 !important}
[data-testid=stLayoutWrapper]:has(> .st-key-jump) {flex: none; width: 0 !important; min-width: 0 !important; overflow: hidden; visibility: hidden; opacity: 0; transform: translateX(-24px);
  transition: width .22s ease, opacity .18s ease, transform .22s ease, visibility .22s}
html[data-tabs-hidden] [data-testid=stLayoutWrapper]:has(> .st-key-jump) {width: 46px !important; visibility: visible; opacity: 1; transform: none}
.st-key-jump {width: 44px !important}
.st-key-jump button[data-testid=stPopoverButton] {width: 40px; height: 44px; min-height: 44px; min-width: 0; padding: 0; justify-content: center;
  border: 0 !important; background: none !important; box-shadow: none !important}
.st-key-jump button[data-testid=stPopoverButton]:hover {color: var(--w-accent)}
.st-key-jump button[data-testid=stPopoverButton]:focus-visible {outline: 2px solid var(--w-accent) !important; outline-offset: -2px; border-radius: 10px}
.st-key-jump button[data-testid=stPopoverButton] p {position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); margin: 0}
.st-key-jump button[data-testid=stPopoverButton] [data-testid=stIconMaterial] {font-size: 1.8rem; margin: 0}
.st-key-jump button[data-testid=stPopoverButton] > div > :last-child:not(:first-child), .st-key-jump button[data-testid=stPopoverButton] > :last-child:not(:first-child) {display: none}
[class*="st-key-narrow_"] {display: none}
@media (max-width: 768px) {
  [class*="st-key-wide_"] {display: none}
  [class*="st-key-narrow_"] {display: block}
  .tiles {gap: 10px}
  h1 {font-size: 1.45rem !important}
  .who {display: none}
  [class*="st-key-metrics_"] {display: grid !important; grid-template-columns: 1fr 1fr; gap: 10px}
  [class*="st-key-metrics_"] > div, [class*="st-key-metrics_"] [data-testid=stMetric] {width: 100% !important}
  .tile {padding: 12px 14px}
  .tile .v {font-size: 1.2rem}
}
@media (prefers-reduced-motion: reduce) {[data-testid=stLayoutWrapper]:has(> .st-key-jump) {transition: none} .st-key-home button::before {transition: none} [class*="st-key-card_"] {transition: none} [class*="st-key-card_"]:hover {transform: none}}
</style>"""


def tile(label, value, note="", score=None):
    """One number. With a score out of 100 it also gets a bar: green from 60, amber from 40, red below."""
    bar = ""
    if score is not None:
        color = "good" if score >= 60 else "mid" if score >= 40 else "bad"
        bar = f"<div class='meter'><i style='width:{max(0, min(100, score)):.0f}%;background:var(--w-{color})'></i></div>"
    return f"<div class='tile'><div class='k'>{escape(label)}</div><div class='v'>{escape(str(value))}</div>{bar}<div class='n'>{escape(note)}</div></div>"


def tiles(items):
    return "<div class='tilebox'><div class='tiles'>" + "".join(tile(*i) for i in items) + "</div></div>"


def stock_card(t, L, target):
    """Price now on a line from the stop to the sell limit, with a tick at the buy limit."""
    at = lambda v: max(0, min(100, (v - L["stop"]) / (L["sell"] - L["stop"]) * 100))
    when = f"{L['results']:%b %-d}" if L["results"] else "unknown"
    nums = "".join(f"<div><span>{k}</span>{v}</div>" for k, v in (
        ("Stop", f"${L['stop']:,.2f}"), ("Buy limit", f"${L['buy']:,.2f}"), ("Sell limit", f"${L['sell']:,.2f}"), ("Shares", L["shares"])))
    return (f"<div class='top'><div>{escape(t)}</div><div>${L['live']:,.2f}</div></div>"
            f"<div class='more'>{escape(L.get('name') or '')} · {escape(L['source'])}</div>"
            f"<div class='range' role='img' aria-label='Price now is {at(L['live']):.0f}% of the way from the stop to the sell limit'>"
            f"<b style='left:{at(L['buy']):.1f}%'></b><i style='left:{at(L['live']):.1f}%'></i></div>"
            f"<div class='nums'>{nums}</div>"
            f"<div class='more' style='margin-top:10px'>Target +{target:.0f}% · Results {when} · Backtest {L['backtest']['return']:+.1f}%, "
            f"{L['backtest']['win_rate']:.0f}% wins</div>"
            + (f"<div class='more' style='margin-top:6px'><b>{escape(L['owned'])}</b></div>" if L.get("owned") else "")
            + (f"<div class='more' style='margin-top:6px'>News: {escape(L['news'])}</div>" if L.get("news") else ""))


def holding_card(r):
    color = {"SELL": "bad", "TRIM": "mid"}.get(r["Verdict"], "good")
    sign = "-" if r["Gain or loss"] < 0 else "+"
    note = f"<div class='more' style='margin-top:6px'><b>{escape(r['Note'])}</b></div>" if r["Note"] else ""
    news = f"<div class='more' style='margin-top:6px'>News: {escape(r['News'])}</div>" if r["News"] and "news" not in r["Why"].lower() else ""
    rebuy = f" · If you sell today, rebuy from {r['Rebuy from']:%b %-d, %Y}" if r["Rebuy from"] else ""
    return (f"<div class='card'><div class='top'><div>{escape(r['Ticker'])}</div><span class='tag' style='background:var(--w-{color})'>{r['Verdict']}</span></div>"
            f"<div class='nums'><div><span>Shares</span>{r['Shares']:g}</div><div><span>Paid</span>${r['Paid']:,.2f}</div>"
            f"<div><span>Now</span>${r['Price now']:,.2f}</div><div><span>Gain or loss</span>{sign}${abs(r['Gain or loss']):,.0f}</div></div>"
            f"<div class='more' style='margin-top:8px'>{escape(r['Why'])}{rebuy}</div>{news}{note}</div>")


def footer(note):
    return (f"<footer class='footer'><div class='brand'><i></i><span>Analyst<b>IQ</b></span></div><p>{escape(note)}</p>"
            "<p>Data: Yahoo Finance, SEC, Nasdaq, Financial Modeling Prep and usaspending.gov.</p></footer>")


def welcome():
    return "<div class='welcome'><i></i><h1>Analyst<b>IQ</b></h1><p>Buy, hold or sell checks for US stocks, with the reasons behind each one.</p></div>"


def watch_card(r):
    money = lambda v: "n/a" if v is None else f"${v:,.2f}"
    yes = r["In Today's 10"] == "Yes"
    return (f"<div class='card'><div class='top'><div>{escape(r['Ticker'])}</div><div>{money(r['Price now'])}</div></div>"
            f"<div class='nums'><div><span>Buy limit</span>{money(r['Buy limit'])}</div><div><span>Stop</span>{money(r['Stop'])}</div>"
            f"<div><span>Sell limit</span>{money(r['Sell limit'])}</div></div>"
            f"<div class='more' style='margin-top:8px'>{'' if yes else 'Not in today’s list: '}{escape(r['Why'] if yes else r['Why'][0].lower() + r['Why'][1:])}</div></div>")


def contract_card(r):
    money = lambda m: f"${m / 1000:,.1f}B" if abs(m) >= 1000 else f"${m:,.0f}M"
    pct = lambda v: "n/a" if v is None or v != v else f"{v:.1f}%"  # v != v: a blank in the table
    tag = "<div class='tag' style='background:var(--w-accent);color:var(--w-on)'>Candidate</div>" if r["Candidate"] else ""
    return (f"<div class='card'><div class='top'><div>{escape(r['Ticker'])}</div>{tag}</div><div class='more'>{escape(r['Company'])}</div>"
            f"<div class='nums'><div><span>Latest year</span>{money(r['Latest year ($M)'])}</div><div><span>Prior year</span>{money(r['Prior year ($M)'])}</div>"
            f"<div><span>Of revenue</span>{pct(r['Contracts / revenue'])}</div><div><span>Growth</span>{pct(r['Growth / revenue'])}</div></div></div>")


def scroll_to_tabs(n):
    """Start a newly opened tab at its top. n makes each one different, so it runs every time.

    The new tab may still be too short to scroll that far, so it tries for up to 3 seconds and stops if you scroll yourself."""
    return (f"<script>/* {n} */ (() => {{const m = document.querySelector('[data-testid=stMain]'); if (!m) return; let tries = 30;"
            "const stop = () => {clearInterval(timer)}, go = () => {const t = document.querySelector('.stTabs [role=tablist]'); if (!tries--) return stop(); if (!t) return;"
            "const y = m.scrollTop + t.getBoundingClientRect().top - 72; m.scrollTop = y; if (tries < 20 && Math.abs(m.scrollTop - y) < 2) stop()};"
            "const timer = setInterval(go, 100); ['wheel', 'touchstart', 'keydown'].forEach(e => m.addEventListener(e, stop, {once: true, passive: true})); go()})()</script>")


def watch_scroll():
    """Mark the page while the tab bar is out of sight, so the styles can show the arrow in the header."""
    return ("<script>(() => {if (window.watchingTabs) return; window.watchingTabs = true; const f = () => {const t = document.querySelector('.stTabs [role=tablist]');"
            "document.documentElement.toggleAttribute('data-tabs-hidden', !!t && t.getBoundingClientRect().bottom < 62)};"
            "document.addEventListener('scroll', f, true); window.addEventListener('resize', f); setInterval(f, 500)})()</script>")
