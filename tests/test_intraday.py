"""Tests du bot intraday (données synthétiques, aucun accès réseau)."""
import datetime as dt
import pathlib
import unittest

import numpy as np
import pandas as pd

from bourse.intraday import backtest, copie, metriques, moteur as M, paper, regime, reglages, strategies as ST, synthetique, tableau
from bourse.intraday.donnees import seance

REG = reglages.charger({})


def jour_fixe(prix):
    """Une séance de 5 min construite à la main : [(open, high, low, close)]."""
    idx = [pd.Timestamp("2025-03-03 09:30", tz="America/New_York") + pd.Timedelta(minutes=5 * k) for k in range(78)]
    rows = [prix[k] if k < len(prix) else prix[-1] for k in range(78)]
    return seance(pd.DataFrame([(o, h, l, c, 1e5) for o, h, l, c in rows], columns=["Open", "High", "Low", "Close", "Volume"],
                               index=pd.DatetimeIndex(idx)))


class Toujours(ST.Strategie):
    """Achète à la première barre, stop fixe."""
    cle = "test"

    def __init__(self, reg, mb, stop):
        super().__init__(reg, mb)
        self.stop = stop

    def decision(self, i, bj, pos, info):
        if i == 0 and pos is None:
            return ST.Ordre(1, self.stop)
        return None


class TestRegime(unittest.TestCase):
    def test_reconnait_les_journees_synthetiques(self):
        df, types = synthetique.barres(160, graine=3, avec_types=True)
        lab, _ = regime.etiquettes_jours(regime.preparer(df, REG), REG)
        connus = [(types[j], l) for j, l in lab.items() if l != "inconnu"]
        self.assertGreater(len(connus), 100)
        self.assertGreater(np.mean([a == b for a, b in connus]), 0.7)

    def test_pas_de_regime_sans_historique(self):
        df = synthetique.barres(5)
        lab, _ = regime.etiquettes_jours(regime.preparer(df, REG), REG)
        self.assertEqual(set(lab.values()), {"inconnu"})


class TestMoteur(unittest.TestCase):
    def _jouer(self, prix, stop, reg=REG):
        bj = regime.preparer(jour_fixe(prix), reg)
        cpt = M.Compte(10000.0)
        M.Moteur(reg, 5).jour(cpt, Toujours(reg, 5, stop), bj, pd.Series({"atr_d": 5.0, "rv_med": 0.001}), {"regime": "x"})
        return cpt

    def test_taille_respecte_le_risque(self):
        cpt = self._jouer([(100, 100.2, 99.8, 100)] * 78, 99.0)
        t = cpt.trades[0]
        self.assertLessEqual((t["prix_entree"] - 99.0) * t["qte"], 10000 * REG["risque"]["risque_par_trade"] + 1e-6)

    def test_ouverture_sous_le_stop_execute_a_l_ouverture(self):
        prix = [(100, 100.2, 99.8, 100), (100, 100.1, 99.9, 100), (97, 97.5, 96.5, 97)] + [(97, 97.2, 96.8, 97)] * 75
        t = self._jouer(prix, 99.0).trades[0]
        self.assertEqual(t["motif_sortie"], "stop")
        self.assertAlmostEqual(t["prix_sortie"], 97 * (1 - REG["risque"]["glissement_bps"] / 1e4), places=3)

    def test_cloture_avant_la_fin_de_seance(self):
        cpt = self._jouer([(100, 100.2, 99.8, 100)] * 78, 90.0)
        t = cpt.trades[0]
        self.assertEqual(t["motif_sortie"], "fin de séance")
        self.assertLessEqual(pd.Timestamp(t["sortie"]).time(), dt.time(15, 55))

    def test_perte_max_du_jour(self):
        reg = reglages.fusion(REG, {"risque": {"risque_par_trade": 0.5, "levier_max": 1.0, "perte_max_jour": 0.01}})
        prix = [(100, 100.1, 99.9, 100), (100, 100.1, 99.9, 100), (100, 100, 98.5, 98.6)] + [(98.6, 98.7, 98.5, 98.6)] * 75
        t = self._jouer(prix, 50.0, reg).trades[0]
        self.assertEqual(t["motif_sortie"], "perte max du jour")

    def test_backtest_complet(self):
        r = backtest.simuler_symbole(synthetique.barres(60), REG)
        self.assertEqual(set(r["strategies"]), {"orb", "ema", "retour_moyenne", "adaptative", "buy_hold", "orb_15", "orb_60",
                                                "ema_20_50", "rm_large", "adapt_achat"})
        self.assertEqual(r["strategies"]["orb_15"]["base"], "orb")
        self.assertNotEqual(r["strategies"]["orb_15"]["metriques"]["rendement"], r["strategies"]["orb"]["metriques"]["rendement"])
        self.assertTrue(all(t["sens"] > 0 for t in r["strategies"]["adapt_achat"]["trades"]))
        for cle, s in r["strategies"].items():
            self.assertEqual(len(s["courbe"]), 60, cle)
            for t in s["trades"]:
                if cle != "buy_hold":
                    self.assertLessEqual(pd.Timestamp(t["sortie"]).time(), dt.time(15, 55))


