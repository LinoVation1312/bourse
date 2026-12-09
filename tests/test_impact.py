"""« Info → conséquence possible » (impact.py) et titres non coupés. Sans réseau."""
import sys
import pathlib
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from bourse import flash as F, impact as I, render as R


def c(title):
    return I.consequence(title, F.theme(title))


class TestImpact(unittest.TestCase):
    def test_banques_centrales(self):
        self.assertIn("taux élevés", c("FED'S POWELL: NOT IN A HURRY TO CUT RATES"))
        self.assertIn("baisse des taux", c("Fed cuts interest rates by 50 basis points"))
        self.assertIn("baisse des taux", c("La BCE abaisse ses taux directeurs"))

    def test_macro(self):
        self.assertIn("moins de baisses de taux", c("US CPI inflation hotter than expected"))
        self.assertIn("baisses de taux plus probables", c("Inflation cools to 2.4% in November"))
        self.assertIn("emploi en recul", c("Unemployment rate rises to 4.6%"))

    def test_autres_themes(self):
        self.assertIn("exportateurs", c("Mexico extends tariffs on steel from China"))
        self.assertIn("pétrole plus cher", c("Oil surges after OPEC output cut"))
        self.assertIn("détente", c("Ceasefire agreed between Israel and Hamas"))
        self.assertIn("baisse probable", c("Nike cuts guidance, misses estimates"))
        self.assertIn("cible", c("Amazon to acquire Decart for $7 billion"))
        self.assertIsNone(c("Apple unveils new iPhone colors"))

    def test_pas_de_fausse_conclusion(self):
        # vraie alerte du 9 déc. : analyse IBD sur une fusion hypothétique, opinion Simply Wall St, fait divers « sanctions »
        tesla = "Tesla Stock: Without SpaceX Merger, Tesla Faces 'Immense Future Cash Burn'"
        self.assertNotEqual(F.theme(tesla), "🤝 Fusion / rachat")
        self.assertIsNone(c(tesla))
        self.assertLess(F.score(tesla), 4)                                   # article d'analyse : écarté
        bloom = "Tariffs Rewrite The Case For Reshoring Bloom Energy Stock And Other US Manufacturers"
        self.assertIsNone(c(bloom))
        self.assertLess(F.score(bloom), 4)
        iran = "Sanctions-busting Iranian oil trader escapes death row, resumes business in London"
        self.assertEqual(F.theme(iran), "🚫 Sanctions")                     # plus confondu avec les droits de douane
        self.assertIsNone(c(iran))
        self.assertLess(F.score(iran), 4)
        self.assertIn("sanctions", c("US imposes new sanctions on Russian oil exporters"))
        self.assertGreaterEqual(F.score("US imposes new sanctions on Russian oil exporters"), 4)

    def test_actu_de_valeur(self):
        self.assertIn("pression possible sur l'action", I.for_stock("Nvidia shares under pressure", "neg"))
        self.assertIsNone(I.for_stock("Nvidia holds annual meeting", None))

    def test_titres_non_coupes(self):
        long = "Stock market today: Wall Street steadies ahead of a pivotal Wednesday for the Fed and Nvidia as traders weigh jobs data"
        self.assertEqual(R.short(long), long)
        items = {"NVDA": [{"title": "Nvidia opens probe into chip smuggling", "kind": "neg", "src": "Reuters", "url": "", "ts": 0}]}
        with mock.patch.dict("os.environ", {"BOURSE_NO_TRANSLATE": "1"}):
            out = R.news_lines(items, {"NVDA": "Nvidia"})
        self.assertTrue(out[1].strip().startswith("→"))


if __name__ == "__main__":
    unittest.main()
