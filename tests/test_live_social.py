"""Cours en direct (live.py), sources Telegram gratuites (social.py), /cours et contrôle rapide « cours ». Sans réseau."""
import sys
import pathlib
import unittest
import datetime as dt
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from bourse import commands, flash as F, jobs, live as L, social, state as ST
from bourse.config import load_config
from bourse.telegram import Telegram

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 9, 15, 0, tzinfo=UTC)          # mercredi, 10h New York, 16h Paris : tout est ouvert
CFG = load_config()

PAGE = """
<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message js-widget_message" data-post="WalterBloomberg/37326">
<div class="tgme_widget_message_text js-message_text" dir="auto">FED&#39;S POWELL: RATE CUT <b>POSSIBLE</b> IN DECEMBER<br/>(@WalterBloomberg)</div>
<a class="tgme_widget_message_date" href="https://t.me/WalterBloomberg/37326"><time datetime="2026-12-09T14:58:00+00:00" class="time">14:58</time></a>
</div></div>
<div class="tgme_widget_message_wrap"><div class="tgme_widget_message" data-post="WalterBloomberg/37327">
<div class="tgme_widget_message_photo_wrap"></div>
<a class="tgme_widget_message_date"><time datetime="2026-12-09T14:59:00+00:00" class="time">14:59</time></a>
</div></div>
"""


def ctx(positions=None):
    st = ST.load(pathlib.Path("/nonexistent/state.json"))
    st["positions"] = positions or {}
    return jobs.Ctx(cfg=CFG, state=st, stats={}, tg=Telegram("", "", dry=True), now=NOW)


class TestSocial(unittest.TestCase):
    def test_parse_telegram(self):
        items = social.parse_telegram(PAGE, "WalterBloomberg", bonus=1)
        self.assertEqual(len(items), 1)                     # le message sans texte (photo) est ignoré
        it = items[0]
        self.assertEqual(it["title"], "FED'S POWELL: RATE CUT POSSIBLE IN DECEMBER")
        self.assertEqual(it["url"], "https://t.me/WalterBloomberg/37326")
        self.assertEqual(it["ts"], dt.datetime(2026, 12, 9, 14, 58, tzinfo=UTC).timestamp())
        self.assertEqual(it["bonus"], 1)
        self.assertIn("Telegram", it["src"])

    def test_telegram_news_reaches_flash(self):
        c = ctx()
        items = social.parse_telegram(PAGE, "WalterBloomberg", bonus=1)
        picks = F.pick(c, items)
        self.assertEqual(len(picks), 1)                     # Powell + baisse de taux : au-dessus du seuil
        self.assertEqual(F.pick(c, items), [])              # jamais renvoyée

    def test_channels_configurable(self):
        c = ctx()
        c.cfg = {**CFG, "flash": {"telegram": []}}
        with mock.patch.object(F, "fetch_feed", lambda f, now: []), \
                mock.patch.object(F.social, "fetch_telegram", side_effect=AssertionError):
            self.assertEqual(F.collect(c), [])


class TestLisibilite(unittest.TestCase):
    def test_bruit_ecarte(self):
        self.assertLess(F.score("Will the Fed hike rates? Here's what investors should know"), 4)
        c = ctx()
        fool = {"title": "Amazon is one of the best stocks with 40% upside", "src": "The Motley Fool", "url": "", "ts": NOW.timestamp(), "bonus": 0}
        self.assertEqual(F.pick(c, [fool], mark=False), [])

    def test_format_trois_lignes(self):
        c = ctx({"NVDA": {"type": "long", "entry": 100.0, "date": "2026-12-01", "peak": 100.0, "qty": None, "setup": None}})
        it = {"title": "FED'S POWELL: NOT IN A HURRY TO CUT RATES, NVIDIA SLIPS|FJ", "src": "WalterBloomberg (Telegram)",
              "url": "https://t.me/WalterBloomberg/1", "ts": NOW.timestamp() - 120, "bonus": 1}
        with mock.patch.dict("os.environ", {"BOURSE_NO_TRANSLATE": "1"}):
            out = F.lines(F.pick(c, [it], mark=False), 5, NOW)
        self.assertTrue(out[0].startswith(("🔴", "🟠")))
        self.assertIn("Fed's powell", out[0])
        self.assertNotIn("|FJ", out[0])
        self.assertIn("→ taux élevés plus longtemps", out[1])          # info -> conséquence possible
        self.assertIn("Banques centrales", out[2])
        self.assertIn("💼 Nvidia (ta position)", out[2])
        self.assertIn("Walter Bloomberg (via X)", out[2])
        self.assertIn("15h58", out[2])                                  # heure de Paris