class TestAdaptative(unittest.TestCase):
    def test_attend_trois_barres_en_60_min(self):
        df = synthetique.barres(40, minutes=60, graine=2)
        d = regime.preparer(df, REG)
        _, jours = regime.etiquettes_jours(d, REG)
        j = sorted(set(d.jour))[-1]
        bj = d[d.jour == j]
        a = ST.Adaptative(REG, 60)
        a.debut_jour(j, jours.loc[j])
        for i in range(2):
            self.assertIsNone(a.decision(i, bj, None, jours.loc[j]))
        self.assertIsNone(a.regime_jour)
        a.decision(2, bj, None, jours.loc[j])
        self.assertIsNotNone(a.regime_jour)


class TestPetitCapital(unittest.TestCase):
    def test_fractions_d_action_avec_1000(self):
        reg = reglages.fusion(REG, {"capital": 1000})
        r = backtest.simuler_symbole(synthetique.barres(40), reg)
        t = r["strategies"]["orb"]["trades"]
        self.assertTrue(t)
        self.assertTrue(any(x["qte"] != int(x["qte"]) for x in t))
        self.assertTrue(all(x["qte"] * x["prix_entree"] <= 1000 * 1.01 for x in t))


def journalier(annees=4, graine=1):
    idx = pd.bdate_range("2021-01-01", periods=252 * annees)
    rng = np.random.default_rng(graine)
    c = 100 * np.cumprod(1 + rng.normal(0.0005, 0.011, len(idx)))
    o = c * (1 + rng.normal(0, 0.003, len(idx)))
    return pd.DataFrame({"Open": o, "High": np.maximum(o, c) * 1.006, "Low": np.minimum(o, c) * 0.994, "Close": c,
                         "Volume": rng.integers(1e6, 3e6, len(idx)).astype(float)}, index=idx)


