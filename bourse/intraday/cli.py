"""Commandes du bot intraday (appelées par run.py) :

  intraday-backtest   backtest de toutes les stratégies + copy-trading, puis tableau de bord et résumé Telegram
  intraday-demo       la même chose sur des données synthétiques (hors ligne, pour voir le tableau de bord)
  intraday-paper      après la clôture US : joue la séance du jour en paper trading et met à jour le journal
  intraday-seance     pendant la séance : positions virtuelles ouvertes à l'instant
"""
import datetime as dt
import json

import pandas as pd

from . import backtest as BT, copie as CP, donnees, hebdo as HB, paper as PP, regime as RG, reglages, tableau
from .reglages import SORTIES

RESULTATS = SORTIES / "resultats_backtest.json"
TABLEAU = SORTIES / "tableau_de_bord.html"


def _ecrire_tableau(bt=None, reg=None):
    if bt is None:
        try:
            bt = json.loads(RESULTATS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            bt = None
    j = PP.charger_journal()
    pp = PP.resume(j, reg) if j.get("symboles") else None
    SORTIES.mkdir(parents=True, exist_ok=True)
    TABLEAU.write_text(tableau.html(bt, pp), encoding="utf-8")
    return TABLEAU


def backtest(tg, reg=None, demo=False, now=None):
    reg = reg or reglages.charger()
    now = now or dt.datetime.now(dt.timezone.utc)
    if demo:
        from . import synthetique
        barres = {s: synthetique.barres(250, graine=i) for i, s in enumerate(reg["symboles"])}
        source = "SYNTHÉTIQUES (démo, sans valeur pour le vrai marché)"
    else:
        barres, source = donnees.charger(reg)
    if not barres:
        tg.send("⚠️ Bot intraday : aucune donnée de cours récupérée, backtest annulé.")
        return None
    res = BT.lancer(reg, barres, source, now=now)
    if reg.get("hebdo", {}).get("actif", True):
        ajouter_hebdo(res, barres, reg, demo)
    if reg["copie"].get("actif", True) and not demo:
        premier = next(iter(barres.values()))
        labels, _ = RG.etiquettes_jours(RG.preparer(premier, reg), reg)
        res["copie"] = CP.lancer(reg, labels, now)
    if not demo:
        SORTIES.mkdir(parents=True, exist_ok=True)
        RESULTATS.write_text(json.dumps(res, ensure_ascii=False, default=float), encoding="utf-8")
        _ecrire_tableau(res, reg)
    else:
        SORTIES.mkdir(parents=True, exist_ok=True)
        (SORTIES / "tableau_de_bord_demo.html").write_text(tableau.html(res, None), encoding="utf-8")
    tg.send(tableau.telegram(res, "Backtest intraday" + (" (démo synthétique)" if demo else "")))
    return res


def _journalier(barres, symboles, periode, demo):
    """Barres journalières : Yahoo (historique long), ou reconstituées à partir des barres intraday en démo."""
    if demo:
        return {s: df.groupby("jour").agg(Open=("Open", "first"), High=("High", "max"), Low=("Low", "min"),
                                          Close=("Close", "last"), Volume=("Volume", "sum"))
                .pipe(lambda x: x.set_index(pd.to_datetime(x.index))) for s, df in barres.items()}
    from .. import data
    return data.daily(list(symboles), period=periode)


def ajouter_hebdo(res, barres, reg, demo=False):
    """Stratégies à la semaine : sur la même période que l'intraday (comparables), puis sur 10 ans (plus de recul)."""
    jour = _journalier(barres, barres.keys(), "12y", demo)
    res["hebdo_long"] = {}
    for sym, blk in res["symboles"].items():
        df = jour.get(sym)
        if df is None or df.empty:
            continue
        labels = {dt.date.fromisoformat(k): v for k, v in blk["regimes"].items()}
        debut = dt.date.fromisoformat(blk["debut"])
        blk["strategies"].update(HB.blocs(df, reg, labels, debut))
        if demo:
            continue
        d10 = max(df.index[0].date() + dt.timedelta(days=300), (pd.Timestamp(df.index[-1]) - pd.DateOffset(years=10)).date())
        longs = {k: {"nom": v["nom"], "base": v["base"], "metriques": v["metriques"]} for k, v in HB.blocs(df, reg, {}, d10).items()}
        bh = HB.buy_hold_bloc(df, reg, {}, d10)
        if bh:
            longs["buy_hold"] = {"nom": bh["nom"], "metriques": bh["metriques"]}
        res["hebdo_long"][sym] = {"debut": str(d10), "fin": str(df.index[-1].date()), "strategies": longs}


def _aujourdhui_ny(now):
    return pd.Timestamp(now).tz_convert(donnees.NY)


def paper(tg, reg=None, now=None):
    reg = reg or reglages.charger()
    now = now or dt.datetime.now(dt.timezone.utc)
    ny = _aujourdhui_ny(now)
    # séance du jour jouée seulement une fois terminée (16h05 à New York)
    limite = ny.date() + dt.timedelta(days=1) if (ny.hour, ny.minute) >= (16, 5) else ny.date()
    barres, _ = donnees.charger(reg, jours=59)
    journal = PP.charger_journal()
    nouveaux = PP.avancer(journal, barres, reg, aujourdhui=limite)
    if reg.get("hebdo", {}).get("actif", True) and journal.get("debut"):
        PP.avancer_hebdo(journal, _journalier(barres, reg["symboles"], "2y", False), reg, limite)
    PP.sauver_journal(journal)
    _ecrire_tableau(None, reg)
    if nouveaux and reg["paper"].get("notifier", True):
        tg.send(tableau.telegram_jour(nouveaux, PP.resume(journal, reg)))
    bilan = bilan_si_du(journal, reg)
    if bilan:
        PP.sauver_journal(journal)
        tg.send(bilan)
    return nouveaux


def bilan_si_du(journal, reg):
    """Bilan complet une seule fois, quand le paper trading atteint `bilan_apres_seances` séances."""
    n = max((len(s["jours"]) for s in journal.get("symboles", {}).values()), default=0)
    if n < reg["paper"].get("bilan_apres_seances", 21) or journal.get("bilan_envoye"):
        return None
    journal["bilan_envoye"] = n
    return tableau.telegram_bilan(PP.resume(journal, reg), n)


def seance(tg, reg=None, now=None):
    reg = reg or reglages.charger()
    now = now or dt.datetime.now(dt.timezone.utc)
    barres, _ = donnees.charger(reg, jours=59)
    etat = PP.seance_en_cours(barres, reg, _aujourdhui_ny(now).date())
    if not etat:
        tg.send("📒 Paper trading : pas de séance en cours.")
        return etat
    lignes = ["📒 <b>Paper trading : positions virtuelles en ce moment</b>"]
    for sym, d in etat.items():
        lignes.append(f"\n<b>{sym}</b>")
        for nom, x in d.items():
            p = x["position"]
            pos = "à plat" if p is None else f"{'achat' if p['sens'] > 0 else 'vente'} {p['qte']} à {p['prix']} (stop {p['stop']})"
            lignes.append(f"• {nom} : {pos} · {x['trades_du_jour']} trade(s) clos, {x['pnl_realise']:+.0f} $")
    tg.send("\n".join(lignes))
    return etat
