"""Saved holdings, watchlists and risk settings for people who sign in with Google. Needs [auth] and [database] in .streamlit/secrets.toml (see README).

Google handles the password; this app never sees one. Each person's row is found by a hash of their Google account number, so the
database holds no name or email. Every read and write names that one row.
"""
import hashlib
import json

import streamlit as st

MAX_BYTES = 200_000
TABLE = """create table if not exists watchlist_accounts (
    id text primary key, data jsonb not null, version integer not null, saved timestamptz not null default now())"""


class Unavailable(Exception):
    pass


def configured():
    try:
        return bool(st.secrets["auth"]["client_id"] and st.secrets["database"]["url"])
    except Exception:  # no secrets file, or a part is missing
        return False


def user():
    """{"id", "email"} for the person signed in, or None."""
    if not configured() or not st.user.is_logged_in:
        return None
    who = st.user.to_dict()
    if not who.get("sub") or not who.get("iss"):
        return None
    return {"id": hashlib.sha256(f"{who['iss']}|{who['sub']}".encode()).hexdigest(), "email": who.get("email") or "your Google account"}


def _run(sql, args):
    import psycopg
    try:
        with psycopg.connect(st.secrets["database"]["url"], connect_timeout=10) as db:
            try:
                return db.execute(sql, args).fetchone()
            except psycopg.errors.UndefinedTable:
                db.rollback()
                db.execute(TABLE)
                return db.execute(sql, args).fetchone()
    except psycopg.Error as e:
        raise Unavailable(type(e).__name__) from None  # the full message can contain the database address


def load(who):
    """(data, version). ({}, 0) for a new account. Raises Unavailable, so a failed read is never mistaken for an empty account."""
    row = _run("select data, version from watchlist_accounts where id = %s", (who,))
    return (row[0], row[1]) if row else ({}, 0)


def save(who, data, version):
    """The new version number, or None if the row changed since `version` was read (another tab or device), in which case nothing is written."""
    text = json.dumps(data)
    if len(text) > MAX_BYTES:
        raise Unavailable("too big")
    if version == 0:
        row = _run("insert into watchlist_accounts (id, data, version) values (%s, %s, 1) on conflict do nothing returning version", (who, text))
    else:
        row = _run("update watchlist_accounts set data = %s, version = version + 1, saved = now() where id = %s and version = %s returning version",
                   (text, who, version))
    return row[0] if row else None


def delete(who):
    _run("delete from watchlist_accounts where id = %s returning id", (who,))
