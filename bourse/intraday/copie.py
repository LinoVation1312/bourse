"""Copy-trading : répliquer les positions publiques de traders ou de fonds connus, et mesurer le coût du retard.

Sources :
  - SEC 13F : portefeuilles trimestriels des fonds > 100 M$ (publiés jusqu'à 45 jours après la fin du trimestre).
    data.sec.gov, sans clé, mais la SEC exige un User-Agent avec un contact (réglage `copie.sec_user_agent`).
    CUSIP -> ticker via OpenFIGI (gratuit, clé facultative OPENFIGI_KEY), mis en cache dans intraday/cache_cusip.json.
  - Élus US (STOCK Act : déclaration jusqu'à 45 jours après l'opération) : fichier JSON/CSV local ou URL (réglage `copie.elus`).
    Format accepté : celui de House/Senate Stock Watcher (transaction_date, disclosure_date, ticker, type, representative).
  - Portefeuilles copiés à la main (ex. portefeuille public d'un Popular Investor eToro, dont l'API demande une clé) :
    un CSV par trader dans intraday/portefeuilles/ (date_operation, date_publication, ticker, action[, poids]).

Chaque source est simulée deux fois, en données quotidiennes (ce n'est pas de l'intraday) :
  - « avec retard » : on n'agit qu'à l'ouverture qui suit la PUBLICATION (ce qui est réellement possible) ;
  - « sans retard » : on agit à l'ouverture qui suit l'OPÉRATION (théorique, impossible en vrai).
L'écart entre les deux = ce que coûte le retard de publication.
Risque : une ligne ne dépasse pas `poids_max_ligne` du capital, stop-loss par ligne à la clôture, durée max de détention.
"""
import csv
import io
import json
import os
import time
import datetime as dt
import pathlib
import xml.etree.ElementTree as ET

import pandas as pd

from . import metriques
from .reglages import ROOT

CACHE_CUSIP = ROOT / "intraday" / "cache_cusip.json"


# ───────────────────────────── sources ─────────────────────────────

