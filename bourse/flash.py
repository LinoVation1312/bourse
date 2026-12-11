"""Flash : toutes les grosses infos de marché, sans filtre sur tes valeurs.

Sources (gratuites, sans clé, toutes interrogées en parallèle) : Google News (dépêches Reuters / Bloomberg / AP / AFP,
en anglais et en français), Yahoo Finance, CNBC, MarketWatch, Bloomberg, WSJ, Financial Times, Seeking Alpha, BBC,
Les Echos, BFM, Réserve fédérale, BCE, les comptes X les plus rapides via leurs chaînes Telegram publiques
(WalterBloomberg = @DeItaone, financialjuice ; voir social.py) ; + Finnhub (général, fusions) si FINNHUB_KEY. Chaque titre reçoit un score d'importance (mots-clés macro / géopolitique / crise / fusions, montants en
milliards, gros mouvements en %, grands noms) ; au-dessus du seuil (4 par défaut) il part immédiatement. Tes valeurs et
tes positions *ajoutent* des points, elles ne servent jamais de filtre. Les titres de type « 5 actions à acheter » sont
pénalisés. Une même histoire n'est envoyée qu'une fois, quelle que soit la source.

Réglages (config.json) : "flash": {"seuil": 4, "fenetre": ["07:00", "23:30"], "intervalle_s": 30, "max_par_message": 5,
"heures": 3, "week_end": false, "actif": true, "flux_en_plus": [{"nom": "...", "url": "...", "bonus": 0}]}
("flux" remplace la liste par défaut, "flux_en_plus" s'y ajoute.)
"""
import re
import time
import datetime as dt
import email.utils
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

import requests

from . import impact, news as N, social, translate
from .fmt import b, esc

def gnews(query, lang="en", when="1h"):
    """Flux RSS Google News d'une recherche (gratuit, sans clé). Agrège Reuters, Bloomberg, AP, AFP, Les Echos… en
    quelques minutes : c'est souvent la source la plus rapide pour une dépêche d'agence."""
    from urllib.parse import quote_plus
    loc = {"en": "hl=en-US&gl=US&ceid=US:en", "fr": "hl=fr&gl=FR&ceid=FR:fr"}[lang]
    q = f"{query} when:{when}" if when else query
    return f"https://news.google.com/rss/search?q={quote_plus(q)}&{loc}"


# Sources gratuites, sans clé, interrogées toutes en parallèle à chaque passage. Une source en panne ou bloquée est
# simplement ignorée (un message dans les logs). Les doublons entre sources sont éliminés (même histoire = 1 envoi).
FEEDS = [
    # agrégateurs (dépêches d'agences, très rapides)
    {"nom": "Google News", "url": "https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx6TVdZU0FtVnVHZ0pWVXlnQVAB?hl=en-US&gl=US&ceid=US:en", "bonus": 0},
    {"nom": "Google News", "url": gnews("stock market OR stocks OR Fed OR tariffs OR oil OR earnings"), "bonus": 0},
    {"nom": "Google News FR", "url": gnews("bourse OR marchés OR CAC 40 OR BCE", "fr"), "bonus": 0},
    # marchés US / monde
    {"nom": "Yahoo Finance", "url": "https://finance.yahoo.com/news/rssindex", "bonus": 0},
    {"nom": "CNBC", "url": "https://www.cnbc.com/id/100003114/device/rss/rss.html", "bonus": 0},
    {"nom": "CNBC Monde", "url": "https://www.cnbc.com/id/100727362/device/rss/rss.html", "bonus": 0},
    {"nom": "MarketWatch", "url": "https://feeds.content.dowjones.io/public/rss/mw_topstories", "bonus": 0},
    {"nom": "MarketWatch", "url": "https://feeds.content.dowjones.io/public/rss/mw_marketpulse", "bonus": 0},
    {"nom": "Bloomberg", "url": "https://feeds.bloomberg.com/markets/news.rss", "bonus": 0},
    {"nom": "WSJ", "url": "https://feeds.a.dj.com/rss/RSSMarketsMain.xml", "bonus": 0},
    {"nom": "WSJ Monde", "url": "https://feeds.a.dj.com/rss/RSSWorldNews.xml", "bonus": 0},
    {"nom": "Financial Times", "url": "https://www.ft.com/markets?format=rss", "bonus": 0},
    {"nom": "Seeking Alpha", "url": "https://seekingalpha.com/market_currents.xml", "bonus": 0},
    {"nom": "BBC", "url": "https://feeds.bbci.co.uk/news/business/rss.xml", "bonus": 0},
    # France / Europe
    {"nom": "Les Echos", "url": "https://www.lesechos.fr/rss/rss_finance-marches.xml", "bonus": 0},
    {"nom": "BFM", "url": "https://www.bfmtv.com/rss/economie/", "bonus": 0},
    # banques centrales
    {"nom": "Réserve fédérale", "url": "https://www.federalreserve.gov/feeds/press_all.xml", "bonus": 1},
    {"nom": "BCE", "url": "https://www.ecb.europa.eu/rss/press.html", "bonus": 1},
]
UA = {"User-Agent": "Mozilla/5.0 (compatible; bourse-bot)"}
DEFAULTS = {"seuil": 4, "fenetre": ["07:00", "23:30"], "intervalle_s": 30, "max_par_message": 5, "heures": 3,
            "week_end": False, "actif": True, "telegram": social.CHANNELS, "bonus_telegram": 1}

