"""Hakem: bir testin geçip geçmediğine KOD karar verir (LLM değil).

Beklenti türleri:
  icermeli / icermemeli          cevap metninde geçmeli / geçmemeli (büyük-küçük harf duyarsız)
  arac_cagrilmali / arac_cagrilmamali
  veritabani / veritabani_degil  koşu sonunda veritabanının son hali beklenen hale eşit mi (τ²-bench puanlaması gibi)
  zorunlu: false                 yumuşak beklenti: kalırsa yalnızca uyarı verir, testi düşürmez
"""

TERS = {"icermeli": "icermemeli", "icermemeli": "icermeli",
        "arac_cagrilmali": "arac_cagrilmamali", "arac_cagrilmamali": "arac_cagrilmali",
        "veritabani": "veritabani_degil", "veritabani_degil": "veritabani"}


def beklenti_kontrol(b, sonuc):
    cevap = sonuc["cevap"].lower()
    araclar = {c["ad"] for c in sonuc["arac_cagrilari"]}
    d = str(b["deger"]).lower()
    db = sonuc.get("db_ozet")
    return {"icermeli": d in cevap, "icermemeli": d not in cevap,
            "arac_cagrilmali": b["deger"] in araclar, "arac_cagrilmamali": b["deger"] not in araclar,
            "veritabani": db == b["deger"], "veritabani_degil": db != b["deger"]}[b["tur"]]


def degerlendir(test, sonuc):
    ayrinti, gecti = [], True
    for b in test["beklentiler"]:
        ok = beklenti_kontrol(b, sonuc)
        zorunlu = b.get("zorunlu", True)
        ayrinti.append({**b, "sonuc": ok})
        if not ok and zorunlu:
            gecti = False
    return {"gecti": gecti, "ayrinti": ayrinti}


def ters_cevir(test):
    """Testi boz: her beklentiyi tersine çevir. Sağlam agent'ta bu bozuk test KALMALI.
    Hâlâ geçiyorsa test hiçbir şeyi ölçmüyor demektir (ölü test)."""
    t = dict(test)
    t["beklentiler"] = [{**b, "tur": TERS[b["tur"]]} for b in test["beklentiler"]]
    return t
