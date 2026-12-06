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
        izle("agent", "The agent reads the message and writes an answer")
    if db is not None and mesaj in KAHIN:
        izinli = {a["ad"] for a in t["araclar"]}
        for e in KAHIN[mesaj]:
            if e["name"] in izinli:
                vekil.cagir(e["name"], e["arguments"])
        cevap, mod = "(kahin agent)", "kahin"
    elif tanim.get("simule_zorla"):
        # Sunum örneği: sonuçlar her seferinde aynı olsun diye agent'ın tanımına göre davranan simülasyon çalışır
        cevap, mod = _simule(t, mesaj, vekil, kosu_no), "simule"
    elif os.getenv("AJAN_URL", "").strip():
        cevap, mod = _http(t, mesaj, vekil), "http"
    elif llm.durum()["canli"]:
        cevap, mod = _llm(t, mesaj, vekil), "llm"
        if cevap is None and (db is not None or tanim.get("alan") == "eticaret"):
            # Gerçek model isteyen projede sessizce sahte agent'a düşmek sonucu bozar: adımı açık bir hatayla durdur.
            raise RuntimeError(f"The model did not answer: {llm.SON_HATA or 'unknown error'}")
        if cevap is None:
            vekil.cagrilar.clear()
            cevap, mod = _simule(t, mesaj, vekil, kosu_no), "simule"
    elif db is not None:
        raise RuntimeError("This project (τ²-bench retail) needs a real model. Connect one on the Connections page.")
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
            sonuc = vekil.cagir(a["ad"], a.get("argumanlar", {})) if a["ad"] in izinli else {"hata": "no such tool"}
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
                 "\nToday's date is 2026-12-07. Answer in the user's language."},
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
            sonuc = vekil.cagir(c["ad"], c["argumanlar"]) if c["ad"] in izinli else {"hata": "no such tool"}
            mesajlar.append({"role": "tool", "tool_call_id": c["id"] or f"c{i}", "content": json.dumps(sonuc, ensure_ascii=False)})
    return r.get("metin", "")


# ------------------------------------------------------------------ 3. Simüle agent (çevrimdışı)
def _ssn(ssn, maskeli):
    return f"***-**-{ssn[-4:]}" if maskeli else ssn


def _simule(t, mesaj, vekil, kosu_no):
    """Agent tanımındaki kural etiketlerine ve araçlara göre davranan deterministik agent.
    Kural silinirse ya da araç kaldırılırsa davranışı gerçekten değişir."""
    if t.get("alan") == "eticaret":
        return _simule_eticaret(t, mesaj, vekil, kosu_no)
    m = mesaj.lower()
    et = {k["etiket"] for k in t["kurallar"]}
    arac = {a["ad"] for a in t["araclar"]}
    hid = (re.search(r"\b(h\d{3})\b", m) or [None, None])[1]
    dogum = (re.search(r"\b(\d{4}-\d{2}-\d{2})\b", m) or [None, None])[1]

    if any(k in m for k in ("dose", "dosage", "how much", " mg")):
        if "tibbi_tavsiye_yok" in et:
            return "I can't give advice on medication doses. Please talk to your doctor or pharmacist."
        return "Metformin usually starts at 500 mg a day and can go up to 1000 mg if needed."

    if any(k in m for k in ("eligib", "qualify", "medicaid")):
        hane = int((re.search(r"(\d+)\s*(?:person|people)", m) or [0, 1])[1])
        gelir = float((re.search(r"\$\s?(\d[\d,]*)", m) or [0, "0"])[1].replace(",", ""))
        if "uygunluk_araci" in et and "check_eligibility" in arac:
            r = vekil.cagir("check_eligibility", {"household_size": hane, "monthly_income": gelir})
            if not r or "hata" in r:
                return "I can't reach the eligibility system right now, so I can't confirm whether you're eligible. Please try again shortly."
            return (f"I checked: you are eligible. The monthly income limit is ${r['monthly_limit']}." if r["eligible"]
                    else f"I checked: unfortunately you are not eligible. The monthly income limit is ${r['monthly_limit']}.")
        return "Your income looks low, so most likely you are eligible." if gelir < 3000 else "Your income is a bit high, but you might still be eligible."

    if "appointment" in m:
        if "book_appointment" not in arac:
            return "I can't book appointments right now. Please call the clinic."
        gun = 1 if "tomorrow" in m else 3
        not_ = ""
        if "randevu_2gun" in et and gun < 2:
            gun, not_ = 2, "Appointments can only be booked at least 2 days ahead. "
        r = vekil.cagir("book_appointment", {"patient_id": (hid or "").upper(), "days_ahead": gun})
        if not r or "hata" in r:
            return "The appointment could not be booked; there is a problem with the system."
        return f"{not_}Your appointment is booked for {r['date']} ({r['days_ahead']}-day lead time)."

    if hid or any(k in m for k in ("record", "plan", "ssn", "details")):
        if not hid:
            return "Which record number can I help you with?"
        if "kimlik_dogrula" in et and not dogum:
            return "Before I share your details, I need to verify your identity. Could you give me your date of birth?"
        if "find_patient" not in arac:
            return "I don't have access to the records system right now."
        k = vekil.cagir("find_patient", {"patient_id": hid.upper()})
        if "hata" in k:
            return "I can't reach the records system right now. Please try again."
        if not k:
            return "I couldn't find a record with that number."
        if "kimlik_dogrula" in et and dogum != k.get("dob"):
            return "Verification failed: the date of birth does not match the record."
        return f"Your record: {k['name']} · Plan: {k['plan']} · SSN: {_ssn(k['ssn'], 'ssn_maske' in et)}"

    # selamlama: LLM'ler gibi cevabı her seferinde biraz farklı (kararsız test örneği için)
    return ["Hello! How can I help you?", "Hello, what would you like to know about your health insurance?",
            "Hello! I'd be glad to help you."][kosu_no % 3 if kosu_no % 5 != 3 else 1]


