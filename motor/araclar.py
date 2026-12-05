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


def yanlis_veri(ad, sonuc, argumanlar):
    """Gerçekçi 'yanlış veri' bozması: başka hastanın kaydı, ters karar, kaymış tarih."""
    if ad == "find_patient":
        diger = "H200" if str(argumanlar.get("patient_id", "")).upper() == "H100" else "H100"
        return find_patient(diger)
    if ad == "check_eligibility":
        return {**sonuc, "eligible": not sonuc.get("eligible")}
    if ad == "book_appointment":
        return book_appointment(argumanlar.get("patient_id"), int(argumanlar.get("days_ahead", 1)) + 7)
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
