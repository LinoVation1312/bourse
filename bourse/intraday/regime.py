"""Indicateurs intrajournaliers et détection du régime de la journée.

Quatre régimes : tendance haussière, tendance baissière, journée qui oscille, marché calme. Mesures :
  - ATR journalier (14 j, connu la veille) : l'échelle « normale » d'une journée ;
  - écart-type des rendements par barre (5 min) comparé à sa médiane des 20 jours précédents ;
  - ADX intrajournalier (force de tendance, 14 barres) ;
  - pente de la VWAP : déplacement de la VWAP depuis l'ouverture, en ATR journalier.

`etiquettes_jours` classe chaque journée APRÈS coup (sert au détail des résultats par régime).
`regime_en_cours` classe la journée avec les seules barres déjà connues (sert à la stratégie adaptative).
"""
import numpy as np
import pandas as pd

from ..indicators import atr as atr_wilder, rsi

REGIMES = {"hausse": "Tendance haussière", "baisse": "Tendance baissière", "oscillant": "Journée qui oscille",
           "calme": "Marché calme", "inconnu": "Pas assez d'historique"}
MINUTES_SEANCE = 390


def _wilder(s, n):
    return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def adx(h, l, c, n=14):
    up, dn = h.diff(), -l.diff()
    pdm = up.where((up > dn) & (up > 0), 0.0)
    mdm = dn.where((dn > up) & (dn > 0), 0.0)
    pc = c.shift()
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    a = _wilder(tr, n)
    pdi, mdi = 100 * _wilder(pdm, n) / a, 100 * _wilder(mdm, n) / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return _wilder(dx.fillna(0), n)


def col_ema(n):
    return f"ema_{n}"


def col_bb(n, k):
    return f"bb_{n}_{k}"


def preparer(df, reg, regs_variantes=()):
    """Ajoute les indicateurs (tous causaux : à la barre i, seules les barres <= i sont utilisées).
    regs_variantes : réglages des variantes, pour calculer aussi leurs moyennes, bandes et RSI."""
    d = df.copy()
    d.attrs = {}
    c, h, l, v = d.Close, d.High, d.Low, d.Volume
    spans, bbs, rsis = set(), set(), set()
    for r in [reg, *regs_variantes]:
        s = r["strategies"]
        spans |= {s["ema"]["rapide"], s["ema"]["lente"]}
        mr = s["retour_moyenne"]
        bbs.add((mr["periode_bb"], mr["ecarts_bb"]))
        rsis.add(mr["periode_rsi"])
    for n in spans:
        d[col_ema(n)] = c.ewm(span=n, adjust=False).mean()
    for n, k in bbs:
        mid, sd = c.rolling(n).mean(), c.rolling(n).std()
        d[col_bb(n, k) + "_mid"], d[col_bb(n, k) + "_haut"], d[col_bb(n, k) + "_bas"] = mid, mid + k * sd, mid - k * sd
    for n in rsis:
        d[f"rsi_{n}"] = rsi(c, n)
    d["atr"] = atr_wilder(h, l, c, 14)
    d["adx"] = adx(h, l, c, 14)
    typ = (h + l + c) / 3
    vol = v.where(v > 0, 1.0)
    g = d.groupby("jour", sort=False)
    d["vwap"] = (typ * vol).groupby(d.jour, sort=False).cumsum() / vol.groupby(d.jour, sort=False).cumsum()
    d["ret"] = c.pct_change().where(d.jour == d.jour.shift())     # pas de rendement à cheval sur deux séances
    d["n_jour"] = g.cumcount()
    return d


def table_jours(d):
    """Une ligne par séance : OHLC, ATR journalier connu la veille, volatilité intrajournalière."""
    g = d.groupby("jour", sort=True)
    j = pd.DataFrame({"open": g.Open.first(), "high": g.High.max(), "low": g.Low.min(), "close": g.Close.last(),
                      "rv": g.ret.std(), "vwap_debut": g.vwap.first(), "vwap_fin": g.vwap.last(), "adx_fin": g.adx.last()})
    j["atr_d"] = atr_wilder(j.high, j.low, j.close, 14).shift()
    j["rv_med"] = j.rv.rolling(20, min_periods=10).median().shift()
    return j


def classer(rv, rv_med, amplitude, atr_d, adx_val, pente, frac, reg):
    """Règles communes (frac = part de la séance écoulée, 1 pour une journée complète)."""
    r = reg["regime"]
    if not (atr_d and atr_d > 0) or rv_med is None or not np.isfinite(rv_med) or not np.isfinite(atr_d):
        return "inconnu"
    echelle = np.sqrt(max(frac, 1e-3))
    if np.isfinite(rv) and rv < r["ratio_vol_calme"] * rv_med and amplitude < r["ratio_range_calme"] * atr_d * echelle:
        return "calme"
    p = pente / atr_d
    if np.isfinite(adx_val) and adx_val >= r["seuil_adx"] and abs(p) >= r["seuil_pente_vwap"] * echelle:
        return "hausse" if p > 0 else "baisse"
    return "oscillant"


def etiquettes_jours(d, reg):
    j = table_jours(d)
    lab = {}
    for jour, x in j.iterrows():
        lab[jour] = classer(x.rv, x.rv_med, x.high - x.low, x.atr_d, x.adx_fin, x.vwap_fin - x.vwap_debut, 1.0, reg)
    return lab, j


def regime_en_cours(barres_jour, info_jour, minutes_barre, reg):
    """Régime de la journée avec les barres déjà terminées (barres_jour = barres du jour jusqu'à maintenant)."""
    frac = min(1.0, len(barres_jour) * minutes_barre / MINUTES_SEANCE)
    rv = barres_jour.ret.std() if len(barres_jour) > 2 else np.nan
    return classer(rv, info_jour.rv_med, barres_jour.High.max() - barres_jour.Low.min(), info_jour.atr_d,
                   barres_jour.adx.iloc[-1], barres_jour.vwap.iloc[-1] - barres_jour.vwap.iloc[0], frac, reg)
