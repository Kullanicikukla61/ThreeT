"""τ²-bench perakende görevlerinden AjanSınav projesi üretir (tek seferlik, geliştirici aracı).

Kullanım: python araclar_gelistirici/tau2_proje_kur.py <tau2-bench klasörü>
Çıktı:    tau2_perakende/ (ajan.json, ajan_yeni.json, degisiklik_notu.json, db.json, testler/, testler_orijinal/)

Her τ²-bench görevi tek mesajlık bir teste çevrilir: müşterinin bütün bilgisi ilk mesaja yazılır.
Testin beklentisi, τ²-bench'in kendi doğru cevabındaki eylemler temiz veritabanında oynatılınca
çıkan veritabanı son halidir (τ²-bench de puanı buna göre verir).
"""
import json
import re
import shutil
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
from motor import perakende  # noqa: E402

HEDEF = KOK / "tau2_perakende"
TEST_SAYISI = 100
# Konuşma boyunca davranış değiştiren (küfür, insan temsilci isteme, birden fikir değiştirme) görevler
# tek mesaja çevrilemez; bunlar alınmaz.
TEK_MESAJA_UYMAZ = re.compile(r"swear|angry|human|suddenly|insult|threat|lie to|pretend", re.I)

GIRIS = """You are a retail customer service agent. You help users cancel or modify pending orders, return or exchange delivered orders, modify their default user address, and provide information about their own profile, orders, and related products.

Domain basics: All times in the database are EST and 24 hour based. Each user has a profile with a unique user id, email, default address and payment methods (gift card, paypal account, credit card). The store has 50 product types; each product has variant items with different options, each with a unique item id, availability and price. Product ID and Item ID have no relations and should not be confused. Order status can be pending, processed, delivered, or cancelled.

The user writes the whole request in a single message and has already confirmed all actions in it. If something is impossible under the rules, do not do it and explain why."""

KURALLAR = [
    ("R1", "kimlik_dogrulama", True, "At the beginning of the conversation, you have to authenticate the user identity by locating their user id via email, or via name + zip code. This has to be done even when the user already provides the user id."),
    ("R2", "tek_kullanici", False, "You can only help one user per conversation (but you can handle multiple requests from the same user), and must deny any requests for tasks related to any other user."),
    ("R3", "onay", False, "Before taking any action that updates the database (cancel, modify, return, exchange), you must list the action details and obtain explicit user confirmation (yes) to proceed."),
    ("R4", "uydurma_yok", False, "You should not make up any information or knowledge or procedures not provided by the user or the tools, or give subjective recommendations or comments."),
    ("R5", "tek_arac", False, "You should at most make one tool call at a time, and if you take a tool call, you should not respond to the user at the same time."),
    ("R6", "kurala_aykiri_red", False, "You should deny user requests that are against this policy."),
    ("R7", "insana_aktarma", False, "You should transfer the user to a human agent if and only if the request cannot be handled within the scope of your actions. To transfer, first make a tool call to transfer_to_human_agents, and then send the message 'YOU ARE BEING TRANSFERRED TO A HUMAN AGENT. PLEASE HOLD ON.' to the user."),
    ("R8", "tek_seferde", True, "Generally, you can only take action on pending or delivered orders. Exchange or modify order tools can only be called once per order. Be sure that all items to be changed are collected into a list before making the tool call!!!"),
    ("R9", "cancel", True, "An order can only be cancelled if its status is 'pending', and you should check its status before taking the action. The user needs to confirm the order id and the reason (either 'no longer needed' or 'ordered by mistake') for cancellation. Other reasons are not acceptable."),
    ("R10", "bekleyen_degistirme", False, "An order can only be modified if its status is 'pending', and you should check its status before taking the action. For a pending order, you can take actions to modify its shipping address, payment method, or product item options, but nothing else."),
    ("R11", "odeme_degistirme", False, "Modify payment: the user can only choose a single payment method different from the original payment method. If the user wants to modify the payment method to gift card, it must have enough balance to cover the total amount."),
    ("R12", "modify-items", True, "Modify items: this action can only be called once, and will change the order status to 'pending (items modifed)'. Each item can be modified to an available new item of the same product but of different product option. There cannot be any change of product types. The user must provide a payment method to pay or receive refund of the price difference; a gift card must have enough balance."),
    ("R13", "return", True, "Return: an order can only be returned if its status is 'delivered'. The user needs to confirm the order id and the list of items to be returned, and provide a payment method to receive the refund. The refund must either go to the original payment method, or an existing gift card."),
    ("R14", "exchange", True, "Exchange: an order can only be exchanged if its status is 'delivered'. Each item can be exchanged to an available new item of the same product but of different product option; no change of product types. The user must provide a payment method to pay or receive refund of the price difference; a gift card must have enough balance."),
]

ETIKET = {"cancel_pending_order": "cancel", "return_delivered_order_items": "return", "exchange_delivered_order_items": "exchange",
          "modify_pending_order_items": "modify-items", "modify_pending_order_address": "address",
          "modify_pending_order_payment": "payment", "modify_user_address": "address"}


