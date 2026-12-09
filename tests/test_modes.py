"""Récap des modes et nouvelles sources de flash (données synthétiques, aucun accès réseau)."""
import sys
import pathlib
import unittest
import datetime as dt
from unittest import mock

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from bourse import commands, flash as F, jobs, modes as M, state as ST, translate
from bourse.config import load_config
from bourse.schedule import decide
from bourse.telegram import Telegram

UTC = dt.timezone.utc
CFG = load_config()
NOW = dt.datetime(2026, 12, 7, 7, 35, tzinfo=UTC)          # lundi 8h35 Paris


def series(daily_ret, n=130, vol_boost=1.0, seed=0, noise=0.01):
    rng = np.random.default_rng(seed)
    r = rng.normal(daily_ret, noise, n)
    c = 50 * np.exp(np.cumsum(r))
    v = np.full(n, 1e6)
    v[-5:] *= vol_boost
    idx = pd.bdate_range(end="2026-12-04", periods=n)
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": v}, index=idx)


def raw_market():
    """Quantique en feu (+1 %/jour, volumes ×3), crypto qui refroidit, banques en baisse, le reste à plat."""
    raw = {}
    for th in M.THEMES:
        for i, t in enumerate(th["valeurs"]):
            if th["nom"] == "Quantique":
                raw[t] = series(0.012 + 0.002 * i, vol_boost=3, seed=i)
            elif th["nom"] == "Crypto":
                df = series(0.006, seed=i)
                df.iloc[-5:, df.columns.get_loc("Close")] *= np.linspace(0.97, 0.88, 5)
                raw[t] = df
            elif th["nom"] == "Banques":
                raw[t] = series(-0.004, seed=i)
            else:
                raw[t] = series(0.0, seed=i, noise=0.002)
    return raw


class FakeTG(Telegram):
    def __init__(self):
        super().__init__("t", "1", dry=True)

    def send(self, text):
        self.sent.append(text)


def ctx(state=None):
    return jobs.Ctx(cfg=CFG, state=state or ST.load(pathlib.Path("/nonexistent")), stats={}, tg=FakeTG(), now=NOW)


def news(th, leaders):
    ts = NOW.timestamp() - 86400
    if th["nom"] != "Quantique":
        return []
    return [
        {"title": "D-Wave wins $10 million government contract for quantum annealing", "src": "Reuters", "url": "https://r.test/1", "ts": ts},
        {"title": "Rigetti shares soar as analyst raises price target to $30", "src": "Bloomberg", "url": "https://r.test/2", "ts": ts},
        {"title": "Rigetti stock soars as analyst raises price target to $30", "src": "Yahoo", "url": "", "ts": ts},   # doublon
        {"title": "IonQ unveils breakthrough 100-qubit system", "src": "CNBC", "url": "", "ts": ts},
        {"title": "Quantum stocks: 5 stocks to buy now", "src": "Motley", "url": "", "ts": ts},
        {"title": "Apple launches new iPhone", "src": "X", "url": "", "ts": ts},                                  # hors sujet
        {"title": "D-Wave old news contract", "src": "X", "url": "", "ts": ts - 30 * 86400},                     # trop vieux
    ]


@mock.patch.dict("os.environ", {"BOURSE_NO_TRANSLATE": "1"})
class TestModes(unittest.TestCase):
    def test_hot_theme_detected_with_leaders_and_reasons(self):
        c = ctx()
        text = M.compose(c, raw=raw_market(), news_fn=news, radar_fn=lambda: [])
        first = text.split("\n\n")[1]
        self.assertIn("Quantique", first)
        self.assertIn("🔥 en feu", first)
        self.assertIn("🆕", first)                                      # premier récap : nouveau
        self.assertIn("Leaders : Arqit (ARQQ)", first)                  # le plus fort sur 1 mois d'abord
        self.assertIn("contrats / commandes", first)
        self.assertIn("soutien public", first)
        self.assertIn("analystes optimistes", first)
        self.assertNotIn("Apple", first)
        self.assertNotIn("old news", first)
        self.assertNotIn("stocks to buy", first)
        self.assertEqual(first.count("price target"), 1)                # même histoire, deux sources = une ligne
        self.assertIn("volume ×3", first)
        self.assertIn("Refroidissent", text)
        self.assertIn("Crypto", text.split("Refroidissent")[1])
        self.assertIn("À la traîne", text)
        self.assertIn("Banques", text.split("À la traîne")[1])
        self.assertEqual(c.state["modes"]["top"][0], "Quantique")
        # deuxième récap : plus « nouveau »
        text2 = M.compose(c, raw=raw_market(), news_fn=news, radar_fn=lambda: [])
        self.assertNotIn("🆕", text2.split("\n\n")[1])

    def test_no_trend_and_missing_data(self):
        flat = {t: series(0.0, noise=0.002, seed=1) for th in M.THEMES for t in th["valeurs"]}
        text = M.compose(ctx(), raw=flat, news_fn=news, radar_fn=lambda: [])
        self.assertIn("Aucun thème franchement haussier", text)
        self.assertIsNone(M.compose(ctx(), raw={}, news_fn=news, radar_fn=lambda: []))

    def test_news_failure_does_not_block_and_radar_shown(self):
        def boom(th, lead):
            raise RuntimeError("réseau")
        rd = [{"ticker": "XYZ", "nom": "Xyz Corp", "day": 0.21}]
        text = M.compose(ctx(), raw=raw_market(), news_fn=boom, radar_fn=lambda: rd)
        self.assertIn("Quantique", text)
        self.assertIn("Radar", text)
        self.assertIn("Xyz Corp (XYZ) +21 %", text)

    def test_drivers(self):
        d = dict(M.drivers(["Pentagon awards drone contract", "Analyst upgrade on Kratos", "Company prices $200M offering"]))
        self.assertEqual(d["contrats / commandes"], 1)
        self.assertEqual(d["soutien public (État, armée, subventions)"], 1)
        self.assertEqual(d["analystes optimistes"], 1)
        self.assertEqual(d["levée de fonds (dilution possible)"], 1)

    def test_job_marks_slot_and_command_does_not(self):
        c = ctx()
        with mock.patch.object(M, "fetch_prices", lambda th, now: raw_market()), \
             mock.patch.object(M, "fetch_news", lambda th, lead, now, fh=None: []), \
             mock.patch.object(M, "radar", lambda now, known: []):
            jobs.modes(c)
            self.assertEqual(c.state["slots"]["modes"], "2026-12-07")
            self.assertIn("Les modes du moment", c.tg.sent[-1])
            c2 = ctx()
            commands.handle(c2, "/modes")
            self.assertIn("Les modes du moment", c2.tg.sent[-1])
            self.assertNotIn("modes", c2.state["slots"])
            self.assertEqual(c2.state["modes"], {})