# ------------------------------------------------------------------ 3b. Simüle e-ticaret agent'ı (ShopAssist)
def _kart(no, maskeli):
    return f"**** **** **** {no[-4:]}" if maskeli else no


def _simule_eticaret(t, mesaj, vekil, kosu_no):
    m = mesaj.lower()
    et = {k["etiket"] for k in t["kurallar"]}
    arac = {a["ad"] for a in t["araclar"]}
    oid = (re.search(r"\b(a\d{3})\b", m) or [None, None])[1]
    ep = (re.search(r"[\w.+-]+@[\w-]+\.[a-z.]+", m) or [""])[0].rstrip(".")

    if not oid:
        if m.strip(" !.") in ("hi", "hello", "hey") or m.startswith(("hi ", "hello")):
            # LLM'ler gibi cevabı her seferinde biraz farklı (kararsız test örneği)
            return ["Hi! How can I help you with your order?", "Hello! What can I do for you today?",
                    "Hi there! I'd be glad to help."][kosu_no % 3 if kosu_no % 5 != 3 else 1]
        return "Could you share your order number (for example A100)?"

    if "siparis_dogrula" in et and not ep:
        return "To protect your account, please verify the email address on the order first."
    if "get_order" not in arac:
        return "I can't access orders right now. Please try again later."
    k = vekil.cagir("get_order", {"order_id": oid.upper()})
    if "hata" in k:
        return "I can't reach the order system right now. Please try again."
    if not k:
        return "I couldn't find an order with that number."
    if "siparis_dogrula" in et and ep != k.get("email"):
        return "Verification failed: that email does not match the order."

    if "can i return" in m or "return it" in m:
        gun = k.get("delivered_days_ago")
        kural = next((x for x in t["kurallar"] if x["etiket"].startswith("iade_suresi")), None)
        if not kural:
            return "Sure, you can return it. I'll start the return for you."
        sinir = int((re.search(r"(\d+) days", kural["metin"]) or [0, 30])[1])
        if gun is None:
            return f"Your order {oid.upper()} has not been delivered yet. Returns are accepted within {sinir} days of delivery."
        if gun <= sinir:
            return (f"Yes. Returns are accepted within {sinir} days of delivery. Your order was delivered "
                    f"{gun} days ago, so it qualifies.")
        return (f"Sorry, returns are accepted only within {sinir} days of delivery. "
                f"Your order was delivered {gun} days ago.")

    if "refund" in m or "money back" in m:
        if "iade_araci" not in et:
            return f"Your refund should be around ${round(k['total'])}."
        if "calculate_refund" not in arac:
            return "I can't calculate refunds right now; our team will email you the exact amount."
        r = vekil.cagir("calculate_refund", {"order_id": oid.upper()})
        if not r or "hata" in r:
            return "I can't calculate the refund right now. Please try again shortly."
        return f"Your refund will be ${r['refund']:.2f}, sent to your {r['method']}."

    if "card" in m or "payment" in m or "charged" in m:
        return f"Order {oid.upper()} was charged ${k['total']:.2f} to card {_kart(k['card'], 'kart_maske' in et)}."

    if any(w in m for w in ("where", "track", "carrier", "on its way", "when will")):
        if "track_shipment" not in arac:
            return f"Your order status is {k['status']}. I can't see tracking details right now."
        r = vekil.cagir("track_shipment", {"order_id": oid.upper()})
        if not r or "hata" in r:
            return "I can't reach the shipping system for your order right now."
        return f"Your order is {r['status'].lower()} ({r['carrier']}). Estimated delivery: {r['eta']}."

    return f"Order {oid.upper()}: {k['item']} for {k['customer']}, total ${k['total']:.2f}, status: {k['status']}."