# (motif, points) : chaque groupe compte une fois ; total des mots-clés plafonné à 8.
KEYWORDS = [
    (r"\bfomc\b|federal reserve|\bthe fed\b|\bfed (?:cuts?|hikes?|raises?|holds?|chair|governor|minutes|officials?)|powell|"
     r"lagarde|\becb\b|bank of japan|\bboj\b|bank of england|\bboe\b", 3),
    (r"rate (?:cut|hike|decision)|(?:cut|cutting|raise|raising|hike|hiking) (?:interest )?rates|interest rates?|\bcpi\b|inflation|jobs report|nonfarm|payrolls|unemployment rate|"
     r"\bgdp\b|recession|\bpce\b", 3),
    (r"\brates?\b", 1),
    (r"tariffs?|trade war|export controls?", 4),
    (impact.SANCTION_ACT, 4),                         # nouvelles sanctions : oui ; fait divers autour des sanctions : peu
    (r"sanctions?|embargo", 1),
    (r"ceasefire|invasion|missile strikes?|airstrikes?|nuclear|\bcoup\b|terror attack", 4),
    (r"\bwar\b|missile|military|troops", 2),
    (r"\bopec\b|oil prices?|crude|natural gas prices?", 2),
    (r"government shutdown|debt ceiling|credit rating|downgrades? (?:u\.?s\.?|france|italy|china|japan)", 4),
    (r"bank run|bank failure|bank collapse|bailout|liquidity crisis|\bdefaults?\b|\bdefaulted\b", 4),
    (r"bankrupt|chapter 11|insolven", 3),
    (r"crash|plunge|plummet|tumble|sell-?off|\brout\b|circuit breaker|trading halt|halted", 3),
    (r"surge|soar|skyrocket|\brall(?:y|ies)\b|record high|all-time high", 2),
    (r"merger|acquir|acquisition|takeover|buyout|\bipo\b|spin-?off", 2),
    (r"layoffs?|job cuts|guidance|profit warning|earnings (?:beat|miss)|beats? estimates|misses? estimates", 2),
    (r"investigation|antitrust|lawsuit|\bsues\b|subpoena|indict|fraud|\bprobe\b|recall", 2),
    (r"\bfda\b|approval|approves", 1),
    (r"bitcoin|crypto|ether(?:eum)?\b|stablecoin", 1),
    (r"election|white house|kremlin|xi jinping|beijing|european commission|g7\b|g20\b|summit", 1),
    (r"\bbreaking\b|just in|urgent", 2),
]
BIG_NAMES = ("apple", "microsoft", "nvidia", "amazon", "alphabet", "google", "meta", "tesla", "berkshire", "jpmorgan",
             "goldman", "tsmc", "openai", "anthropic", "spacex", "samsung", "lvmh", "totalenergies", "airbus", "asml",
             "intel", "amd", "boeing", "exxon", "saudi aramco", "alibaba", "tencent", "binance", "coinbase", "broadcom",
             "palantir", "netflix", "eli lilly", "novo nordisk", "toyota", "sony", "nestle", "shell", "bp", "hsbc",
             "blackrock", "softbank", "arm", "micron", "oracle", "salesforce", "walmart", "costco", "byd", "xiaomi")