def _sec(url, ua):
    import requests
    time.sleep(0.15)                                       # la SEC limite à 10 requêtes/s
    r = requests.get(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip, deflate"}, timeout=30)
    r.raise_for_status()
    return r


def lire_infotable(xml_text):
    """[(cusip, émetteur, valeur)] des lignes actions d'un 13F (options exclues)."""
    root = ET.fromstring(xml_text)
    out = []
    for e in root.iter():
        if e.tag.split("}")[-1] != "infoTable":
            continue
        f = {c.tag.split("}")[-1]: (c.text or "").strip() for c in e.iter()}
        if f.get("putCall"):
            continue
        try:
            out.append((f.get("cusip", "").upper(), f.get("nameOfIssuer", ""), float(f.get("value", "0") or 0)))
        except ValueError:
            continue
    return out


def cusip_vers_ticker(cusips):
    import requests
    try:
        cache = json.loads(CACHE_CUSIP.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    todo = [c for c in dict.fromkeys(cusips) if c and c not in cache]
    key = os.environ.get("OPENFIGI_KEY")
    lot = 100 if key else 10
    headers = {"Content-Type": "application/json", **({"X-OPENFIGI-APIKEY": key} if key else {})}
    for k in range(0, len(todo), lot):
        part = todo[k:k + lot]
        try:
            r = requests.post("https://api.openfigi.com/v3/mapping", headers=headers, timeout=30,
                              json=[{"idType": "ID_CUSIP", "idValue": c, "exchCode": "US"} for c in part])
            if r.status_code == 429:
                time.sleep(30)
                continue
            for c, res in zip(part, r.json()):
                data = res.get("data") or []
                cache[c] = data[0].get("ticker") if data else None
        except Exception as e:
            print(f"OpenFIGI indisponible ({type(e).__name__})")
            break
        time.sleep(0.3 if key else 2.6)                   # 25 requêtes/min sans clé
    try:
        CACHE_CUSIP.parent.mkdir(parents=True, exist_ok=True)
        CACHE_CUSIP.write_text(json.dumps(cache, indent=0, sort_keys=True), encoding="utf-8")
    except OSError:
        pass
    return {c: cache.get(c) for c in cusips}


def evenements_13f(fonds, ua, top, nb_depots=12):
    """Un instantané de portefeuille par dépôt 13F-HR : date d'opération = fin de trimestre, publication = dépôt."""
    sub = _sec(f"https://data.sec.gov/submissions/CIK{fonds['cik'].zfill(10)}.json", ua).json()
    rec = sub["filings"]["recent"]
    depots = [(a, f, r) for a, form, f, r in zip(rec["accessionNumber"], rec["form"], rec["filingDate"], rec["reportDate"])
              if form == "13F-HR"][:nb_depots]
    out = []
    for acc, depot, periode in depots:
        base = f"https://www.sec.gov/Archives/edgar/data/{int(fonds['cik'])}/{acc.replace('-', '')}"
        items = _sec(base + "/index.json", ua).json()["directory"]["item"]
        xmls = [i["name"] for i in items if i["name"].lower().endswith(".xml") and i["name"].lower() != "primary_doc.xml"]
        if not xmls:
            continue
        lignes = lire_infotable(_sec(f"{base}/{xmls[0]}", ua).text)
        par_cusip = {}
        for cusip, nom, val in lignes:
            par_cusip[cusip] = par_cusip.get(cusip, 0.0) + val
        meilleurs = sorted(par_cusip.items(), key=lambda x: -x[1])[:top]
        tickers = cusip_vers_ticker([c for c, _ in meilleurs])
        poids = {}
        for c, v in meilleurs:
            if tickers.get(c):
                poids[tickers[c]] = poids.get(tickers[c], 0.0) + v
        tot = sum(poids.values())
        if tot > 0:
            out.append({"groupe": fonds["nom"], "source": "SEC 13F", "type": "portefeuille", "date_operation": periode,
                        "date_publication": depot, "poids": {t: v / tot for t, v in poids.items()}})
    return out


def _action(txt):
    t = str(txt).lower()
    if any(k in t for k in ("purchase", "buy", "achat")):
        return "achat"
    if any(k in t for k in ("sale", "sell", "vente")):
        return "vente"
    return None


def _date(x):
    try:
        d = pd.to_datetime(x, errors="coerce")
        return None if pd.isna(d) else d.date().isoformat()
    except (ValueError, TypeError):
        return None


def lignes_transactions(rows, source, groupe_defaut, qui=()):
    out = []
    for r in rows:
        r = {str(k).lower(): v for k, v in r.items()}
        nom = r.get("representative") or r.get("senator") or r.get("name") or r.get("trader") or groupe_defaut
        if qui and not any(q.lower() in str(nom).lower() for q in qui):
            continue
        tick = str(r.get("ticker") or "").strip().upper()
        act = _action(r.get("type") or r.get("action") or r.get("transaction_type") or "")
        op = _date(r.get("transaction_date") or r.get("date_operation"))
        pub = _date(r.get("disclosure_date") or r.get("date_publication") or r.get("date_received"))
        if not tick or tick in ("--", "N/A") or not act or not op or not pub or pub < op:
            continue
        poids = r.get("poids")
        out.append({"groupe": str(nom) if qui else groupe_defaut, "source": source, "type": act, "ticker": tick,
                    "date_operation": op, "date_publication": pub,
                    "poids": float(poids) if poids not in (None, "") else None})
    return out


def evenements_elus(conf):
    import requests
    rows = []
    if conf.get("fichier"):
        p = ROOT / conf["fichier"]
        txt = p.read_text(encoding="utf-8")
        rows = json.loads(txt) if p.suffix == ".json" else list(csv.DictReader(io.StringIO(txt)))
    elif conf.get("url"):
        r = requests.get(conf["url"], timeout=60)
        r.raise_for_status()
        rows = r.json() if conf["url"].endswith(".json") else list(csv.DictReader(io.StringIO(r.text)))
    return lignes_transactions(rows, "Élus US (STOCK Act)", "Élus US (tous)", conf.get("qui") or ())


def evenements_manuels(dossier):
    out = []
    for p in sorted(pathlib.Path(dossier).glob("*.csv")):
        rows = list(csv.DictReader(io.StringIO(p.read_text(encoding="utf-8"))))
        out += lignes_transactions(rows, "Portefeuille copié", p.stem.replace("_", " "))
    return out


# ───────────────────────────── simulation ─────────────────────────────

def yahoo(t):
    return t.replace(".", "-").replace("/", "-")


def simuler(evts, prix, reg, retard=True, debut=None, capital=None):
    """Portefeuille quotidien. prix = {ticker yahoo: DataFrame Open/Close (index = dates)}."""
    c = reg["copie"]
    r = reg["risque"]
    capital = capital or reg["capital"]
    cle = "date_publication" if retard else "date_operation"
    evts = sorted(evts, key=lambda e: e[cle])
    jours = sorted(set().union(*[set(df.index.date) for df in prix.values()])) if prix else []
    if debut:
        jours = [j for j in jours if j >= debut]
    cash, pos, trades, courbe = capital, {}, [], []
    k, attente_vente, attente_vente_motif = 0, set(), {}

    def px(t, j, champ):
        df = prix.get(yahoo(t))
        if df is None:
            return None
        try:
            v = df.loc[pd.Timestamp(j), champ]
        except KeyError:
            return None
        return float(v) if pd.notna(v) and v > 0 else None

    def vendre(t, j, motif):
        nonlocal cash
        p = px(t, j, "Open")
        if p is None:
            return
        q = pos.pop(t)
        p *= 1 - r["glissement_bps"] / 1e4
        cash += q["qte"] * p - r["frais_ordre"]
        trades.append({"jour": str(j), "ticker": t, "entree": q["date"], "sortie": str(j), "sens": 1, "qte": q["qte"],
                       "prix_entree": round(q["prix"], 4), "prix_sortie": round(p, 4),
                       "pnl": round((p - q["prix"]) * q["qte"] - 2 * r["frais_ordre"], 2), "r": 0.0,
                       "motif_entree": q["motif"], "motif_sortie": motif, "regime": None})

    def acheter(t, j, montant, motif):
        nonlocal cash
        p = px(t, j, "Open")
        if p is None or montant <= 0:
            return
        p *= 1 + r["glissement_bps"] / 1e4
        q = int(min(montant, cash - r["frais_ordre"]) / p)
        if q < 1:
            return
        cash -= q * p + r["frais_ordre"]
        if t in pos:                                       # renforcement : prix moyen
            o = pos[t]
            o["prix"] = (o["prix"] * o["qte"] + p * q) / (o["qte"] + q)
            o["qte"] += q
        else:
            pos[t] = {"qte": q, "prix": p, "date": str(j), "motif": motif, "j0": j}

    def valeur(j):
        tot = cash
        for t, q in pos.items():
            p = px(t, j, "Close")
            tot += q["qte"] * (p if p is not None else q.get("dernier", q["prix"]))
            if p is not None:
                q["dernier"] = p
        return tot

    for j in jours:
        js = j.isoformat()
        for t in list(attente_vente):
            if t in pos:
                vendre(t, j, attente_vente_motif.get(t, "stop"))
        attente_vente = set()
        attente_vente_motif = {}
        while k < len(evts) and evts[k][cle] < js:          # connu avant l'ouverture de j
            e = evts[k]
            k += 1
            eq = valeur(j)
            if e["type"] == "portefeuille":
                cible = {t: min(w, c["poids_max_ligne"]) for t, w in e["poids"].items()}
                for t in [t for t in pos if t not in cible]:
                    vendre(t, j, "sorti du portefeuille")
                for t, w in cible.items():
                    p = px(t, j, "Open")
                    if p is None:
                        continue
                    actuel = pos[t]["qte"] * p if t in pos else 0.0
                    if w * eq > actuel * 1.2 or (t not in pos):
                        acheter(t, j, w * eq - actuel, f"13F {e['date_operation']}")
            elif e["type"] == "achat" and e["ticker"] not in pos:
                acheter(e["ticker"], j, (e.get("poids") or c["poids_max_ligne"]) * eq, f"copie achat {e['date_operation']}")
            elif e["type"] == "vente" and e["ticker"] in pos:
                vendre(e["ticker"], j, "copie vente")
        courbe.append((js, round(valeur(j), 2)))
        for t, q in pos.items():                           # contrôles à la clôture, exécution le lendemain
            p = px(t, j, "Close")
            if p is not None and p <= q["prix"] * (1 - c["stop_ligne"]):
                attente_vente.add(t)
                attente_vente_motif[t] = "stop"
            elif not q["motif"].startswith("13F") and (j - q["j0"]).days >= c["duree_max_jours"]:
                attente_vente.add(t)
                attente_vente_motif[t] = "durée max"
    return courbe, trades


def lancer(reg, labels=None, now=None, telecharger=None):
    """Exécute toutes les sources configurées. telecharger(tickers, period) -> {ticker: DataFrame} (par défaut Yahoo)."""
    from .. import data
    now = now or dt.datetime.now(dt.timezone.utc)
    c = reg["copie"]
    debut = (now - dt.timedelta(days=int(reg["donnees"]["jours"] * 7 / 5))).date()
    telecharger = telecharger or (lambda ts, period: data.daily(ts, period=period))
    evts, erreurs = [], []
    if c.get("sec_user_agent"):
        for f in c.get("fonds_13f", []):
            try:
                evts += evenements_13f(f, c["sec_user_agent"], c["top_lignes_13f"])
            except Exception as e:
                erreurs.append(f"13F {f['nom']} : {type(e).__name__} {str(e)[:120]}")
    else:
        erreurs.append("13F ignoré : renseigne `intraday.copie.sec_user_agent` (nom + email, exigé par la SEC).")
    try:
        evts += evenements_elus(c.get("elus", {}))
    except Exception as e:
        erreurs.append(f"Élus US : {type(e).__name__} {str(e)[:120]}")
    try:
        evts += evenements_manuels(ROOT / c["portefeuilles_manuels"])
    except Exception as e:
        erreurs.append(f"Portefeuilles manuels : {type(e).__name__} {str(e)[:120]}")
    return simuler_groupes(evts, reg, labels or {}, debut, telecharger, erreurs)


def simuler_groupes(evts, reg, labels, debut, telecharger, erreurs=None):
    groupes = {}
    for e in evts:
        groupes.setdefault(e["groupe"], []).append(e)
    tickers = set()
    for e in evts:
        tickers |= set(e["poids"]) if e["type"] == "portefeuille" else {e["ticker"]}
    prix = telecharger(sorted(yahoo(t) for t in tickers), "3y") if tickers else {}
    prix = {t: df.assign(_d=df.index.normalize()).set_index("_d") for t, df in prix.items()}
    out = {"groupes": {}, "erreurs": erreurs or []}
    cap = reg["capital"]
    for g, ev in groupes.items():
        # un 13F publié avant le début reste la base du portefeuille au premier jour
        avant = [e for e in ev if e["type"] == "portefeuille" and e["date_publication"] < debut.isoformat()]
        base = max(avant, key=lambda e: e["date_publication"]) if avant else None
        ev = [e for e in ev if e["date_publication"] >= debut.isoformat()] + ([base] if base else [])
        delais = [(dt.date.fromisoformat(e["date_publication"]) - dt.date.fromisoformat(e["date_operation"])).days for e in ev]
        res = {"source": ev[0]["source"] if ev else "", "nb_evenements": len(ev),
               "delai_moyen_jours": round(sum(delais) / len(delais), 1) if delais else None}
        for nom, retard in (("avec_retard", True), ("sans_retard", False)):
            courbe, trades = simuler(ev, prix, reg, retard, debut, cap)
            eq = [cap] + [x for _, x in courbe]
            pnl_jours = {dt.date.fromisoformat(d): eq[i + 1] - eq[i] for i, (d, _) in enumerate(courbe)}
            for t in trades:
                t["regime"] = labels.get(dt.date.fromisoformat(t["sortie"]), "inconnu")
            res[nom] = {"nom": f"Copie {g} ({'avec retard réel' if retard else 'sans retard, théorique'})",
                        "famille": "copie", "metriques": metriques.calculer(courbe, trades, cap),
                        "par_regime": metriques.par_regime(pnl_jours, labels, trades, cap),
                        "courbe": courbe, "trades": trades[-200:], "nb_trades_total": len(trades)}
        a, s = res["avec_retard"]["metriques"], res["sans_retard"]["metriques"]
        res["cout_du_retard"] = s["rendement"] - a["rendement"]
        out["groupes"][g] = res
    return out
