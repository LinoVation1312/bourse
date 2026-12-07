"""Récap des « modes » de la bourse : quels thèmes montent (quantique, IA, nucléaire, spatial…), quelles actions mènent
la danse, et pourquoi (les actus des 7 derniers jours qui expliquent la hausse).

Envoyé automatiquement le lundi, le mercredi et le vendredi vers 8h30 (avant l'ouverture), et à tout moment avec /modes.

Pour chaque thème (panier d'actions, à pondération égale), on mesure sur les cours de clôture :
  - la variation médiane sur 5 séances, 1 mois (21 séances) et 3 mois (63 séances) ;
  - la largeur : la part des valeurs du thème au-dessus de leur moyenne 50 j (une mode = tout le panier monte) ;
  - l'afflux de volume : volume moyen des 5 dernières séances / volume moyen des 50 précédentes.
Le score combine ces mesures ; les thèmes les mieux classés (et réellement haussiers) sont détaillés : leaders, moteurs
de la hausse (contrats, soutien public, résultats, analystes…) et les titres d'actualité qui les illustrent.

Réglages (config.json) : "modes": {"actif": true, "jours": ["lundi", "mercredi", "vendredi"], "fenetre": ["08:30", "15:00"],
"top": 4, "themes": [...]}  (un thème : {"nom": "Quantique", "emoji": "⚛️", "requete": "quantum computing stocks",
"valeurs": {"IONQ": "IonQ", ...}, "mots": ["quantum", "qubit"]}). "themes_en_plus" ajoute des thèmes à la liste par défaut.
"""
import re
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from . import data, flash as F, news as N, translate
from .fmt import b, esc, fr_date, pct, price