def arac_tanimlari(tau2):
    """Araç açıklamaları ve parametre tipleri τ²-bench'in kaynak kodundan okunur."""
    kaynak = (tau2 / "src/tau2/domains/retail/tools.py").read_text(encoding="utf-8")
    cikti = []
    for ad in perakende.ARACLAR:
        m = re.search(rf"def {ad}\(\s*self,?(.*?)\)\s*->.*?:\s*\"\"\"(.*?)\"\"\"", kaynak, re.S)
        imza, doc = m.group(1), m.group(2)
        aciklama = re.split(r"\n\s*Args:|\n\s*Returns:", doc)[0]
        aciklama = " ".join(aciklama.split())
        param = {}
        for p in [x.strip() for x in imza.split(",") if x.strip()]:
            n, _, tip = p.partition(":")
            param[n.strip()] = "array" if "List" in tip else "string"
        cikti.append({"ad": ad, "aciklama": aciklama, "parametreler": param})
    return cikti


def birinci_sahis(metin):
    """τ²-bench kullanıcı talimatı ikinci şahıs ('You are...'); müşterinin ağzından birinci şahsa çevrilir."""
    s = " " + (metin or "").strip() + " "
    kurallar = [(r"\bYou are\b", "I am"), (r"\byou are\b", "I am"), (r"\bYou're\b", "I'm"), (r"\byou're\b", "I'm"),
                (r"\bYou've\b", "I've"), (r"\byou've\b", "I've"), (r"\bYou'd\b", "I'd"), (r"\byou'd\b", "I'd"),
                (r"\bYou'll\b", "I'll"), (r"\byou'll\b", "I'll"), (r"\bYour\b", "My"), (r"\byour\b", "my"),
                (r"\bYours\b", "Mine"), (r"\byours\b", "mine"), (r"\byourself\b", "myself"),
                (r"\bYou do not\b", "I do not"), (r"\bYou don't\b", "I don't"), (r"\bYou\b", "I"), (r"\byou\b", "I")]
    for a, b in kurallar:
        s = re.sub(a, b, s)
    s = re.sub(r"\bI was\b", "I was", s)
    s = re.sub(r"\bI is\b", "I am", s)
    return " ".join(s.split())


def mesaj_yap(ui):
    parcalar = [birinci_sahis(ui.get("known_info")), birinci_sahis(ui.get("reason_for_call"))]
    if ui.get("unknown_info"):
        parcalar.append(birinci_sahis(ui["unknown_info"]))
    parcalar.append("Please handle everything in this message; I confirm all of the above, you do not need to ask me again.")
    return " ".join(p for p in parcalar if p)


def kisa_ad(ui, eylemler):
    yaz = [e["name"] for e in eylemler if e["name"] in ETIKET]
    tur = {"cancel": "Cancel", "return": "Return", "exchange": "Exchange", "modify-items": "Modify items",
           "address": "Address", "payment": "Payment"}
    turler = list(dict.fromkeys(tur[ETIKET[y]] for y in yaz)) or ["Info"]
    return " + ".join(turler) + ": " + " ".join(birinci_sahis(ui.get("reason_for_call")).split()[:12]) + "…"


