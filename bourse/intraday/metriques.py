"""Statistiques de performance à partir d'une courbe de capital quotidienne et d'une liste de trades."""
import numpy as np
import pandas as pd


def calculer(courbe, trades, capital):
    if not courbe:
        return {"rendement": 0.0, "drawdown_max": 0.0, "sharpe": None, "taux_reussite": None, "nb_trades": 0}
    eq = pd.Series([e for _, e in courbe], index=pd.to_datetime([d for d, _ in courbe]))
    eq = eq[~eq.index.duplicated(keep="last")]
    base = pd.concat([pd.Series([capital], index=[eq.index[0] - pd.Timedelta(days=1)]), eq])
    r = base.pct_change().dropna()
    dd = (base / base.cummax() - 1).min()
    ans = max((eq.index[-1] - eq.index[0]).days / 365.25, 1 / 252)
    pnl = np.array([t["pnl"] for t in trades]) if trades else np.array([])
    gains, pertes = pnl[pnl > 0], pnl[pnl <= 0]
    sd = r.std()
    return {
        "rendement": float(eq.iloc[-1] / capital - 1),
        "rendement_annuel": float((eq.iloc[-1] / capital) ** (1 / ans) - 1) if eq.iloc[-1] > 0 else -1.0,
        "drawdown_max": float(dd),
        "sharpe": float(r.mean() / sd * np.sqrt(252)) if sd and sd > 0 else None,
        "taux_reussite": float((pnl > 0).mean()) if len(pnl) else None,
        "nb_trades": int(len(pnl)),
        "gain_moyen": float(pnl.mean()) if len(pnl) else None,
        "profit_factor": float(gains.sum() / -pertes.sum()) if len(pertes) and pertes.sum() < 0 else None,
        "jours": int(len(eq)),
        "capital_final": float(eq.iloc[-1]),
    }


def par_regime(pnl_jours, labels, trades, capital):
    """pnl_jours = {jour: P&L}, labels = {jour: régime}. Détail du P&L et des trades par régime de marché."""
    out = {}
    for jour, pnl in pnl_jours.items():
        lab = labels.get(jour, "inconnu")
        o = out.setdefault(lab, {"jours": 0, "pnl": 0.0, "jours_positifs": 0, "trades": 0, "gagnants": 0})
        o["jours"] += 1
        o["pnl"] += pnl
        o["jours_positifs"] += pnl > 0
    for t in trades:
        o = out.get(t.get("regime", "inconnu"))
        if o is not None:
            o["trades"] += 1
            o["gagnants"] += t["pnl"] > 0
    for o in out.values():
        o["pnl"] = round(o["pnl"], 2)
        o["rendement"] = o["pnl"] / capital
        o["pnl_moyen_jour"] = round(o["pnl"] / o["jours"], 2) if o["jours"] else 0.0
        o["taux_reussite"] = o["gagnants"] / o["trades"] if o["trades"] else None
    return out
