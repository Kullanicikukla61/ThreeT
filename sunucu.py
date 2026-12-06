"""AjanSınav paneli: http://localhost:8780  (bağımlılık yok, Python 3.9+)"""
import json
import os
import sys
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

KOK = Path(__file__).resolve().parent
sys.path.insert(0, str(KOK))
from motor import hat, llm  # noqa: E402

PORT = int(os.getenv("PANEL_PORT", "8780"))
PROJELER = {"ornek_eticaret": "E-commerce support agent (sample)",
            "ornek_ajan": "Health assistant (sample)",
            "tau2_perakende": "Retail agent (τ²-bench)"}
H = hat.Hat(KOK / os.getenv("AJANSINAV_PROJE", "ornek_eticaret"))


def baglantilar():
    d = llm.durum()
    return [
        {"ad": "Model API (Muse Glimmer / OpenRouter)", "gerekli": True, "bagli": d["canli"],
         "detay": f"{d['model']} · {d['url']}" if d["canli"] else
         "CEVRIMDISI=1 in .env: a key is set, but the offline stand-in is running" if os.getenv("LLM_API_KEY", "").strip() else
         "No LLM_API_KEY in .env: the offline stand-in is running"},
        {"ad": "Agent under test", "gerekli": True, "bagli": True,
         "detay": (f"HTTP: {os.getenv('AJAN_URL')}" if os.getenv("AJAN_URL") else
                   f"Definition file: {H.proje.name}/ajan.json (running {'on the model' if d['canli'] else 'simulated'})")},
        {"ad": "Test suite", "gerekli": True, "bagli": bool(H.testler), "detay": f"{len(H.testler)} tests · {H.proje.name}/testler/"},
        {"ad": "New version + release notes", "gerekli": False, "bagli": bool(H.tanim_yeni and H.degisiklik),
         "detay": "ajan_yeni.json + degisiklik_notu.json (for step 4)"},
        {"ad": "GitHub (pull requests)", "gerekli": False, "bagli": False, "detay": "Coming next: opens approved tests as a pull request"},
    ]


def model_dene():
    """Bağlantılar sayfasındaki "Bağlantıyı dene" düğmesi: modele tek kısa soru sorar."""
    import time
    d = llm.durum()
    if not d["canli"]:
        return {"tamam": False, "mesaj": "No LLM_API_KEY in .env (or CEVRIMDISI=1). The dashboard is running on the offline stand-in."}
    t0 = time.time()
    r = llm.sohbet([{"role": "user", "content": "Reply with just 'ok'."}], is_adi="baglanti_testi")
    if r is None:
        return {"tamam": False, "mesaj": f"Could not reach the model: {llm.SON_HATA or 'unknown error'}"}
    return {"tamam": True, "mesaj": f"{d['model']} answered ({time.time() - t0:.1f} s)."}


class Isleyici(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(KOK / "arayuz"), **kw)

    def log_message(self, *a):
        pass

    def _json(self, v, kod=200):
        b = json.dumps(v, ensure_ascii=False, default=str).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path).path
        if u == "/api/durum":
            return self._json({"is": H.is_durumu, "ozet": H.ozet(), "model": {**llm.durum(), "hata": llm.HATA_SAYISI, "son_hata": llm.SON_HATA}, "gunluk": H.gunluk[-80:][::-1], "akis": H.akis})
        if u == "/api/projeler":
            return self._json({"liste": [{"ad": a, "baslik": b, "secili": H.proje.name == a}
                                         for a, b in PROJELER.items() if (KOK / a / "ajan.json").exists()]})
        if u == "/api/baglantilar":
            return self._json({"liste": baglantilar(), "ajan": H.tanim, "testler": H.testler})
        if u == "/api/agent":
            from motor import ajan as ajan_mod, araclar
            return self._json({"ajan": H.tanim, "ajan_yeni": H.tanim_yeni, "degisiklik": H.degisiklik,
                               "sistem_promptu": ajan_mod.sistem_promptu(H.tanim), "testler": H.testler,
                               "ornek_veri": None if H.tanim.get("alan") in ("perakende", "eticaret") else araclar.HASTALAR, "saglik": H.saglik, "matris": H.matris,
                               "proje": H.proje.name, "mod": llm.durum()["etiket"]})
        if u == "/api/saglik":
            return self._json({"saglik": H.saglik, "testler": H.testler})
        if u == "/api/matris":
            return self._json({"matris": H.matris, "bozmalar": H.bozmalar, "asilar": H.asilar,
                               "testler": [{"id": t["id"], "ad": t["ad"]} for t in H.testler],
                               "durumlar": {k: v["durum"] for k, v in (H.saglik or {}).items()}})
        if u == "/api/bakim":
            return self._json({"bakim": H.bakim})
        if u == "/api/rapor.md":
            b = H.rapor().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="TEST_DOKUMANI.md"')
            self.end_headers()
            return self.wfile.write(b)
        if u == "/api/rapor":
            return self._json({"metin": H.rapor()})
        if u == "/api/denetim":
            yol = llm.DENETIM
            satirlar = yol.read_text(encoding="utf-8").splitlines()[-100:] if yol.exists() else []
            return self._json([json.loads(s) for s in reversed(satirlar) if s.strip()])
        return super().do_GET()

    def do_POST(self):
        u = urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        g = json.loads(self.rfile.read(n) or b"{}")
        try:
            if u == "/api/calistir/saglik":
                H.arka_planda("saglik", H.saglik_kontrol)
            elif u == "/api/calistir/sinama":
                H.arka_planda("sinama", H.sinama)
            elif u == "/api/calistir/bakim":
                H.arka_planda("bakim", H.bakim_modu)
            elif u == "/api/asi":
                return self._json(H.asi_yaz(g["bozma"]))
            elif u == "/api/asi/onayla":
                return self._json(H.asi_onayla(g["bozma"]))
            elif u == "/api/bakim/onayla":
                return self._json(H.guncelleme_onayla(g["test"]))
            elif u == "/api/model_dene":
                return self._json(model_dene())
            elif u == "/api/proje":
                if g.get("ad") not in PROJELER:
                    raise ValueError("Bilinmeyen proje")
                if H.is_durumu["calisiyor"]:
                    raise RuntimeError("A step is running. Please wait for it to finish.")
                H.yukle(KOK / g["ad"])
            elif u == "/api/sifirla":
                H.sifirla()
            else:
                return self._json({"hata": "Unknown address"}, 404)
            return self._json({"tamam": True})
        except Exception as e:
            return self._json({"hata": str(e)}, 400)


def main():
    s = ThreadingHTTPServer(("127.0.0.1", PORT), Isleyici)
    adres = f"http://localhost:{PORT}"
    print(f"ThreeT dashboard: {adres}  (close this window to stop it)")
    print("Model:", llm.durum()["etiket"])
    if "--tarayici-yok" not in sys.argv:
        try:
            webbrowser.open(adres)
        except Exception:
            pass
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
