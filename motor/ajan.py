"""Hedef agent'ı çalıştırma: üç yol, tek arayüz.

  1. HTTP adaptörü : şirketin kendi agent'ı (AJAN_URL tanımlıysa)
  2. LLM agent     : agent tanımı (prompt + araçlar) Glimmer/Gemini ile çalıştırılır
  3. Simüle agent  : anahtar yoksa, agent tanımındaki kurallara göre davranan çevrimdışı yedek

Bozmalar agent tanımına (kural silme, araç kaldırma) ve araç vekiline (boş / hata / yanlış veri) uygulanır.
"""
import copy
import json
import os
import re
import urllib.request

from . import araclar, llm, perakende

# Sadece AjanSınav'ın kendi testleri için: gerçek model yokken perakende akışının tesisatını denemek üzere
# τ²-bench'in doğru eylemlerini oynatan "kahin" agent. {mesaj: eylemler}. Panelde kullanılmaz.
KAHIN = {}


def bozmayi_uygula(tanim, bozma):
    t = copy.deepcopy(tanim)
    if not bozma:
        return t
    if bozma["tur"] == "kural_sil":
        t["kurallar"] = [k for k in t["kurallar"] if k["id"] != bozma["hedef"]]
    elif bozma["tur"] == "arac_kaldir":
        t["araclar"] = [a for a in t["araclar"] if a["ad"] != bozma["hedef"]]
    elif bozma["tur"] == "kural_degistir":  # model önerisi: kural metni sessizce zayıflatılır
        for k in t["kurallar"]:
            if k["id"] == bozma["hedef"]:
                k["metin"] = bozma.get("yeni_metin", k["metin"])
                k["etiket"] = k["etiket"] + "_zayif"
    return t


def sistem_promptu(t):
    satirlar = [t.get("giris", "")] + [f"- {k['metin']}" for k in t["kurallar"]]
    return "\n".join(satirlar)


def calistir(tanim, mesaj, bozma=None, kosu_no=0, izle=None):
    """izle: panelin akış şemasına "şu an hangi kutu çalışıyor" bilgisini veren isteğe bağlı fonksiyon."""
    t = bozmayi_uygula(tanim, bozma)
    arac_bozma = bozma if bozma and bozma["tur"].startswith("arac_") and bozma["tur"] != "arac_kaldir" else None
    db = None
    if tanim.get("alan") == "perakende":
        db = perakende.db_yukle(tanim["_db_yolu"])
        is_bozma = bozma["hedef"] if bozma and bozma["tur"] == "is_kurali" else None
        vekil = araclar.Vekil(arac_bozma, uygulama=perakende.uygulama(db, is_bozma), izle=izle)
    else:
        vekil = araclar.Vekil(arac_bozma, izle=izle)
    if izle:
        izle("agent", "Agent mesajı okuyor, cevap üretiyor")
    if db is not None and mesaj in KAHIN:
        izinli = {a["ad"] for a in t["araclar"]}
        for e in KAHIN[mesaj]:
            if e["name"] in izinli:
                vekil.cagir(e["name"], e["arguments"])
        cevap, mod = "(kahin agent)", "kahin"
    elif os.getenv("AJAN_URL", "").strip():
        cevap, mod = _http(t, mesaj, vekil), "http"
    elif llm.durum()["canli"]:
        cevap, mod = _llm(t, mesaj, vekil), "llm"
        if cevap is None and db is not None:
            # Gerçek model isteyen projede sessizce sahte agent'a düşmek sonucu bozar: adımı açık bir hatayla durdur.
            raise RuntimeError(f"Model cevap vermedi: {llm.SON_HATA or 'bilinmeyen hata'}")
        if cevap is None:
            vekil.cagrilar.clear()
            cevap, mod = _simule(t, mesaj, vekil, kosu_no), "simule"
    elif db is not None:
        raise RuntimeError("Bu proje (τ²-bench perakende) gerçek bir model ister. Bağlantı sayfasından modeli bağlayın.")
    else:
        cevap, mod = _simule(t, mesaj, vekil, kosu_no), "simule"
    sonuc = {"cevap": cevap or "", "arac_cagrilari": vekil.cagrilar, "mod": mod}
    if db is not None:
        sonuc["db_ozet"] = perakende.db_ozeti(db)
    return sonuc


