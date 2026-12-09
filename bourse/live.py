"""Cours en direct.

Trois sources, de la plus rapide à la plus simple :
  1. Flux temps réel Yahoo (WebSocket, gratuit, sans clé) : seulement en boucle permanente (`python run.py daemon`).
     Chaque transaction met à jour le cours en mémoire, en général en moins d'une seconde.
  2. Finnhub /quote (si FINNHUB_KEY, clé gratuite) : temps réel pour les actions US.
  3. Yahoo (yfinance, sans clé) : dernier cours connu, pour toutes les places (Paris, Varsovie, Hong Kong…).
Les cours européens de Yahoo peuvent avoir jusqu'à 15 min de retard selon la place : l'âge du cours est indiqué.

Réglages (config.json) : "cours": {"actif": true, "intervalle_s": 60, "flux_temps_reel": true}
  intervalle_s     : en boucle permanente, fréquence du contrôle rapide des cours (stops, gros mouvements)
  flux_temps_reel  : abonnement WebSocket Yahoo en boucle permanente
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from . import markets

DEFAULTS = {"actif": True, "intervalle_s": 60, "flux_temps_reel": True}
STREAM = None          # flux temps réel (boucle permanente seulement), voir Stream


def conf(cfg):
    return {**DEFAULTS, **(cfg or {}).get("cours", {})}


def _quote(price, prev, ts, src):
    if not price or not prev:
        return None
    return {"price": float(price), "prev": float(prev), "day": float(price) / float(prev) - 1, "ts": float(ts), "src": src}


# ------------------------------------------------------------------ sources ponctuelles
def finnhub_quote(ticker, key, timeout=5):
    """Cours temps réel Finnhub (actions US seulement avec la clé gratuite)."""
    try:
        r = requests.get("https://finnhub.io/api/v1/quote", params={"symbol": ticker, "token": key}, timeout=timeout).json()
        return _quote(r.get("c"), r.get("pc"), r.get("t") or time.time(), "Finnhub")
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        return None


def yahoo_quote(ticker):
    """Dernier cours Yahoo (toutes places). L'heure exacte de la transaction n'est pas fournie : on prend maintenant."""
    try:
        import yfinance as yf
        fi = yf.Ticker(ticker).fast_info
        return _quote(fi["last_price"], fi["previous_close"], time.time(), "Yahoo")
    except Exception:
        return None


def finnhub_ok(ticker):
    return markets.market(ticker) == "US" and not ticker.startswith("^")


def quotes(tickers, finnhub=None, max_age_s=120):
    """{ticker: {price, prev, day, ts, src}} : flux temps réel s'il est frais, sinon Finnhub (US), sinon Yahoo.
    Les valeurs introuvables sont absentes."""
    tickers = list(dict.fromkeys(tickers))
    out = {}
    if STREAM is not None:
        STREAM.ensure(tickers)
        for t in tickers:
            q = STREAM.get(t, max_age_s)
            if q:
                out[t] = q
    todo = [t for t in tickers if t not in out]

    def one(t):
        q = finnhub_quote(t, finnhub) if finnhub and finnhub_ok(t) else None
        return t, q or yahoo_quote(t)

    if todo:
        with ThreadPoolExecutor(max_workers=min(12, len(todo))) as ex:
            out.update({t: q for t, q in ex.map(one, todo) if q})
    return out


def overlay(st, q, now):
    """Remplace le cours des barres de 5 min par un cours en direct plus récent (la variation sur 1 h est gardée)."""
    if not q:
        return st
    age = (now.timestamp() - q["ts"]) / 60
    if st is None:
        return {"price": q["price"], "prev": q["prev"], "day": q["day"], "flash": None, "age_min": age, "src": q["src"]}
    if age > st["age_min"]:
        return st
    prev = st.get("prev") or q["prev"]
    return {**st, "price": q["price"], "day": q["price"] / prev - 1, "age_min": age, "src": q["src"]}


# ------------------------------------------------------------------ flux temps réel (boucle permanente)
class Stream:
    """Abonnement WebSocket Yahoo dans un fil d'exécution de fond, avec reconnexion automatique.
    Garde en mémoire le dernier cours de chaque valeur abonnée."""

    def __init__(self, url=None):
        self.url, self.ws, self.subs = url, None, set()
        self.last, self.lock = {}, threading.Lock()
        self.thread = threading.Thread(target=self._run, name="cours-temps-reel", daemon=True)
        self.thread.start()

    def _on(self, msg):
        if not isinstance(msg, dict) or not msg.get("id") or msg.get("price") is None:
            return
        price = float(msg["price"])
        chg, chp = msg.get("change"), msg.get("change_percent")
        prev = price - float(chg) if chg is not None else (price / (1 + float(chp) / 100) if chp is not None else None)
        ts = float(msg.get("time") or 0) / 1000 or time.time()
        q = _quote(price, prev, ts, "Yahoo temps réel")
        if q:
            with self.lock:
                self.last[msg["id"]] = q

    def _run(self):
        import yfinance as yf
        while True:
            try:
                self.ws = yf.WebSocket(verbose=False) if not self.url else yf.WebSocket(self.url, verbose=False)
                if self.subs:
                    self.ws.subscribe(sorted(self.subs))
                self.ws.listen(self._on)
            except Exception as e:
                print(f"Flux temps réel interrompu ({type(e).__name__}), reconnexion dans 15 s")
            self.ws = None
            time.sleep(15)

    def ensure(self, tickers):
        new = set(tickers) - self.subs
        if not new:
            return
        self.subs |= new
        if self.ws is not None:
            try:
                self.ws.subscribe(sorted(new))
            except Exception:
                pass                                   # pris en compte à la reconnexion

    def get(self, ticker, max_age_s=120):
        with self.lock:
            q = self.last.get(ticker)
        return q if q and time.time() - q["ts"] <= max_age_s else None


def start_stream(cfg):
    """Démarre le flux temps réel (une seule fois). Utilisé par la boucle permanente."""
    global STREAM
    if STREAM is None and conf(cfg)["actif"] and conf(cfg)["flux_temps_reel"]:
        try:
            STREAM = Stream()
        except Exception as e:
            print(f"Flux temps réel indisponible ({type(e).__name__})")
    return STREAM
