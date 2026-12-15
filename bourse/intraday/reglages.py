"""Réglages du bot intraday : valeurs par défaut, surchargées par la clé "intraday" de config.json."""
import copy
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
SORTIES = ROOT / "intraday"

DEFAUT = {
    "symboles": ["SPY", "QQQ"],          # ETF d'indice tradés en intraday ; le buy & hold de référence porte sur chacun
    "capital": 10000.0,
    "donnees": {
        "source": "auto",                # auto : Alpaca si ALPACA_KEY/ALPACA_SECRET, sinon Yahoo ; ou "yahoo", "alpaca", "csv"
        "jours": 730,                    # 2 ans
        "intervalle_min": 5,             # Yahoo ne donne que 60 jours en 5 min : au-delà il bascule en 60 min
        "dossier_csv": "intraday/donnees",
    },
    "risque": {
        "risque_par_trade": 0.005,       # 0,5 % du capital risqué par trade (distance au stop)
        "perte_max_jour": 0.02,          # au-delà de -2 % dans la journée : tout est fermé, plus de trade ce jour-là
        "levier_max": 1.0,               # exposition max = 1 x le capital
        "minutes_avant_cloture": 5,      # tout est clôturé avant la fin de séance
        "frais_ordre": 1.0,              # frais fixes par ordre (en $)
        "frais_bps": 0.0,                # frais proportionnels (points de base)
        "glissement_bps": 2.0,           # slippage à chaque exécution (points de base)
        "vente_a_decouvert": True,       # autorise les positions vendeuses (simulation uniquement)
        "fractions": True,               # fractions d'action (indispensable avec un petit capital : SPY vaut plus de 600 $)
        "ordre_min": 10.0,               # pas d'ordre de moins de 10 $
    },
    "regime": {
        "seuil_adx": 25.0,
        "seuil_pente_vwap": 0.25,        # déplacement de la VWAP sur la journée, en ATR journalier
        "ratio_vol_calme": 0.75,         # vol. 5 min du jour < 0,75 x sa médiane sur 20 jours
        "ratio_range_calme": 0.8,        # amplitude du jour < 0,8 x ATR journalier
        "minutes_detection": 60,         # la stratégie adaptative décide après 60 min de séance
    },
    "strategies": {
        "orb": {"actif": True, "minutes_range": 30, "objectif_r": 2.0},
        "ema": {"actif": True, "rapide": 9, "lente": 21, "stop_atr": 1.5, "max_trades_jour": 3},
        "retour_moyenne": {"actif": True, "periode_bb": 20, "ecarts_bb": 2.0, "periode_rsi": 14,
                           "rsi_bas": 30, "rsi_haut": 70, "stop_atr": 1.5, "max_trades_jour": 3},
        "adaptative": {"actif": True},
        "buy_hold": {"actif": True},
    },
    # Variantes testées chaque jour en plus des stratégies de base : "strategie" / "risque" / "regime" remplacent
    # les réglages correspondants pour cette variante seulement.
    "variantes": [
        {"cle": "orb_15", "base": "orb", "nom": "Cassure du range, 15 min", "strategie": {"minutes_range": 15}},
        {"cle": "orb_60", "base": "orb", "nom": "Cassure du range, 60 min, objectif 3 R",
         "strategie": {"minutes_range": 60, "objectif_r": 3.0}},
        {"cle": "ema_20_50", "base": "ema", "nom": "Croisement EMA 20/50, 1 trade par jour",
         "strategie": {"rapide": 20, "lente": 50, "max_trades_jour": 1}},
        {"cle": "rm_large", "base": "retour_moyenne", "nom": "Retour à la moyenne, stop large (RSI 25/75, stop 2,5 ATR)",
         "strategie": {"rsi_bas": 25, "rsi_haut": 75, "stop_atr": 2.5, "max_trades_jour": 2}},
        {"cle": "adapt_achat", "base": "adaptative", "nom": "Adaptative, achats seulement",
         "risque": {"vente_a_decouvert": False}},
    ],
    # stratégies à la semaine (barres journalières, positions gardées plusieurs nuits) et leurs variantes ;
    # interet_annuel = coût de l'emprunt quand la position dépasse le capital (levier)
    "hebdo": {"actif": True, "variantes": [
        {"cle": "sem_elan_levier2", "base": "sem_elan", "nom": "Semaine : élan, levier 2 (intérêts 6 %/an)",
         "risque": {"risque_par_trade": 1.0, "levier_max": 2.0}, "interet_annuel": 0.06,
         "description": "Élan de la semaine avec une position de 2 fois le capital ; la moitié empruntée coûte 6 % par an."},
        {"cle": "sem_elan_2pct", "base": "sem_elan", "nom": "Semaine : élan, 2 % de risque",
         "risque": {"risque_par_trade": 0.02}},
        {"cle": "sem_rebond_2pct", "base": "sem_rebond", "nom": "Semaine : rebond, 2 % de risque",
         "risque": {"risque_par_trade": 0.02}},
        {"cle": "sem_rebond_levier2", "base": "sem_rebond", "nom": "Semaine : rebond, levier 2 (intérêts 6 %/an)",
         "risque": {"risque_par_trade": 1.0, "levier_max": 2.0}, "interet_annuel": 0.06},
    ]},
    "copie": {
        "actif": True,
        "poids_max_ligne": 0.10,         # une ligne copiée ne dépasse pas 10 % du capital
        "stop_ligne": 0.15,              # stop-loss par ligne : -15 % depuis l'achat (vérifié à la clôture)
        "duree_max_jours": 120,          # une transaction copiée est revendue au plus tard après 120 jours
        "top_lignes_13f": 15,
        "fonds_13f": [
            {"nom": "Berkshire Hathaway (Buffett)", "cik": "0001067983"},
            {"nom": "Pershing Square (Ackman)", "cik": "0001336528"},
            {"nom": "Scion (Burry)", "cik": "0001649339"},
        ],
        "sec_user_agent": "",            # la SEC exige un User-Agent avec un contact : "Prénom Nom email@exemple.com"
        "elus": {"url": "", "fichier": "", "qui": []},   # transactions déclarées des élus US (JSON ou CSV), voir README
        "portefeuilles_manuels": "intraday/portefeuilles",  # CSV copiés à la main (ex. portefeuille public eToro)
    },
    "paper": {"actif": True, "notifier": True,
              "debut": None,                 # première séance jouée (AAAA-MM-JJ) ; vide = la dernière séance terminée
              "bilan_apres_seances": 21},    # bilan complet envoyé au bout de 21 séances (≈ 1 mois)
}


def fusion(base, extra):
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = fusion(out[k], v)
        else:
            out[k] = v
    return out


def charger(cfg=None):
    if cfg is None:
        try:
            cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cfg = {}
    return fusion(DEFAUT, cfg.get("intraday", {}))