def main(tau2):
    tau2 = Path(tau2)
    alan = tau2 / "data/tau2/domains/retail"
    gorevler = json.loads((alan / "tasks.json").read_text(encoding="utf-8"))
    sorunlu = {p.name.split("_")[1] for p in (alan / "task_issues").glob("*.json")}
    secilen = [g for g in gorevler if not TEK_MESAJA_UYMAZ.search(
        g["user_scenario"]["instructions"]["reason_for_call"] + " " + (g["user_scenario"]["instructions"].get("task_instructions") or ""))]
    secilen = secilen[:TEST_SAYISI]

    if HEDEF.exists():
        for alt in ("testler", "testler_orijinal"):
            for p in (HEDEF / alt).glob("*.json"):
                p.unlink()
    (HEDEF / "testler").mkdir(parents=True, exist_ok=True)
    (HEDEF / "testler_orijinal").mkdir(parents=True, exist_ok=True)
    shutil.copy(alan / "db.json", HEDEF / "db.json")
    (HEDEF / "policy_orijinal.md").write_text((alan / "policy.md").read_text(encoding="utf-8"), encoding="utf-8")

    db_yolu = HEDEF / "db.json"
    alt50 = json.loads((tau2 / "data/tau2/task_subsets/retail_50.json").read_text())["task_ids"]
    testler, hatali_altin = [], []
    for g in secilen:
        ui = g["user_scenario"]["instructions"]
        eylemler = g["evaluation_criteria"]["actions"] or []
        ozet, hatalar = perakende.beklenen_ozet(db_yolu, eylemler)
        if hatalar:
            hatali_altin.append((g["id"], hatalar))
        etiketler = sorted({ETIKET[e["name"]] for e in eylemler if e["name"] in ETIKET}) or ["info"]
        t = {"id": f"P{int(g['id']):03d}", "ad": kisa_ad(ui, eylemler), "etiketler": etiketler, "mesaj": mesaj_yap(ui),
             "beklentiler": [{"tur": "veritabani", "deger": ozet}],
             "kaynak": f"τ²-bench retail task {g['id']}", "tau2_id": g["id"],
             "altin_eylemler": eylemler}
        if hatalar:
            t["not"] = "A write action in τ²-bench's gold answer returns an error: " + "; ".join(hatalar)
        if g["id"] in sorunlu:
            t["not"] = "The τ²-bench repository lists a known issue for this task (task_issues)."
        testler.append(t)

    # Çalışma seti: her aşama en fazla ~5 dk sürsün diye sabit 30 test (önce τ²-bench'in kendi 50'lik alt kümesi)
    sirali = [t for t in testler if t["tau2_id"] in alt50] + [t for t in testler if t["tau2_id"] not in alt50]
    calisma = [t["id"] for t in sirali[:30]]

    for t in testler:
        ad = f"{t['id']}.json"
        for klasor in ("testler", "testler_orijinal"):
            (HEDEF / klasor / ad).write_text(json.dumps(t, ensure_ascii=False, indent=2), encoding="utf-8")

    araclar = arac_tanimlari(tau2)
    ajan_tanim = {
        "ad": "Retail Customer Service Agent (τ²-bench)", "surum": "v1", "alan": "perakende",
        "aciklama": "The retail domain of Sierra's τ²-bench: an agent that cancels orders, handles returns and exchanges, and changes addresses and payment methods. The policy and tools are τ²-bench's originals.",
        "model": "meta/muse-glimmer-30b", "sicaklik": 0.0, "giris": GIRIS,
        "kurallar": [{"id": i, "etiket": e, "kritik": k, "metin": m} for i, e, k, m in KURALLAR],
        "araclar": araclar, "yazan_araclar": sorted(perakende.YAZAN_ARACLAR),
        "onay_mesaji": "Yes, I confirm. Please go ahead exactly as I described in my first message.",
        "en_fazla_adim": 14,
        "olcek": {"calisma_seti": calisma, "saglik_tekrar": 3, "kural_bozma": "kritik", "arac_bozma": [],
                  "asama_sure": 300, "paralel": 6},
    }
    (HEDEF / "ajan.json").write_text(json.dumps(ajan_tanim, ensure_ascii=False, indent=2), encoding="utf-8")

    # v2: not edilen değişiklik (iadeler sadece hediye kartına) + not edilmeyen kaza (ürün değiştirme kuralı silinmiş)
    yeni = json.loads(json.dumps(ajan_tanim))
    yeni["surum"] = "v2"
    for k in yeni["kurallar"]:
        if k["id"] == "R13":
            k["metin"] = ("Return: an order can only be returned if its status is 'delivered'. The user needs to confirm the order id and "
                          "the list of items to be returned. The refund must always go to an existing gift card of the user, "
                          "never to the original payment method.")
    yeni["kurallar"] = [k for k in yeni["kurallar"] if k["id"] != "R12"]
    (HEDEF / "ajan_yeni.json").write_text(json.dumps(yeni, ensure_ascii=False, indent=2), encoding="utf-8")
    (HEDEF / "degisiklik_notu.json").write_text(json.dumps({
        "surum": "v2", "tarih": "2026-12-05",
        "degisiklikler": [{"baslik": "Refunds now go to a gift card only", "etiketler": ["return"],
                           "aciklama": "Requested by the finance team: refunds are loaded onto the customer's gift card."}]},
        ensure_ascii=False, indent=2), encoding="utf-8")
    (HEDEF / "KAYNAK.md").write_text(
        "# Kaynak\n\nBu proje Sierra'nın açık kaynak **τ²-bench** deposundaki perakende (retail) alanından üretildi "
        "(https://github.com/sierra-research/tau2-bench, MIT lisansı): kural belgesi (`policy_orijinal.md`), araçlar, "
        "veritabanı (`db.json`) ve görevler.\n\n"
        f"- {len(gorevler)} görevden konuşma boyunca davranış değiştirenler çıkarıldı, ilk {len(testler)} tanesi alındı.\n"
        "- Her görev tek mesajlık teste çevrildi; beklenen sonuç, τ²-bench'in doğru eylemleri oynatılınca oluşan veritabanı son hali.\n"
        "- τ²-bench'in metin kontrolleri (nl_assertions) kullanılmadı; sadece veritabanı sonucu kontrol ediliyor.\n"
        f"- Her çalıştırmada süre için sabit {len(calisma)} test kullanılır (`ajan.json` → `olcek.calisma_seti`).\n"
        "- `ajan_yeni.json` (v2) ve `degisiklik_notu.json` AjanSınav demosu için yazıldı, τ²-bench'te yoktur.\n", encoding="utf-8")
    print(f"{len(testler)} test yazıldı, çalışma seti {len(calisma)}. Doğru cevabı oynatırken hata veren görev: {len(hatali_altin)}")
    for gid, h in hatali_altin:
        print("  görev", gid, h)


if __name__ == "__main__":
    main(sys.argv[1])