class TestHebdo(unittest.TestCase):
    def test_strategies_semaine(self):
        from bourse.intraday import hebdo
        df = journalier()
        r = hebdo.blocs(df, REG, {}, df.index[300].date())
        self.assertEqual(set(r), {v["cle"] for v in hebdo.liste(REG)})
        for cle, v in r.items():
            self.assertEqual(v["courbe"][0][0], str(df.index[300].date()))
            for t in v["trades"]:
                self.assertGreaterEqual(t["sortie"], t["entree"])
                plus_haut = max(10000, max(e for _, e in v["courbe"]))
                self.assertLessEqual(t["qte"] * t["prix_entree"], plus_haut * (2.01 if "levier" in cle else 1.01))
        elan = r["sem_elan"]["trades"]
        self.assertTrue(elan)
        self.assertTrue(all(pd.Timestamp(t["entree"]).weekday() == 0 or t["motif_sortie"] != "fin de semaine" for t in elan[:20]))
        self.assertTrue(all(pd.Timestamp(t["sortie"]).weekday() == 4 for t in elan if t["motif_sortie"] == "fin de semaine"))

    def test_levier_2_avec_interets(self):
        from bourse.intraday import hebdo
        df = journalier()
        d0 = df.index[300].date()
        avec = hebdo.simuler(df, REG, d0, cles=["sem_elan_levier2"])["sem_elan_levier2"]
        sans_reg = reglages.fusion(REG, {})
        sans_reg["hebdo"]["variantes"] = [dict(v, interet_annuel=0.0) for v in REG["hebdo"]["variantes"]]
        sans = hebdo.simuler(df, sans_reg, d0, cles=["sem_elan_levier2"])["sem_elan_levier2"]
        t = avec["trades"][0]
        self.assertAlmostEqual(t["qte"] * t["prix_entree"], 2 * 10000, delta=50)      # position de 2 x le capital
        self.assertLess(avec["courbe"][-1][1], sans["courbe"][-1][1])                   # les intérêts coûtent
        self.assertEqual(len(avec["trades"]), len(sans["trades"]))

    def test_pas_de_regard_vers_le_futur(self):
        from bourse.intraday import hebdo
        df = journalier()
        d0, d1 = df.index[300].date(), df.index[700].date()
        court = hebdo.simuler(df[df.index.date <= d1], REG, d0)
        long_ = hebdo.simuler(df, REG, d0)
        for cle in court:
            n = len(court[cle]["courbe"]) - 6                       # les derniers jours peuvent différer (sorties en attente)
            self.assertEqual(court[cle]["courbe"][:n], long_[cle]["courbe"][:n], cle)

    def test_paper_semaine(self):
        df = journalier()
        j = {"debut": str(df.index[700].date()), "symboles": {"SPY": {"jours": [], "regimes": {}, "strategies": {}, "buy_hold": None}}}
        paper.avancer_hebdo(j, {"SPY": df}, REG, df.index[730].date())
        h = j["symboles"]["SPY"]["hebdo"]
        self.assertEqual(h["sem_elan"]["courbe"][-1][0], str(df.index[729].date()))
        self.assertIn("sem_repli", paper.resume(j, REG)["symboles"]["SPY"]["strategies"])

    def test_backtest_demo_avec_semaine(self):
        from bourse.intraday import cli
        res = backtest.lancer(REG, {"SPY": synthetique.barres(60)}, "test")
        cli.ajouter_hebdo(res, {"SPY": synthetique.barres(60)}, REG, demo=True)
        self.assertIn("sem_elan", res["symboles"]["SPY"]["strategies"])


class TestMetriques(unittest.TestCase):
    def test_drawdown_et_rendement(self):
        m = metriques.calculer([("2025-01-02", 11000), ("2025-01-03", 9900), ("2025-01-06", 12000)],
                               [{"pnl": 10}, {"pnl": -5}], 10000)
        self.assertAlmostEqual(m["rendement"], 0.2)
        self.assertAlmostEqual(m["drawdown_max"], -0.1)
        self.assertEqual(m["taux_reussite"], 0.5)


def prix_factices(ts, period):
    idx = pd.bdate_range("2024-01-01", "2025-12-31")
    out = {}
    for i, t in enumerate(ts):
        c = 100 * np.cumprod(1 + np.random.default_rng(i).normal(0.001, 0.01, len(idx)))
        out[t] = pd.DataFrame({"Open": c, "Close": c}, index=idx)
    return out


