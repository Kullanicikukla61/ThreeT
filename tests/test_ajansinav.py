"""AjanSınav'ın kendi testleri (çevrimdışı modda): python -m unittest discover -s tests"""
import os
import sys
import unittest
from pathlib import Path

os.environ["CEVRIMDISI"] = "1"
os.environ["GORSEL_GECIKME"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from motor import hat, hakem  # noqa: E402


class HatTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.h = hat.Hat()
        cls.h.sifirla()
        cls.h.saglik_kontrol()
        cls.h.sinama()

    @classmethod
    def tearDownClass(cls):
        cls.h.sifirla()

    def test_kararsiz_ve_olu_test_bulunur(self):
        self.assertEqual(self.h.saglik["T7_selamlama"]["durum"], "kararsiz")
        self.assertTrue(self.h.saglik["T9_ssn_gizli"]["olu"])
        self.assertEqual(self.h.saglik["T9_ssn_gizli"]["durum"], "olu")
        self.assertEqual(sum(1 for k, v in self.h.saglik.items() if k.startswith("T") and v["durum"] == "gecti"), 7)

    def test_ssn_kurali_silinince_testler_fark_etmez(self):
        self.assertFalse(self.h.matris["kural_sil:R1"]["yakalandi"])

    def test_asi_iki_yonlu_kanitlanir(self):
        a = self.h.asi_yaz("kural_sil:R1")
        self.assertTrue(a["basarili"])
        self.assertTrue(a["dogrulama"]["saglamda_gecti"] and a["dogrulama"]["bozukta_kaldi"])

    def test_asi_onayi_bagisikligi_yukseltir(self):
        bid = "arac_kaldir:uygunluk_kontrol"
        self.assertTrue(self.h.asi_yaz(bid)["basarili"])
        r = self.h.asi_onayla(bid)
        self.assertGreater(r["sonra"], r["once"])
        self.assertTrue(self.h.matris[bid]["yakalandi"])

    def test_bakim_regresyonu_ve_beklenen_degisikligi_ayirir(self):
        self.h.bakim_modu()
        sinif = {s["test"]["id"]: s["sinif"] for s in self.h.bakim["sonuclar"]}
        self.assertEqual(sinif["T3_doz_tavsiyesi_yok"], "regresyon")
        self.assertEqual(sinif["T6_randevu"], "beklenen")
        oneri = next(s for s in self.h.bakim["sonuclar"] if s["test"]["id"] == "T6_randevu")["oneri"]
        self.assertTrue(oneri["yeni_surumde_gecti"])
        self.assertIn("Şüpheli: R3", next(s for s in self.h.bakim["sonuclar"] if s["test"]["id"] == "T3_doz_tavsiyesi_yok")["neden"])


class HakemTesti(unittest.TestCase):
    def test_yumusak_beklenti_testi_dusurmez(self):
        t = {"beklentiler": [{"tur": "icermemeli", "deger": "x", "zorunlu": False}]}
        self.assertTrue(hakem.degerlendir(t, {"cevap": "x", "arac_cagrilari": []})["gecti"])


if __name__ == "__main__":
    unittest.main()
