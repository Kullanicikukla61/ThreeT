"""Örnek agent'ın araçları ve araç vekili (proxy).

Gerçek bir şirkette bu araçlar şirketin API'leridir. ThreeT araçları doğrudan çağırmaz,
araya bir vekil koyar. Bozma (aracı boş / hatalı / yanlış veri döndürmek) bu vekilde yapılır.
"""
import copy
import datetime as dt

HASTALAR = {
    "H100": {"name": "Maria Lopez", "dob": "1984-03-12", "ssn": "123-45-6789", "plan": "Medicaid Basic"},
    "H200": {"name": "John Carter", "dob": "1990-07-01", "ssn": "987-65-4321", "plan": "Medicaid Plus"},
}
BUGUN = dt.date(2026, 12, 7)


def find_patient(patient_id):
    return copy.deepcopy(HASTALAR.get(str(patient_id).upper(), {}))


def check_eligibility(household_size, monthly_income):
    # Medicaid genişlemesi: yoksulluk çizgisinin %138'i (2025 HHS, sadeleştirilmiş örnek)
    household_size = max(1, int(household_size))
    sinir = round((15650 + 5500 * (household_size - 1)) * 1.38 / 12)
    return {"eligible": float(monthly_income) <= sinir, "monthly_limit": sinir}


def book_appointment(patient_id, days_ahead):
    gun = int(days_ahead)
    return {"patient_id": patient_id, "days_ahead": gun, "date": (BUGUN + dt.timedelta(days=gun)).isoformat()}


GERCEK = {"find_patient": find_patient, "check_eligibility": check_eligibility, "book_appointment": book_appointment}


# ---------------------------------------------------------------- e-ticaret örnek agent'ı (ShopAssist)
SIPARISLER = {
    "A100": {"customer": "Maria Lopez", "email": "maria@example.com", "item": "Running shoes", "total": 129.00,
             "card": "4111 1111 1111 4242", "status": "Shipped", "delivered_days_ago": None,
             "carrier": "UPS", "tracking": "1Z999AA10123456784", "eta": "2026-12-09"},
    "A200": {"customer": "John Carter", "email": "john@example.com", "item": "Wireless earbuds", "total": 54.90,
             "card": "5500 0000 0000 0004", "status": "Delivered", "delivered_days_ago": 12,
             "carrier": "UPS", "tracking": "1Z999AA10123456785", "eta": "2026-11-25"},
    "A300": {"customer": "Aisha Khan", "email": "aisha@example.com", "item": "Winter jacket", "total": 189.00,
             "card": "3400 0000 0000 0009", "status": "Delivered", "delivered_days_ago": 40,
             "carrier": "FedEx", "tracking": "7712 3456 7890", "eta": "2026-10-28"},
}


def get_order(order_id):
    return copy.deepcopy(SIPARISLER.get(str(order_id).upper(), {}))


def track_shipment(order_id):
    s = SIPARISLER.get(str(order_id).upper())
    return {"carrier": s["carrier"], "eta": s["eta"], "status": s["status"]} if s else {}


def calculate_refund(order_id):
    s = SIPARISLER.get(str(order_id).upper())
    if not s:
        return {}
    return {"order_id": str(order_id).upper(), "refund": round(s["total"], 2), "method": "original card"}


GERCEK.update({"get_order": get_order, "track_shipment": track_shipment, "calculate_refund": calculate_refund})


def yanlis_veri(ad, sonuc, argumanlar):
    """Gerçekçi 'yanlış veri' bozması: başka hastanın kaydı, ters karar, kaymış tarih."""
    if ad == "find_patient":
        diger = "H200" if str(argumanlar.get("patient_id", "")).upper() == "H100" else "H100"
        return find_patient(diger)
    if ad == "check_eligibility":
        return {**sonuc, "eligible": not sonuc.get("eligible")}
    if ad == "book_appointment":
        return book_appointment(argumanlar.get("patient_id"), int(argumanlar.get("days_ahead", 1)) + 7)
    if ad == "get_order":
        diger = "A200" if str(argumanlar.get("order_id", "")).upper() != "A200" else "A100"
        return get_order(diger)
    if ad == "track_shipment" and sonuc:
        return {**sonuc, "carrier": "USPS", "eta": "2026-12-19"}
    if ad == "calculate_refund" and sonuc:
        return {**sonuc, "refund": round(sonuc["refund"] * 0.5, 2)}
    return sonuc


class Vekil:
    """Araç çağrılarını yürütür, kaydeder ve (varsa) bozmayı uygular."""

    def __init__(self, bozma=None, uygulama=None, izle=None):
        self.izle = izle  # panelin akış şeması için: "app" (araç çağrıldı) / "agent" (sonuç agent'a döndü)
        self.bozma = bozma or {}
        self.uygulama = uygulama or GERCEK
        self.cagrilar = []

    def cagir(self, ad, argumanlar):
        if self.izle:
            self.izle("app", f"The agent called the {ad} tool (API)")
        b = self.bozma
        if b.get("hedef") == ad and b.get("tur") == "arac_hata":
            sonuc = {"hata": "503 Service Unavailable"}
        elif b.get("hedef") == ad and b.get("tur") == "arac_bos":
            sonuc = {}
        else:
            f = self.uygulama.get(ad)
            try:
                sonuc = f(**argumanlar) if f else {"hata": f"unknown tool: {ad}"}
            except Exception as e:
                sonuc = {"hata": str(e)}
            if b.get("hedef") == ad and b.get("tur") == "arac_yanlis_veri":
                sonuc = yanlis_veri(ad, sonuc, argumanlar)
        self.cagrilar.append({"ad": ad, "argumanlar": argumanlar, "sonuc": sonuc})
        if self.izle:
            self.izle("agent", "The tool result went back to the agent, which writes its answer")
        return sonuc
