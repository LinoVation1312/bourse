"""Données synthétiques (marche aléatoire avec journées de tendance, d'oscillation et calmes).
Servent aux tests et à la démo hors ligne : AUCUNE valeur de ces résultats ne dit quoi que ce soit du vrai marché."""
import numpy as np
import pandas as pd

from .donnees import seance


def barres(jours=120, minutes=5, prix=500.0, graine=0, avec_types=False):
    rng = np.random.default_rng(graine)
    dates = pd.bdate_range("2025-01-02", periods=jours)
    n = 390 // minutes
    rows, idx, types = [], [], {}
    for d in dates:
        kind = rng.choice(["hausse", "baisse", "oscillant", "calme"], p=[0.25, 0.2, 0.35, 0.2])
        types[d.date()] = kind
        vol = {"calme": 0.0004, "oscillant": 0.0010, "hausse": 0.0009, "baisse": 0.0011}[kind] * np.sqrt(minutes / 5)
        drift = {"hausse": 0.00025, "baisse": -0.00025}.get(kind, 0.0) * minutes / 5
        prix *= 1 + rng.normal(0, 0.004)
        ancre = prix
        for k in range(n):
            r = drift + rng.normal(0, vol)
            if kind == "oscillant":
                r -= 0.15 * (prix / ancre - 1)
            o = prix
            c = prix * (1 + r)
            h, l = max(o, c) * (1 + abs(rng.normal(0, vol / 2))), min(o, c) * (1 - abs(rng.normal(0, vol / 2)))
            rows.append((o, h, l, c, float(rng.integers(50_000, 150_000))))
            idx.append(pd.Timestamp(d.date()).tz_localize("America/New_York") + pd.Timedelta(hours=9, minutes=30 + k * minutes))
            prix = c
    df = seance(pd.DataFrame(rows, columns=["Open", "High", "Low", "Close", "Volume"], index=pd.DatetimeIndex(idx)))
    return (df, types) if avec_types else df
