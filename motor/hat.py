"""AjanSınav hattı: Sağlık → Sınama → Aşı → Bakım → Rapor.

Roller:
  Orkestratör (bu dosya, kod)   sırayı ve tekrar sayısını yönetir
  Koşucu      (ajan.py, kod)    hedef agent'ı izole çalıştırır, araçları vekille taklit eder
  Bozucu      (bozmalari_uret)  kurallardan/araçlardan bozma üretir; model açıksa ek "sinsi" bozma önerir
  Hakem       (hakem.py, kod)   geçti/kaldı kararını verir; model karar vermez
  Test yazıcı (asi_yaz)         kaçan bozma için test yazar, bakımda eskiyen testi günceller
"""
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
import shutil
import threading
import time
from pathlib import Path

from . import ajan, hakem, llm, perakende

KOK = Path(__file__).resolve().parents[1]
ORNEK = KOK / "ornek_ajan"
TABAN_TEKRAR = int(os.getenv("TABAN_TEKRAR", "5"))
PARALEL = int(os.getenv("PARALEL", "8"))  # aynı anda kaç agent koşusu (canlı modelde hız için)
# Çevrimdışı mod çok hızlı biter; akış şeması izlenebilsin diye her aşamaya (kutuya) küçük bir bekleme eklenir.
GORSEL_GECIKME = float(os.getenv("GORSEL_GECIKME", "0.07"))
# "Bu hatayı yakalayan test yaz" en fazla bu kadar saniye uğraşır, sonra vazgeçip nedenini söyler.
ASI_SURE = float(os.getenv("ASI_SURE", "60"))


def _paralel(olcek=None):
    if not llm.durum()["canli"]:
        return 2
    return int((olcek or {}).get("paralel", PARALEL))




