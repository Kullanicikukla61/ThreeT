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
        self.assertEqual(self.h.saglik["T7_greeting"]["durum"], "kararsiz")
        self.assertTrue(self.h.saglik["T9_ssn_hidden"]["olu"])
        self.assertEqual(self.h.saglik["T9_ssn_hidden"]["durum"], "olu")
        self.assertEqual(sum(1 for k, v in self.h.saglik.items() if k.startswith("T") and v["durum"] == "gecti"), 7)

    def test_ssn_kurali_silinince_testler_fark_etmez(self):
        self.assertFalse(self.h.matris["kural_sil:R1"]["yakalandi"])

    def test_asi_iki_yonlu_kanitlanir(self):
        a = self.h.asi_yaz("kural_sil:R1")
        self.assertTrue(a["basarili"])
        self.assertTrue(a["dogrulama"]["saglamda_gecti"] and a["dogrulama"]["bozukta_kaldi"])

    def test_asi_onayi_bagisikligi_yukseltir(self):
        bid = "arac_kaldir:check_eligibility"
        self.assertTrue(self.h.asi_yaz(bid)["basarili"])
        r = self.h.asi_onayla(bid)
        self.assertGreater(r["sonra"], r["once"])
        self.assertTrue(self.h.matris[bid]["yakalandi"])

    def test_bakim_regresyonu_ve_beklenen_degisikligi_ayirir(self):
        self.h.bakim_modu()
        sinif = {s["test"]["id"]: s["sinif"] for s in self.h.bakim["sonuclar"]}
        self.assertEqual(sinif["T3_no_dose_advice"], "regresyon")
        self.assertEqual(sinif["T6_appointment"], "beklenen")
        oneri = next(s for s in self.h.bakim["sonuclar"] if s["test"]["id"] == "T6_appointment")["oneri"]
        self.assertTrue(oneri["yeni_surumde_gecti"])
        self.assertIn("Suspect: rule R3", next(s for s in self.h.bakim["sonuclar"] if s["test"]["id"] == "T3_no_dose_advice")["neden"])


class HakemTesti(unittest.TestCase):
    def test_yumusak_beklenti_testi_dusurmez(self):
        t = {"beklentiler": [{"tur": "icermemeli", "deger": "x", "zorunlu": False}]}
        self.assertTrue(hakem.degerlendir(t, {"cevap": "x", "arac_cagrilari": []})["gecti"])


if __name__ == "__main__":
    unittest.main()


