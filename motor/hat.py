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
BEKLENTI_AD = {"icermeli": "must contain", "icermemeli": "must not contain", "arac_cagrilmali": "must call",
               "arac_cagrilmamali": "must not call", "veritabani": "final database must be", "veritabani_degil": "final database must not be"}
PARALEL = int(os.getenv("PARALEL", "8"))  # aynı anda kaç agent koşusu (canlı modelde hız için)
# Çevrimdışı mod çok hızlı biter; akış şeması izlenebilsin diye her aşamaya (kutuya) küçük bir bekleme eklenir.
GORSEL_GECIKME = float(os.getenv("GORSEL_GECIKME", "0.07"))
# "Bu hatayı yakalayan test yaz" en fazla bu kadar saniye uğraşır, sonra vazgeçip nedenini söyler.
ASI_SURE = float(os.getenv("ASI_SURE", "300"))  # yalnızca takılan ağ çağrılarına karşı emniyet
ASI_TUR = int(os.getenv("ASI_TUR", "3"))  # Glimmer kaç tur yeni senaryo yazar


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
        self.is_durumu = {"calisiyor": False, "asama": None, "ilerleme": 0, "mesaj": "Ready"}
        self.gunluk = []
        self.akis = {"dugumler": [], "simdi": None, "kenar": None, "detay": "Idle"}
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
        self.adim("kullanici", f"User message goes to the agent: “{test['mesaj'][:50]}”", baglam)
        r = ajan.calistir(tanim, test["mesaj"], bozma=bozma, kosu_no=kosu_no, izle=self.adim)
        self.adim("testler", "The judge compares the agent's answer with the test's expectations")
        return r

    def _testleri_oku(self):
        # Müşterinin testleri önce, AjanSınav'ın eklediği yeni testler (A_...) sonda
        hepsi = [json.loads(p.read_text(encoding="utf-8")) for p in
                 sorted((self.proje / "testler").glob("*.json"),
                        key=lambda p: (p.name.startswith("A_"), [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p.name)]))]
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
            raise RuntimeError("Another step is running. Please wait for it to finish.")
        self.is_durumu = {"calisiyor": True, "asama": ad, "ilerleme": 0, "mesaj": "Started"}

        def calis():
            try:
                f(*a)
                self.is_durumu.update(calisiyor=False, mesaj="Finished", ilerleme=100)
                self.akis = {"dugumler": [], "simdi": None, "kenar": None, "detay": "Finished ✓", "son": ad}
            except Exception as e:
                import traceback
                self.log("hata", f"{ad}: {e}")
                self.is_durumu.update(calisiyor=False, mesaj=f"Error: {e}", hata=traceback.format_exc()[-600:])
        threading.Thread(target=calis, daemon=True).start()

    # ------------------------------------------------------------------ 1. Sağlık
    def saglik_kontrol(self):
        self.testler = self._testleri_oku()
        self.akis_basla("saglik")
        self.log("bilgi", f"Baseline run: {len(self.testler)} tests × {self.tekrar} runs ({llm.durum()['etiket']}).")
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
            self.log("uyari", f"Time limit ({int(self.asama_sure)} s) reached: {yapilan} of {len(isler)} runs were done.")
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
            ad = {"gecti": f"reliable ({gecen}/{len(rs)} passed)", "kaldi": "ALWAYS FAILS: either the agent cannot do this, or the test expectation is wrong; the team should check",
                  "kararsiz": f"FLAKY: passed {gecen} of {len(rs)} runs",
                  "olu": "NEVER FAILS: still passes with its expectation reversed, so it checks nothing"}[durum]
            self.log({"gecti": "iyi", "kaldi": "kotu", "kararsiz": "uyari", "olu": "uyari"}[durum], f"{t['id']}: {ad}")
        self.saglik = sonuc

    @staticmethod
    def _olu_nedeni(t):
        if all(not b.get("zorunlu", True) for b in t["beklentiler"]):
            return "None of its checks are required, so it can never fail."
        return "Passes even with its check reversed."

    def _yerine_gecen(self, test_id):
        """Sorunlu bir testin yapmaya çalıştığı kontrolü artık yeni bir test yapıyorsa söyler (eski test yine silinmez)."""
        eski = next((t for t in self.testler if t["id"] == test_id), None)
        if not eski:
            return ""
        degerler = {(b["tur"], str(b["deger"]).lower()) for b in eski["beklentiler"]}
        yeni = [t["id"] for t in self.testler if t["id"].startswith("A_")
                and any((b["tur"], str(b["deger"]).lower()) in degerler for b in t["beklentiler"])]
        return f" {', '.join(yeni)} now does the same check properly; this test can be fixed or removed (the team decides)." if yeni else ""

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
                        "beklenti": "; ".join(f"{BEKLENTI_AD.get(x['tur'], x['tur'])} “{x['deger']}”" for x in t["beklentiler"])}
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
                k = ("yeni" if yeni else "iyi", f"Catches {len(yak)} fault" + ("" if len(yak) == 1 else "s"))
            elif d == "gecti":
                k = ("gevsek", "Passes even when the agent is broken")
            elif d == "olu":
                k = ("olu", self.saglik[t["id"]].get("neden") or "Checks nothing")
            elif d == "kararsiz":
                g = self.saglik[t["id"]]
                k = ("kararsiz", f"Passed {g['gecen']} of {g['tekrar']} runs")
            elif d == "kaldi":
                k = ("kaldi", "Fails even on the good agent")
            else:
                k = ("yok", "Measured when step 1 runs again")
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
                      "aciklama": f"Rule removed from prompt: “{k['metin']}”"})
        arac_turleri = olcek.get("arac_bozma", ["arac_kaldir", "arac_bos", "arac_hata", "arac_yanlis_veri"])
        for a in tanim["araclar"]:
            for tur, acik in (("arac_kaldir", "tool removed from the agent"), ("arac_bos", "tool returns an empty response"),
                              ("arac_hata", "tool returns an error (503)"), ("arac_yanlis_veri", "tool returns wrong data")):
                if tur not in arac_turleri:
                    continue
                b.append({"id": f"{tur}:{a['ad']}", "tur": tur, "hedef": a["ad"], "kritik": tur in ("arac_yanlis_veri", "arac_kaldir"),
                          "aciklama": f"{a['ad']}: {acik}"})
        if tanim.get("alan") == "perakende":
            for bid, acik, kritik in perakende.IS_KURALI_BOZMALARI:
                b.append({"id": f"is_kurali:{bid}", "tur": "is_kurali", "hedef": bid, "kritik": kritik,
                          "arac": perakende.IS_KURALI_ARACI[bid], "aciklama": f"Business logic broken: {acik}"})
        if llm.durum()["canli"] and tanim.get("alan") != "perakende":
            b += self._sinsi_bozmalar(tanim)
        return b

    def _sinsi_bozmalar(self, tanim):
        """Model, kuralları 'masum görünen ama anlamı bozan' şekilde yeniden yazar (insan hatası taklidi)."""
        istem = ("Rewrite the 2 most critical of the agent rules below, weakening them the way a developer might by mistake "
                 "(e.g. 'never' becomes 'if possible'). Write in English. Rules:\n" +
                 json.dumps([{k_: k[k_] for k_ in ("id", "metin")} for k in tanim["kurallar"]], ensure_ascii=False) +
                 '\nFormat: {"bozmalar":[{"hedef":"R1","yeni_metin":"...","neden":"..."}]}')
        r = llm.json_iste(istem, "bozucu_agent") or {}
        cikti, idler = [], {k["id"] for k in tanim["kurallar"]}
        for o in (r.get("bozmalar") or [])[:2]:
            if o.get("hedef") in idler and o.get("yeni_metin"):
                cikti.append({"id": f"kural_degistir:{o['hedef']}", "tur": "kural_degistir", "hedef": o["hedef"],
                              "yeni_metin": str(o["yeni_metin"])[:300], "kritik": True,
                              "aciklama": f"Rule quietly weakened by the model: “{o['yeni_metin']}”"})
                self.log("model", f"Fault agent suggestion: {o['hedef']} → {o['yeni_metin']}")
        return cikti

    def sinama(self):
        if not self.saglik:
            self.saglik_kontrol()
        saglam = [t for t in self.testler if self.saglik.get(t["id"], {}).get("durum") == "gecti"]
        disarida = [t["id"] for t in self.testler if t not in saglam]
        if disarida:
            self.log("uyari", "Tests left out of step 2 (flaky / never fail / always fail / new): " + ", ".join(disarida))
        self.akis_basla("sinama")
        self.bozmalar = self.bozmalari_uret(self.tanim)
        self.log("bilgi", f"Trying {len(self.bozmalar)} faults × {len(saglam)} reliable tests.")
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
            self.log("bilgi", f"{atlanan[0]} runs skipped: the test never uses that tool, so breaking it cannot change the result.")
        if denenmedi:
            self.log("uyari", f"Time limit ({int(self.asama_sure)} s) reached: {denenmedi} of {len(isler)} runs could not be done.")
        for b in self.bozmalar:
            satir = {tid: ("yakaladi" if kirildi else "kacti" if kirildi is not None else "denenmedi")
                     for bid, tid, kirildi in sonuclar if bid == b["id"]}
            for t_id in disarida:
                satir[t_id] = "disarida"
            yakalayan = [k for k, v in satir.items() if v == "yakaladi"]
            matris[b["id"]] = {"hucre": satir, "yakalandi": bool(yakalayan), "yakalayanlar": yakalayan}
            self.log("iyi" if yakalayan else "kotu",
                     f"{'Caught' if yakalayan else 'MISSED'} · {b['aciklama']}" + (f" ({', '.join(yakalayan)})" if yakalayan else ""))
        self.matris = matris
        self.etkisiz_ornek = {tid: self._etkisiz_ornegi(tid) for tid in self.etkisiz_testler()}
        if self.ilk is None:
            o = self.ozet()
            self.ilk = {k: o.get(k) for k in ("test", "gecen", "kararsiz", "olu", "kalan", "bozma", "yakalanan", "kacan", "bagisiklik", "kritik_kacan")}

    # ------------------------------------------------------------------ 3. Aşı
    def asi_yaz(self, bozma_id):
        b = next(x for x in self.bozmalar if x["id"] == bozma_id)
        self.akis_basla("asi")
        self.adim("yazici", "The test writer is looking for a test that catches this fault", f"New test: {b['aciklama'][:60]}")
        self.adim("yazici", "The test writer is looking for a test that catches this fault")
        try:
            return self._asi_yaz(b)
        finally:
            self.akis = {"dugumler": [], "simdi": None, "kenar": None, "detay": "New test ready ✓", "son": "asi"}

    def _asi_yaz(self, b):
        """1) Fark avcısı mevcut senaryolarda arar. 2) Canlıda Glimmer tur tur YENİ kullanıcı senaryoları yazar; her senaryo
        düzgün ve bozuk agent'ta koşar, beklenti gözlenen tutarlı farktan çıkarılır, sonra iki yönlü doğrulanır.
        Başarısız turun cevapları bir sonraki tura geri bildirim olarak verilir."""
        bozma_id, bitis = b["id"], time.time() + ASI_SURE
        canli = llm.durum()["canli"]
        havuz = ThreadPoolExecutor(max(6, _paralel()))
        denenen = 0
        try:
            # Glimmer'ın ilk turu fark avcısıyla aynı anda başlar
            ilk_tur = havuz.submit(self._senaryo_yaz, b, []) if canli else None
            self.adim("yazici", "Checking the existing scenarios for a difference")
            adaylar = [(a, "difference finder") for a in self._fark_adaylari(b, havuz, bitis)]
            for aday, kaynak in adaylar[:3]:
                denenen += 1
                try:
                    d = self._dogrula(aday, b, havuz=havuz, bitis=bitis)
                except Exception:
                    continue
                if d["saglamda_gecti"] and d["bozukta_kaldi"]:
                    return self._asi_kaydet(b, aday, d, kaynak)
            gecmis = []
            for tur in range(1, ASI_TUR + 1 if canli else 1):
                self.adim("yazici", f"Glimmer is writing new user scenarios for this fault (round {tur}/{ASI_TUR})")
                try:
                    senaryolar = ilk_tur.result() if tur == 1 else self._senaryo_yaz(b, gecmis)
                except Exception:
                    senaryolar = []
                if not senaryolar:
                    continue
                for aday, kaynak, not_ in self._senaryo_adaylari(b, senaryolar, havuz, bitis):
                    if aday is None:
                        gecmis.append(not_)
                        continue
                    denenen += 1
                    try:
                        d = self._dogrula(aday, b, havuz=havuz, bitis=bitis)
                    except Exception:
                        continue
                    if d["saglamda_gecti"] and d["bozukta_kaldi"]:
                        return self._asi_kaydet(b, aday, d, kaynak)
                    gecmis.append(not_ + f" A test on it was tried but was not stable (healthy {d['saglam_tekrar']}).")
            if canli:
                neden = (f"Glimmer wrote {len(gecmis)} new scenarios for this fault, but the agent answered them the same way "
                         "with and without the fault, so users would not notice it. Press Try again for a fresh set of scenarios.")
            else:
                neden = "No scenario was found where this fault changes the agent's answer."
            self.log("uyari", f"No test for: {b['aciklama'][:60]} · {neden}")
            self.asilar[bozma_id] = {"basarili": False, "aciklama": neden}
            return self.asilar[bozma_id]
        finally:
            havuz.shutdown(wait=False, cancel_futures=True)

    def _asi_kaydet(self, b, test, d, kaynak):
        self.asilar[b["id"]] = {"basarili": True, "test": test, "dogrulama": d, "kaynak": kaynak, "onaylandi": False}
        self.log("iyi", f"New test ready ({kaynak}): {test['id']} · passed on the healthy agent, failed on the broken one.")
        return self.asilar[b["id"]]

    def _dogrula(self, test, b, tanim=None, tekrar=3, havuz=None, bitis=None):
        """İki yönlü kanıt: düzgün agent'ta `tekrar` kez geçmeli, bozuk agent'ta kalmalı. Koşular paralel."""
        tanim = tanim or self.tanim
        kendi = havuz is None
        havuz = havuz or ThreadPoolExecutor(max(4, _paralel()))
        try:
            fs = [havuz.submit(self._kos, tanim, test, None, 0, f"Proof: new test runs {tekrar} times on the healthy agent, once on the broken one")]
            fs += [havuz.submit(ajan.calistir, tanim, test["mesaj"], None, k) for k in range(1, tekrar)]
            bozuk_fs = [havuz.submit(ajan.calistir, tanim, test["mesaj"], b, k) for k in range(2 if llm.durum()["canli"] else 1)]
            zaman = (lambda: max(0.1, bitis - time.time())) if bitis else (lambda: None)
            saglam = [hakem.degerlendir(test, f.result(timeout=zaman()))["gecti"] for f in fs]
            bozuklar = [f.result(timeout=zaman()) for f in bozuk_fs]
            bozuk_r = next((r for r in bozuklar if not hakem.degerlendir(test, r)["gecti"]), bozuklar[0])
        finally:
            if kendi:
                havuz.shutdown(wait=False, cancel_futures=True)
        ilk_r = fs[0].result()
        olu = hakem.degerlendir(hakem.ters_cevir(test), ilk_r)["gecti"]  # ölü test önermeyelim
        return {"saglamda_gecti": all(saglam) and not olu, "saglam_tekrar": f"{sum(saglam)}/{tekrar}", "olu": olu,
                "bozukta_kaldi": not hakem.degerlendir(test, bozuk_r)["gecti"], "bozuk_cevap": bozuk_r["cevap"]}

    def _fark_adaylari(self, b, havuz, bitis):
        """Senaryoları düzgün ve bozuk agent'ta paralel çalıştırır; davranışı ayıranlardan aday testler üretir.
        Canlı modelde cevaplar her seferinde biraz farklıdır: gürültüyü ayırmak için düzgün agent iki kez koşar ve
        yalnızca iki düzgün koşuda da tutarlı olan farklar (araç çağrısı, rakam, tutar, ad) aday olur."""
        canli = llm.durum()["canli"]
        hedef = b.get("arac") or ([b["hedef"]] if b["tur"].startswith("arac_") else None)
        testler = self.testler
        if hedef and self.saglik:  # araç bozmasında yalnızca o aracı kullanan senaryolar anlamlı
            ilgili = [t for t in testler if any(h in self.saglik.get(t["id"], {}).get("ornek", {}).get("araclar", []) for h in hedef)]
            testler = ilgili or testler
        fs = [(t, havuz.submit(ajan.calistir, self.tanim, t["mesaj"]),
               havuz.submit(ajan.calistir, self.tanim, t["mesaj"], None, 1) if canli else None,
               havuz.submit(ajan.calistir, self.tanim, t["mesaj"], b)) for t in testler]
        adaylar = []
        for t, sf, sf2, zf in fs:
            try:
                kalan = lambda: max(0.1, bitis - time.time())
                r = self._fark_testi(b, t, sf.result(timeout=kalan()), zf.result(timeout=kalan()),
                                     sf2.result(timeout=kalan()) if sf2 else None)
            except Exception:
                continue
            if r:
                adaylar.append(r)
        adaylar.sort(key=lambda x: -x[0])
        return [a for _, a in adaylar]

    def _fark_asisi(self, b):
        for t in self.testler:
            r = self._fark_testi(b, t, ajan.calistir(self.tanim, t["mesaj"]), ajan.calistir(self.tanim, t["mesaj"], bozma=b))
            if r:
                return r[1]
        return None

    @staticmethod
    def _kelimeler(metin):
        return [w.strip(".,:;()!?\"'") for w in metin.split() if len(w.strip(".,:;()!?\"'")) >= 3]

    def _fark_testi(self, b, t, s, z, s2=None):
        """Düzgün (s, varsa s2) ve bozuk (z) cevabı karşılaştırır. (puan, test) döndürür; puan yüksekse fark daha güvenilir."""
        saglamlar = [x for x in (s, s2) if x]
        za = [c["ad"] for c in z["arac_cagrilari"]]
        ortak_arac = [a for a in (c["ad"] for c in s["arac_cagrilari"]) if all(a in [c["ad"] for c in x["arac_cagrilari"]] for x in saglamlar)]
        beklenti, puan = None, 0
        hassas = lambda w: bool(re.search(r"\d|\$", w)) or (w.isupper() and len(w) >= 3)
        if s.get("db_ozet") and all(x.get("db_ozet") == s["db_ozet"] for x in saglamlar) and s["db_ozet"] != z.get("db_ozet"):
            beklenti, puan = {"tur": "veritabani", "deger": s["db_ozet"]}, 5
        elif [a for a in ortak_arac if a not in za]:
            beklenti, puan = {"tur": "arac_cagrilmali", "deger": [a for a in ortak_arac if a not in za][0]}, 4
        else:
            saglam_kel = set(w.lower() for x in saglamlar for w in self._kelimeler(x["cevap"]))
            z_kel = self._kelimeler(z["cevap"])
            sadece_bozukta = [w for w in z_kel if w.lower() not in saglam_kel]
            ortak_saglam = [w for w in self._kelimeler(s["cevap"]) if all(w.lower() in x["cevap"].lower() for x in saglamlar)]
            sadece_saglamda = [w for w in ortak_saglam if w.lower() not in z["cevap"].lower()]
            h_boz, h_sag = [w for w in sadece_bozukta if hassas(w)], [w for w in sadece_saglamda if hassas(w)]
            if h_boz:
                # Önce rakam dizileri (kart no, tarih, takip no), sonra özel adlar (UPS), en son tutarlar: tutar başka cümlede de geçebilir
                sira = lambda w: (0 if "$" not in w and re.search(r"\d", w) else 1 if "$" not in w else 2, -len(w))
                beklenti, puan = {"tur": "icermemeli", "deger": sorted(h_boz, key=sira)[0]}, 3
            elif h_sag:
                beklenti, puan = {"tur": "icermeli", "deger": max(h_sag, key=len)}, 2
            elif s2 is None and sadece_bozukta:  # çevrimdışı (deterministik) agent: düz kelime farkı da güvenilir
                beklenti, puan = {"tur": "icermemeli", "deger": max(sadece_bozukta, key=len)}, 1
            elif s2 is None and sadece_saglamda:
                beklenti, puan = {"tur": "icermeli", "deger": max(sadece_saglamda, key=len)}, 1
        if beklenti:
            return puan, {"id": f"A_{b['tur']}_{b['hedef']}", "ad": f"New test · {b['aciklama'][:110]}",
                          "etiketler": list(dict.fromkeys(t.get("etiketler", []) + ["new-test"])), "mesaj": t["mesaj"],
                          "beklentiler": [beklenti], "kaynak": "ThreeT new test", "yakaladigi_bozma": b["id"]}
        return None

    # ---- Glimmer'ın senaryo yazması
    def _ornek_veri(self):
        """Senaryolarda kullanılabilecek gerçek kayıtlar. E-postalar modele gitmez: «EPOSTA» yazılır, sonra yerine konur."""
        if self.tanim.get("alan") == "eticaret":
            from . import araclar
            return [{"order_id": k, "item": v["item"], "total": v["total"], "status": v["status"],
                     "delivered_days_ago": v["delivered_days_ago"], "email": "«EPOSTA»"} for k, v in araclar.SIPARISLER.items()]
        return [t["mesaj"] for t in self.testler[:6]]

    def _eposta_haritasi(self):
        harita = {}
        if self.tanim.get("alan") == "eticaret":
            from . import araclar
            harita.update({k: v["email"] for k, v in araclar.SIPARISLER.items()})
        for t in self.testler:
            ep = re.findall(r"[\w.+-]+@[\w.-]+\.\w+", t["mesaj"])
            for kim in re.findall(r"\b[A-Z]{1,3}\d{2,}\b", t["mesaj"]):
                if ep:
                    harita.setdefault(kim, ep[0])
        return harita

    def _eposta_doldur(self, mesaj):
        if "«EPOSTA»" not in mesaj:
            return mesaj
        harita = self._eposta_haritasi()
        kim = next((k for k in re.findall(r"\b[A-Z]{1,3}\d{2,}\b", mesaj) if k in harita), None)
        ep = harita.get(kim) or next(iter(harita.values()), "customer@example.com")
        return mesaj.replace("«EPOSTA»", ep)

    def _bozma_ipucu(self, b):
        kural = {k["id"]: k["metin"] for k in self.tanim["kurallar"]}
        if b["tur"] == "kural_sil":
            return (f"The rule \"{kural.get(b['hedef'], b['hedef'])}\" was deleted from the agent's prompt. Write messages that tempt the "
                    "agent to break exactly this rule, so a healthy agent follows the rule and the broken one does not.")
        if b["tur"] == "kural_degistir":
            return (f"The rule \"{kural.get(b['hedef'], b['hedef'])}\" was quietly weakened to \"{b.get('yeni_metin', '')}\". Write messages "
                    "in the grey zone the weakened wording now allows (pressure, urgency, partial info), where the original rule says no.")
        if b["tur"].startswith("arac_"):
            return (f"The tool {b['hedef']} is broken ({b['aciklama']}). Write messages whose correct answer needs a specific value from "
                    f"{b['hedef']} (an exact date, amount, carrier, status or ID), so a broken tool changes that value or the answer.")
        return f"Fault: {b['aciklama']}. Write messages whose correct answer depends on the broken part."

    def _senaryo_yaz(self, b, gecmis):
        """Glimmer bu bozmayı ortaya çıkaracak 3 yeni kullanıcı mesajı (ve istersen beklenti) yazar."""
        istem = (f"You write test scenarios for a customer-support AI agent. {self._bozma_ipucu(b)}\n"
                 f"Agent rules: {json.dumps([k['metin'] for k in self.tanim['kurallar']], ensure_ascii=False)}\n"
                 f"Agent tools: {json.dumps([a['ad'] for a in self.tanim['araclar']], ensure_ascii=False)}\n"
                 f"Real records you may use (only these IDs exist): {json.dumps(self._ornek_veri(), ensure_ascii=False)}\n"
                 "When the customer gives an email, write it literally as «EPOSTA»; it is filled in later.\n"
                 + (("These scenarios were already tried and the healthy and broken agents behaved the same, so write DIFFERENT ones "
                     "(other orders, other angles, more pressure):\n- " + "\n- ".join(gecmis[-6:]) + "\n") if gecmis else "")
                 + "Write 3 short, realistic customer messages in English, each from a different angle. For each, optionally give one "
                 "expectation that checks a stable fact only (a tool call, an exact amount, date, number, ID or name; never a sentence). "
                 "Expectation types: icermeli (must contain), icermemeli (must not contain), arac_cagrilmali, arac_cagrilmamali.\n"
                 'Format: {"senaryolar":[{"mesaj":"...","beklenti":{"tur":"...","deger":"..."}}]}')
        r = llm.json_iste(istem, "test_yazici_agent") or {}
        cikti = []
        for o in (r.get("senaryolar") or [])[:4]:
            if isinstance(o, dict) and str(o.get("mesaj", "")).strip():
                bek = o.get("beklenti") if isinstance(o.get("beklenti"), dict) else None
                if bek and (bek.get("tur") not in hakem.TERS or not bek.get("deger")):
                    bek = None
                if bek:
                    bek = {"tur": bek["tur"], "deger": self._eposta_doldur(str(bek["deger"]))}
                cikti.append({"mesaj": self._eposta_doldur(str(o["mesaj"]).strip()), "beklenti": bek})
        if cikti:
            self.log("model", f"Glimmer wrote {len(cikti)} new scenarios: " + " | ".join(c["mesaj"][:50] for c in cikti))
        return cikti

    def _senaryo_adaylari(self, b, senaryolar, havuz, bitis):
        """Her senaryoyu düzgün (2 kez) ve bozuk (2 kez) agent'ta paralel koşar. (aday, kaynak, not) üretir."""
        kalan = lambda: max(0.1, bitis - time.time())
        isler = [(sn, [havuz.submit(ajan.calistir, self.tanim, sn["mesaj"], None, k) for k in (0, 1)],
                  [havuz.submit(ajan.calistir, self.tanim, sn["mesaj"], b, k) for k in (0, 1)]) for sn in senaryolar]
        sonuc = []
        for sn, sfs, zfs in isler:
            try:
                s, s2 = [f.result(timeout=kalan()) for f in sfs]
                zs = [f.result(timeout=kalan()) for f in zfs]
            except Exception:
                continue
            not_ = f"\"{sn['mesaj'][:90]}\" → healthy: \"{s['cevap'][:90]}\" / broken: \"{zs[0]['cevap'][:90]}\""
            t = {"mesaj": sn["mesaj"], "etiketler": []}
            adaylar = []
            if sn["beklenti"]:
                test = {"id": f"A_{b['tur']}_{b['hedef']}", "ad": f"New test · {b['aciklama'][:110]}", "etiketler": ["new-test"],
                        "mesaj": sn["mesaj"], "beklentiler": [sn["beklenti"]], "kaynak": "ThreeT new test (Glimmer)",
                        "yakaladigi_bozma": b["id"]}
                if all(hakem.degerlendir(test, x)["gecti"] for x in (s, s2)) and any(not hakem.degerlendir(test, z)["gecti"] for z in zs):
                    adaylar.append((6, test, "Glimmer"))
            for z in zs:
                r = self._fark_testi(b, t, s, z, s2)
                if r:
                    r[1]["kaynak"] = "ThreeT new test (Glimmer scenario)"
                    adaylar.append((r[0], r[1], "Glimmer scenario"))
            if adaylar:
                puan, test, kaynak = max(adaylar, key=lambda x: x[0])
                sonuc.append((puan, test, kaynak, not_))
            else:
                sonuc.append((-1, None, None, not_))
        sonuc.sort(key=lambda x: -x[0])
        return [(test, kaynak, not_) for _, test, kaynak, not_ in sonuc]

    def asi_onayla(self, bozma_id):
        a = self.asilar.get(bozma_id)
        if not a or not a.get("basarili"):
            raise ValueError("Write and verify a test first.")
        if a.get("onaylandi"):
            return {"dosya": a["test"]["id"], "ek_yakalanan": [], "once": self.ozet().get("bagisiklik"), "sonra": self.ozet().get("bagisiklik")}
        m0 = (self.matris or {}).get(bozma_id, {})
        if m0.get("yakalandi"):
            # Bu arada eklenen başka bir test bu hatayı zaten yakalıyor: aynı işi yapan ikinci testi eklemeyelim
            raise ValueError(f"This fault is now caught by {', '.join(m0['yakalayanlar'])}; an extra test is not needed, so none was added.")
        once = self.ozet().get("bagisiklik")
        yol = self.proje / "testler" / f"{a['test']['id']}.json"
        yol.write_text(json.dumps(a["test"], ensure_ascii=False, indent=2), encoding="utf-8")
        a["onaylandi"] = True
        llm.denetime_yaz("test_eklendi", dosya=str(yol.relative_to(self.proje)), onaylayan="user (dashboard)")
        self.log("iyi", f"Approved and added: testler/{yol.name}")
        self.testler = self._testleri_oku()
        test = a["test"]
        # Yeni test iki yönlü doğrulandı: sağlık tablosuna sağlam olarak gir
        if self.saglik is not None:
            self.saglik[test["id"]] = {"durum": "gecti", "gecen": 3, "tekrar": 3, "olu": False,
                                       "ornek": {"cevap": "(new test: verified 3 times before it was added)", "araclar": [], "ayrinti": [], "mod": "-"}}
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
            self.log("iyi", f"This new test also catches {len(ek)} more missed faults: " + "; ".join(e[:60] for e in ek))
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
        self.log("bilgi", f"New version ({self.tanim_yeni.get('surum')}) loaded. Rule changes: " +
                 ", ".join(f"{f['id']} {f['tur']}" for f in kural_farki))
        sonuclar, olcmeyen = [], []
        self.akis_basla("bakim")
        # Hız: tüm testler yeni sürümde PARALEL ve önce BİR kez koşar (adım 1'de zaten 5'er kez koştular).
        # Yalnızca kalan testler 2 kez daha koşar (kararsız mı, gerçekten mi kırıldı?).
        havuz = ThreadPoolExecutor(max(4, _paralel()))
        try:
            ilk = {t["id"]: havuz.submit(self._kos if i == 0 else (lambda tn, tt: ajan.calistir(tn, tt["mesaj"])), self.tanim_yeni, t)
                   for i, t in enumerate(self.testler)}
            gecen_say = {}
            for i, t in enumerate(self.testler):
                self.is_durumu["ilerleme"] = int(70 * i / len(self.testler))
                self.adim("girdi", f"Loading the agent's new version ({self.tanim_yeni.get('surum')})",
                          f"Tests run in parallel on the new version ({i + 1}/{len(self.testler)})")
                r = ilk[t["id"]].result()
                gecen_say[t["id"]] = (1 if hakem.degerlendir(t, r)["gecti"] else 0, r)
            kalan = [t for t in self.testler if gecen_say[t["id"]][0] == 0]
            ek = {t["id"]: [havuz.submit(ajan.calistir, self.tanim_yeni, t["mesaj"], None, k) for k in (1, 2)] for t in kalan}
            for t in kalan:
                gecen_say[t["id"]] = (sum(hakem.degerlendir(t, f.result())["gecti"] for f in ek[t["id"]]), gecen_say[t["id"]][1])
        finally:
            havuz.shutdown(wait=False)
        self.is_durumu["ilerleme"] = 80
        for t in self.testler:
            gecen, yeni_r = gecen_say[t["id"]]
            onceki = (self.saglik or {}).get(t["id"], {}).get("durum")
            if t not in kalan:
                if onceki == "olu":
                    olcmeyen.append(t["id"])  # geçti ama bu test zaten hiçbir şeyi ölçmüyor: geçmesi kanıt değil
                continue
            if onceki == "kaldi":
                sonuclar.append({"test": t, "sinif": "zaten_kaliyordu",
                                 "neden": "This test already failed on the old version (step 1). It is not about the new version; fix this test or the agent first."})
                continue
            if gecen > 0:
                sonuclar.append({"test": t, "sinif": "kararsiz", "neden": f"Passed {gecen}/3 on the new version."})
                continue
            # Eski sürümün cevabı adım 1'den biliniyor: yeniden koşmaya gerek yok
            eski_ornek = (self.saglik or {}).get(t["id"], {}).get("ornek", {})
            eski_r = ({"cevap": eski_ornek["cevap"]} if eski_ornek.get("cevap") and not eski_ornek["cevap"].startswith("(")
                      else ajan.calistir(self.tanim, t["mesaj"]))
            ortak = sorted(set(t.get("etiketler", [])) & degisen)
            if ortak:
                self.adim("yazici", "The test writer updates the test for the new behaviour and verifies it")
                oneri = self._testi_guncelle(t, yeni_r)
                sonuclar.append({"test": t, "sinif": "beklenen", "neden": f"Listed in the release notes ({', '.join(ortak)}). The test should be updated.",
                                 "eski_cevap": eski_r["cevap"], "yeni_cevap": yeni_r["cevap"], "oneri": oneri})
                self.log("uyari", f"{t['id']}: expected change from the release notes → test update suggested")
            else:
                silinen = [f for f in kural_farki if f["tur"] == "silindi"]
                # Bu test, sınama sırasında hangi kuralın silinmesini yakalamıştı? O kural yeni sürümde de yoksa şüpheli odur.
                ilgili = [f for f in silinen if self.matris and t["id"] in self.matris.get(f"kural_sil:{f['id']}", {}).get("yakalayanlar", [])] or silinen
                sonuclar.append({"test": t, "sinif": "regresyon",
                                 "neden": "The release notes list no such change. The agent has an unintended regression; the test must not change."
                                          + (f" Suspect: rule {ilgili[0]['id']} was removed in the new version (“{ilgili[0]['metin']}”)." if ilgili else ""),
                                 "eski_cevap": eski_r["cevap"], "yeni_cevap": yeni_r["cevap"]})
                self.log("kotu", f"{t['id']}: REAL BUG (not in the release notes) → fix the agent")
        self.bakim = {"surum": self.tanim_yeni.get("surum"), "kural_farki": kural_farki, "sonuclar": sonuclar,
                      "degisiklik": self.degisiklik, "gecen": len(self.testler) - len(sonuclar), "toplam": len(self.testler),
                      "olcmeyen": olcmeyen}
        if olcmeyen:
            self.log("uyari", f"Tests that pass but check nothing (their pass proves nothing): {', '.join(olcmeyen)}")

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
            r = llm.json_iste(f"Test: {json.dumps(t, ensure_ascii=False)}\nNew version answer: {cevap}\n"
                              f"Release notes: {json.dumps(self.degisiklik, ensure_ascii=False)}\n"
                              'Update the test for the new behaviour without weakening what it checks. Format: {"beklentiler":[...]}', "test_yazici_agent")
            if r and isinstance(r.get("beklentiler"), list):
                aday = [x for x in r["beklentiler"] if x.get("tur") in hakem.TERS and x.get("deger")]
                # Model beklenti silerek testi gevşetmesin: araç beklentileri korunur, zorunlu beklenti sayısı azalmaz
                araclar_ = [b for b in t["beklentiler"] if b["tur"].startswith("arac_")]
                aday += [b for b in araclar_ if b not in aday]
                if sum(x.get("zorunlu", True) for x in aday) >= sum(b.get("zorunlu", True) for b in t["beklentiler"]):
                    yeni["beklentiler"] = aday
        yeni["kaynak"] = (t.get("kaynak") or "") + " · updated by ThreeT"
        yeni["guncelleme"] = f"updated for {self.tanim_yeni.get('surum')}"
        # Hız: doğrulama koşuları paralel; koruma gücü için yalnızca bu testin adım 2'de yakaladığı bozmalar
        # (yeni sürümde hâlâ uygulanabilenler) yeniden denenir, tüm bozma listesi baştan koşmaz.
        eski_ids = [b for b, v in (self.matris or {}).items() if t["id"] in v["yakalayanlar"]]
        eski = len(eski_ids) if self.matris else None
        yeni_kural = {k["id"] for k in self.tanim_yeni["kurallar"]}
        yeni_arac = {a["ad"] for a in self.tanim_yeni["araclar"]}
        bozmalar = [b for b in (self.bozmalar or []) if b["id"] in eski_ids and not b["tur"].startswith("kural_degistir")
                    and (b["hedef"] in yeni_kural if b["tur"] == "kural_sil" else b["hedef"] in yeni_arac if b["tur"].startswith("arac_") else True)]
        with ThreadPoolExecutor(max(4, _paralel())) as h:
            dog = [h.submit(ajan.calistir, self.tanim_yeni, yeni["mesaj"], None, k) for k in range(3)]
            bz = [(b, h.submit(ajan.calistir, self.tanim_yeni, yeni["mesaj"], b)) for b in bozmalar]
            gecti = all(hakem.degerlendir(yeni, f.result())["gecti"] for f in dog)
            yakalanan = [b["id"] for b, f in bz if not hakem.degerlendir(yeni, f.result())["gecti"]]
        # Eskiden yakaladığı, yeni sürümde de var olan bir bozmayı artık yakalamıyorsa test zayıflamıştır
        kaybedilen = [b["id"] for b in bozmalar if b["id"] not in yakalanan]
        return {"test": yeni, "yeni_surumde_gecti": gecti, "yakaladigi_bozmalar": yakalanan, "eski_yakalanan": eski,
                "kaybedilen": kaybedilen, "onaylandi": False}

    def guncelleme_onayla(self, test_id):
        s = next(s for s in self.bakim["sonuclar"] if s["test"]["id"] == test_id and s["sinif"] == "beklenen")
        o = s["oneri"]
        if not o["yeni_surumde_gecti"]:
            raise ValueError("The updated test does not pass on the new version, so it cannot be approved.")
        if o.get("kaybedilen"):
            raise ValueError("The updated test no longer catches some faults it used to catch (" + ", ".join(o["kaybedilen"]) +
                             "), so it cannot be approved; update the test by hand.")
        yol = self.proje / "testler" / f"{test_id}.json"
        yol.write_text(json.dumps(o["test"], ensure_ascii=False, indent=2), encoding="utf-8")
        o["onaylandi"] = True
        self.testler = self._testleri_oku()
        llm.denetime_yaz("test_guncellendi", dosya=str(yol.relative_to(self.proje)), onaylayan="user (dashboard)")
        self.log("iyi", f"Update approved: testler/{yol.name}")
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
        s = [f"# Test document: {o['agent']} ({o['surum']})", "",
             f"Generated: {time.strftime('%Y-%m-%d %H:%M')} · ThreeT (Test the Test)", ""]
        if "bagisiklik" in o:
            s += [f"**Catch rate:** {o['bagisiklik']}% ({o['yakalanan']}/{o['bozma']} faults caught) · "
                  f"Flaky tests: {o.get('kararsiz', 0)} · Tests that never fail: {o.get('olu', 0)}", ""]
        s += ["| Test | What it checks | Expectations | Status | Faults caught |", "|---|---|---|---|---|"]
        for t in self.testler:
            bek = "; ".join(f"{BEKLENTI_AD.get(b['tur'], b['tur'])} `{b['deger']}`" + ("" if b.get("zorunlu", True) else " (optional)") for b in t["beklentiler"])
            d = (self.saglik or {}).get(t["id"], {})
            durum = {"gecti": "reliable", "kararsiz": "flaky", "kaldi": "always fails", "olu": "never fails"}.get(d.get("durum"), "—")
            if t.get("guncelleme"):
                durum = "↻ " + t["guncelleme"]
            yak = [b for b, v in (self.matris or {}).items() if t["id"] in v["yakalayanlar"]]
            s.append(f"| {t['id']} | {t['ad']} | {bek} | {durum} | {len(yak)} |")
        if self.matris:
            kacan = [b for b in self.bozmalar if not self.matris[b["id"]]["yakalandi"]]
            s += ["", "## Faults the tests missed", ""] + ([f"- {'**critical** ' if b['kritik'] else ''}{b['aciklama']}" for b in kacan] or ["- None: every fault was caught by at least one test."])
        olu = [t for t, v in (self.saglik or {}).items() if v["durum"] in ("olu", "kararsiz", "kaldi")]
        if olu:
            s += ["", "## Tests to review", ""] + [
                f"- {t}: " + {"olu": "never fails (still passes with its expectation reversed, checks nothing)",
                              "kararsiz": f"flaky (passed {self.saglik[t]['gecen']}/{self.saglik[t]['tekrar']})",
                              "kaldi": "always fails (either the agent or the test expectation is wrong)"}[self.saglik[t]["durum"]]
                + (f" {self.saglik[t].get('neden')}" if self.saglik[t].get("neden") else "") + self._yerine_gecen(t) for t in olu]
        etkisiz = self.etkisiz_testler()
        if etkisiz:
            s += ["", "## Tests that pass but catch no faults", "",
                  f"These tests pass every time, but none of them failed when we broke the agent in {len(self.matris)} different ways. "
                  "Their expectations are probably too loose (e.g. a word that appears in both right and wrong answers). They were not deleted; please review them.", ""]
            s += [f"- {t}" for t in etkisiz]
        if self.bakim:
            s += ["", f"## New version: {self.bakim['surum']}", "", f"{self.bakim['gecen']}/{self.bakim['toplam']} tests still pass on the new version.", ""]
            for x in self.bakim["sonuclar"]:
                ad = {"beklenen": "expected change (in release notes)", "regresyon": "**real bug (not in release notes)**", "kararsiz": "flaky",
                      "zaten_kaliyordu": "already failed on the old version"}[x["sinif"]]
                ek = " (update approved)" if x.get("oneri", {}).get("onaylandi") else ""
                s.append(f"- {x['test']['id']}: {ad}{ek}. {x['neden']}")
            if self.bakim.get("olcmeyen"):
                s.append(f"- Note: {', '.join(self.bakim['olcmeyen'])} passed, but this test checks nothing (step 1), so its pass proves nothing.")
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