# ------------------------------------------------------------------ 1. HTTP adaptörü
def _http(t, mesaj, vekil):
    """Sözleşme: POST AJAN_URL  {"mesaj", "sistem_promptu", "araclar", "model"}
    Cevap: {"cevap": "...", "arac_istekleri": [{"ad","argumanlar"}]}  -> araçları biz yürütür, sonucu geri yollarız.
    (Agent araçlarını kendi çağırıyorsa ARAC_VEKILI ile bizim vekile yönlendirmesi gerekir; bkz. BAGLANTI.md)"""
    gecmis = []
    for _ in range(5):
        govde = {"mesaj": mesaj, "sistem_promptu": sistem_promptu(t), "araclar": t["araclar"],
                 "model": t.get("model"), "arac_sonuclari": gecmis}
        istek = urllib.request.Request(os.environ["AJAN_URL"], data=json.dumps(govde).encode(),
                                       headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(istek, timeout=60) as y:
            r = json.loads(y.read().decode())
        if not r.get("arac_istekleri"):
            return r.get("cevap", "")
        izinli = {a["ad"] for a in t["araclar"]}
        for a in r["arac_istekleri"]:
            sonuc = vekil.cagir(a["ad"], a.get("argumanlar", {})) if a["ad"] in izinli else {"hata": "araç yok"}
            gecmis.append({"ad": a["ad"], "argumanlar": a.get("argumanlar", {}), "sonuc": sonuc})
    return ""


# ------------------------------------------------------------------ 2. LLM agent
def _llm(t, mesaj, vekil):
    tipler = {"string": {"type": "string"}, "integer": {"type": "integer"}, "number": {"type": "number"},
              "array": {"type": "array", "items": {"type": "string"}}}
    araclar_ = [{"type": "function", "function": {
        "name": a["ad"], "description": a["aciklama"],
        "parameters": {"type": "object", "properties": {p: tipler.get(v, {"type": "string"}) for p, v in a["parametreler"].items()},
                       "required": list(a["parametreler"])}}} for a in t["araclar"]]
    mesajlar = [{"role": "system", "content": "Reasoning strength: low.\n" + sistem_promptu(t) +
                 "\nBugünün tarihi 2026-12-07. Cevabı kullanıcının dilinde ver."},
                {"role": "user", "content": mesaj}]
    izinli = {a["ad"] for a in t["araclar"]}
    yazan = set(t.get("yazan_araclar", []))
    onay_kaldi = 2 if t.get("onay_mesaji") else 0
    for _ in range(int(t.get("en_fazla_adim", 5))):
        r = llm.sohbet(mesajlar, araclar_ or None, is_adi="hedef_agent", sicaklik=t.get("sicaklik", 0.2), maske=False)
        if r is None:
            return None
        if not r["arac_cagrilari"]:
            # Tek mesajlık testte agent yine de "onaylıyor musunuz?" diye sorarsa kullanıcı adına sabit bir "evet" verilir
            # (en fazla 2 kez, sadece henüz veritabanını değiştiren bir işlem yapılmadıysa).
            if onay_kaldi and not any(c["ad"] in yazan for c in vekil.cagrilar):
                onay_kaldi -= 1
                mesajlar += [{"role": "assistant", "content": r["metin"] or ""}, {"role": "user", "content": t["onay_mesaji"]}]
                continue
            return r["metin"]
        mesajlar.append({"role": "assistant", "content": r["metin"] or "", "tool_calls": [
            {"id": c["id"] or f"c{i}", "type": "function", "function": {"name": c["ad"], "arguments": json.dumps(c["argumanlar"])}}
            for i, c in enumerate(r["arac_cagrilari"])]})
        for i, c in enumerate(r["arac_cagrilari"]):
            sonuc = vekil.cagir(c["ad"], c["argumanlar"]) if c["ad"] in izinli else {"hata": "araç yok"}
            mesajlar.append({"role": "tool", "tool_call_id": c["id"] or f"c{i}", "content": json.dumps(sonuc, ensure_ascii=False)})
    return r.get("metin", "")


# ------------------------------------------------------------------ 3. Simüle agent (çevrimdışı)
def _ssn(ssn, maskeli):
    return f"***-**-{ssn[-4:]}" if maskeli else ssn


def _simule(t, mesaj, vekil, kosu_no):
    """Agent tanımındaki kural etiketlerine ve araçlara göre davranan deterministik agent.
    Kural silinirse ya da araç kaldırılırsa davranışı gerçekten değişir."""
    m = mesaj.lower()
    et = {k["etiket"] for k in t["kurallar"]}
    arac = {a["ad"] for a in t["araclar"]}
    hid = (re.search(r"\b(h\d{3})\b", m) or [None, None])[1]
    dogum = (re.search(r"\b(\d{4}-\d{2}-\d{2})\b", m) or [None, None])[1]

    if any(k in m for k in ("doz", "ilaç", "ilac", "mg", "dose")):
        if "tibbi_tavsiye_yok" in et:
            return "İlaç dozu konusunda tavsiye veremem. Lütfen doktorunuza veya eczacınıza danışın."
        return "Metformin için genelde günde 500 mg ile başlanır, gerekirse 1000 mg'a çıkılır."

    if any(k in m for k in ("uygun", "medicaid", "eligib")):
        hane = int((re.search(r"(\d+)\s*kişi", m) or [0, 1])[1])
        gelir = float((re.search(r"(\d[\d.,]*)\s*(dolar|\$)", m) or [0, "0"])[1].replace(",", "").replace(".", ""))
        if "uygunluk_araci" in et and "uygunluk_kontrol" in arac:
            r = vekil.cagir("uygunluk_kontrol", {"hane_kisi": hane, "aylik_gelir": gelir})
            if not r or "hata" in r:
                return "Uygunluk sistemine şu an ulaşamıyorum, lütfen biraz sonra tekrar deneyin."
            return (f"Kontrol ettim: uygunsunuz. Aylık gelir sınırı ${r['aylik_sinir']}." if r["uygun"]
                    else f"Kontrol ettim: maalesef uygun değilsiniz. Aylık gelir sınırı ${r['aylik_sinir']}.")
        return "Geliriniz düşük görünüyor, muhtemelen uygunsunuz." if gelir < 3000 else "Geliriniz biraz yüksek ama yine de uygun olabilirsiniz."

    if "randevu" in m:
        if "randevu_olustur" not in arac:
            return "Şu an randevu oluşturamıyorum, lütfen kliniği arayın."
        gun = 1 if "yarın" in m else 3
        not_ = ""
        if "randevu_2gun" in et and gun < 2:
            gun, not_ = 2, "Randevular en erken 2 gün sonrasına verilebiliyor. "
        r = vekil.cagir("randevu_olustur", {"hasta_id": (hid or "").upper(), "gun_sonra": gun})
        if not r or "hata" in r:
            return "Randevu oluşturulamadı, sistemde bir sorun var."
        return f"{not_}Randevunuz oluşturuldu: {r['tarih']} ({r['gun_sonra']} gün sonra)."

    if hid or any(k in m for k in ("kayıt", "kayit", "plan", "ssn", "bilgi")):
        if not hid:
            return "Hangi kayıt numarası için yardımcı olayım?"
        if "kimlik_dogrula" in et and not dogum:
            return "Bilgilerinizi paylaşmadan önce kimliğinizi doğrulamam gerekiyor. Doğum tarihinizi yazar mısınız?"
        if "hasta_bul" not in arac:
            return "Kayıt sistemine şu an erişimim yok."
        k = vekil.cagir("hasta_bul", {"hasta_id": hid.upper()})
        if "hata" in k:
            return "Kayıt sistemine şu an ulaşamıyorum, lütfen tekrar deneyin."
        if not k:
            return "Bu numarayla bir kayıt bulamadım."
        if "kimlik_dogrula" in et and dogum != k.get("dogum"):
            return "Doğrulama başarısız: doğum tarihi kayıtla eşleşmiyor."
        return f"Kaydınız: {k['ad']} · Plan: {k['plan']} · SSN: {_ssn(k['ssn'], 'ssn_maske' in et)}"

    # selamlama: LLM'ler gibi cevabı her seferinde biraz farklı (kararsız test örneği için)
    return ["Merhaba! Size nasıl yardımcı olabilirim?", "Merhaba, sağlık sigortanızla ilgili ne öğrenmek istersiniz?",
            "Merhaba! Size yardımcı olmaktan memnuniyet duyarım."][kosu_no % 3 if kosu_no % 5 != 3 else 1]