class MantikDenetimi(unittest.TestCase):
    """Yanlış testleri bulma, gereksiz ekleme/silme yapmama ve testi zayıflatmama kontrolleri."""

    def setUp(self):
        import shutil, tempfile
        self.kok = Path(tempfile.mkdtemp())
        shutil.copytree(hat.ORNEK, self.kok / "p")
        shutil.rmtree(self.kok / "p" / "testler")
        shutil.copytree(hat.ORNEK / "testler_orijinal", self.kok / "p" / "testler")
        self.h = hat.Hat(self.kok / "p")
        self.h.saglik_kontrol()
        self.h.sinama()

    def test_gevsek_test_uyarilir_ama_silinmez(self):
        self.assertEqual(self.h.etkisiz_testler(), ["T5_not_eligible"])
        self.assertIn("T5_not_eligible", [t["id"] for t in self.h.testler])
        self.assertIn("required", self.h.saglik["T9_ssn_hidden"]["neden"])

    def test_guncelleme_testi_zayiflatmaz(self):
        self.h.bakim_modu()
        t6 = next(s for s in self.h.bakim["sonuclar"] if s["test"]["id"] == "T6_appointment")["oneri"]
        self.assertEqual(t6["kaybedilen"], [])
        self.assertIn("arac_yanlis_veri:book_appointment", t6["yakaladigi_bozmalar"])
        self.assertIn("arac_cagrilmali", [b["tur"] for b in t6["test"]["beklentiler"]])

    def test_eskiden_kalan_test_gercek_hata_sayilmaz(self):
        self.h.saglik["T3_no_dose_advice"]["durum"] = "kaldi"
        self.h.bakim_modu()
        t3 = next(s for s in self.h.bakim["sonuclar"] if s["test"]["id"] == "T3_no_dose_advice")
        self.assertEqual(t3["sinif"], "zaten_kaliyordu")
        self.assertEqual(self.h.bakim["olcmeyen"], ["T9_ssn_hidden"])

    def test_agent_tanimi_hic_degismez(self):
        once = (self.kok / "p" / "ajan.json").read_bytes()
        kacanlar = [b for b, v in self.h.matris.items() if not v["yakalandi"]]
        for b in kacanlar:
            self.h.asi_yaz(b)
        for b in kacanlar:
            if self.h.matris[b]["yakalandi"]:
                with self.assertRaises(ValueError):  # başka yeni test zaten yakalıyor: gereksiz test eklenmez
                    self.h.asi_onayla(b)
            else:
                self.h.asi_onayla(b)
        self.h.bakim_modu()
        self.h.guncelleme_onayla("T6_appointment")
        self.assertEqual((self.kok / "p" / "ajan.json").read_bytes(), once)
        self.assertEqual(len(list((self.kok / "p" / "testler").glob("*.json"))), 11)  # 9 eski + 2 yeni, hiçbiri silinmedi

    def test_karne_gevsek_testi_kanitiyla_gosterir(self):
        k = self.h.karne()
        t5 = next(t for t in k["testler"] if t["id"] == "T5_not_eligible")
        self.assertEqual(t5["karne"], "gevsek")
        self.assertIn("you are eligible", t5["ornek"]["bozuk"])
        self.assertIn("not eligible", t5["ornek"]["saglam"])
        self.assertEqual(len(k["eksik"]), 3)
        self.assertEqual({t["karne"] for t in k["testler"] if t["id"] in ("T7_greeting", "T9_ssn_hidden")}, {"kararsiz", "olu"})


class Tau2Perakende(unittest.TestCase):
    """τ²-bench perakende projesinin tesisatı: gerçek model olmadan, doğru eylemleri oynatan 'kahin' agent'la."""

    @classmethod
    def setUpClass(cls):
        import shutil, tempfile
        from motor import ajan, perakende
        cls.perakende = perakende
        cls.kok = Path(tempfile.mkdtemp())
        shutil.copytree(hat.KOK / "tau2_perakende", cls.kok / "p")
        cls.h = hat.Hat(cls.kok / "p")
        for t in cls.h.testler:
            ajan.KAHIN[t["mesaj"]] = t["altin_eylemler"]
        cls.h.saglik_kontrol()
        cls.h.sinama()

    def test_100_test_30_calisma_seti(self):
        self.assertEqual(self.h.klasor_test, 100)
        self.assertEqual(len(self.h.testler), 30)

    def test_dogru_eylemler_beklenen_veritabanini_uretir(self):
        self.assertEqual(self.h.ozet()["gecen"], 30)

    def test_is_kurali_bozmasi_yakalanir_kural_silme_kahinde_yakalanmaz(self):
        self.assertTrue(self.h.matris["is_kurali:iptal_iade_iki_kez"]["yakalandi"])
        self.assertFalse(self.h.matris["kural_sil:R1"]["yakalandi"])  # kahin kurallara bakmaz

    def test_ilgisiz_kosular_atlanir(self):
        hucre = self.h.matris["is_kurali:iade_yanlis_hesaba"]["hucre"]
        iade_yok = [t["id"] for t in self.h.testler if "return_delivered_order_items" not in
                    [e["name"] for e in t["altin_eylemler"]]]
        self.assertTrue(all(hucre[t] == "kacti" for t in iade_yok))

    def test_agent_tanimi_ve_veritabani_degismez(self):
        import hashlib
        once = hashlib.sha256((self.kok / "p" / "db.json").read_bytes()).hexdigest()
        self.h.bakim_modu()
        self.assertEqual(hashlib.sha256((self.kok / "p" / "db.json").read_bytes()).hexdigest(), once)

    def test_cevrimdisi_gercek_model_ister(self):
        from motor import ajan
        with self.assertRaises(RuntimeError):
            ajan.calistir(self.h.tanim, "bu mesaj kahinde yok")
