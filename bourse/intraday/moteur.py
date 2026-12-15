"""Moteur de simulation intraday, commun au backtest et au paper trading.

Règles de risque appliquées à toutes les stratégies :
  - taille = (capital x risque_par_trade) / distance au stop, plafonnée à levier_max x capital ;
  - stop-loss obligatoire, surveillé dans chaque barre (si l'ouverture saute le stop, exécution à l'ouverture) ;
  - si stop et objectif sont touchés dans la même barre, on suppose le stop (prudent) ;
  - perte max par jour : au-delà, tout est fermé et plus aucun trade ce jour-là ;
  - aucune position après `minutes_avant_cloture` avant la fin de séance ;
  - frais fixes + proportionnels et glissement (slippage) à chaque exécution.
"""
import math
from dataclasses import dataclass, field

import pandas as pd

from .strategies import Ordre


@dataclass
class Position:
    sens: int
    qte: int
    prix: float
    stop: float
    objectif: float = None
    heure: object = None
    motif: str = ""
    risque: float = 0.0


@dataclass
class Compte:
    capital: float
    equity: float = None
    trades: list = field(default_factory=list)
    courbe: list = field(default_factory=list)       # [(jour, equity fin de journée)]

    def __post_init__(self):
        self.equity = self.capital if self.equity is None else self.equity


def index_fin(bj, mb, minutes_avant):
    """Première barre à l'ouverture de laquelle on doit être à plat."""
    limite = 16 * 60 - minutes_avant
    for k, ts in enumerate(bj.index):
        if ts.hour * 60 + ts.minute + mb > limite:
            return k
    return len(bj) - 1


def taille(x, r):
    """Nombre d'actions : entier, ou fraction à 4 décimales si `fractions` (Trade Republic le permet sur les ETF)."""
    if not math.isfinite(x) or x <= 0:
        return 0
    return math.floor(x * 1e4) / 1e4 if r.get("fractions") else int(x)


