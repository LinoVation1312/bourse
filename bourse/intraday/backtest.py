"""Backtest de toutes les stratégies intraday sur l'historique disponible, avec le même moteur que le paper trading."""
import datetime as dt

from . import metriques, regime as RG, strategies as ST
from .moteur import Compte, Moteur, buy_hold
from .donnees import minutes_par_barre

MAX_TRADES_EXPORT = 400


def simuler_symbole(df, reg, capital=None):
    """Toutes les stratégies sur un symbole. df = barres de séance (donnees.seance)."""
    capital = capital or reg["capital"]
    mb = minutes_par_barre(df)
    d = RG.preparer(df, reg, [v.reg for v in ST.actives(reg)])
    labels, jours = RG.etiquettes_jours(d, reg)
    groupes = {j: g for j, g in d.groupby("jour", sort=True)}
    res = {}
    for S in ST.actives(reg):
        moteur = Moteur(S.reg, mb)
        strat, cpt, pnl_jours = S.creer(mb), Compte(capital), {}
        for jour, bj in groupes.items():
            if len(bj) < 2:
                continue
            lab = labels.get(jour, "inconnu")
            pnl, _ = moteur.jour(cpt, strat, bj, jours.loc[jour], {"jour": str(jour), "regime": lab})
            pnl_jours[jour] = pnl
        res[S.cle] = _bloc(S.nom, S.famille, S.description, cpt, pnl_jours, labels, capital)
        res[S.cle]["minutes_barre"] = mb
        res[S.cle]["base"] = S.base
    if reg["strategies"].get("buy_hold", {}).get("actif", True):
        cpt = buy_hold(jours, capital, reg)
        eq = [capital] + [e for _, e in cpt.courbe]
        pnl_jours = {j: eq[k + 1] - eq[k] for k, j in enumerate(jours.index)}
        res["buy_hold"] = _bloc("Buy & hold (référence)", "référence", "Achat de l'indice le premier jour, conservé jusqu'au bout.",
                                cpt, pnl_jours, labels, capital)
    compte = {}
    for lab in labels.values():
        compte[lab] = compte.get(lab, 0) + 1
    return {"strategies": res, "regimes": {str(k): v for k, v in labels.items()}, "compte_regimes": compte,
            "minutes_barre": mb, "debut": str(min(groupes)), "fin": str(max(groupes)), "jours": len(groupes)}


def _bloc(nom, famille, description, cpt, pnl_jours, labels, capital):
    return {"nom": nom, "famille": famille, "description": description,
            "metriques": metriques.calculer(cpt.courbe, cpt.trades, capital),
            "par_regime": metriques.par_regime(pnl_jours, labels, cpt.trades, capital),
            "courbe": cpt.courbe, "trades": cpt.trades[-MAX_TRADES_EXPORT:], "nb_trades_total": len(cpt.trades)}


def lancer(reg, barres, source, copie=None, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    out = {"genere": now.strftime("%Y-%m-%d %H:%M UTC"), "source": source, "capital": reg["capital"],
           "risque": reg["risque"], "symboles": {},
           "reglages_copie": {k: reg["copie"][k] for k in ("poids_max_ligne", "stop_ligne", "duree_max_jours")}}
    for sym, df in barres.items():
        out["symboles"][sym] = simuler_symbole(df, reg)
    if copie is not None:
        out["copie"] = copie
    return out