class TestCopie(unittest.TestCase):
    XML = """<informationTable xmlns="http://www.sec.gov/edgar/document/thirteenf/informationtable">
      <infoTable><nameOfIssuer>APPLE INC</nameOfIssuer><cusip>037833100</cusip><value>1000</value></infoTable>
      <infoTable><nameOfIssuer>APPLE INC</nameOfIssuer><cusip>037833100</cusip><value>500</value><putCall>Call</putCall></infoTable>
      <infoTable><nameOfIssuer>COCA COLA</nameOfIssuer><cusip>191216100</cusip><value>300</value></infoTable></informationTable>"""

    def test_lecture_13f_sans_options(self):
        self.assertEqual(copie.lire_infotable(self.XML), [("037833100", "APPLE INC", 1000.0), ("191216100", "COCA COLA", 300.0)])

    def test_transactions_des_elus(self):
        rows = [{"representative": "Jane Doe", "ticker": "AAA", "type": "Purchase", "transaction_date": "03/01/2024",
                 "disclosure_date": "04/10/2024"},
                {"representative": "John Roe", "ticker": "BBB", "type": "Purchase", "transaction_date": "2024-03-01",
                 "disclosure_date": "2024-03-05"},
                {"representative": "Jane Doe", "ticker": "--", "type": "Purchase", "transaction_date": "2024-03-01",
                 "disclosure_date": "2024-03-05"}]
        ev = copie.lignes_transactions(rows, "Élus", "Tous", ["jane"])
        self.assertEqual([(e["groupe"], e["ticker"], e["date_publication"]) for e in ev], [("Jane Doe", "AAA", "2024-04-10")])

    def test_le_retard_decale_l_achat(self):
        ev = [{"groupe": "F", "source": "SEC 13F", "type": "portefeuille", "date_operation": "2024-03-31",
               "date_publication": "2024-05-15", "poids": {"AAA": 1.0}}]
        r = copie.simuler_groupes(ev, REG, {}, dt.date(2024, 1, 2), prix_factices)["groupes"]["F"]
        self.assertEqual(r["delai_moyen_jours"], 45.0)
        self.assertEqual(r["avec_retard"]["trades"], [])                     # toujours détenu
        pos = r["sans_retard"]["courbe"]
        self.assertNotEqual(dict(pos)["2024-04-02"], 10000)                  # déjà investi avant la publication
        self.assertEqual(dict(r["avec_retard"]["courbe"])["2024-04-02"], 10000)
        self.assertGreater(r["cout_du_retard"], 0)                           # marché haussier : attendre coûte


class TestPaper(unittest.TestCase):
    def test_avance_une_seule_fois_par_seance(self):
        df = synthetique.barres(40)
        jours = sorted(set(df.jour))
        j = paper.charger_journal(pathlib.Path("/inexistant"))
        paper.avancer(j, {"SPY": df[df.jour <= jours[30]]}, REG)
        self.assertEqual(j["symboles"]["SPY"]["jours"], [str(jours[30])])
        paper.avancer(j, {"SPY": df}, REG, aujourdhui=jours[-1])
        self.assertEqual(len(j["symboles"]["SPY"]["jours"]), 9)
        self.assertEqual(paper.avancer(j, {"SPY": df}, REG, aujourdhui=jours[-1]), {})
        r = paper.resume(j, REG)
        self.assertEqual(len(r["symboles"]["SPY"]["strategies"]["orb"]["courbe"]), 9)

    def test_date_de_depart_et_bilan(self):
        from bourse.intraday import cli
        df = synthetique.barres(40)
        jours = sorted(set(df.jour))
        reg = reglages.fusion(REG, {"capital": 1000, "paper": {"debut": str(jours[25]), "bilan_apres_seances": 10}})
        j = paper.charger_journal(pathlib.Path("/inexistant"))
        paper.avancer(j, {"SPY": df}, reg, aujourdhui=jours[-1] + dt.timedelta(days=1))
        self.assertEqual(j["symboles"]["SPY"]["jours"][0], str(jours[25]))
        self.assertEqual(len(j["symboles"]["SPY"]["jours"]), 15)
        txt = cli.bilan_si_du(j, reg)
        self.assertIn("Bilan", txt)
        self.assertIsNone(cli.bilan_si_du(j, reg))                         # envoyé une seule fois


class TestTableau(unittest.TestCase):
    def test_html_autonome(self):
        r = backtest.lancer(REG, {"SPY": synthetique.barres(30)}, "test")
        h = tableau.html(r, None)
        self.assertNotIn("/*DONNEES*/", h)
        self.assertNotIn("http://", h.replace("http://www.w3.org", ""))
        self.assertIn("Cassure du range", tableau.telegram(r, "Backtest"))


if __name__ == "__main__":
    unittest.main()
