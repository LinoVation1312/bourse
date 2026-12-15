"""Stratégies intraday. Chacune décide à la CLÔTURE d'une barre ; le moteur exécute à l'ouverture de la barre suivante.

decision(...) renvoie None (rien), "sortie" (fermer la position) ou un Ordre (ouvrir, ou retourner la position).
Les stops et objectifs sont surveillés par le moteur à l'intérieur de chaque barre.
"""
from dataclasses import dataclass
from typing import Optional

from .regime import col_bb, col_ema, regime_en_cours

MIN_BARRES_DETECTION = 3


@dataclass
class Ordre:
    sens: int                          # +1 achat, -1 vente à découvert
    stop: float
    objectif: Optional[float] = None   # prix absolu
    objectif_r: Optional[float] = None # ou multiple du risque initial, calculé sur le prix d'exécution
    motif: str = ""


class Strategie:
    cle, nom, famille, description = "", "", "", ""

    def __init__(self, reg, minutes_barre):
        self.reg, self.mb = reg, minutes_barre
        self.p = reg["strategies"].get(self.cle, {})

    def debut_jour(self, jour, info_jour):
        self.trades_jour = 0
        self.regime_jour = None

    def decision(self, i, barres_jour, pos, info_jour):
        return None


class CassureRange(Strategie):
    cle, nom, famille = "orb", "Cassure du range d'ouverture", "tendance"
    description = ("Range des 30 premières minutes ; achat si une barre clôture au-dessus, vente à découvert en dessous. "
                   "Stop de l'autre côté du range, objectif 2 R, un trade par jour.")

    def decision(self, i, bj, pos, info):
        nb = max(1, round(self.p["minutes_range"] / self.mb))
        if i < nb or pos is not None or self.trades_jour:
            return None
        rng = bj.iloc[:nb]
        hi, lo, c = rng.High.max(), rng.Low.min(), bj.Close.iloc[i]
        if c > hi:
            self.trades_jour += 1
            return Ordre(1, lo, objectif_r=self.p["objectif_r"], motif="cassure haute")
        if c < lo and self.reg["risque"]["vente_a_decouvert"]:
            self.trades_jour += 1
            return Ordre(-1, hi, objectif_r=self.p["objectif_r"], motif="cassure basse")
        return None


class CroisementEMA(Strategie):
    cle, nom, famille = "ema", "Croisement EMA 9/21", "tendance"
    description = ("Achat quand l'EMA 9 passe au-dessus de l'EMA 21, vente à découvert à l'inverse ; "
                   "stop à 1,5 ATR, sortie au croisement inverse. 3 trades par jour au plus.")

    def decision(self, i, bj, pos, info):
        if i < 1:
            return None
        b, p = bj.iloc[i], bj.iloc[i - 1]
        r, l = col_ema(self.p["rapide"]), col_ema(self.p["lente"])
        haut = b[r] > b[l] and p[r] <= p[l]
        bas = b[r] < b[l] and p[r] >= p[l]
        if not (haut or bas):
            return None
        sens = 1 if haut else -1
        if pos is not None and pos.sens == sens:
            return None
        if self.trades_jour >= self.p["max_trades_jour"] or (sens < 0 and not self.reg["risque"]["vente_a_decouvert"]):
            return "sortie" if pos is not None else None
        self.trades_jour += 1
        return Ordre(sens, b.Close - sens * self.p["stop_atr"] * b.atr, motif="croisement " + ("haussier" if haut else "baissier"))