NOISE = (r"stocks? to (?:buy|watch|sell)|should you (?:buy|sell)|best (?:stocks?|etfs?)|here'?s why|motley fool|zacks|"
         r"here'?s what|what (?:investors|traders|you) (?:need|should|must) (?:to )?know|one of the best|"
         r"(?:growth|dividend|ai) stocks? (?:to|for)|millionaire|retire (?:early|rich)|could (?:soar|double|make you)|"
         r"top \d+ |\d+ (?:stocks|etfs)|price target|analyst picks?|what to know|things to know|horoscope|"
         r"announces? (?:approval|termination|enforcement)|written agreement|\bapplication\b")
AMOUNT = re.compile(r"[$€£]\s?(\d[\d,.]*)\s?(trillion|tn|billion|bn|million|m)\b|(\d[\d,.]*)\s?(trillion|billion|bn)\s?(?:of\s)?(?:dollars|euros)", re.I)
NOISE_SRC = re.compile(r"motley fool|zacks|investorplace|24/7 wall|tipranks|gurufocus|insider monkey|upstox|simply wall|"
                       r"benzinga|validea|marketbeat|stocktwits", re.I)
# Articles d'analyse / d'opinion, pas des nouvelles : « Tesla Stock: … », « the case for… », « is X a buy? »…
OPINION = (r"^[\w .&'’-]{2,40} stock:|\bstock(?:s)? (?:is|looks|could|may|might)\b|the case for|rewrites? the case|"
           r"bull case|bear case|\bis it time to\b|\bbuy the dip\b|\bundervalued\b|\bovervalued\b|"
           r"\bopinion\b|\banalysis:|\bcommentary\b|\bcolumn\b|\bexplainer\b|\bwhy (?:i|we)\b")

# Rachat réellement annoncé ou proposé (et pas un article qui parle d'une fusion hypothétique)
DEAL = (r"\b(?:to|will|agrees? to|agreed to|in talks to|offers? to|bids? to|plans? to) (?:acquire|buy|merge with|take over)\b|"
        r"\bacquires\b|\bbuys\b .*\bfor \$|takeover (?:bid|offer)|tender offer|merger (?:agreement|deal)|\bbuyout (?:deal|offer)|"
        r"\b(?:launches|files for|prices) (?:an |its )?ipo\b|rachète|va racheter|offre (?:de rachat|publique)|\bopa\b|"
        r"accord de fusion|introduction en bourse")

# Thème de l'info, pour dire en un coup d'œil pourquoi elle compte (le premier qui correspond l'emporte).
THEMES = [
    (r"\bfomc\b|federal reserve|\bthe fed\b|\bfed\b|powell|lagarde|\becb\b|\bbce\b|bank of japan|\bboj\b|bank of england|"
     r"rate (?:cut|hike|decision)|interest rates?|taux (?:directeurs?|d'intérêt)|banque centrale", "🏦 Banques centrales / taux"),
    (r"\bcpi\b|inflation|jobs report|nonfarm|payrolls|unemployment|\bgdp\b|recession|\bpce\b|chômage|\bpib\b|récession", "📊 Macro (inflation, emploi…)"),
    (r"tariffs?|trade war|export controls?|droits de douane|guerre commerciale", "🌐 Commerce / droits de douane"),
    (r"sanctions?|embargo", "🚫 Sanctions"),
    (r"ceasefire|invasion|missile|airstrikes?|military|troops|\bwar\b|\bcoup\b|guerre|cessez-le-feu|frappes?", "⚔️ Géopolitique"),
    (r"\bopec\b|oil|crude|natural gas|pétrole|\bgaz\b|brent", "🛢️ Pétrole / énergie"),
    (r"bank run|bank failure|bailout|liquidity crisis|\bdefaults?\b|bankrupt|chapter 11|insolven|faillite|défaut", "🏚️ Crise / faillite"),
    (r"shutdown|debt ceiling|credit rating|downgrade|plafond de la dette|note souveraine", "🏛️ Dette / notation"),
    (DEAL, "🤝 Fusion / rachat"),
    (r"earnings|guidance|profit warning|beats? estimates|misses? estimates|layoffs?|job cuts|résultats|chiffre d'affaires|"
     r"avertissement|licenciements", "🧾 Résultats / entreprise"),
    (r"investigation|antitrust|lawsuit|\bsues\b|subpoena|indict|fraud|\bprobe\b|enquête|amende|procès", "⚖️ Justice / enquête"),
    (r"crash|plunge|plummet|tumble|sell-?off|\brout\b|halt|plonge|chute|s'effondre|dégringole", "📉 Forte baisse"),
    (r"surge|soar|skyrocket|\brall(?:y|ies)\b|record high|all-time high|bondit|s'envole|flambe|record", "📈 Forte hausse"),
    (r"bitcoin|crypto|ether(?:eum)?\b|stablecoin", "₿ Crypto"),
]
LEVELS = ((9, "🔴", "majeure"), (6, "🟠", "importante"), (0, "🟡", "à noter"))


