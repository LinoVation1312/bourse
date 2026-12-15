"""Paper trading : chaque soir, les stratégies jouent la séance qui vient de se terminer, sans la connaître à l'avance
(décisions à la clôture de chaque barre, exécution à l'ouverture suivante, même moteur que le backtest).
Le journal (intraday/paper.json) garde le capital virtuel de chaque stratégie d'un jour à l'autre.
AUCUN ordre réel n'est jamais envoyé."""
import datetime as dt
import json

from . import metriques, regime as RG, strategies as ST
from . import moteur as M
from .moteur import Compte, Moteur
from .donnees import minutes_par_barre
from .reglages import SORTIES

FICHIER = SORTIES / "paper.json"


def charger_journal(path=None):
    try:
        return json.loads((path or FICHIER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"debut": None, "symboles": {}}


def sauver_journal(j, path=None):
    p = path or FICHIER
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf-8")


def avancer(journal, barres, reg, aujourdhui=None):
    """Joue toutes les séances terminées pas encore jouées. Retourne {symbole: {stratégie: pnl}} des jours ajoutés."""
    cap = reg["capital"]
    nouveaux = {}
    for sym, df in barres.items():
        mb = minutes_par_barre(df)
        d = RG.preparer(df, reg, [v.reg for v in ST.actives(reg)])
        labels, jours = RG.etiquettes_jours(d, reg)
        js = journal["symboles"].setdefault(sym, {"jours": [], "regimes": {}, "strategies": {}, "buy_hold": None})
        deja = set(js["jours"])
        a_jouer = [j for j in sorted(set(d.jour)) if str(j) not in deja and (aujourdhui is None or j < aujourdhui)]
        if not journal.get("debut") and reg["paper"].get("debut"):
            journal["debut"] = reg["paper"]["debut"]
        if journal.get("debut"):
            a_jouer = [j for j in a_jouer if str(j) >= journal["debut"]]
        elif a_jouer:
            a_jouer = a_jouer[-1:]                         # première exécution : on commence par la dernière séance
            journal["debut"] = str(a_jouer[0])
        for S in ST.actives(reg):
            moteur = Moteur(S.reg, mb)
            st = js["strategies"].setdefault(S.cle, {"nom": S.nom, "famille": S.famille, "base": S.base, "equity": cap,
                                                     "courbe": [], "trades": []})
            cpt, strat = Compte(cap, equity=st["equity"]), S.creer(mb)
            for j in a_jouer:
                bj = d[d.jour == j]
                pnl, _ = moteur.jour(cpt, strat, bj, jours.loc[j], {"jour": str(j), "regime": labels.get(j, "inconnu")})
                nouveaux.setdefault(sym, {})[S.cle] = nouveaux.get(sym, {}).get(S.cle, 0.0) + pnl
            st["equity"] = cpt.equity
            st["courbe"] += cpt.courbe
            st["trades"] += cpt.trades
        if a_jouer and reg["strategies"].get("buy_hold", {}).get("actif", True):
            bh = js["buy_hold"]
            if bh is None:
                px = float(jours.loc[a_jouer[0]].open)
                qte = M.taille((cap - reg["risque"]["frais_ordre"]) / px, reg["risque"])
                bh = js["buy_hold"] = {"qte": qte, "cash": cap - qte * px - reg["risque"]["frais_ordre"], "courbe": []}
            for j in a_jouer:
                v = round(bh["cash"] + bh["qte"] * float(jours.loc[j].close), 2)
                prev = bh["courbe"][-1][1] if bh["courbe"] else cap
                bh["courbe"].append((str(j), v))
                nouveaux.setdefault(sym, {})["buy_hold"] = nouveaux.get(sym, {}).get("buy_hold", 0.0) + v - prev
        for j in a_jouer:
            js["jours"].append(str(j))
            js["regimes"][str(j)] = labels.get(j, "inconnu")
    return nouveaux


def avancer_hebdo(journal, jour, reg, aujourdhui):
    """Stratégies à la semaine : rejouées chaque soir depuis le début du paper trading, sur les séances terminées.
    Les règles étant causales et fixes, rejouer revient à les avoir suivies au jour le jour."""
    from . import hebdo as HB
    debut = dt.date.fromisoformat(journal["debut"])
    fin = aujourdhui - dt.timedelta(days=1)
    for sym, df in jour.items():
        js = journal["symboles"].get(sym)
        if js is None or df is None or df.empty:
            continue
        labels = {dt.date.fromisoformat(k): v for k, v in js["regimes"].items()}
        js["hebdo"] = HB.blocs(df, reg, labels, debut, fin)


def resume(journal, reg):
    """Même format que le backtest (pour le tableau de bord)."""
    cap = reg["capital"]
    out = {"debut": journal.get("debut"), "capital": cap, "risque": reg["risque"], "symboles": {}}
    for sym, js in journal["symboles"].items():
        labels = {dt.date.fromisoformat(k): v for k, v in js["regimes"].items()}
        strats = {}
        for cle, st in js["strategies"].items():
            strats[cle] = _bloc(st["nom"], st["famille"], st["courbe"], st["trades"], labels, cap)
            strats[cle]["base"] = st.get("base", cle)
        strats.update(js.get("hebdo") or {})          # déjà au format du tableau de bord
        if js.get("buy_hold"):
            strats["buy_hold"] = _bloc("Buy & hold (référence)", "référence", js["buy_hold"]["courbe"], [], labels, cap)
        compte = {}
        for v in js["regimes"].values():
            compte[v] = compte.get(v, 0) + 1
        out["symboles"][sym] = {"strategies": strats, "compte_regimes": compte, "jours": len(js["jours"]),
                                "debut": js["jours"][0] if js["jours"] else None, "fin": js["jours"][-1] if js["jours"] else None}
    return out


def _bloc(nom, famille, courbe, trades, labels, cap):
    eq = [cap] + [e for _, e in courbe]
    pnl_jours = {dt.date.fromisoformat(d): eq[i + 1] - eq[i] for i, (d, _) in enumerate(courbe)}
    return {"nom": nom, "famille": famille, "metriques": metriques.calculer(courbe, trades, cap),
            "par_regime": metriques.par_regime(pnl_jours, labels, trades, cap), "courbe": courbe,
            "trades": trades[-200:], "nb_trades_total": len(trades)}


def seance_en_cours(barres, reg, aujourdhui):
    """Positions virtuelles ouvertes à l'instant, en rejouant la séance du jour jusqu'à la dernière barre terminée."""
    out = {}
    for sym, df in barres.items():
        mb = minutes_par_barre(df)
        d = RG.preparer(df, reg, [v.reg for v in ST.actives(reg)])
        _, jours = RG.etiquettes_jours(d, reg)
        bj = d[d.jour == aujourdhui]
        if len(bj) < 2:
            continue
        for S in ST.actives(reg):
            moteur = Moteur(S.reg, mb)
            cpt, strat = Compte(reg["capital"]), S.creer(mb)
            moteur.jour(cpt, strat, bj.iloc[:-1], jours.loc[aujourdhui], {"jour": str(aujourdhui)}, partiel=True)
            p = moteur.position_ouverte
            out.setdefault(sym, {})[S.nom] = {
                "trades_du_jour": len(cpt.trades), "pnl_realise": round(cpt.equity - reg["capital"], 2),
                "position": None if p is None else {"sens": p.sens, "qte": p.qte, "prix": round(p.prix, 2),
                                                    "stop": round(float(p.stop), 2), "depuis": str(p.heure)}}
    return out