JOURS = {"lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4, "samedi": 5, "dimanche": 6}
DEFAULTS = {"actif": True, "jours": ["lundi", "mercredi", "vendredi"], "fenetre": ["08:30", "15:00"], "top": 4}

THEMES = [
    {"nom": "Quantique", "emoji": "⚛️", "requete": "quantum computing stocks", "mots": ["quantum", "qubit"],
     "valeurs": {"IONQ": "IonQ", "RGTI": "Rigetti", "QBTS": "D-Wave Quantum", "QUBT": "Quantum Computing Inc",
                 "ARQQ": "Arqit"}},
    {"nom": "IA & semi-conducteurs", "emoji": "🤖", "requete": "AI chip stocks", "mots": ["ai", "chip", "semiconductor", "gpu", "data center"],
     "valeurs": {"NVDA": "Nvidia", "AMD": "AMD", "AVGO": "Broadcom", "TSM": "TSMC", "MU": "Micron", "ARM": "Arm",
                 "ASML.AS": "ASML", "SMCI": "Super Micro"}},
    {"nom": "Logiciels IA", "emoji": "🧠", "requete": "AI software stocks", "mots": ["ai", "software", "agent"],
     "valeurs": {"PLTR": "Palantir", "MSFT": "Microsoft", "ORCL": "Oracle", "NOW": "ServiceNow", "SOUN": "SoundHound",
                 "BBAI": "BigBear.ai"}},
    {"nom": "Nucléaire & uranium", "emoji": "☢️", "requete": "nuclear uranium SMR stocks", "mots": ["nuclear", "uranium", "reactor", "smr"],
     "valeurs": {"OKLO": "Oklo", "SMR": "NuScale", "CCJ": "Cameco", "NNE": "Nano Nuclear", "LEU": "Centrus Energy",
                 "BWXT": "BWX Technologies"}},
    {"nom": "Électricité des data centers", "emoji": "⚡", "requete": "data center power stocks", "mots": ["power", "grid", "electricity", "data center"],
     "valeurs": {"VST": "Vistra", "CEG": "Constellation", "TLN": "Talen", "GEV": "GE Vernova", "VRT": "Vertiv",
                 "ETN": "Eaton"}},
    {"nom": "Spatial", "emoji": "🚀", "requete": "space stocks", "mots": ["space", "satellite", "rocket", "launch", "lunar"],
     "valeurs": {"RKLB": "Rocket Lab", "ASTS": "AST SpaceMobile", "LUNR": "Intuitive Machines", "PL": "Planet Labs",
                 "RDW": "Redwire", "SPCX": "SpaceX"}},
    {"nom": "Défense & drones", "emoji": "🛡️", "requete": "defense drone stocks", "mots": ["defense", "defence", "drone", "military", "pentagon"],
     "valeurs": {"LMT": "Lockheed Martin", "RHM.DE": "Rheinmetall", "KTOS": "Kratos", "AVAV": "AeroVironment",
                 "HO.PA": "Thales", "BA.L": "BAE Systems"}},
    {"nom": "Cybersécurité", "emoji": "🔐", "requete": "cybersecurity stocks", "mots": ["cyber", "security", "hack", "breach"],
     "valeurs": {"CRWD": "CrowdStrike", "PANW": "Palo Alto", "ZS": "Zscaler", "NET": "Cloudflare", "FTNT": "Fortinet"}},
    {"nom": "Crypto", "emoji": "🪙", "requete": "bitcoin crypto stocks", "mots": ["bitcoin", "crypto", "ether", "stablecoin"],
     "valeurs": {"COIN": "Coinbase", "MSTR": "Strategy", "MARA": "MARA", "RIOT": "Riot", "IREN": "IREN", "HOOD": "Robinhood"}},
    {"nom": "Robotique & conduite autonome", "emoji": "🦾", "requete": "robotics humanoid robot stocks", "mots": ["robot", "humanoid", "autonomous", "robotaxi"],
     "valeurs": {"TSLA": "Tesla", "SYM": "Symbotic", "SERV": "Serve Robotics", "ISRG": "Intuitive Surgical",
                 "TER": "Teradyne"}},
    {"nom": "Obésité & biotech", "emoji": "💊", "requete": "obesity drug GLP-1 stocks", "mots": ["obesity", "glp-1", "weight", "fda"],
     "valeurs": {"LLY": "Eli Lilly", "NVO": "Novo Nordisk", "VKTX": "Viking Therapeutics", "HIMS": "Hims & Hers"}},
    {"nom": "Solaire & hydrogène", "emoji": "☀️", "requete": "solar hydrogen stocks", "mots": ["solar", "hydrogen", "fuel cell", "renewable"],
     "valeurs": {"FSLR": "First Solar", "ENPH": "Enphase", "CSIQ": "Canadian Solar", "PLUG": "Plug Power",
                 "BE": "Bloom Energy"}},
    {"nom": "Or & métaux précieux", "emoji": "🥇", "requete": "gold miners stocks", "mots": ["gold", "silver", "precious"],
     "valeurs": {"NEM": "Newmont", "AEM": "Agnico Eagle", "B": "Barrick", "WPM": "Wheaton", "GDX": "ETF mines d'or"}},
    {"nom": "Terres rares & lithium", "emoji": "🧲", "requete": "rare earth lithium stocks", "mots": ["rare earth", "lithium", "critical mineral"],
     "valeurs": {"MP": "MP Materials", "ALB": "Albemarle", "SQM": "SQM", "LAC": "Lithium Americas"}},
    {"nom": "Tech chinoise", "emoji": "🇨🇳", "requete": "Chinese tech stocks", "mots": ["china", "chinese", "beijing"],
     "valeurs": {"BABA": "Alibaba", "PDD": "PDD", "JD": "JD.com", "BIDU": "Baidu", "1810.HK": "Xiaomi"}},
    {"nom": "Banques", "emoji": "🏦", "requete": "bank stocks", "mots": ["bank", "lender"],
     "valeurs": {"JPM": "JPMorgan", "GS": "Goldman Sachs", "MS": "Morgan Stanley", "BNP.PA": "BNP Paribas",
                 "GLE.PA": "Société Générale"}},
]

# moteurs de hausse repérés dans les titres : (libellé, motif)
CATALYSTS = [
    ("contrats / commandes", r"\bcontracts?\b|\borders?\b|awarded|\bwins?\b|\bdeal\b|\bcontrat"),
    ("soutien public (État, armée, subventions)", r"government|pentagon|darpa|department of (?:energy|defense|commerce|war)|"
     r"\bdoe\b|\bdod\b|subsid|\bgrants?\b|\bequity stake|executive order|chips act|white house|congress|gouvernement"),
    ("résultats / chiffre d'affaires", r"earnings|revenue|results|quarter|guidance|beats?\b|bookings|résultats"),
    ("analystes optimistes", r"upgrade|price target|raises? (?:its )?(?:price )?target|initiat|outperform|overweight|"
     r"\bbuy rating|bullish|relève"),
    ("partenariats / grands clients", r"partner|collaborat|teams? up|alliance|agreement|signs?\b|partenariat"),
    ("avancée technologique / nouveau produit", r"breakthrough|unveil|milestone|launch|roadmap|new (?:chip|system|processor|model)|"
     r"qubit|first-ever|world's first"),
    ("rachat / fusion", r"acquir|merger|takeover|buyout|rachat"),
    ("levée de fonds (dilution possible)", r"offering|private placement|convertible|at-the-market|raises \$|raise \$|augmentation de capital"),
    ("spéculation / engouement des particuliers", r"short squeeze|\bmeme\b|retail (?:investors|traders)|frenzy|bubble|hype|mania"),
    ("baisse des taux attendue", r"rate cuts?|fed cut|lower rates|baisse des taux"),
]


def conf(cfg):
    c = {**DEFAULTS, **cfg.get("modes", {})}
    c["themes"] = (c.get("themes") or THEMES) + c.get("themes_en_plus", [])
    return c


def days(cfg):
    """Jours d'envoi (0 = lundi)."""
    return {JOURS.get(str(j).lower(), j) for j in conf(cfg)["jours"]}


# ------------------------------------------------------------------ mesures
def ticker_stats(df):
    """Mesures d'une valeur à partir de son historique journalier (au moins 25 séances), ou None."""
    if df is None or len(df) < 25:
        return None
    c = df.Close.astype(float).to_numpy()
    v = df.Volume.astype(float).to_numpy() if "Volume" in df else np.zeros(len(c))

    def ret(n):
        return float(c[-1] / c[-1 - n] - 1) if len(c) > n and c[-1 - n] > 0 else None

    sma50 = c[-50:].mean() if len(c) >= 50 else c.mean()
    v5, v50 = v[-5:].mean(), v[-55:-5].mean() if len(v) >= 30 else 0
    lr = np.diff(np.log(c[-64:]))
    return {"close": float(c[-1]), "r5": ret(5), "r21": ret(21), "r63": ret(63),
            "above50": bool(c[-1] > sma50), "vol_ratio": float(v5 / v50) if v50 > 0 else None,
            "vol_ann": float(lr.std() * np.sqrt(252)) if len(lr) > 5 else None}


def _med(xs):
    xs = [x for x in xs if x is not None]
    return float(np.median(xs)) if xs else None


def theme_stats(theme, raw):
    """Mesures d'un thème (médianes de ses valeurs) + ses valeurs classées par performance sur 1 mois."""
    members = []
    for t, nom in theme["valeurs"].items():
        s = ticker_stats(raw.get(t))
        if s and s["r21"] is not None:
            members.append({"ticker": t, "nom": nom, **s})
    if len(members) < 2:
        return None
    members.sort(key=lambda m: -m["r21"])
    st = {"theme": theme, "members": members, "n": len(members),
          "r5": _med(m["r5"] for m in members), "r21": _med(m["r21"] for m in members),
          "r63": _med(m["r63"] for m in members), "vol_ratio": _med(m["vol_ratio"] for m in members),
          "vol_ann": _med(m["vol_ann"] for m in members),
          "breadth": sum(m["above50"] for m in members) / len(members),
          "up21": sum(m["r21"] > 0 for m in members)}
    st["score"] = score(st)
    st["etat"] = etat(st)
    return st


def score(st):
    """Note de « mode » : 1 mois compte le plus, 5 séances pour l'élan récent, largeur et volume pour la confirmation."""
    r5, r21, r63 = st["r5"] or 0, st["r21"] or 0, st["r63"] or 0
    vol = min(max((st["vol_ratio"] or 1) - 1, -0.5), 2)
    return 100 * (0.5 * r21 + 0.5 * r5 + 0.15 * r63) + 10 * st["breadth"] + 4 * vol


def etat(st):
    r5, r21, br = st["r5"] or 0, st["r21"] or 0, st["breadth"]
    if r21 >= 0.15 and br >= 0.6 and r5 > -0.05:
        return "feu"
    if r21 >= 0.05 and br >= 0.5 and r5 > -0.05:
        return "hausse"
    if (st["r63"] or 0) >= 0.15 and r5 <= -0.05:
        return "refroidit"
    if r21 <= -0.05:
        return "baisse"
    return "neutre"


ETATS = {"feu": "🔥 en feu", "hausse": "📈 haussier", "refroidit": "🧊 refroidit", "baisse": "📉 en baisse", "neutre": "➖ neutre"}


# ------------------------------------------------------------------ pourquoi
def drivers(titles):
    """[(libellé, nombre de titres)] des moteurs repérés, du plus cité au moins cité."""
    cnt = {}
    for t in titles:
        low = t.lower()
        for label, pat in CATALYSTS:
            if re.search(pat, low):
                cnt[label] = cnt.get(label, 0) + 1
    return sorted(cnt.items(), key=lambda kv: (-kv[1], [l for l, _ in CATALYSTS].index(kv[0])))


def relevant(item, theme):
    """Le titre parle-t-il du thème : une de ses valeurs (nom ou ticker) ou un de ses mots-clés ?"""
    low = item["title"].lower()
    for t, nom in theme["valeurs"].items():
        if N.mentions(item["title"], {"ticker": t, "nom": nom, "alias": []}):
            return True
    return any(re.search(rf"(?<![a-z]){re.escape(m)}(?![a-z])", low) for m in theme.get("mots", []))


def headlines(items, theme, now, days_back=7, limit=3):
    """Titres récents et pertinents, sans doublon d'une même histoire, les plus parlants d'abord :
    ceux qui expliquent la hausse (moteurs repérés, ton positif) et qui citent un leader du thème."""
    lim = now.timestamp() - days_back * 86400
    leaders = [m["ticker"] for m in theme.get("_leaders", [])]
    seen, out = [], []
    cands = []
    for it in items:
        if it.get("ts", 0) < lim or not relevant(it, theme):
            continue
        w = N.words(it["title"])
        if any(N.similar(w, o, 0.5) for o in seen):
            continue
        seen.append(w)
        sc = F.score(it["title"]) + 2 * len(drivers([it["title"]])) + (2 if N.classify(it["title"]) == "pos" else 0)
        sc += 2 if any(N.mentions(it["title"], {"ticker": t, "nom": theme["valeurs"][t], "alias": []}) for t in leaders) else 0
        sc -= 3 if re.search(F.NOISE, it["title"].lower()) else 0
        cands.append((sc, it["ts"], it))
    cands.sort(key=lambda x: (-x[0], -x[1]))
    return [it for _, _, it in cands], [it for _, _, it in cands[:limit]]


# ------------------------------------------------------------------ collecte
def fetch_prices(themes, now):
    tickers = sorted({t for th in themes for t in th["valeurs"]})
    raw = data.daily(tickers, period="6mo")
    return {t: data.completed(df, t, now) for t, df in raw.items()}


def fetch_news(theme, leaders, now, finnhub=None):
    """Actus du thème : recherche Google News (7 jours) + actus Yahoo (et Finnhub) de ses leaders, en parallèle."""
    feed = {"nom": "Google News", "url": F.gnews(theme["requete"], when="7d"), "bonus": 0}
    jobs = [lambda: F.fetch_feed(feed, now, timeout=8)]
    jobs += [lambda t=t: N.fetch(t, now, finnhub) for t in leaders]
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        return [it for part in ex.map(lambda j: j(), jobs) for it in part]


def radar(now, known):
    """Plus fortes hausses de la dernière séance aux US (> 2 Md$ de capitalisation) hors thèmes suivis : de quoi
    repérer une nouvelle mode. Au mieux : [] si le filtre Yahoo est indisponible."""
    try:
        import yfinance as yf
        res = yf.screen("day_gainers", count=25)
        quotes = res.get("quotes", []) if isinstance(res, dict) else []
    except Exception:
        return []
    out = []
    for q in quotes:
        t, ch = q.get("symbol"), q.get("regularMarketChangePercent")
        if not t or ch is None or t in known or (q.get("marketCap") or 0) < 2e9:
            continue
        out.append({"ticker": t, "nom": q.get("shortName") or t, "day": float(ch) / 100})
    return out[:5]


# ------------------------------------------------------------------ message
def theme_block(rank, st, prev, items, now):
    th = st["theme"]
    new = "" if th["nom"] in prev else " 🆕"
    head = (f"{rank}. {th.get('emoji', '•')} {b(th['nom'])}{new} · {ETATS[st['etat']]}\n"
            f"   1 mois {pct(st['r21'])} · 5 j {pct(st['r5'] or 0)}"
            + (f" · 3 mois {pct(st['r63'])}" if st["r63"] is not None else "")
            + f" · {st['up21']}/{st['n']} en hausse sur 1 mois"
            + (f" · volume ×{st['vol_ratio']:.1f}".replace(".", ",") if (st["vol_ratio"] or 0) >= 1.3 else ""))
    lines = [head]
    lead = st["members"][:4]
    lines.append("   Leaders : " + " · ".join(
        f"{esc(m['nom'])} ({esc(m['ticker'])}) {pct(m['r21'])}" + (f" [5 j {pct(m['r5'])}]" if m["r5"] is not None else "")
        for m in lead))
    allrel, top = headlines(items, {**th, "_leaders": lead}, now)
    drv = drivers(it["title"] for it in allrel)
    if drv:
        lines.append("   Pourquoi : " + " · ".join(f"{esc(l)} ({n})" for l, n in drv[:3]))
    elif not allrel:
        lines.append("   Pourquoi : pas d'actualité marquante trouvée, hausse portée par le flux acheteur (élan, rotation).")
    translate.fr_many(it["title"] for it in top)
    for it in top:
        link = f' <a href="{esc(it["url"])}">lien</a>' if it.get("url") else ""
        lines.append(f"   📰 {esc(translate.fr(it['title'])[:160])} ({esc(it['src'])}){link}")
    risk = []
    if (st["r21"] or 0) >= 0.4:
        risk.append(f"déjà {pct(st['r21'])} en 1 mois")
    if (st["vol_ann"] or 0) >= 0.8:
        risk.append(f"volatilité ≈ {st['vol_ann'] * 100:.0f} %/an")
    if any(l.startswith("levée de fonds") for l, _ in drv[:4]):
        risk.append("levées de fonds dans l'actu (dilution)")
    if risk:
        lines.append("   ⚠️ Très spéculatif : " + ", ".join(risk) + ". Gare aux prises de bénéfices brutales.")
    return "\n".join(lines)


def compose(ctx, raw=None, news_fn=None, radar_fn=None, remember=True):
    """Texte du récap des modes, ou None si les cours manquent. Avec remember, mémorise le classement : les thèmes
    absents du récap précédent sont marqués 🆕."""
    c = conf(ctx.cfg)
    themes = c["themes"]
    raw = raw if raw is not None else fetch_prices(themes, ctx.now)
    stats = [s for s in (theme_stats(th, raw) for th in themes) if s]
    if len(stats) < 3:
        return None
    stats.sort(key=lambda s: -s["score"])
    hot = [s for s in stats if s["etat"] in ("feu", "hausse")][: c["top"]]
    prev = set(ctx.state.get("modes", {}).get("top", []))
    news_fn = news_fn or (lambda th, lead: fetch_news(th, lead, ctx.now, ctx.finnhub))

    out = [f"🔥 {b('Les modes du moment')} · {fr_date(ctx.now.date())}\n"
           f"<i>Les thèmes boursiers qui montent, leurs leaders et pourquoi (actus des 7 derniers jours). "
           f"Variations médianes du panier, à la dernière clôture.</i>"]
    if hot:
        with ThreadPoolExecutor(max_workers=len(hot)) as ex:
            news = list(ex.map(lambda s: _safe(news_fn, s["theme"], [m["ticker"] for m in s["members"][:3]]), hot))
        for i, (s, items) in enumerate(zip(hot, news), 1):
            out.append(theme_block(i, s, prev, items, ctx.now))
    else:
        out.append("Aucun thème franchement haussier en ce moment : pas de mode claire, le marché tourne sans fil conducteur.")

    rest = [s for s in stats if s not in hot]
    cool = [s for s in rest if s["etat"] == "refroidit"]
    if cool:
        out.append(b("🧊 Refroidissent (prises de bénéfices)") + "\n" + " · ".join(
            f"{s['theme'].get('emoji', '')} {esc(s['theme']['nom'])} 5 j {pct(s['r5'])} (3 mois {pct(s['r63'])})" for s in cool))
    lag = sorted([s for s in rest if s not in cool and (s["r21"] or 0) <= -0.03], key=lambda s: s["r21"])[:3]
    if lag:
        out.append(b("📉 À la traîne (1 mois)") + "\n" + " · ".join(
            f"{s['theme'].get('emoji', '')} {esc(s['theme']['nom'])} {pct(s['r21'])}" for s in lag))
    mid = [s for s in rest if s not in cool and s not in lag]
    if mid:
        out.append("<i>Autres thèmes : " + ", ".join(f"{esc(s['theme']['nom'])} {pct(s['r21'])}" for s in mid) + "</i>")

    known = {t for th in themes for t in th["valeurs"]}
    rd = (radar_fn or (lambda: radar(ctx.now, known)))()
    if rd:
        out.append(b("📡 Radar : plus fortes hausses US de la dernière séance (hors thèmes suivis)") + "\n" + " · ".join(
            f"{esc(r['nom'])} ({esc(r['ticker'])}) {pct(r['day'])}" for r in rd)
            + "\n<i>Si plusieurs valeurs d'un même secteur apparaissent ici, une nouvelle mode se forme peut-être.</i>")

    nxt = next_day(ctx.cfg, ctx.now.date())
    out.append(f"<i>Prochain récap {nxt} · /modes à tout moment. Une mode peut se retourner très vite : "
               f"ce n'est pas un conseil d'achat.</i>")
    if remember:
        ctx.state["modes"] = {"top": [s["theme"]["nom"] for s in hot], "date": str(ctx.now.date()),
                              "scores": {s["theme"]["nom"]: round(s["score"], 1) for s in stats}}
    return "\n\n".join(out)


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:                       # une source en panne ne doit pas bloquer le récap
        print(f"Actus du thème indisponibles ({type(e).__name__})")
        return []


def next_day(cfg, today):
    import datetime as dt
    from .fmt import JOURS as NOMS
    ds = days(cfg)
    for k in range(1, 8):
        d = today + dt.timedelta(days=k)
        if d.weekday() in ds:
            return NOMS[d.weekday()]
    return "bientôt"