def theme(title):
    low = title.lower()
    return next((lab for pat, lab in THEMES if re.search(pat, low)), None)


def level(sc):
    return next(l for l in LEVELS if sc >= l[0])


PCT = re.compile(r"(\d+(?:[.,]\d+)?)\s?(?:%|percent)")


def conf(ctx_or_cfg):
    cfg = ctx_or_cfg.cfg if hasattr(ctx_or_cfg, "cfg") else ctx_or_cfg
    return {**DEFAULTS, **cfg.get("flash", {})}


# ------------------------------------------------------------------ collecte
def _parse_date(text):
    text = text.strip()
    try:
        return email.utils.parsedate_to_datetime(text).timestamp()
    except (TypeError, ValueError):
        pass
    try:
        return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def parse_feed(content, nom, bonus=0, now=None):
    """Titres d'un flux RSS ou Atom -> [{title, src, url, ts, bonus}]. Les flux avec DOCTYPE/ENTITY sont refusés."""
    text = content if isinstance(content, str) else content.decode("utf-8", "replace")
    if "<!DOCTYPE" in text[:2000].upper() and "<!ENTITY" in text.upper():
        return []
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except ET.ParseError:
        return []
    out = []
    for it in root.iter():
        if it.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        g = lambda name: next((c for c in it if c.tag.rsplit("}", 1)[-1] == name), None)
        title, link = g("title"), g("link")
        date = next((d for d in map(g, ("pubDate", "published", "updated", "date")) if d is not None), None)
        if title is None or not (title.text or "").strip():
            continue
        url = (link.text or link.get("href") or "").strip() if link is not None else ""
        ts = _parse_date(date.text) if date is not None and date.text else None
        text, src = re.sub(r"\s+", " ", title.text).strip(), nom
        orig = g("source")                     # Google News : « Titre - Reuters » + <source>Reuters</source>
        if orig is not None and (orig.text or "").strip():
            src = orig.text.strip()
            if text.endswith(" - " + src):
                text = text[: -len(src) - 3].strip()
        out.append({"title": text, "src": src, "url": url,
                    "ts": ts if ts else (now.timestamp() if now else time.time()), "bonus": bonus})
    return out


_validators = {}          # url -> (ETag, Last-Modified) : en boucle permanente, un flux inchangé répond 304 (vide, instantané)


def fetch_feed(feed, now, timeout=6):
    headers = dict(UA)
    etag, lm = _validators.get(feed["url"], (None, None))
    if etag:
        headers["If-None-Match"] = etag
    if lm:
        headers["If-Modified-Since"] = lm
    try:
        r = requests.get(feed["url"], headers=headers, timeout=timeout)
        if r.status_code == 304:
            return []
        r.raise_for_status()
        if r.headers.get("ETag") or r.headers.get("Last-Modified"):
            _validators[feed["url"]] = (r.headers.get("ETag"), r.headers.get("Last-Modified"))
        return parse_feed(r.content, feed["nom"], feed.get("bonus", 0), now)
    except (requests.RequestException, ValueError) as e:
        print(f"Flux {feed['nom']} indisponible ({type(e).__name__})")
        return []