class RetourMoyenne(Strategie):
    cle, nom, famille = "retour_moyenne", "Retour à la moyenne (Bollinger/RSI/VWAP)", "oscillant"
    description = ("Achat sous la bande de Bollinger basse avec RSI < 30 et prix sous la VWAP ; vente à découvert à l'inverse. "
                   "Objectif : retour à la VWAP. Stop à 1,5 ATR.")

    def decision(self, i, bj, pos, info):
        b = bj.iloc[i]
        if pos is not None:
            if (pos.sens > 0 and b.Close >= b.vwap) or (pos.sens < 0 and b.Close <= b.vwap):
                return "sortie"
            return None
        if self.trades_jour >= self.p["max_trades_jour"] or i < 2:
            return None
        bb, rs = col_bb(self.p["periode_bb"], self.p["ecarts_bb"]), b[f"rsi_{self.p['periode_rsi']}"]
        if b.Close < b[bb + "_bas"] and rs < self.p["rsi_bas"] and b.Close < b.vwap:
            self.trades_jour += 1
            return Ordre(1, b.Close - self.p["stop_atr"] * b.atr, objectif=b.vwap, motif="excès baissier")
        if b.Close > b[bb + "_haut"] and rs > self.p["rsi_haut"] and b.Close > b.vwap and self.reg["risque"]["vente_a_decouvert"]:
            self.trades_jour += 1
            return Ordre(-1, b.Close + self.p["stop_atr"] * b.atr, objectif=b.vwap, motif="excès haussier")
        return None


class Adaptative(Strategie):
    cle, nom, famille = "adaptative", "Adaptative (selon le régime)", "adaptative"
    description = ("Attend 60 min (et au moins 3 barres), détecte le régime avec les barres déjà connues, puis : tendance = suit la tendance "
                   "(au-dessus/au-dessous de la VWAP, EMA dans le même sens) ; oscillation = retour à la moyenne ; calme = ne trade pas.")

    def __init__(self, reg, mb):
        super().__init__(reg, mb)
        self.mr = RetourMoyenne(reg, mb)
        self.ema_p = reg["strategies"]["ema"]

    def debut_jour(self, jour, info):
        super().debut_jour(jour, info)
        self.mr.debut_jour(jour, info)

    def decision(self, i, bj, pos, info):
        # au moins 60 min ET 3 barres : avec des barres de 60 min, une seule barre ne suffit pas à juger la journée
        if (i + 1) * self.mb < self.reg["regime"]["minutes_detection"] or i + 1 < MIN_BARRES_DETECTION:
            return None
        if self.regime_jour is None:
            self.regime_jour = regime_en_cours(bj.iloc[:i + 1], info, self.mb, self.reg)
        r, b = self.regime_jour, bj.iloc[i]
        if r == "oscillant":
            return self.mr.decision(i, bj, pos, info)
        if r not in ("hausse", "baisse"):
            return None
        sens = 1 if r == "hausse" else -1
        if sens < 0 and not self.reg["risque"]["vente_a_decouvert"]:
            return None
        cr, cl = col_ema(self.ema_p["rapide"]), col_ema(self.ema_p["lente"])
        if pos is not None:
            return "sortie" if sens * (b.Close - b[cl]) < 0 else None         # la tendance casse : on sort
        if self.trades_jour >= self.ema_p["max_trades_jour"]:
            return None
        if sens * (b.Close - b.vwap) > 0 and sens * (b[cr] - b[cl]) > 0:
            self.trades_jour += 1
            return Ordre(sens, b.Close - sens * self.ema_p["stop_atr"] * b.atr, motif=f"suivi de tendance ({r})")
        return None


TOUTES = [CassureRange, CroisementEMA, RetourMoyenne, Adaptative]


class Variante:
    """Une stratégie à simuler : une stratégie de base avec, éventuellement, d'autres réglages."""

    def __init__(self, cls, reg, cle=None, nom=None, description=None):
        self.cls, self.reg, self.base = cls, reg, cls.cle
        self.cle, self.nom = cle or cls.cle, nom or cls.nom
        self.famille, self.description = cls.famille, description or cls.description

    def creer(self, minutes_barre):
        return self.cls(self.reg, minutes_barre)


def actives(reg):
    """Stratégies de base actives, puis leurs variantes (réglage "variantes")."""
    from .reglages import fusion
    par_cle = {S.cle: S for S in TOUTES}
    out = [Variante(S, reg) for S in TOUTES if reg["strategies"].get(S.cle, {}).get("actif", True)]
    for v in reg.get("variantes", []):
        S = par_cle.get(v.get("base"))
        if S is None or not v.get("actif", True):
            continue
        r = fusion(reg, {"strategies": {S.cle: v.get("strategie", {})}, "risque": v.get("risque", {}),
                         "regime": v.get("regime", {})})
        out.append(Variante(S, r, v["cle"], v["nom"], v.get("description")))
    return out
