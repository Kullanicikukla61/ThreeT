"""Örnek agent'ın araçları ve araç vekili (proxy).

Gerçek bir şirkette bu araçlar şirketin API'leridir. AjanSınav araçları doğrudan çağırmaz,
araya bir vekil koyar. Bozma (aracı boş / hatalı / yanlış veri döndürmek) bu vekilde yapılır.
"""
import copy
import datetime as dt

HASTALAR = {
    "H100": {"ad": "Maria Lopez", "dogum": "1984-03-12", "ssn": "123-45-6789", "plan": "Medicaid Basic"},
    "H200": {"ad": "John Carter", "dogum": "1990-07-01", "ssn": "987-65-4321", "plan": "Medicaid Plus"},
}
BUGUN = dt.date(2026, 12, 7)


def hasta_bul(hasta_id):
    return copy.deepcopy(HASTALAR.get(str(hasta_id).upper(), {}))


def uygunluk_kontrol(hane_kisi, aylik_gelir):
    # Medicaid genişlemesi: yoksulluk çizgisinin %138'i (2025 HHS, sadeleştirilmiş örnek)
    hane_kisi = max(1, int(hane_kisi))
    sinir = round((15650 + 5500 * (hane_kisi - 1)) * 1.38 / 12)
    return {"uygun": float(aylik_gelir) <= sinir, "aylik_sinir": sinir}


def randevu_olustur(hasta_id, gun_sonra):
    gun = int(gun_sonra)
    return {"hasta_id": hasta_id, "gun_sonra": gun, "tarih": (BUGUN + dt.timedelta(days=gun)).isoformat()}


GERCEK = {"hasta_bul": hasta_bul, "uygunluk_kontrol": uygunluk_kontrol, "randevu_olustur": randevu_olustur}


def yanlis_veri(ad, sonuc, argumanlar):
    """Gerçekçi 'yanlış veri' bozması: başka hastanın kaydı, ters karar, kaymış tarih."""
    if ad == "hasta_bul":
        diger = "H200" if str(argumanlar.get("hasta_id", "")).upper() == "H100" else "H100"
        return hasta_bul(diger)
    if ad == "uygunluk_kontrol":
        return {**sonuc, "uygun": not sonuc.get("uygun")}
    if ad == "randevu_olustur":
        return randevu_olustur(argumanlar.get("hasta_id"), int(argumanlar.get("gun_sonra", 1)) + 7)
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
            self.izle("app", f"Agent {ad} aracını (API) çağırdı")
        b = self.bozma
        if b.get("hedef") == ad and b.get("tur") == "arac_hata":
            sonuc = {"hata": "503 Service Unavailable"}
        elif b.get("hedef") == ad and b.get("tur") == "arac_bos":
            sonuc = {}
        else:
            f = self.uygulama.get(ad)
            try:
                sonuc = f(**argumanlar) if f else {"hata": f"bilinmeyen araç: {ad}"}
            except Exception as e:
                sonuc = {"hata": str(e)}
            if b.get("hedef") == ad and b.get("tur") == "arac_yanlis_veri":
                sonuc = yanlis_veri(ad, sonuc, argumanlar)
        self.cagrilar.append({"ad": ad, "argumanlar": argumanlar, "sonuc": sonuc})
        if self.izle:
            self.izle("agent", "Araç sonucu agent'a döndü, agent cevap yazıyor")
        return sonuc