def fetch_finnhub(key, now, cats=("general", "merger")):
    out = []
    for cat in cats:
        try:
            r = requests.get("https://finnhub.io/api/v1/news", params={"category": cat, "token": key}, timeout=6).json()
            out += [{"title": x["headline"], "src": x.get("source", "Finnhub"), "url": x.get("url", ""),
                     "ts": float(x.get("datetime", 0)), "bonus": 0} for x in r if isinstance(x, dict) and x.get("headline")]
        except (requests.RequestException, ValueError, TypeError):
            print(f"Finnhub {cat} indisponible")
    return out


def collect(ctx):
    """Tous les flux en parallèle (≈ 2-6 s au total : le plus lent fixe la durée ; un flux en panne n'empêche pas les autres)."""
    c = conf(ctx)
    feeds = (c.get("flux") or FEEDS) + c.get("flux_en_plus", [])
    jobs = [lambda f=f: fetch_feed(f, ctx.now) for f in feeds]
    jobs += [lambda ch=ch: social.fetch_telegram(ch, ctx.now, c["bonus_telegram"]) for ch in c.get("telegram") or []]
    if ctx.finnhub:
        jobs += [lambda k=k: fetch_finnhub(ctx.finnhub, ctx.now, (k,)) for k in ("general", "merger")]
    with ThreadPoolExecutor(max_workers=min(24, len(jobs))) as ex:
        return [it for part in ex.map(lambda j: j(), jobs) for it in part]


# ------------------------------------------------------------------ score
def score(title, bonus=0):
    """Importance d'un titre, indépendamment de tes valeurs (0 = anodin, 4 = à envoyer, 8+ = majeur)."""
    low = title.lower()
    pts = min(8, sum(p for pat, p in KEYWORDS if re.search(pat, low)))
    amount = 0
    for m in AMOUNT.finditer(title):
        num = m.group(1) or m.group(3)
        unit = (m.group(2) or m.group(4)).lower()
        try:
            n = float(num.replace(",", ""))
        except ValueError:
            continue
        bn = n * (1000 if unit in ("trillion", "tn") else 1 if unit in ("billion", "bn") else 0.001)
        amount = max(amount, 4 if bn >= 100 else 3 if bn >= 10 else 2 if bn >= 1 else 0)
    pct = max((float(m.group(1).replace(",", ".")) for m in PCT.finditer(title)), default=0)
    pts += amount + (3 if pct >= 10 else 2 if pct >= 5 else 0)
    pts += min(2, sum(1 for n in BIG_NAMES if re.search(rf"\b{re.escape(n)}\b", low)))
    if re.search(NOISE, low):
        pts -= 4
    if re.search(OPINION, low):
        pts -= 4
    if title.rstrip().endswith("?"):                  # « La Fed va-t-elle… ? » : un avant-papier, pas une nouvelle
        pts -= 2
    return pts + bonus


def touch_info(ctx, title, entries):
    """('held', nom) si le titre cite une de tes positions, ('watch', nom) s'il cite une valeur suivie, sinon (None, None)."""
    held, hit = ctx.state["positions"], (None, None)
    for w in entries:
        if N.mentions(title, w):
            if w["ticker"] in held:
                return "held", w["nom"]
            if hit[0] is None:
                hit = ("watch", w["nom"])
    return hit


def touches(ctx, title, entries):
    """'held' si le titre cite une de tes positions, 'watch' s'il cite une valeur suivie, sinon None."""
    return touch_info(ctx, title, entries)[0]