class Moteur:
    def __init__(self, reg, minutes_barre):
        self.r, self.mb = reg["risque"], minutes_barre

    def _frais(self, prix, qte):
        return self.r["frais_ordre"] + prix * qte * self.r["frais_bps"] / 1e4

    def _glisse(self, prix, sens):
        return prix * (1 + sens * self.r["glissement_bps"] / 1e4)

    def _ouvrir(self, cpt, o, prix_brut, ts):
        prix = self._glisse(prix_brut, o.sens)
        rps = (prix - o.stop) * o.sens
        if not (rps > 0) or not math.isfinite(rps):
            return None                                   # l'ouverture a déjà franchi le stop : on n'entre pas
        qte = taille(min(cpt.equity * self.r["risque_par_trade"] / rps, cpt.equity * self.r["levier_max"] / prix), self.r)
        if qte <= 0 or qte * prix < self.r.get("ordre_min", 1.0):
            return None
        obj = o.objectif
        if obj is None and o.objectif_r:
            obj = prix + o.sens * o.objectif_r * rps
        if obj is not None and (obj - prix) * o.sens <= 0:
            obj = None
        cpt.equity -= self._frais(prix, qte)
        return Position(o.sens, qte, prix, o.stop, obj, ts, o.motif, rps * qte)

    def _fermer(self, cpt, pos, prix_brut, ts, motif, extra):
        prix = self._glisse(prix_brut, -pos.sens)
        frais = self._frais(prix, pos.qte)
        brut = (prix - pos.prix) * pos.sens * pos.qte
        cpt.equity += brut - frais
        net = brut - frais - self.r["frais_ordre"] - pos.prix * pos.qte * self.r["frais_bps"] / 1e4
        cpt.trades.append({**extra, "entree": str(pos.heure), "sortie": str(ts), "sens": pos.sens, "qte": pos.qte,
                           "prix_entree": round(float(pos.prix), 4), "prix_sortie": round(float(prix), 4), "pnl": round(float(net), 2),
                           "r": round(float(net / pos.risque), 2) if pos.risque else 0.0, "motif_entree": pos.motif,
                           "motif_sortie": motif})

    def jour(self, cpt, strat, bj, info, extra, partiel=False):
        """Simule une séance complète. bj = barres du jour avec indicateurs. Retourne le P&L du jour."""
        strat.debut_jour(bj.jour.iloc[0], info)
        depart, pos, attente, arret = cpt.equity, None, None, False
        k = index_fin(bj, self.mb, self.r["minutes_avant_cloture"])
        n = len(bj)
        O, H, L, C = (bj[x].to_numpy(float) for x in ("Open", "High", "Low", "Close"))
        for i in range(n):
            ts, o, h, l, c = bj.index[i], O[i], H[i], L[i], C[i]
            # 1) ordres décidés à la barre précédente, exécutés à l'ouverture
            if attente is not None and i < k:
                if pos is not None and (attente == "sortie" or isinstance(attente, Ordre)):
                    self._fermer(cpt, pos, o, ts, "signal", extra)
                    pos = None
                if isinstance(attente, Ordre) and not arret:
                    pos = self._ouvrir(cpt, attente, o, ts)
            attente = None
            # 2) clôture obligatoire avant la fin de séance
            if i >= k:
                if pos is not None:
                    self._fermer(cpt, pos, o, ts, "fin de séance", extra)
                    pos = None
                break
            # 3) stop / objectif dans la barre
            if pos is not None:
                if (pos.sens > 0 and l <= pos.stop) or (pos.sens < 0 and h >= pos.stop):
                    px = min(o, pos.stop) if pos.sens > 0 else max(o, pos.stop)
                    self._fermer(cpt, pos, px, ts, "stop", extra)
                    pos = None
                elif pos.objectif is not None and ((pos.sens > 0 and h >= pos.objectif) or (pos.sens < 0 and l <= pos.objectif)):
                    px = max(o, pos.objectif) if pos.sens > 0 else min(o, pos.objectif)
                    self._fermer(cpt, pos, px, ts, "objectif", extra)
                    pos = None
            # 4) perte max du jour (latente comprise)
            latente = (c - pos.prix) * pos.sens * pos.qte if pos is not None else 0.0
            if not arret and cpt.equity + latente - depart <= -self.r["perte_max_jour"] * depart:
                arret = True
                if pos is not None:
                    self._fermer(cpt, pos, c, ts, "perte max du jour", extra)
                    pos = None
            # 5) décision pour la barre suivante
            if not arret and i + 1 < k:
                d = strat.decision(i, bj, pos, info)
                if d == "sortie" and pos is not None:
                    attente = d
                elif isinstance(d, Ordre):
                    if d.sens < 0 and not self.r["vente_a_decouvert"]:
                        d = None
                    attente = d
        self.position_ouverte = pos
        if partiel:                                       # séance en cours (paper trading) : on ne force rien
            return cpt.equity - depart, getattr(strat, "regime_jour", None)
        if pos is not None:                               # filet de sécurité (journée tronquée)
            self._fermer(cpt, pos, bj.Close.iloc[-1], bj.index[-1], "fin de séance", extra)
        cpt.courbe.append((str(bj.jour.iloc[0]), round(float(cpt.equity), 2)))
        return cpt.equity - depart, getattr(strat, "regime_jour", None)


def buy_hold(jours, capital, reg):
    """Achat à l'ouverture du premier jour, conservation. jours = table_jours (open/close par séance)."""
    r = reg["risque"]
    if jours.empty:
        return Compte(capital)
    px = jours.open.iloc[0] * (1 + r["glissement_bps"] / 1e4)
    qte = taille((capital - r["frais_ordre"]) / px, r)
    cash = capital - qte * px - r["frais_ordre"] - px * qte * r["frais_bps"] / 1e4
    cpt = Compte(capital)
    for jour, x in jours.iterrows():
        cpt.courbe.append((str(jour), round(float(cash + qte * x.close), 2)))
    cpt.equity = cpt.courbe[-1][1]
    cpt.trades.append({"entree": str(jours.index[0]), "sortie": "", "sens": 1, "qte": qte, "prix_entree": round(px, 4),
                       "prix_sortie": round(float(jours.close.iloc[-1]), 4), "pnl": round(cpt.equity - capital, 2),
                       "r": 0.0, "motif_entree": "achat initial", "motif_sortie": "toujours détenu"})
    return cpt
