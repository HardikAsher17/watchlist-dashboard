"""Look and layout: the page's CSS and the small HTML pieces. No trading logic here."""
from html import escape

LIGHT = dict(surface="#ffffff", line="#cfdedb", ink="#14211f", soft="#50625f", accent="#0b7a6b", on="#ffffff", track="#dbe7e5",
             good="#0b7a6b", mid="#a15c00", bad="#b3352c",
             page="linear-gradient(155deg, #d3f1e6 0%, #eaf4f7 38%, #dbe8fb 100%)")
DARK = dict(surface="#121d28", line="#2a3b49", ink="#e9f1f0", soft="#a3b5b7", accent="#35c2ac", on="#06201c", track="#263746",
            good="#35c2ac", mid="#e5a13c", bad="#f07f74",
            page="linear-gradient(155deg, #0b3a3a 0%, #0d1a27 42%, #14254a 100%)")


def css(dark):
    c = DARK if dark else LIGHT
    return "<style>:root {" + "".join(f"--w-{k}: {v};" for k, v in c.items()) + "}" + """
.stApp {background: var(--w-page) fixed}
.stAppHeader, .stSidebar {background: transparent}
.stSidebar > div:first-child {background: color-mix(in srgb, var(--w-surface) 82%, transparent)}
.stMainBlockContainer {max-width: 1440px; padding: 3.75rem clamp(1rem, 3vw, 3rem) 3rem}
h1 {font-size: clamp(1.7rem, 1.2rem + 1.8vw, 2.6rem) !important; padding: 0 !important}

/* rounded tabs, in a bar that scrolls sideways on small screens */
.stTabs [role=tablist] {gap: 4px; padding: 5px; border: 1px solid var(--w-line); border-radius: 999px; background: var(--w-surface);
  width: fit-content; max-width: 100%; overflow-x: auto; scrollbar-width: none}
.stTabs [role=tab] {border-radius: 999px; padding: 0 18px; min-height: 42px; height: 42px; white-space: nowrap; flex: none; color: var(--w-soft)}
.stTabs [role=tab]:hover {background: var(--w-track); color: var(--w-ink)}
.stTabs [role=tab][aria-selected=true] {background: var(--w-accent); color: var(--w-on)}
.stTabs [role=tab] p {font-weight: 600}
.stTabs .react-aria-SelectionIndicator {display: none}
.stTabs [role=tablist]::before, .stTabs [role=tablist]::after {display: none !important}
.stTabs [role=tablist] {box-shadow: none !important}
.stTabs button[aria-hidden], .stTabs [data-testid*=Scroll] {border-radius: 999px; background: var(--w-surface) !important}

.tag {border-radius: 99px; padding: 2px 10px; font-size: .85rem; font-weight: 650; color: var(--w-surface)}
.st-key-head {margin-bottom: 6px; flex-wrap: nowrap !important}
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

[class*="st-key-narrow_"] {display: none}
@media (max-width: 768px) {
  [class*="st-key-wide_"] {display: none}
  [class*="st-key-narrow_"] {display: block}
  .tiles {gap: 10px}
  h1 {font-size: 1.45rem !important}
  [class*="st-key-metrics_"] {display: grid !important; grid-template-columns: 1fr 1fr; gap: 10px}
  [class*="st-key-metrics_"] > div, [class*="st-key-metrics_"] [data-testid=stMetric] {width: 100% !important}
  .tile {padding: 12px 14px}
  .tile .v {font-size: 1.2rem}
}
@media (prefers-reduced-motion: reduce) {[class*="st-key-card_"] {transition: none} [class*="st-key-card_"]:hover {transform: none}}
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
            + (f"<div class='more' style='margin-top:6px'><b>{escape(L['owned'])}</b></div>" if L.get("owned") else ""))


def holding_card(r):
    color = {"SELL": "bad", "TRIM": "mid"}.get(r["Verdict"], "good")
    sign = "-" if r["Gain or loss"] < 0 else "+"
    note = f"<div class='more' style='margin-top:6px'><b>{escape(r['Note'])}</b></div>" if r["Note"] else ""
    rebuy = f" · If you sell today, rebuy from {r['Rebuy from']:%b %-d, %Y}" if r["Rebuy from"] else ""
    return (f"<div class='card'><div class='top'><div>{escape(r['Ticker'])}</div><span class='tag' style='background:var(--w-{color})'>{r['Verdict']}</span></div>"
            f"<div class='nums'><div><span>Shares</span>{r['Shares']:g}</div><div><span>Paid</span>${r['Paid']:,.2f}</div>"
            f"<div><span>Now</span>${r['Price now']:,.2f}</div><div><span>Gain or loss</span>{sign}${abs(r['Gain or loss']):,.0f}</div></div>"
            f"<div class='more' style='margin-top:8px'>{escape(r['Why'])}{rebuy}</div>{note}</div>")
