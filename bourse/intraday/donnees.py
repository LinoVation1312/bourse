"""Barres intrajournalières de la séance régulière US (9h30-16h, heure de New York).

Sources :
  - Alpaca (gratuit avec une clé, flux IEX) : plusieurs années en 5 min. Variables ALPACA_KEY et ALPACA_SECRET.
  - Yahoo (sans clé) : 60 jours en 5 min, 730 jours en 60 min. Pour 2 ans sans Alpaca, le backtest tourne donc en 60 min.
  - CSV : <dossier_csv>/<SYMBOLE>.csv avec les colonnes datetime, Open, High, Low, Close, Volume.
"""
import os
import datetime as dt
import pathlib

import pandas as pd

NY = "America/New_York"
OUVERTURE, CLOTURE = dt.time(9, 30), dt.time(16, 0)


def seance(df):
    """Garde la séance régulière, index en heure de New York, colonne `jour`."""
    if df is None or df.empty:
        return None
    df = df.copy()
    idx = pd.to_datetime(df.index)
    idx = idx.tz_localize("UTC") if idx.tz is None else idx
    df.index = idx.tz_convert(NY)
    t = df.index.time
    df = df[(t >= OUVERTURE) & (t < CLOTURE)]
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df[["Open", "High", "Low", "Close", "Volume"]].astype(float).dropna(subset=["Close"])
    df["jour"] = df.index.date
    return df if len(df) else None


def minutes_par_barre(df):
    d = pd.Series(df.index).diff().dropna()
    d = d[d < pd.Timedelta(hours=3)]
    return int(round(d.median().total_seconds() / 60)) if len(d) else 5


def _yahoo(symboles, jours, intervalle):
    from .. import data
    if intervalle <= 5 and jours <= 59:
        raw = data.intraday(symboles, period=f"{jours}d", interval=f"{intervalle}m")
    else:
        raw = data.intraday(symboles, period=f"{min(jours, 729)}d", interval="60m")
    return {s: seance(df) for s, df in raw.items()}


def _alpaca(symboles, jours, intervalle, key, secret):
    import requests
    fin = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=20)
    debut = fin - dt.timedelta(days=int(jours * 7 / 5) + 3)
    out = {}
    for s in symboles:
        rows, token = [], None
        while True:
            params = {"symbols": s, "timeframe": f"{intervalle}Min", "start": debut.isoformat(), "end": fin.isoformat(),
                      "limit": 10000, "feed": "iex", "adjustment": "all"}
            if token:
                params["page_token"] = token
            r = requests.get("https://data.alpaca.markets/v2/stocks/bars", params=params, timeout=30,
                             headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
            r.raise_for_status()
            j = r.json()
            rows += j.get("bars", {}).get(s, []) or []
            token = j.get("next_page_token")
            if not token:
                break
        if rows:
            df = pd.DataFrame(rows)
            df.index = pd.to_datetime(df.t, utc=True)
            df = df.rename(columns={"o": "Open", "h": "High", "l": "Low", "c": "Close", "v": "Volume"})
            out[s] = seance(df)
    return out


def _csv(symboles, dossier):
    out = {}
    for s in symboles:
        p = pathlib.Path(dossier) / f"{s}.csv"
        if p.exists():
            df = pd.read_csv(p)
            col = next(c for c in df.columns if c.lower() in ("datetime", "date", "timestamp", "t"))
            df.index = pd.to_datetime(df[col], utc=True)
            out[s] = seance(df)
    return out


def charger(reg, symboles=None, jours=None):
    """{symbole: DataFrame} et le nom de la source utilisée."""
    from .reglages import ROOT
    d = reg["donnees"]
    symboles = symboles or reg["symboles"]
    jours = jours or d["jours"]
    src = d["source"]
    key, secret = os.environ.get("ALPACA_KEY"), os.environ.get("ALPACA_SECRET")
    if src == "csv":
        res, nom = _csv(symboles, ROOT / d["dossier_csv"]), "fichiers CSV"
    elif src == "alpaca" or (src == "auto" and key and secret):
        res, nom = _alpaca(symboles, jours, d["intervalle_min"], key, secret), f"Alpaca IEX {d['intervalle_min']} min"
    else:
        res = _yahoo(symboles, jours, d["intervalle_min"])
        nom = "Yahoo " + ("5 min" if d["intervalle_min"] <= 5 and jours <= 59 else "60 min (limite Yahoo pour 2 ans)")
    return {k: v for k, v in res.items() if v is not None}, nom