class TestLive(unittest.TestCase):
    def test_overlay_prefers_fresher_quote(self):
        st = {"price": 100.0, "prev": 98.0, "day": 100 / 98 - 1, "flash": 0.01, "age_min": 4}
        q = {"price": 101.0, "prev": 98.0, "day": 101 / 98 - 1, "ts": NOW.timestamp() - 5, "src": "Finnhub"}
        out = L.overlay(st, q, NOW)
        self.assertEqual(out["price"], 101.0)
        self.assertAlmostEqual(out["day"], 101 / 98 - 1)
        self.assertEqual(out["flash"], 0.01)
        old = {**q, "ts": NOW.timestamp() - 600}
        self.assertEqual(L.overlay(st, old, NOW)["price"], 100.0)

    def test_quotes_finnhub_for_us_yahoo_elsewhere(self):
        calls = []
        fh = lambda t, k: calls.append(("fh", t)) or {"price": 1.0, "prev": 1.0, "day": 0.0, "ts": 0, "src": "Finnhub"}
        yh = lambda t: calls.append(("yh", t)) or {"price": 2.0, "prev": 1.0, "day": 1.0, "ts": 0, "src": "Yahoo"}
        with mock.patch.object(L, "finnhub_quote", fh), mock.patch.object(L, "yahoo_quote", yh):
            q = L.quotes(["NVDA", "ENGI.PA"], finnhub="k")
        self.assertEqual(q["NVDA"]["src"], "Finnhub")
        self.assertEqual(q["ENGI.PA"]["src"], "Yahoo")
        with mock.patch.object(L, "finnhub_quote", side_effect=AssertionError), mock.patch.object(L, "yahoo_quote", yh):
            self.assertEqual(L.quotes(["NVDA"])["NVDA"]["src"], "Yahoo")      # sans clé : Yahoo

    def test_stream_message(self):
        s = L.Stream.__new__(L.Stream)
        s.last, s.lock = {}, __import__("threading").Lock()
        s._on({"id": "NVDA", "price": 110.0, "change": 10.0, "time": str(int(NOW.timestamp() * 1000))})
        q = s.last["NVDA"]
        self.assertAlmostEqual(q["day"], 0.10)
        self.assertEqual(q["prev"], 100.0)
        s._on({"id": "ENGI.PA", "price": 20.0, "change_percent": 5.0})
        self.assertAlmostEqual(s.last["ENGI.PA"]["prev"], 20 / 1.05)


class TestCoursJob(unittest.TestCase):
    def quotes(self, tickers, finnhub=None):
        return {t: {"price": 90.0, "prev": 100.0, "day": -0.10, "ts": NOW.timestamp() - 30, "src": "Yahoo"} for t in tickers}

    def test_stop_and_big_move_once(self):
        pos = {"NVDA": {"type": "swing", "entry": 100.0, "stop": 95.0, "target": 110.0, "date": "2026-12-08",
                        "qty": None, "setup": None, "max_days": 5, "sma5_exit": False, "peak": 100.0}}
        c = ctx(pos)
        with mock.patch.object(L, "quotes", self.quotes):
            jobs.cours(c)
            self.assertEqual(len(c.tg.sent), 1)
            msg = c.tg.sent[0]
            self.assertIn("Nvidia", msg)
            self.assertIn("Alertes", msg)
            self.assertIn("touché ton stop", msg)
            jobs.cours(c)
            self.assertEqual(len(c.tg.sent), 1)                 # pas de doublon

    def test_cours_command(self):
        c = ctx()
        with mock.patch.object(L, "quotes", self.quotes):
            commands.handle(c, "/cours nvidia engie")
        msg = c.tg.sent[0]
        self.assertIn("Cours en direct", msg)
        self.assertIn("Nvidia", msg)
        self.assertIn("Engie", msg)
        self.assertIn("−10 %", msg)


if __name__ == "__main__":
    unittest.main()