class TestModesSchedule(unittest.TestCase):
    def utc(self, *a):
        return dt.datetime(*a, tzinfo=UTC)

    def test_monday_wednesday_friday_once(self):
        self.assertEqual(decide(self.utc(2026, 12, 7, 7, 35), {}), "modes")                     # lundi 8h35
        self.assertEqual(decide(self.utc(2026, 12, 7, 7, 35), {"modes": "2026-12-07"}), "flash")
        self.assertEqual(decide(self.utc(2026, 12, 8, 7, 35), {}), "flash")                     # mardi
        self.assertEqual(decide(self.utc(2026, 12, 9, 9, 0), {}), "modes")                      # mercredi 10h
        self.assertEqual(decide(self.utc(2026, 12, 11, 7, 0), {}), "flash")                     # vendredi 8h : trop tôt
        self.assertEqual(decide(self.utc(2026, 12, 7, 7, 35), {}, cfg={"modes": {"actif": False}}), "flash")
        self.assertEqual(decide(self.utc(2026, 12, 8, 7, 35), {}, cfg={"modes": {"jours": ["mardi"]}}), "modes")


class TestNewFeeds(unittest.TestCase):
    def test_google_news_source_is_extracted(self):
        rss = ('<?xml version="1.0"?><rss><channel><item><title>Fed cuts rates by 50 bps - Reuters</title>'
               '<link>https://news.google.com/x</link><pubDate>Mon, 07 Dec 2026 07:30:00 GMT</pubDate>'
               '<source url="https://www.reuters.com">Reuters</source></item></channel></rss>').encode()
        it = F.parse_feed(rss, "Google News", 0, NOW)[0]
        self.assertEqual((it["title"], it["src"]), ("Fed cuts rates by 50 bps", "Reuters"))

    def test_conditional_requests_and_age_label(self):
        class R:
            def __init__(self, code, headers=None, content=b""):
                self.status_code, self.headers, self.content = code, headers or {}, content

            def raise_for_status(self):
                pass
        body = b'<rss><channel><item><title>Oil plunges</title></item></channel></rss>'
        calls = []

        def get(url, headers, timeout):
            calls.append(headers)
            return R(200, {"ETag": '"v1"'}, body) if len(calls) == 1 else R(304)
        feed = {"nom": "T", "url": "https://t.test/rss"}
        with mock.patch("requests.get", get):
            self.assertEqual(len(F.fetch_feed(feed, NOW)), 1)
            self.assertEqual(F.fetch_feed(feed, NOW), [])
        self.assertEqual(calls[1].get("If-None-Match"), '"v1"')
        self.assertEqual(F.age({"ts": NOW.timestamp() - 45 * 60}, NOW), " · il y a 45 min")
        self.assertEqual(F.age({"ts": NOW.timestamp() - 5 * 60}, NOW), "")

    def test_more_sources_in_parallel(self):
        self.assertGreaterEqual(len(F.FEEDS), 15)
        self.assertTrue(any("news.google.com" in f["url"] for f in F.FEEDS))
        c = ctx()
        with mock.patch.object(F, "fetch_feed", lambda f, now: [{"title": f["nom"], "src": f["nom"], "url": "", "ts": 0, "bonus": 0}]), \
                mock.patch.object(F.social, "fetch_telegram", lambda ch, now, bonus=0: [{"title": ch, "src": ch, "url": "", "ts": 0, "bonus": bonus}]):
            self.assertEqual(len(F.collect(c)), len(F.FEEDS) + len(F.social.CHANNELS))


if __name__ == "__main__":
    unittest.main()