# ------------------------------------------------------------------ sélection
def pick(ctx, items, hours=None, thr=None, mark=True):
    """Titres importants, jamais renvoyés (même histoire sous un autre titre = doublon), les plus importants d'abord."""
    from .synthese import tracked
    c = conf(ctx)
    hours = c["heures"] if hours is None else hours
    thr = c["seuil"] if thr is None else thr
    lim = ctx.now.timestamp() - hours * 3600
    seen, sigs = ctx.state["news_seen"], ctx.state.setdefault("news_sigs", {})
    entries = tracked(ctx)
    out, batch = [], []
    for it in sorted(items, key=lambda x: -x["ts"]):
        if it["ts"] < lim:
            continue
        k = N.key(it["title"])
        if k in seen:
            continue
        touch, who = touch_info(ctx, it["title"], entries)
        sc = score(it["title"], it.get("bonus", 0)) + {"held": 3, "watch": 2}.get(touch, 0)
        if NOISE_SRC.search(it.get("src") or ""):
            sc -= 4                                   # sites d'opinion / listes d'actions : rarement une vraie nouvelle
        if sc < thr:
            continue
        w = N.words(it["title"])
        if any(N.similar(w, v["w"], 0.6) for v in sigs.values()) or any(N.similar(w, o, 0.6) for o in batch):
            if mark:
                seen[k] = ctx.now.timestamp()
            continue
        batch.append(w)
        out.append({**it, "score": sc, "touch": touch, "who": who, "kind": N.classify(it["title"]) or "info", "_k": k, "_w": w})
    out.sort(key=lambda x: (-x["score"], -x["ts"]))
    if mark:
        log = ctx.state.setdefault("flash_log", [])
        for it in out:
            seen[it["_k"]] = ctx.now.timestamp()
            sigs[it["_k"]] = {"t": ctx.now.timestamp(), "w": it["_w"], "tk": None}
            log.append({"title": it["title"], "src": it["src"], "url": it["url"], "ts": it["ts"], "score": it["score"],
                        "kind": it["kind"], "t": ctx.now.timestamp()})
        del log[:-80]
    return out


def age(it, now):
    """« il y a 40 min » si l'info n'est plus toute fraîche (au-delà de 20 min), sinon ''."""
    if not now or not it.get("ts"):
        return ""
    m = int((now.timestamp() - it["ts"]) // 60)
    if m < 20:
        return ""
    return f" · il y a {m} min" if m < 90 else f" · il y a {m // 60} h"


def src_name(src):
    """« WalterBloomberg (Telegram) » -> « Walter Bloomberg (via X) » ; les autres sources telles quelles."""
    m = re.match(r"(\w+) \(Telegram\)$", src or "")
    if m:
        return {"WalterBloomberg": "Walter Bloomberg", "financialjuice": "FinancialJuice"}.get(m.group(1), m.group(1)) + " (via X)"
    return src or ""


def lines(picks, cap, now=None):
    """Une info = trois lignes :
        🔴 Titre complet, en français
            → conséquence possible (impact.py)
            🏦 Banques centrales / taux · 💼 Nvidia · Reuters · 11h09 · lien
    Pastille = importance (🔴 majeure, 🟠 importante, 🟡 à noter), puis pourquoi ça compte (thème), si ça touche
    une de tes valeurs (💼 position, 👀 suivie), la source et l'heure de publication (Paris)."""
    from .impact import consequence
    from .render import clean_title, hhmm, meta, short
    shown = picks[:cap]
    translate.fr_many(clean_title(it["title"]) for it in shown)
    out = []
    for it in shown:
        dot = level(it.get("score", 0))[1]
        title = short(translate.fr(clean_title(it["title"])))
        who = it.get("who")
        tag = (f"💼 {who} (ta position)" if it.get("touch") == "held" else f"👀 {who}") if who else None
        th = theme(it["title"])
        out.append(f"{dot} {b(title)}")
        c = consequence(it["title"], th)
        if c:
            out.append(f"    → {esc(c)}")
        out.append(meta([th, tag, src_name(it.get("src")), hhmm(it.get("ts"))], it.get("url")))
    if len(picks) > cap:
        out.append(f"<i>+ {len(picks) - cap} autre(s) info(s) moins importante(s) dans /synthese</i>")
    return out


def block(ctx):
    """Texte « ⚡ Flash marché » des nouvelles grosses infos (les marque comme envoyées), ou None."""
    c = conf(ctx)
    if not c["actif"]:
        return None
    picks = pick(ctx, collect(ctx))
    return (b("⚡ Infos marché") + "\n" + "\n".join(lines(picks, c["max_par_message"], ctx.now))) if picks else None


def recent(ctx, hours):
    """Grosses infos déjà envoyées en flash depuis `hours` h, pour le récapitulatif des synthèses (sans rien consommer)."""
    lim = ctx.now.timestamp() - hours * 3600
    return [{**e, "touch": None} for e in ctx.state.get("flash_log", []) if e["t"] > lim]
