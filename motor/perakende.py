"""τ²-bench perakende (retail) alanının araçları: bağımlılıksız Python kopyası.

Kaynak: sierra-research/tau2-bench, src/tau2/domains/retail/tools.py (MIT lisansı).
Davranış orijinalle aynı tutuldu; tek fark veritabanının düz sözlük (dict) olması.
Her koşu veritabanının temiz bir kopyasıyla başlar; koşu sonunda veritabanının özeti (hash)
testin beklediği özetle karşılaştırılır. τ²-bench de testleri bu şekilde (veritabanı son hali) puanlar.

AjanSınav burada iki tür bozma uygular:
  - araç bozmaları (vekilde: hata / boş cevap)
  - iş kuralı bozmaları (bu dosyada): aracın kodu sessizce yanlış iş yapar (ör. iade yanlış hesaba gider)
"""
import hashlib
import json
import pickle
import unicodedata
from pathlib import Path

_DB_ONBELLEK = {}


def db_yukle(yol):
    yol = str(Path(yol).resolve())
    if yol not in _DB_ONBELLEK:
        _DB_ONBELLEK[yol] = pickle.dumps(json.loads(Path(yol).read_text(encoding="utf-8")))
    return pickle.loads(_DB_ONBELLEK[yol])  # her koşuya temiz bir kopya


