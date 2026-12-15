"""Stratégies à la semaine (swing de quelques séances) sur barres journalières, avec la même gestion du risque.

Elles reprennent les setups swing de l'app (bourse/setups.py : mêmes signaux, mêmes stops, mêmes durées) et en
ajoutent un : l'élan de la semaine. Signal à la clôture, entrée à l'ouverture suivante, la position peut rester
ouverte plusieurs nuits (c'est la différence avec l'intraday). Sorties : stop > objectif > signal de sortie > durée max.
"""
import datetime as dt

import numpy as np
import pandas as pd

from .. import setups as SU
from ..indicators import compute
from . import metriques
from .moteur import Compte, taille

STRATS = {
    "sem_repli": {"setup": "pullback", "nom": "Semaine : repli en tendance haussière",
                  "description": "Setup « pullback » de l'app : RSI 2 j < 10 sous la moyenne 5 j, au-dessus des moyennes 50 et 200 j. "
                                 "Sortie au retour au-dessus de la moyenne 5 j, 5 séances max, stop 1,5 ATR."},
    "sem_cassure": {"setup": "breakout", "nom": "Semaine : cassure 20 jours avec volume",
                    "description": "Setup « breakout » de l'app : plus haut de clôture sur 20 j, volume > 1,5 x la normale, "
                                   "en tendance haussière. Objectif 2 R, 7 séances max, stop 2 ATR."},
    "sem_rebond": {"setup": "capitulation", "nom": "Semaine : rebond après chute brutale",
                   "description": "Setup « capitulation » de l'app : baisse sur 3 j d'au moins 2,5 écarts-types. "
                                  "Sortie au retour au-dessus de la moyenne 5 j, 5 séances max, stop 2 ATR."},
    "sem_elan": {"setup": None, "nom": "Semaine : élan de la semaine",
                 "description": "Chaque lundi à l'ouverture, achat si la semaine précédente a monté et que le cours est au-dessus "
                                "de sa moyenne 50 j ; revente le vendredi à la clôture. Stop 2 ATR."},
}


def liste(reg):
    """Stratégies à simuler : les 4 de base puis les variantes (réglage hebdo.variantes)."""
    from .reglages import fusion
    out = [{"cle": k, "base": k, "nom": v["nom"], "description": v["description"], "reg": reg, "interet": 0.0}
           for k, v in STRATS.items()]
    for v in reg.get("hebdo", {}).get("variantes", []):
        if v.get("base") not in STRATS or not v.get("actif", True):
            continue
        out.append({"cle": v["cle"], "base": v["base"], "nom": v["nom"],
                    "description": v.get("description") or STRATS[v["base"]]["description"],
                    "reg": fusion(reg, {"risque": v.get("risque", {})}), "interet": float(v.get("interet_annuel", 0.0))})
    return out


def _signaux(ind):
    sig = SU.signals(ind).fillna(False).astype(bool)
    c = ind.Close.astype(float)
    iso = ind.index.isocalendar()
    sem = pd.Series(iso.year.to_numpy() * 100 + iso.week.to_numpy(), index=ind.index)
    fin = (sem != sem.shift(-1)).to_numpy().copy()
    if len(fin):
        fin[-1] = ind.index[-1].weekday() == 4                # dernière barre connue : fin de semaine seulement le vendredi
    premier = sem != sem.shift(1)
    ouverture_sem = ind.Open.astype(float).where(premier).ffill()
    sig["fin_semaine"] = fin
    sig["elan"] = sig["fin_semaine"] & (c > ouverture_sem) & (c > ind.sma50).fillna(False)
    return sig


