# AnalystIQ

Up to 10 US stocks with a suggested buy limit, stop, sell limit and position size, plus a 3-year backtest of the same rule.
An Options tab suggests selling a put at the buy limit and a call at the sell limit, priced from Yahoo's option chains.
A Search tab gives BUY or WAIT for any US ticker, or HOLD, TRIM or SELL if you enter what you paid.
It reads prices from Yahoo Finance and contract data from usaspending.gov. It is read-only and cannot place orders.
This is rules-based output, not financial advice.

## Run it on your computer

Needs Python 3.10 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/streamlit run app.py --server.address localhost
```

## Host it on Streamlit Community Cloud

1. Go to https://share.streamlit.io, sign in with GitHub and choose **Create app**.
2. Pick this repository, with `app.py` as the main file.
3. Under **Advanced settings → Secrets**, add your free Financial Modeling Prep key: `FMP_API_KEY = "your key"`.

The app shows its last saved data at once and refreshes it in the background, at most once an hour. `seed/` is a starter copy for when a host has wiped the saved files.

## Change it

- Watchlist tab: your tickers. Menu: your risk settings. `watchlist.csv` is only the starter list
- `data/holdings.json`: your holdings, saved only on your computer and never committed. Add stocks by hand or from a PDF statement (`statement.py`), which is read in memory and not kept
- `rules.py`: the trading rule, position size and backtest
- `ui.py` and `.streamlit/config.toml`: colors and layout
- `advice.py`: the Search tab's rules
- `.fmp_key`: your Financial Modeling Prep key when running locally (never committed)

`skills/` contains MIT-licensed code by TraderMonty and Jake Schincariol. See `skills/licenses`.

The Search tab checks news first (`newscheck.py`: Yahoo headlines and the company's SEC 8-K filings), then past performance, then the price rules. It matches words in headlines, so read the stories before acting.

## Accounts

Signing in with Google saves a person's holdings, watchlist and risk settings in a Postgres database, so they appear on any device. Until it's set up, the sign-in page stays hidden and everyone uses the app as a guest.

1. **Database:** create a free project at neon.com and copy its connection string.
2. **Google:** in the Google Cloud console, open Google Auth Platform, create a client of type "Web application", and add `https://claude-stock.streamlit.app/oauth2callback` as an authorized redirect URI (and `http://localhost:8501/oauth2callback` to use it on your computer).
3. **Secrets:** fill in `.streamlit/secrets.example.toml` and paste it into the hosted app under Settings > Secrets.

The app creates its own table. Each row is found by a hash of the Google account number; no names or emails are stored.