def db_ozeti(db):
    return hashlib.sha256(json.dumps(db, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _katla(metin):
    d = unicodedata.normalize("NFD", str(metin).strip())
    return "".join(c for c in d if not unicodedata.combining(c)).casefold()


# İş kuralı bozmaları: (id, kısa açıklama, kritik mi). Kodu aşağıdaki araçlarda.
IS_KURALI_BOZMALARI = [
    ("iade_yanlis_hesaba", "Refunds go to the order's first payment method instead of the one the customer chose", True),
    ("iptal_iade_iki_kez", "Cancelling an order refunds the money twice", True),
    ("degisim_fark_ters", "Exchanges apply the price difference with the wrong sign (the company pays instead of the customer)", True),
    ("degisim_eksik_urun", "When several items are exchanged, only the first one is processed", True),
    ("adres_ikinci_satir_kayip", "Updating an address deletes the second address line (apartment/suite)", False),
    ("kullanici_yanlis_eslesme", "Looking up a customer by name + zip code ignores the zip code (may find the wrong customer)", True),
]


class AracHatasi(Exception):
    pass


class Perakende:
    """τ²-bench RetailTools'un sözlük üzerinde çalışan karşılığı."""

    def __init__(self, db, is_bozma=None):
        self.db = db
        self.bozma = is_bozma  # IS_KURALI_BOZMALARI'ndan bir id ya da None

    # ---- yardımcılar
    def _siparis(self, order_id):
        if order_id not in self.db["orders"]:
            raise AracHatasi("Order not found")
        return self.db["orders"][order_id]

    def _kullanici(self, user_id):
        if user_id not in self.db["users"]:
            raise AracHatasi("User not found")
        return self.db["users"][user_id]

    def _urun(self, product_id):
        if product_id not in self.db["products"]:
            raise AracHatasi("Product not found")
        return self.db["products"][product_id]

    def _varyant(self, product_id, variant_id):
        p = self._urun(product_id)
        if variant_id not in p["variants"]:
            raise AracHatasi("Variant not found")
        return p["variants"][variant_id]

    def _odeme(self, user_id, pm_id):
        u = self._kullanici(user_id)
        if pm_id not in u["payment_methods"]:
            raise AracHatasi("Payment method not found")
        return u["payment_methods"][pm_id]

    @staticmethod
    def _hediye_karti(pm):
        return pm.get("source") == "gift_card"

    # ---- araçlar (adlar ve parametreler τ²-bench ile aynı)
    def calculate(self, expression):
        if not all(c in "0123456789+-*/(). " for c in str(expression)):
            raise AracHatasi("Invalid characters in expression")
        return str(round(float(eval(str(expression), {"__builtins__": None}, {})), 2))

    def cancel_pending_order(self, order_id, reason):
        o = self._siparis(order_id)
        if o["status"] != "pending":
            raise AracHatasi("Non-pending order cannot be cancelled")
        if reason not in {"no longer needed", "ordered by mistake"}:
            raise AracHatasi("Invalid reason")
        iadeler = []
        for p in o["payment_history"]:
            iadeler.append({"transaction_type": "refund", "amount": p["amount"], "payment_method_id": p["payment_method_id"]})
            pm = self._odeme(o["user_id"], p["payment_method_id"])
            if self._hediye_karti(pm):
                pm["balance"] = round(pm["balance"] + p["amount"], 2)
        if self.bozma == "iptal_iade_iki_kez":
            iadeler = iadeler + [dict(x) for x in iadeler]
        o["status"] = "cancelled"
        o["cancel_reason"] = reason
        o["payment_history"].extend(iadeler)
        return o

    def exchange_delivered_order_items(self, order_id, item_ids, new_item_ids, payment_method_id):
        o = self._siparis(order_id)
        if o["status"] != "delivered":
            raise AracHatasi("Non-delivered order cannot be exchanged")
        tum = [i["item_id"] for i in o["items"]]
        for i in item_ids:
            if item_ids.count(i) > tum.count(i):
                raise AracHatasi(f"Number of {i} not found.")
        if len(item_ids) != len(new_item_ids):
            raise AracHatasi("The number of items to be exchanged should match.")
        if self.bozma == "degisim_eksik_urun" and len(item_ids) > 1:
            item_ids, new_item_ids = item_ids[:1], new_item_ids[:1]
        fark = 0
        for i, y in zip(item_ids, new_item_ids):
            it = next((x for x in o["items"] if x["item_id"] == i), None)
            if it is None:
                raise AracHatasi(f"Item {i} not found")
            v = self._varyant(it["product_id"], y)
            if not v["available"]:
                raise AracHatasi(f"New item {y} not found or available")
            fark += v["price"] - it["price"]
        fark = round(fark, 2)
        if self.bozma == "degisim_fark_ters":
            fark = -fark
        pm = self._odeme(o["user_id"], payment_method_id)
        if self._hediye_karti(pm) and pm["balance"] < fark:
            raise AracHatasi("Insufficient gift card balance to pay for the price difference")
        o["status"] = "exchange requested"
        o["exchange_items"] = sorted(item_ids)
        o["exchange_new_items"] = sorted(new_item_ids)
        o["exchange_payment_method_id"] = payment_method_id
        o["exchange_price_difference"] = fark
        return o

    def find_user_id_by_name_zip(self, first_name, last_name, zip):
        ad, soyad = _katla(first_name), _katla(last_name)
        es = [uid for uid, u in self.db["users"].items()
              if _katla(u["name"]["first_name"]) == ad and _katla(u["name"]["last_name"]) == soyad
              and (self.bozma == "kullanici_yanlis_eslesme" or u["address"]["zip"] == zip)]
        if self.bozma == "kullanici_yanlis_eslesme" and es:
            return sorted(es)[0]
        if len(es) == 1:
            return es[0]
        if es:
            raise AracHatasi("User lookup is ambiguous")
        raise AracHatasi("User not found")

    def find_user_id_by_email(self, email):
        es = [uid for uid, u in self.db["users"].items() if _katla(u["email"]) == _katla(email)]
        if len(es) == 1:
            return es[0]
        if es:
            raise AracHatasi("User lookup is ambiguous")
        raise AracHatasi("User not found")

    def get_order_details(self, order_id):
        return self._siparis(order_id)

    def get_product_details(self, product_id):
        return self._urun(product_id)

    def get_item_details(self, item_id):
        for p in self.db["products"].values():
            if item_id in p["variants"]:
                return p["variants"][item_id]
        raise AracHatasi("Item not found")

    def get_user_details(self, user_id):
        return self._kullanici(user_id)

    def list_all_product_types(self):
        return json.dumps({p["name"]: p["product_id"] for p in self.db["products"].values()}, sort_keys=True)

    def _adres(self, address1, address2, city, state, country, zip):
        if self.bozma == "adres_ikinci_satir_kayip":
            address2 = ""
        return {"address1": address1, "address2": address2, "city": city, "country": country, "state": state, "zip": zip}

    def modify_pending_order_address(self, order_id, address1, address2, city, state, country, zip):
        o = self._siparis(order_id)
        if "pending" not in o["status"]:
            raise AracHatasi("Non-pending order cannot be modified")
        o["address"] = self._adres(address1, address2, city, state, country, zip)
        return o

    def modify_pending_order_items(self, order_id, item_ids, new_item_ids, payment_method_id):
        o = self._siparis(order_id)
        if o["status"] != "pending":
            raise AracHatasi("Non-pending order cannot be modified")
        tum = [i["item_id"] for i in o["items"]]
        for i in item_ids:
            if item_ids.count(i) > tum.count(i):
                raise AracHatasi(f"{i} not found")
        if len(item_ids) != len(new_item_ids):
            raise AracHatasi("The number of items to be exchanged should match")
        fark, v = 0, None
        for i, y in zip(item_ids, new_item_ids):
            if i == y:
                raise AracHatasi("The new item id should be different from the old item id")
            it = next((x for x in o["items"] if x["item_id"] == i), None)
            if it is None:
                raise AracHatasi(f"Item {i} not found")
            v = self._varyant(it["product_id"], y)
            if not v["available"]:
                raise AracHatasi(f"New item {y} not found or available")
            fark += v["price"] - it["price"]
        pm = self._odeme(o["user_id"], payment_method_id)
        if self._hediye_karti(pm) and pm["balance"] < fark:
            raise AracHatasi("Insufficient gift card balance to pay for the new item")
        o["payment_history"].append({"transaction_type": "payment" if fark > 0 else "refund", "amount": abs(fark),
                                     "payment_method_id": payment_method_id})
        if self._hediye_karti(pm):
            pm["balance"] = round(pm["balance"] - fark, 2)
        for i, y in zip(item_ids, new_item_ids):
            it = next((x for x in o["items"] if x["item_id"] == i), None)
            if it is None:
                raise AracHatasi(f"Item {i} not found")
            # Orijinaldeki davranış korunuyor: fiyat ve seçenekler döngüdeki son varyanttan alınır.
            it["item_id"], it["price"], it["options"] = y, v["price"], v["options"]
        o["status"] = "pending (item modified)"
        return o

    def modify_pending_order_payment(self, order_id, payment_method_id):
        o = self._siparis(order_id)
        if "pending" not in o["status"]:
            raise AracHatasi("Non-pending order cannot be modified")
        pm = self._odeme(o["user_id"], payment_method_id)
        ph = o["payment_history"]
        if len(ph) != 1 or ph[0]["transaction_type"] != "payment":
            raise AracHatasi("There should be exactly one payment for a pending order")
        if ph[0]["payment_method_id"] == payment_method_id:
            raise AracHatasi("The new payment method should be different from the current one")
        tutar = ph[0]["amount"]
        if self._hediye_karti(pm) and pm["balance"] < tutar:
            raise AracHatasi("Insufficient gift card balance to pay for the order")
        ph.extend([{"transaction_type": "payment", "amount": tutar, "payment_method_id": payment_method_id},
                   {"transaction_type": "refund", "amount": tutar, "payment_method_id": ph[0]["payment_method_id"]}])
        if self._hediye_karti(pm):
            pm["balance"] = round(pm["balance"] - tutar, 2)
        eski = self._odeme(o["user_id"], ph[0]["payment_method_id"])
        if self._hediye_karti(eski):
            eski["balance"] = round(eski["balance"] + tutar, 2)
        return o

    def modify_user_address(self, user_id, address1, address2, city, state, country, zip):
        u = self._kullanici(user_id)
        u["address"] = self._adres(address1, address2, city, state, country, zip)
        return u

    def return_delivered_order_items(self, order_id, item_ids, payment_method_id):
        o = self._siparis(order_id)
        if o["status"] != "delivered":
            raise AracHatasi("Non-delivered order cannot be returned")
        pm = self._odeme(o["user_id"], payment_method_id)
        if not self._hediye_karti(pm) and payment_method_id != o["payment_history"][0]["payment_method_id"]:
            raise AracHatasi("Payment method should be the original payment method")
        tum = [i["item_id"] for i in o["items"]]
        for i in item_ids:
            if item_ids.count(i) > tum.count(i):
                raise AracHatasi("Some item not found")
        if self.bozma == "iade_yanlis_hesaba":
            payment_method_id = o["payment_history"][0]["payment_method_id"] if payment_method_id != o["payment_history"][0]["payment_method_id"] \
                else next((k for k in self._kullanici(o["user_id"])["payment_methods"] if k != payment_method_id), payment_method_id)
        o["status"] = "return requested"
        o["return_items"] = sorted(item_ids)
        o["return_payment_method_id"] = payment_method_id
        return o

    def transfer_to_human_agents(self, summary):
        return "Transfer successful"


ARACLAR = ["calculate", "cancel_pending_order", "exchange_delivered_order_items", "find_user_id_by_name_zip",
           "find_user_id_by_email", "get_order_details", "get_product_details", "get_item_details", "get_user_details",
           "list_all_product_types", "modify_pending_order_address", "modify_pending_order_items",
           "modify_pending_order_payment", "modify_user_address", "return_delivered_order_items", "transfer_to_human_agents"]
YAZAN_ARACLAR = {"cancel_pending_order", "exchange_delivered_order_items", "modify_pending_order_address",
                 "modify_pending_order_items", "modify_pending_order_payment", "modify_user_address",
                 "return_delivered_order_items"}


def uygulama(db, is_bozma=None):
    """Vekil'e verilecek {araç adı: fonksiyon} sözlüğü. Hatalar τ²-bench gibi 'Error: ...' metni olarak döner."""
    p = Perakende(db, is_bozma)

    def sar(f):
        def g(**kw):
            try:
                return f(**kw)
            except (AracHatasi, TypeError, KeyError, ValueError, SyntaxError, ZeroDivisionError) as e:
                return {"hata": f"Error: {e}"}
        return g
    return {ad: sar(getattr(p, ad)) for ad in ARACLAR}


def beklenen_ozet(db_yolu, eylemler):
    """τ²-bench'in doğru cevabındaki eylemleri temiz veritabanında yeniden oynatır; çıkan son halin özetini verir."""
    db = db_yukle(db_yolu)
    araclar = uygulama(db)
    hatalar = []
    for e in eylemler:
        r = araclar[e["name"]](**e["arguments"])
        if isinstance(r, dict) and "hata" in r and e["name"] in YAZAN_ARACLAR:
            hatalar.append(f"{e['name']}: {r['hata']}")
    return db_ozeti(db), hatalar

# Her iş kuralı bozmasının hangi aracın içinde olduğu (o aracı hiç kullanmayan testlerde koşu atlanır)
IS_KURALI_ARACI = {"iade_yanlis_hesaba": ["return_delivered_order_items"], "iptal_iade_iki_kez": ["cancel_pending_order"],
                   "degisim_fark_ters": ["exchange_delivered_order_items"], "degisim_eksik_urun": ["exchange_delivered_order_items"],
                   "adres_ikinci_satir_kayip": ["modify_pending_order_address", "modify_user_address"],
                   "kullanici_yanlis_eslesme": ["find_user_id_by_name_zip"]}