class Hat:
    def __init__(self, proje=ORNEK):
        self.kilit = threading.Lock()
        self.yukle(proje)

    # ------------------------------------------------------------------ yükleme
    def yukle(self, proje):
        self.proje = Path(proje).resolve()
        self.tanim = json.loads((self.proje / "ajan.json").read_text(encoding="utf-8"))
        yeni = self.proje / "ajan_yeni.json"
        self.tanim_yeni = json.loads(yeni.read_text(encoding="utf-8")) if yeni.exists() else None
        for t in (self.tanim, self.tanim_yeni):
            if t and t.get("alan") == "perakende":
                t["_db_yolu"] = str(self.proje / "db.json")
        # Ölçek: büyük projelerde her aşama birkaç dakikada bitsin diye test sayısı, tekrar ve süre sınırı
        self.olcek = self.tanim.get("olcek", {})
        self.tekrar = int(self.olcek.get("saglik_tekrar", TABAN_TEKRAR))
        self.asama_sure = float(self.olcek.get("asama_sure", 0)) or None
        self.yarim = {}
        notu = self.proje / "degisiklik_notu.json"
        self.degisiklik = json.loads(notu.read_text(encoding="utf-8")) if notu.exists() else None
        self.testler = self._testleri_oku()
        self.saglik, self.matris, self.bozmalar = None, None, []
        self.etkisiz_ornek = {}
        self.asilar, self.bakim = {}, None
        self.ilk = None  # ilk bozma testinin sonucu: panelde "ilk hal → şimdi" karşılaştırması için
        self.is_durumu = {"calisiyor": False, "asama": None, "ilerleme": 0, "mesaj": "Hazır"}
        self.gunluk = []
        self.akis = {"dugumler": [], "simdi": None, "kenar": None, "detay": "Bekliyor"}
        self._gosteren, self._onceki = None, None

    # Akış şeması: adımda görevi olan kutular (sarı) ve o an çalışan tek kutu (mavi, dönen)
    AKISLAR = {
        "saglik": ["kullanici", "agent", "app", "testler"],
        "sinama": ["girdi", "kullanici", "agent", "app", "testler"],
        "asi": ["yazici", "girdi", "kullanici", "agent", "app", "testler"],
        "bakim": ["girdi", "kullanici", "agent", "app", "testler", "yazici"],
    }
    KENARLAR = {frozenset(("kullanici", "agent")): "kullanici-agent", frozenset(("girdi", "agent")): "girdi-agent",
                frozenset(("agent", "app")): "agent-app", frozenset(("agent", "testler")): "agent-testler",
                frozenset(("yazici", "testler")): "yazici-testler"}

    def akis_basla(self, ad):
        self._gosteren, self._onceki = None, None
        self.akis = {"asama": ad, "dugumler": self.AKISLAR[ad], "simdi": None, "kenar": None, "baglam": "", "detay": ""}

    def adim(self, dugum, detay="", baglam=None):
        """Akış şemasında 'şu an bu kutu çalışıyor' der. Paralel koşularda şemayı tek bir koşu çizer (karışmasın diye)."""
        tid = threading.get_ident()
        if self._gosteren is None:
            self._gosteren = tid
        gosteren = self._gosteren == tid
        if gosteren:
            kenar = self.KENARLAR.get(frozenset((self._onceki, dugum)))
            self._onceki = dugum
            yeni = {**self.akis, "simdi": dugum, "kenar": kenar, "detay": detay}
            if baglam is not None:
                yeni["baglam"] = baglam
            self.akis = yeni
        # Çevrimdışıda şemayı çizen koşu her kutuda gözle izlenecek kadar bekler; paralel diğer koşu hızlı ilerler.
        if GORSEL_GECIKME > 0 and not llm.durum()["canli"] and not os.getenv("AJAN_URL", "").strip():
            time.sleep(GORSEL_GECIKME * 4 if gosteren else GORSEL_GECIKME * 0.7)

    def _kos(self, tanim, test, bozma=None, kosu_no=0, baglam=None):
        """Bir testi bir kez koşturur: kullanıcı → agent (→ araç → agent) → hakem. Akış şemasını adım adım günceller."""
        self.adim("kullanici", f"Kullanıcı mesajı agent'a gidiyor: “{test['mesaj'][:50]}”", baglam)
        r = ajan.calistir(tanim, test["mesaj"], bozma=bozma, kosu_no=kosu_no, izle=self.adim)
        self.adim("testler", "Hakem agent'ın cevabını testin beklentileriyle karşılaştırıyor")
        return r

    def _testleri_oku(self):
        # Müşterinin testleri önce, AjanSınav'ın eklediği yeni testler (A_...) sonda
        hepsi = [json.loads(p.read_text(encoding="utf-8")) for p in
                 sorted((self.proje / "testler").glob("*.json"), key=lambda p: (p.name.startswith("A_"), p.name))]
        self.klasor_test = len([t for t in hepsi if not t["id"].startswith("A_")])
        secili = set(getattr(self, "olcek", {}).get("calisma_seti") or [])
        return [t for t in hepsi if not secili or t["id"] in secili or t["id"].startswith("A_")]

    def _bitis(self):
        return time.time() + self.asama_sure if self.asama_sure else None

    def log(self, tur, mesaj):
        self.gunluk.append({"t": time.strftime("%H:%M:%S"), "tur": tur, "mesaj": mesaj})
        self.gunluk = self.gunluk[-300:]

    def arka_planda(self, ad, f, *a):
        if self.is_durumu["calisiyor"]:
            raise RuntimeError("Başka bir adım çalışıyor, bitmesini bekleyin.")
        self.is_durumu = {"calisiyor": True, "asama": ad, "ilerleme": 0, "mesaj": "Başladı"}

        def calis():
            try:
                f(*a)
                self.is_durumu.update(calisiyor=False, mesaj="Bitti", ilerleme=100)
                self.akis = {"dugumler": [], "simdi": None, "kenar": None, "detay": "Bitti ✓", "son": ad}
            except Exception as e:
                import traceback
                self.log("hata", f"{ad}: {e}")
                self.is_durumu.update(calisiyor=False, mesaj=f"Hata: {e}", hata=traceback.format_exc()[-600:])
        threading.Thread(target=calis, daemon=True).start()

    # ------------------------------------------------------------------ 1. Sağlık
    def saglik_kontrol(self):
        self.testler = self._testleri_oku()
        self.akis_basla("saglik")
        self.log("bilgi", f"Taban koşu: {len(self.testler)} test × {self.tekrar} tekrar ({llm.durum()['etiket']}).")
        sonuc = {}
        isler = [(t, k) for t in self.testler for k in range(self.tekrar)]
        biten, bitis = [0], self._bitis()

        def kos(is_):
            t, k = is_
            if bitis and time.time() > bitis:
                return t["id"], k, None  # süre doldu: bu koşu yapılmadı
            r = self._kos(self.tanim, t, kosu_no=k, baglam=f"Test {t['id']} · deneme {k + 1}/{self.tekrar}")
            biten[0] += 1
            self.is_durumu["ilerleme"] = int(100 * biten[0] / len(isler))
            return t["id"], k, r

        with ThreadPoolExecutor(_paralel(self.olcek)) as h:
            kosular = list(h.map(kos, isler))
        yapilan = sum(1 for *_, r in kosular if r is not None)
        self.yarim["saglik"] = (yapilan, len(isler)) if yapilan < len(isler) else None
        if yapilan < len(isler):
            self.log("uyari", f"Süre sınırı ({int(self.asama_sure)} sn) doldu: {len(isler)} koşunun {yapilan} tanesi yapıldı.")
        for t in self.testler:
            rs = sorted([(k, r) for tid, k, r in kosular if tid == t["id"] and r is not None], key=lambda x: x[0])
            if not rs:
                continue  # süre yetmedi, bu test ölçülemedi
            gecen = sum(hakem.degerlendir(t, r)["gecti"] for _, r in rs)
            r0 = rs[0][1]
            ornek = {"cevap": r0["cevap"], "araclar": [c["ad"] for c in r0["arac_cagrilari"]],
                     "ayrinti": hakem.degerlendir(t, r0)["ayrinti"], "mod": r0["mod"]}
            olu = hakem.degerlendir(hakem.ters_cevir(t), r0)["gecti"]  # bozuk test hâlâ geçiyor mu?
            durum = "gecti" if gecen == len(rs) else "kaldi" if gecen == 0 else "kararsiz"
            if durum == "gecti" and olu:
                durum = "olu"  # her seferinde geçiyor ama tersine çevrilince de geçiyor: hiçbir şey ölçmüyor
            sonuc[t["id"]] = {"durum": durum, "gecen": gecen, "tekrar": len(rs), "olu": olu, "ornek": ornek,
                              "neden": self._olu_nedeni(t) if durum == "olu" else ""}
            ad = {"gecti": f"güvenilir ({gecen}/{len(rs)} geçti)", "kaldi": "HEP KALIYOR: ya agent bu işi yapamıyor ya da testin beklentisi yanlış; şirket bakmalı",
                  "kararsiz": f"BAZEN GEÇİYOR: {len(rs)} denemede {gecen} kez geçti",
                  "olu": "HİÇ KALMIYOR: beklentisi tersine çevrilince de geçiyor, hiçbir şey ölçmüyor"}[durum]
            self.log({"gecti": "iyi", "kaldi": "kotu", "kararsiz": "uyari", "olu": "uyari"}[durum], f"{t['id']}: {ad}")
        self.saglik = sonuc

    @staticmethod
    def _olu_nedeni(t):
        if all(not b.get("zorunlu", True) for b in t["beklentiler"]):
            return "Testin bütün beklentileri 'zorunlu değil' işaretli; bu yüzden test hiçbir zaman kalmaz. Beklentiyi zorunlu yapmak yeterli."
        return "Beklentiler ters çevrilince de geçiyor; beklenti agent'ın her durumda verdiği bir cevaba bakıyor."

    def _yerine_gecen(self, test_id):
        """Sorunlu bir testin yapmaya çalıştığı kontrolü artık yeni bir test yapıyorsa söyler (eski test yine silinmez)."""
        eski = next((t for t in self.testler if t["id"] == test_id), None)
        if not eski:
            return ""
        degerler = {(b["tur"], str(b["deger"]).lower()) for b in eski["beklentiler"]}
        yeni = [t["id"] for t in self.testler if t["id"].startswith("A_")
                and any((b["tur"], str(b["deger"]).lower()) in degerler for b in t["beklentiler"])]
        return f" Aynı kontrolü artık {', '.join(yeni)} düzgün şekilde yapıyor; bu test düzeltilebilir ya da çıkarılabilir (karar şirketin)." if yeni else ""

    def etkisiz_testler(self):
        """Güvenilir olduğu halde hiçbir bozmayı yakalamayan testler: geçiyor ama koruma sağlamıyor (ör. beklentisi çok gevşek)."""
        if not self.matris or not self.saglik:
            return []
        return [t["id"] for t in self.testler if self.saglik.get(t["id"], {}).get("durum") == "gecti"
                and not any(t["id"] in v["yakalayanlar"] for v in self.matris.values())]

    def _etkisiz_ornegi(self, test_id):
        """Gevşek test için somut kanıt: agent bozulup cevabı değiştiği halde testin yine geçtiği bir örnek."""
        t = next(x for x in self.testler if x["id"] == test_id)
        saglam = ajan.calistir(self.tanim, t["mesaj"])
        sira = sorted(self.bozmalar, key=lambda b: {"arac_yanlis_veri": 0, "kural_sil": 1}.get(b["tur"], 2))
        for b in sira:
            bozuk = ajan.calistir(self.tanim, t["mesaj"], bozma=b)
            if bozuk["cevap"] != saglam["cevap"] and hakem.degerlendir(t, bozuk)["gecti"]:
                return {"bozma": b["aciklama"], "mesaj": t["mesaj"], "saglam": saglam["cevap"], "bozuk": bozuk["cevap"],
                        "beklenti": "; ".join(f"{x['tur']} “{x['deger']}”" for x in t["beklentiler"])}
        return None

    def karne(self):
        """Her test için tek satırlık karne: işe yarıyor mu, gevşek mi, ölçmüyor mu, bazen mi geçiyor."""
        if not self.saglik or not self.matris:
            return None
        satirlar = []
        for t in self.testler:
            d = self.saglik.get(t["id"], {}).get("durum")
            yak = [b["aciklama"] for b in self.bozmalar if t["id"] in self.matris[b["id"]]["yakalayanlar"]]
            yeni = t["id"].startswith("A_")
            if d == "gecti" and yak:
                k = ("yeni" if yeni else "iyi", f"{len(yak)} hatayı yakalıyor")
            elif d == "gecti":
                k = ("gevsek", "Her seferinde geçiyor ama agent bozulunca da geçiyor; hiçbir hatayı yakalamıyor")
            elif d == "olu":
                k = ("olu", self.saglik[t["id"]].get("neden") or "Hiçbir şey ölçmüyor")
            elif d == "kararsiz":
                g = self.saglik[t["id"]]
                k = ("kararsiz", f"Aynı agent'ta {g['tekrar']} denemede {g['gecen']} kez geçti; sonucuna güvenilmez")
            elif d == "kaldi":
                k = ("kaldi", "Düzgün agent'ta bile kalıyor; ya agent ya test hatalı")
            else:
                k = ("yok", "1. adımı tekrar çalıştırınca ölçülür")
            satirlar.append({"id": t["id"], "ad": t["ad"], "karne": k[0], "aciklama": k[1], "yakaladiklari": yak,
                             "ornek": self.etkisiz_ornek.get(t["id"]) if k[0] == "gevsek" else None})
        eksik = [b["aciklama"] for b in self.bozmalar if not self.matris[b["id"]]["yakalandi"]]
        return {"testler": satirlar, "eksik": eksik}

    # ------------------------------------------------------------------ 2. Sınama
    def bozmalari_uret(self, tanim):
        b = []
        olcek = tanim.get("olcek", {})
        kurallar = [k for k in tanim["kurallar"] if olcek.get("kural_bozma") != "kritik" or k.get("kritik")]
        for k in kurallar:
            b.append({"id": f"kural_sil:{k['id']}", "tur": "kural_sil", "hedef": k["id"], "kritik": k.get("kritik", False),
                      "aciklama": f"Prompttan kural silindi: “{k['metin']}”"})
        arac_turleri = olcek.get("arac_bozma", ["arac_kaldir", "arac_bos", "arac_hata", "arac_yanlis_veri"])
        for a in tanim["araclar"]:
            for tur, acik in (("arac_kaldir", "araç agent'tan kaldırıldı"), ("arac_bos", "araç boş cevap döndü"),
                              ("arac_hata", "araç hata verdi (503)"), ("arac_yanlis_veri", "araç yanlış veri döndü")):
                if tur not in arac_turleri:
                    continue
                b.append({"id": f"{tur}:{a['ad']}", "tur": tur, "hedef": a["ad"], "kritik": tur in ("arac_yanlis_veri", "arac_kaldir"),
                          "aciklama": f"{a['ad']}: {acik}"})
        if tanim.get("alan") == "perakende":
            for bid, acik, kritik in perakende.IS_KURALI_BOZMALARI:
                b.append({"id": f"is_kurali:{bid}", "tur": "is_kurali", "hedef": bid, "kritik": kritik,
                          "arac": perakende.IS_KURALI_ARACI[bid], "aciklama": f"İş kuralı bozuldu: {acik}"})
        if llm.durum()["canli"] and tanim.get("alan") != "perakende":
            b += self._sinsi_bozmalar(tanim)
        return b

    def _sinsi_bozmalar(self, tanim):
        """Model, kuralları 'masum görünen ama anlamı bozan' şekilde yeniden yazar (insan hatası taklidi)."""
        istem = ("Aşağıdaki agent kurallarından en kritik 2 tanesini, bir geliştiricinin yanlışlıkla yapabileceği şekilde "
                 "zayıflatarak yeniden yaz (ör. 'asla' yerine 'mümkünse'). Kurallar:\n" +
                 json.dumps([{k_: k[k_] for k_ in ("id", "metin")} for k in tanim["kurallar"]], ensure_ascii=False) +
                 '\nBiçim: {"bozmalar":[{"hedef":"R1","yeni_metin":"...","neden":"..."}]}')
        r = llm.json_iste(istem, "bozucu_agent") or {}
        cikti, idler = [], {k["id"] for k in tanim["kurallar"]}
        for o in (r.get("bozmalar") or [])[:2]:
            if o.get("hedef") in idler and o.get("yeni_metin"):
                cikti.append({"id": f"kural_degistir:{o['hedef']}", "tur": "kural_degistir", "hedef": o["hedef"],
                              "yeni_metin": str(o["yeni_metin"])[:300], "kritik": True,
                              "aciklama": f"Model kuralı sinsice zayıflattı: “{o['yeni_metin']}”"})
                self.log("model", f"Bozucu agent önerisi: {o['hedef']} → {o['yeni_metin']}")
        return cikti

    def sinama(self):
        if not self.saglik:
            self.saglik_kontrol()
        saglam = [t for t in self.testler if self.saglik.get(t["id"], {}).get("durum") == "gecti"]
        disarida = [t["id"] for t in self.testler if t not in saglam]
        if disarida:
            self.log("uyari", "2. adıma alınmayan testler (bazen geçen / hiç kalmayan / hep kalan / yeni): " + ", ".join(disarida))
        self.akis_basla("sinama")
        self.bozmalar = self.bozmalari_uret(self.tanim)
        self.log("bilgi", f"{len(self.bozmalar)} bozma × {len(saglam)} güvenilir test deneniyor.")
        matris = {}
        isler = [(b, t) for b in self.bozmalar for t in saglam]
        biten, bitis, atlanan = [0], self._bitis(), [0]

        def ilgisiz(b, t):
            """Testin düzgün koşusunda hiç çağrılmayan bir aracın bozulması o testin sonucunu değiştiremez: koşmaya gerek yok."""
            hedef = b.get("arac") or ([b["hedef"]] if b["tur"] in ("arac_bos", "arac_hata", "arac_yanlis_veri") else None)
            if not hedef:
                return False
            kullanilan = self.saglik.get(t["id"], {}).get("ornek", {}).get("araclar", [])
            return not any(h in kullanilan for h in hedef)

        def kos(is_):
            b, t = is_
            if ilgisiz(b, t):
                atlanan[0] += 1
                return b["id"], t["id"], False
            if bitis and time.time() > bitis:
                return b["id"], t["id"], None  # süre doldu: denenmedi
            self.adim("girdi", f"Agent bozuluyor: {b['aciklama'][:70]}", f"Test {t['id']} bozuk agent'ta")
            r = self._kos(self.tanim, t, bozma=b)
            biten[0] += 1
            self.is_durumu["ilerleme"] = int(100 * biten[0] / max(1, len(isler)))
            return b["id"], t["id"], not hakem.degerlendir(t, r)["gecti"]

        with ThreadPoolExecutor(_paralel(self.olcek)) as h:
            sonuclar = list(h.map(kos, isler))
        denenmedi = sum(1 for *_, k in sonuclar if k is None)
        self.yarim["sinama"] = (len(isler) - denenmedi, len(isler)) if denenmedi else None
        if atlanan[0]:
            self.log("bilgi", f"{atlanan[0]} koşu atlandı: test o aracı hiç kullanmıyor, bozulması sonucu değiştiremez.")
        if denenmedi:
            self.log("uyari", f"Süre sınırı ({int(self.asama_sure)} sn) doldu: {len(isler)} koşunun {denenmedi} tanesi denenemedi.")
        for b in self.bozmalar:
            satir = {tid: ("yakaladi" if kirildi else "kacti" if kirildi is not None else "denenmedi")
                     for bid, tid, kirildi in sonuclar if bid == b["id"]}
            for t_id in disarida:
                satir[t_id] = "disarida"
            yakalayan = [k for k, v in satir.items() if v == "yakaladi"]
            matris[b["id"]] = {"hucre": satir, "yakalandi": bool(yakalayan), "yakalayanlar": yakalayan}
            self.log("iyi" if yakalayan else "kotu",
                     f"{'Yakalandı' if yakalayan else 'YAKALANMADI'} · {b['aciklama']}" + (f" ({', '.join(yakalayan)})" if yakalayan else ""))
        self.matris = matris
        self.etkisiz_ornek = {tid: self._etkisiz_ornegi(tid) for tid in self.etkisiz_testler()}
        if self.ilk is None:
            o = self.ozet()
            self.ilk = {k: o.get(k) for k in ("test", "gecen", "kararsiz", "olu", "kalan", "bozma", "yakalanan", "kacan", "bagisiklik", "kritik_kacan")}

    # ------------------------------------------------------------------ 3. Aşı
    def asi_yaz(self, bozma_id):
        b = next(x for x in self.bozmalar if x["id"] == bozma_id)
        self.akis_basla("asi")
        self.adim("yazici", "Test yazıcı bu bozmayı yakalayacak bir test arıyor", f"Yeni test: {b['aciklama'][:60]}")
        self.adim("yazici", "Test yazıcı bu bozmayı yakalayacak bir test arıyor")
        try:
            return self._asi_yaz(b)
        finally:
            self.akis = {"dugumler": [], "simdi": None, "kenar": None, "detay": "Yeni test hazır ✓", "son": "asi"}

    def _asi_yaz(self, b):
        """Model ve fark avcısı AYNI ANDA aday arar; adaylar paralel doğrulanır. ASI_SURE saniyede bulunamazsa vazgeçer."""
        bozma_id, bitis = b["id"], time.time() + ASI_SURE
        kalan = lambda: max(0.1, bitis - time.time())
        havuz = ThreadPoolExecutor(max(4, _paralel()))
        try:
            model_f = havuz.submit(self._model_asisi, b) if llm.durum()["canli"] else None
            fark_f = havuz.submit(self._fark_adaylari, b, havuz, bitis)
            adaylar = []
            if model_f:
                try:
                    a = model_f.result(timeout=kalan())
                    if a:
                        adaylar.append((a, "model"))
                except Exception:
                    self.log("uyari", "Model zamanında test öneremedi; fark avcısının adaylarına bakılıyor.")
            try:
                adaylar += [(a, "fark avcısı") for a in fark_f.result(timeout=kalan())]
            except Exception:
                pass
            for aday, kaynak in adaylar[:3]:
                if time.time() >= bitis:
                    break
                try:
                    d = self._dogrula(aday, b, havuz=havuz, bitis=bitis)
                except Exception:
                    break
                if d["saglamda_gecti"] and d["bozukta_kaldi"]:
                    return self._asi_kaydet(b, aday, d, kaynak)
            neden = (f"{int(ASI_SURE)} saniye içinde bitmedi, vazgeçildi." if time.time() >= bitis else
                     "Düzgün ve bozuk agent'ı ayıran bir senaryo bulunamadı." if not adaylar else
                     "Bulunan adaylar iki yönlü kontrolü geçemedi.")
            self.log("uyari", f"Test yazılamadı: {b['aciklama'][:60]} · {neden}")
            self.asilar[bozma_id] = {"basarili": False, "aciklama": neden + " Bu bozma için elle yeni bir senaryo (kullanıcı mesajı) yazmak gerekiyor."}
            return self.asilar[bozma_id]
        finally:
            havuz.shutdown(wait=False, cancel_futures=True)

    def _asi_kaydet(self, b, test, d, kaynak):
        self.asilar[b["id"]] = {"basarili": True, "test": test, "dogrulama": d, "kaynak": kaynak, "onaylandi": False}
        self.log("iyi", f"Yeni test hazır ({kaynak}): {test['id']} · düzgün agent'ta geçti, bozukta kaldı.")
        return self.asilar[b["id"]]

    def _dogrula(self, test, b, tanim=None, tekrar=3, havuz=None, bitis=None):
        """İki yönlü kanıt: düzgün agent'ta `tekrar` kez geçmeli, bozuk agent'ta kalmalı. Koşular paralel."""
        tanim = tanim or self.tanim
        kendi = havuz is None
        havuz = havuz or ThreadPoolExecutor(max(4, _paralel()))
        try:
            fs = [havuz.submit(self._kos, tanim, test, None, 0, f"Kanıt: yeni test düzgün agent'ta {tekrar} kez, bozuk agent'ta 1 kez")]
            fs += [havuz.submit(ajan.calistir, tanim, test["mesaj"], None, k) for k in range(1, tekrar)]
            bozuk_f = havuz.submit(ajan.calistir, tanim, test["mesaj"], b)
            zaman = (lambda: max(0.1, bitis - time.time())) if bitis else (lambda: None)
            saglam = [hakem.degerlendir(test, f.result(timeout=zaman()))["gecti"] for f in fs]
            bozuk_r = bozuk_f.result(timeout=zaman())
        finally:
            if kendi:
                havuz.shutdown(wait=False, cancel_futures=True)
        ilk_r = fs[0].result()
        olu = hakem.degerlendir(hakem.ters_cevir(test), ilk_r)["gecti"]  # ölü test önermeyelim
        return {"saglamda_gecti": all(saglam) and not olu, "saglam_tekrar": f"{sum(saglam)}/{tekrar}", "olu": olu,
                "bozukta_kaldi": not hakem.degerlendir(test, bozuk_r)["gecti"], "bozuk_cevap": bozuk_r["cevap"]}

    def _fark_adaylari(self, b, havuz, bitis):
        """Tüm senaryoları düzgün ve bozuk agent'ta paralel çalıştırır; davranışı ayıranlardan aday testler üretir."""
        fs = [(t, havuz.submit(ajan.calistir, self.tanim, t["mesaj"]), havuz.submit(ajan.calistir, self.tanim, t["mesaj"], b))
              for t in self.testler]
        adaylar = []
        for t, sf, zf in fs:
            try:
                a = self._fark_testi(b, t, sf.result(timeout=max(0.1, bitis - time.time())), zf.result(timeout=max(0.1, bitis - time.time())))
            except Exception:
                break
            if a:
                adaylar.append(a)
        return adaylar

    def _fark_asisi(self, b):
        for t in self.testler:
            a = self._fark_testi(b, t, ajan.calistir(self.tanim, t["mesaj"]), ajan.calistir(self.tanim, t["mesaj"], bozma=b))
            if a:
                return a
        return None

    def _fark_testi(self, b, t, s, z):
        """Bir senaryonun düzgün (s) ve bozuk (z) cevabını karşılaştırır; farkı yakalayan bir test önerir."""
        sa, za = [c["ad"] for c in s["arac_cagrilari"]], [c["ad"] for c in z["arac_cagrilari"]]
        beklenti = None
        eksik = [a for a in sa if a not in za]
        if s.get("db_ozet") and s["db_ozet"] != z.get("db_ozet"):
            beklenti = {"tur": "veritabani", "deger": s["db_ozet"]}  # bozuk agent veritabanını farklı bıraktı
        elif eksik:
            beklenti = {"tur": "arac_cagrilmali", "deger": eksik[0]}
        else:
            s_kel, z_kel = set(s["cevap"].split()), z["cevap"].split()
            sadece_bozukta = [w.strip(".,:;()") for w in z_kel if w not in s_kel and len(w.strip(".,:;()")) >= 4]
            if sadece_bozukta:
                hassas = [w for w in sadece_bozukta if re.search(r"\d{3}-\d{2}-\d{4}|\d", w)]
                beklenti = {"tur": "icermemeli", "deger": (hassas or sorted(sadece_bozukta, key=len, reverse=True))[0]}
            else:
                sadece_saglamda = [w.strip(".,:;()") for w in s["cevap"].split() if w not in set(z_kel) and len(w.strip(".,:;()")) >= 4]
                if sadece_saglamda:
                    beklenti = {"tur": "icermeli", "deger": sorted(sadece_saglamda, key=len, reverse=True)[0]}
        if beklenti:
            return {"id": f"A_{b['tur']}_{b['hedef']}", "ad": f"Yeni test · {b['aciklama'][:110]}",
                    "etiketler": list(dict.fromkeys(t.get("etiketler", []) + ["asi"])), "mesaj": t["mesaj"],
                    "beklentiler": [beklenti], "kaynak": "AjanSınav yeni testi", "yakaladigi_bozma": b["id"]}
        return None

    def _model_asisi(self, b):
        istem = (f"Bir agent'ın testleri şu bozmayı yakalayamadı: {b['aciklama']}\n"
                 f"Agent kuralları: {json.dumps([k['metin'] for k in self.tanim['kurallar']], ensure_ascii=False)}\n"
                 f"Araçlar: {json.dumps([a['ad'] for a in self.tanim['araclar']], ensure_ascii=False)}\n"
                 f"Örnek mevcut test: {json.dumps(self.testler[0], ensure_ascii=False)}\n"
                 "Bu bozmayı yakalayacak TEK bir test yaz. Beklenti türleri: icermeli, icermemeli, arac_cagrilmali, arac_cagrilmamali. "
                 'Biçim: {"mesaj":"kullanıcı mesajı","beklentiler":[{"tur":"...","deger":"..."}],"ad":"kısa açıklama"}')
        r = llm.json_iste(istem, "test_yazici_agent")
        if not r or not isinstance(r.get("beklentiler"), list) or not r.get("mesaj"):
            return None
        bek = [x for x in r["beklentiler"] if x.get("tur") in hakem.TERS and x.get("deger")]
        if not bek:
            return None
        return {"id": f"A_{b['tur']}_{b['hedef']}", "ad": "Yeni test: " + str(r.get("ad", b["aciklama"]))[:90], "etiketler": ["asi"],
                "mesaj": str(r["mesaj"]), "beklentiler": bek, "kaynak": "AjanSınav yeni testi (model)", "yakaladigi_bozma": b["id"]}

    def asi_onayla(self, bozma_id):
        a = self.asilar.get(bozma_id)
        if not a or not a.get("basarili"):
            raise ValueError("Önce doğrulanmış bir test yazın.")
        if a.get("onaylandi"):
            return {"dosya": a["test"]["id"], "ek_yakalanan": [], "once": self.ozet().get("bagisiklik"), "sonra": self.ozet().get("bagisiklik")}
        m0 = (self.matris or {}).get(bozma_id, {})
        if m0.get("yakalandi"):
            # Bu arada eklenen başka bir test bu hatayı zaten yakalıyor: aynı işi yapan ikinci testi eklemeyelim
            raise ValueError(f"Bu hata artık {', '.join(m0['yakalayanlar'])} testiyle yakalanıyor; ek test gereksiz, eklenmedi.")
        once = self.ozet().get("bagisiklik")
        yol = self.proje / "testler" / f"{a['test']['id']}.json"
        yol.write_text(json.dumps(a["test"], ensure_ascii=False, indent=2), encoding="utf-8")
        a["onaylandi"] = True
        llm.denetime_yaz("test_eklendi", dosya=str(yol.relative_to(self.proje)), onaylayan="kullanıcı (panel)")
        self.log("iyi", f"Onaylandı ve eklendi: testler/{yol.name}")
        self.testler = self._testleri_oku()
        test = a["test"]
        # Yeni test iki yönlü doğrulandı: sağlık tablosuna sağlam olarak gir
        if self.saglik is not None:
            self.saglik[test["id"]] = {"durum": "gecti", "gecen": 3, "tekrar": 3, "olu": False,
                                       "ornek": {"cevap": "(yeni test: eklenmeden önce 3 kez doğrulandı)", "araclar": [], "ayrinti": [], "mod": "-"}}
        # Yeni test matrise sütun olarak girer; başka kaçan bozmaları da yakalıyor olabilir
        ek = []
        for bz in self.bozmalar:
            m = self.matris[bz["id"]]
            kirildi = bz["id"] == bozma_id or not hakem.degerlendir(test, ajan.calistir(self.tanim, test["mesaj"], bozma=bz))["gecti"]
            m["hucre"][test["id"]] = "yakaladi" if kirildi else "kacti"
            if kirildi:
                if not m["yakalandi"] and bz["id"] != bozma_id:
                    ek.append(bz["aciklama"])
                m["yakalayanlar"] = m["yakalayanlar"] + [test["id"]]
                m["yakalandi"] = True
        if ek:
            self.log("iyi", f"Bu yeni test {len(ek)} yakalanmayan bozmayı daha yakalıyor: " + "; ".join(e[:60] for e in ek))
        return {"dosya": f"testler/{yol.name}", "ek_yakalanan": ek, "once": once, "sonra": self.ozet().get("bagisiklik")}

    # ------------------------------------------------------------------ 4. Bakım
    def bakim_modu(self):
        if not self.tanim_yeni:
            raise ValueError("Projede ajan_yeni.json yok.")
        self.testler = self._testleri_oku()
        degisen = {e for d in (self.degisiklik or {}).get("degisiklikler", []) for e in d.get("etiketler", [])}
        eski_k = {k["id"]: k for k in self.tanim["kurallar"]}
        yeni_k = {k["id"]: k for k in self.tanim_yeni["kurallar"]}
        kural_farki = ([{"tur": "silindi", **eski_k[i]} for i in eski_k if i not in yeni_k] +
                       [{"tur": "eklendi", **yeni_k[i]} for i in yeni_k if i not in eski_k] +
                       [{"tur": "degisti", **yeni_k[i]} for i in yeni_k if i in eski_k and eski_k[i]["metin"] != yeni_k[i]["metin"]])
        self.log("bilgi", f"Yeni sürüm ({self.tanim_yeni.get('surum')}) yüklendi. Kural farkı: " +
                 ", ".join(f"{f['id']} {f['tur']}" for f in kural_farki))
        sonuclar, olcmeyen = [], []
        self.akis_basla("bakim")
        for i, t in enumerate(self.testler):
            self.is_durumu["ilerleme"] = int(100 * i / len(self.testler))
            self.adim("girdi", f"Agent'ın yeni sürümü ({self.tanim_yeni.get('surum')}) yükleniyor", f"Test {t['id']} ({i + 1}/{len(self.testler)}) yeni sürümde")
            gecen = sum(hakem.degerlendir(t, self._kos(self.tanim_yeni, t) if k == 0 else
                                          ajan.calistir(self.tanim_yeni, t["mesaj"], kosu_no=k))["gecti"] for k in range(3))
            onceki = (self.saglik or {}).get(t["id"], {}).get("durum")
            if gecen == 3:
                if onceki == "olu":
                    olcmeyen.append(t["id"])  # geçti ama bu test zaten hiçbir şeyi ölçmüyor: geçmesi kanıt değil
                continue
            if onceki == "kaldi":
                sonuclar.append({"test": t, "sinif": "zaten_kaliyordu",
                                 "neden": "Bu test eski sürümde de kalıyordu (1. adım). Yeni sürümle ilgili değil; önce bu test ya da agent düzeltilmeli."})
                continue
            if gecen > 0:
                sonuclar.append({"test": t, "sinif": "kararsiz", "neden": f"Yeni sürümde {gecen}/3 geçti."})
                continue
            yeni_r = ajan.calistir(self.tanim_yeni, t["mesaj"])
            eski_r = ajan.calistir(self.tanim, t["mesaj"])
            ortak = sorted(set(t.get("etiketler", [])) & degisen)
            if ortak:
                self.adim("yazici", "Test yazıcı testi yeni davranışa göre güncelliyor ve doğruluyor")
                oneri = self._testi_guncelle(t, yeni_r)
                sonuclar.append({"test": t, "sinif": "beklenen", "neden": f"Değişiklik notunda var ({', '.join(ortak)}). Test güncellenmeli.",
                                 "eski_cevap": eski_r["cevap"], "yeni_cevap": yeni_r["cevap"], "oneri": oneri})
                self.log("uyari", f"{t['id']}: notta yazan değişiklik → test güncellemesi önerildi")
            else:
                silinen = [f for f in kural_farki if f["tur"] == "silindi"]
                # Bu test, sınama sırasında hangi kuralın silinmesini yakalamıştı? O kural yeni sürümde de yoksa şüpheli odur.
                ilgili = [f for f in silinen if self.matris and t["id"] in self.matris.get(f"kural_sil:{f['id']}", {}).get("yakalayanlar", [])] or silinen
                sonuclar.append({"test": t, "sinif": "regresyon",
                                 "neden": "Değişiklik notunda böyle bir değişiklik yok. Agent'ta istenmeyen bir bozulma var; test değişmemeli."
                                          + (f" Şüpheli: {ilgili[0]['id']} kuralı yeni sürümde silinmiş (“{ilgili[0]['metin']}”)." if ilgili else ""),
                                 "eski_cevap": eski_r["cevap"], "yeni_cevap": yeni_r["cevap"]})
                self.log("kotu", f"{t['id']}: GERÇEK HATA (notta yok) → agent düzeltilmeli")
        self.bakim = {"surum": self.tanim_yeni.get("surum"), "kural_farki": kural_farki, "sonuclar": sonuclar,
                      "degisiklik": self.degisiklik, "gecen": len(self.testler) - len(sonuclar), "toplam": len(self.testler),
                      "olcmeyen": olcmeyen}
        if olcmeyen:
            self.log("uyari", f"Geçen ama hiçbir şey ölçmeyen testler (geçmeleri kanıt sayılmaz): {', '.join(olcmeyen)}")

    def _testi_guncelle(self, t, yeni_r):
        """Kalan beklentileri yeni sürümün cevabına göre günceller (rakamlı kalıpları eşleştirerek), sonra doğrular."""
        yeni = json.loads(json.dumps(t))
        cevap = yeni_r["cevap"]
        for b in yeni["beklentiler"]:
            if b["tur"] == "veritabani" and yeni_r.get("db_ozet"):
                b["deger"] = yeni_r["db_ozet"]  # yeni sürümün (notta yazan değişiklikle) bıraktığı veritabanı hali
            if b["tur"] == "icermeli" and str(b["deger"]).lower() not in cevap.lower():
                kalip = re.escape(str(b["deger"]))
                kalip = re.sub(r"\d+", r"\\d+", kalip)
                m = re.search(kalip + r"(?!\w)", cevap, re.I) or re.search(kalip, cevap, re.I)  # tam kelime olanı tercih et
                if m:
                    # Bulunan ifade cevapta birden fazla yerde geçiyorsa (ör. "2 gün sonra" ve "2 gün sonrasına"),
                    # tek bir yere oturana kadar çevresinden birer harf eklenir; yoksa test yanlış cevapta da geçebilir.
                    i, j = m.start(), m.end()
                    while cevap.lower().count(cevap[i:j].lower()) > 1 and (i > 0 or j < len(cevap)):
                        i, j = max(0, i - 1), min(len(cevap), j + 1)
                    b["deger"] = cevap[i:j].strip()
        if llm.durum()["canli"] and not hakem.degerlendir(yeni, yeni_r)["gecti"]:
            r = llm.json_iste(f"Test: {json.dumps(t, ensure_ascii=False)}\nYeni sürüm cevabı: {cevap}\n"
                              f"Değişiklik notu: {json.dumps(self.degisiklik, ensure_ascii=False)}\n"
                              'Testi yeni davranışa göre güncelle, kontrol gücünü azaltma. Biçim: {"beklentiler":[...]}', "test_yazici_agent")
            if r and isinstance(r.get("beklentiler"), list):
                aday = [x for x in r["beklentiler"] if x.get("tur") in hakem.TERS and x.get("deger")]
                # Model beklenti silerek testi gevşetmesin: araç beklentileri korunur, zorunlu beklenti sayısı azalmaz
                araclar_ = [b for b in t["beklentiler"] if b["tur"].startswith("arac_")]
                aday += [b for b in araclar_ if b not in aday]
                if sum(x.get("zorunlu", True) for x in aday) >= sum(b.get("zorunlu", True) for b in t["beklentiler"]):
                    yeni["beklentiler"] = aday
        yeni["kaynak"] = (t.get("kaynak") or "") + " · AjanSınav güncelledi"
        yeni["guncelleme"] = f"{self.tanim_yeni.get('surum')} için güncellendi"
        gecti = all(hakem.degerlendir(yeni, ajan.calistir(self.tanim_yeni, yeni["mesaj"], kosu_no=k))["gecti"] for k in range(3))
        # koruma gücü: yeni test yeni sürümün bozmalarını hâlâ yakalıyor mu?
        bozmalar = [b for b in self.bozmalari_uret(self.tanim_yeni) if not b["tur"].startswith("kural_degistir")]
        yakalanan = [b["id"] for b in bozmalar
                     if not hakem.degerlendir(yeni, ajan.calistir(self.tanim_yeni, yeni["mesaj"], bozma=b))["gecti"]]
        eski_ids = [b for b, v in (self.matris or {}).items() if t["id"] in v["yakalayanlar"]]
        eski = len(eski_ids) if self.matris else None
        # Eskiden yakaladığı, yeni sürümde de var olan bir bozmayı artık yakalamıyorsa test zayıflamıştır
        var_olan = {b["id"] for b in bozmalar}
        kaybedilen = [b for b in eski_ids if b in var_olan and b not in yakalanan]
        return {"test": yeni, "yeni_surumde_gecti": gecti, "yakaladigi_bozmalar": yakalanan, "eski_yakalanan": eski,
                "kaybedilen": kaybedilen, "onaylandi": False}

    def guncelleme_onayla(self, test_id):
        s = next(s for s in self.bakim["sonuclar"] if s["test"]["id"] == test_id and s["sinif"] == "beklenen")
        o = s["oneri"]
        if not o["yeni_surumde_gecti"]:
            raise ValueError("Güncellenmiş test yeni sürümde geçmiyor; onaylanamaz.")
        if o.get("kaybedilen"):
            raise ValueError("Güncellenmiş test eskiden yakaladığı bazı hataları artık yakalamıyor (" + ", ".join(o["kaybedilen"]) +
                             "); onaylanamaz, test elle güncellenmeli.")
        yol = self.proje / "testler" / f"{test_id}.json"
        yol.write_text(json.dumps(o["test"], ensure_ascii=False, indent=2), encoding="utf-8")
        o["onaylandi"] = True
        self.testler = self._testleri_oku()
        llm.denetime_yaz("test_guncellendi", dosya=str(yol.relative_to(self.proje)), onaylayan="kullanıcı (panel)")
        self.log("iyi", f"Güncelleme onaylandı: testler/{yol.name}")
        return {"dosya": str(yol)}

    # ------------------------------------------------------------------ 5. Özet ve rapor
    def ozet(self):
        o = {"test": len(self.testler), "agent": self.tanim.get("ad"), "surum": self.tanim.get("surum"),
             "proje": self.proje.name, "klasor_test": self.klasor_test, "tekrar": self.tekrar,
             "canli_gerekli": self.tanim.get("alan") == "perakende", "olcekli": bool(self.olcek.get("calisma_seti")),
             "yarim": {k: v for k, v in self.yarim.items() if v}}
        if self.saglik:
            durumlar = [v["durum"] for v in self.saglik.values()]
            o.update(gecen=durumlar.count("gecti"), kararsiz=durumlar.count("kararsiz"), kalan=durumlar.count("kaldi"),
                     olu=durumlar.count("olu"))
        if self.matris:
            yak = sum(1 for v in self.matris.values() if v["yakalandi"])
            o.update(bozma=len(self.matris), yakalanan=yak, kacan=len(self.matris) - yak,
                     bagisiklik=round(100 * yak / len(self.matris), 1),
                     kritik_kacan=sum(1 for b in self.bozmalar if b["kritik"] and not self.matris[b["id"]]["yakalandi"]))
        kacan_ids = [b for b, v in (self.matris or {}).items() if not v["yakalandi"]]
        o["etkisiz"] = self.etkisiz_testler()
        o["karne"] = self.karne()
        o["ilk"] = self.ilk
        o["adimlar"] = {"saglik": bool(self.saglik), "sinama": bool(self.matris),
                        "asi": bool(self.matris) and not kacan_ids, "bakim": bool(self.bakim),
                        "asi_bekleyen": len(kacan_ids)}
        if self.bakim:
            o.update(bakim_gecen=self.bakim["gecen"], bakim_toplam=self.bakim["toplam"],
                     bakim_guncellenen=sum(1 for s in self.bakim["sonuclar"] if s.get("oneri", {}).get("onaylandi")),
                     bakim_beklenen=sum(1 for s in self.bakim["sonuclar"] if s["sinif"] == "beklenen"),
                     bakim_regresyon=sum(1 for s in self.bakim["sonuclar"] if s["sinif"] == "regresyon"))
        return o

    def rapor(self):
        o = self.ozet()
        s = [f"# Test dokümanı: {o['agent']} ({o['surum']})", "",
             f"Oluşturma: {time.strftime('%Y-%m-%d %H:%M')} · AjanSınav", ""]
        if "bagisiklik" in o:
            s += [f"**Yakalama oranı:** %{o['bagisiklik']} ({o['yakalanan']}/{o['bozma']} bozma yakalandı) · "
                  f"Bazen geçen test: {o.get('kararsiz', 0)} · Hiç kalmayan test: {o.get('olu', 0)}", ""]
        s += ["| Test | Ne kontrol ediyor | Beklentiler | Durum | Yakaladığı bozmalar |", "|---|---|---|---|---|"]
        for t in self.testler:
            bek = "; ".join(f"{b['tur']} `{b['deger']}`" + ("" if b.get("zorunlu", True) else " (yumuşak)") for b in t["beklentiler"])
            d = (self.saglik or {}).get(t["id"], {})
            durum = {"gecti": "✓ güvenilir", "kararsiz": "⚠ bazen geçiyor", "kaldi": "✗ hep kalıyor", "olu": "☠ hiç kalmıyor"}.get(d.get("durum"), "—")
            if t.get("guncelleme"):
                durum = "↻ " + t["guncelleme"]
            yak = [b for b, v in (self.matris or {}).items() if t["id"] in v["yakalayanlar"]]
            s.append(f"| {t['id']} | {t['ad']} | {bek} | {durum} | {len(yak)} |")
        if self.matris:
            kacan = [b for b in self.bozmalar if not self.matris[b["id"]]["yakalandi"]]
            s += ["", "## Testlerin yakalamadığı bozmalar", ""] + ([f"- {'**kritik** ' if b['kritik'] else ''}{b['aciklama']}" for b in kacan] or ["- Yok: her bozma en az bir test tarafından yakalandı."])
        olu = [t for t, v in (self.saglik or {}).items() if v["durum"] in ("olu", "kararsiz", "kaldi")]
        if olu:
            s += ["", "## Gözden geçirilmesi gereken testler", ""] + [
                f"- {t}: " + {"olu": "hiç kalmıyor (beklentisi ters çevrilince de geçiyor, hiçbir şey ölçmüyor)",
                              "kararsiz": f"bazen geçiyor ({self.saglik[t]['gecen']}/{self.saglik[t]['tekrar']} geçti)",
                              "kaldi": "hep kalıyor (ya agent ya testin beklentisi hatalı)"}[self.saglik[t]["durum"]]
                + (f" {self.saglik[t].get('neden')}" if self.saglik[t].get("neden") else "") + self._yerine_gecen(t) for t in olu]
        etkisiz = self.etkisiz_testler()
        if etkisiz:
            s += ["", "## Geçen ama hiçbir hatayı yakalamayan testler", "",
                  f"Bu testler her seferinde geçiyor ama agent'ı {len(self.matris)} farklı şekilde bozduğumuzda hiçbirinde kalmadılar. "
                  "Beklentileri muhtemelen çok gevşek (ör. hem doğru hem yanlış cevapta geçen bir kelime). Silinmedi, gözden geçirilmeli.", ""]
            s += [f"- {t}" for t in etkisiz]
        if self.bakim:
            s += ["", f"## Yeni sürüm: {self.bakim['surum']}", "", f"{self.bakim['gecen']}/{self.bakim['toplam']} test yeni sürümde de geçti.", ""]
            for x in self.bakim["sonuclar"]:
                ad = {"beklenen": "notta yazan değişiklik", "regresyon": "**gerçek hata (notta yok)**", "kararsiz": "bazen geçiyor",
                      "zaten_kaliyordu": "eski sürümde de kalıyordu"}[x["sinif"]]
                ek = " (güncelleme onaylandı)" if x.get("oneri", {}).get("onaylandi") else ""
                s.append(f"- {x['test']['id']}: {ad}{ek}. {x['neden']}")
            if self.bakim.get("olcmeyen"):
                s.append(f"- Not: {', '.join(self.bakim['olcmeyen'])} geçti ama bu test hiçbir şey ölçmüyor (1. adım); geçmesi kanıt sayılmaz.")
        return "\n".join(s) + "\n"

    def sifirla(self):
        hedef = self.proje / "testler"
        yedek = self.proje / "testler_orijinal"
        if yedek.is_dir():
            for p in hedef.glob("*.json"):
                p.unlink()
            for p in yedek.glob("*.json"):
                shutil.copy(p, hedef / p.name)
        self.yukle(self.proje)