def simuler(df, reg, debut=None, fin=None, capital=None, cles=None):
    """{clé: {courbe, trades}} sur barres journalières. df = OHLCV journalier (index = dates), avec de l'historique avant
    `debut` pour les moyennes 200 j."""
    capital = capital or reg["capital"]
    ind = compute(df)
    sig = _signaux(ind)
    dates = [d for d in ind.index if (debut is None or d.date() >= debut) and (fin is None or d.date() <= fin)]
    if not dates:
        return {}
    i0 = ind.index.get_loc(dates[0])
    i1 = ind.index.get_loc(dates[-1])
    O, H, L, C = (ind[x].to_numpy(float) for x in ("Open", "High", "Low", "Close"))
    ATR, SMA5 = ind.atr.to_numpy(float), ind.sma5.to_numpy(float)
    out = {}
    for v in liste(reg):
        cle, sdef, r, taux = v["cle"], STRATS[v["base"]], v["reg"]["risque"], v["interet"]
        glis = r["glissement_bps"] / 1e4
        if cles and cle not in cles:
            continue
        p = SU.params(sdef["setup"]) if sdef["setup"] else {"hold": 5, "rr": None, "sma5_exit": False, "k": 2.0}
        col = sdef["setup"] or "elan"
        S = sig[col].to_numpy(bool)
        FS = sig["fin_semaine"].to_numpy(bool)
        cpt = Compte(capital)
        pos, attente, sortie_attente = None, False, None

        def fermer(i, prix, motif):
            nonlocal pos
            px = prix * (1 - glis)
            frais = r["frais_ordre"] + px * pos["qte"] * r["frais_bps"] / 1e4
            brut = (px - pos["prix"]) * pos["qte"]
            cpt.equity += brut - frais
            net = brut - frais - r["frais_ordre"] - pos["prix"] * pos["qte"] * r["frais_bps"] / 1e4 - pos["interets"]
            cpt.trades.append({"jour": str(ind.index[i].date()), "entree": str(pos["date"]), "sortie": str(ind.index[i].date()),
                               "sens": 1, "qte": pos["qte"], "prix_entree": round(float(pos["prix"]), 4), "prix_sortie": round(float(px), 4),
                               "pnl": round(float(net), 2), "r": round(float(net / pos["risque"]), 2) if pos["risque"] else 0.0,
                               "motif_entree": sdef["nom"].split(" : ")[1], "motif_sortie": motif})
            pos = None

        for i in range(i0, i1 + 1):
            # 1) ordres à l'ouverture
            if sortie_attente and pos is not None:
                fermer(i, O[i], sortie_attente)
            sortie_attente = None
            if attente and pos is None:
                px = O[i] * (1 + glis)
                stop = px - p["k"] * ATR[i - 1] if np.isfinite(ATR[i - 1]) else px * 0.97
                rps = px - stop
                q = taille(min(cpt.equity * r["risque_par_trade"] / rps, cpt.equity * r["levier_max"] / px), r) if rps > 0 else 0
                if q > 0 and q * px >= r.get("ordre_min", 1.0):
                    cpt.equity -= r["frais_ordre"] + px * q * r["frais_bps"] / 1e4
                    pos = {"qte": q, "prix": px, "stop": stop, "obj": px + p["rr"] * rps if p["rr"] else None,
                           "date": ind.index[i].date(), "i": i, "risque": rps * q, "interets": 0.0,
                           "emprunt": max(0.0, q * px - cpt.equity)}
            attente = False
            # 2) stop / objectif pendant la séance
            if pos is not None:
                if L[i] <= pos["stop"]:
                    fermer(i, min(O[i], pos["stop"]), "stop")
                elif pos["obj"] is not None and H[i] >= pos["obj"]:
                    fermer(i, max(O[i], pos["obj"]), "objectif")
            # 3) à la clôture : sorties sur signal ou durée, puis nouveaux signaux
            if pos is not None:
                tenu = i - pos["i"] + 1
                if col == "elan" and FS[i]:
                    fermer(i, C[i], "fin de semaine")
                elif p["sma5_exit"] and C[i] > SMA5[i]:
                    sortie_attente = "retour au-dessus de la moyenne 5 j"
                elif tenu >= p["hold"]:
                    sortie_attente = "durée max"
            if pos is None and i < i1 and S[i]:
                attente = True
            # 4) intérêts sur la part empruntée (levier), jours calendaires jusqu'à la séance suivante
            if pos is not None and taux and pos["emprunt"] > 0:
                nuits = (ind.index[i + 1] - ind.index[i]).days if i + 1 < len(ind.index) else 1
                cout = pos["emprunt"] * taux / 360 * nuits
                cpt.equity -= cout
                pos["interets"] += cout
            # 5) valeur en fin de séance
            val = cpt.equity + ((C[i] - pos["prix"]) * pos["qte"] if pos is not None else 0.0)
            cpt.courbe.append((str(ind.index[i].date()), round(float(val), 2)))
        out[cle] = {"courbe": cpt.courbe, "trades": cpt.trades, "position_ouverte": None if pos is None else
                    {"depuis": str(pos["date"]), "prix": round(float(pos["prix"]), 2), "stop": round(float(pos["stop"]), 2)}}
    return out


def blocs(df, reg, labels, debut=None, fin=None, capital=None):
    """Même format que le backtest intraday (pour le tableau de bord)."""
    capital = capital or reg["capital"]
    res = {}
    noms = {v["cle"]: v for v in liste(reg)}
    for cle, x in simuler(df, reg, debut, fin, capital).items():
        eq = [capital] + [e for _, e in x["courbe"]]
        pnl_jours = {dt.date.fromisoformat(d): eq[k + 1] - eq[k] for k, (d, _) in enumerate(x["courbe"])}
        for t in x["trades"]:
            t["regime"] = labels.get(dt.date.fromisoformat(t["entree"]), "inconnu")
        v = noms[cle]
        res[cle] = {"nom": v["nom"], "famille": "semaine", "description": v["description"], "base": v["base"],
                    "metriques": metriques.calculer(x["courbe"], x["trades"], capital),
                    "par_regime": metriques.par_regime(pnl_jours, labels, x["trades"], capital),
                    "courbe": x["courbe"], "trades": x["trades"][-400:], "nb_trades_total": len(x["trades"]),
                    "position_ouverte": x["position_ouverte"]}
    return res


def buy_hold_bloc(df, reg, labels, debut, fin=None, capital=None):
    capital = capital or reg["capital"]
    d = df[(df.index.date >= debut) & ((fin is None) | (df.index.date <= fin))] if fin else df[df.index.date >= debut]
    if d.empty:
        return None
    px = float(d.Open.iloc[0]) * (1 + reg["risque"]["glissement_bps"] / 1e4)
    q = taille((capital - reg["risque"]["frais_ordre"]) / px, reg["risque"])
    cash = capital - q * px - reg["risque"]["frais_ordre"]
    courbe = [(str(i.date()), round(float(cash + q * c), 2)) for i, c in d.Close.items()]
    return {"nom": "Buy & hold (référence)", "famille": "référence", "metriques": metriques.calculer(courbe, [], capital),
            "par_regime": {}, "courbe": courbe, "trades": [], "nb_trades_total": 1}
