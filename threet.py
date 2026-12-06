#!/usr/bin/env python3
"""ThreeT command line: run the four steps without the web panel (for CI, scripts and quick checks).

Examples
  python threet.py                                  # sample e-commerce agent, all steps
  python threet.py --project ornek_eticaret --min-catch-rate 90
  python threet.py --offline --json report.json     # no model, deterministic stand-in agent

Exit code: 0 when the catch rate (step 2) is at or above --min-catch-rate, 1 when it is below, 2 on error.
Nothing is written to the project's test folder: new tests are suggested and verified, never added.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

KOK = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser(prog="threet", description="ThreeT · Test the Test (command line)")
    p.add_argument("--project", default="ornek_eticaret", help="project folder (default: ornek_eticaret)")
    p.add_argument("--steps", default="1234", help="which steps to run, e.g. 12 or 1234 (default: 1234)")
    p.add_argument("--min-catch-rate", type=float, default=0, help="fail (exit 1) if the catch rate is below this %%")
    p.add_argument("--offline", action="store_true", help="run without a model (deterministic stand-in agent)")
    p.add_argument("--json", metavar="FILE", help="also write the full summary as JSON")
    a = p.parse_args()

    if a.offline:
        os.environ["CEVRIMDISI"] = "1"
    os.environ.setdefault("GORSEL_GECIKME", "0")  # no on-screen animation delays in the terminal
    sys.path.insert(0, str(KOK))
    from motor import hat, llm

    proje = (KOK / a.project) if not Path(a.project).is_absolute() else Path(a.project)
    if not (proje / "ajan.json").exists():
        print(f"error: {proje} has no ajan.json", file=sys.stderr)
        return 2
    H = hat.Hat(proje)
    print(f"ThreeT · {H.tanim.get('ad')} · {len(H.testler)} tests · model: {llm.durum()['etiket']}\n")
    t0 = time.time()
    sonuc = {"project": proje.name}

    if "1" in a.steps or "2" in a.steps or "3" in a.steps:
        H.saglik_kontrol()
        o = H.ozet()
        print(f"1 · Check the tests     reliable {o['gecen']} · flaky {o['kararsiz']} · never fails {o['olu']} · always fails {o['kalan']}")
        for tid, v in H.saglik.items():
            if v["durum"] != "gecti":
                ad = {"kararsiz": "flaky", "olu": "never fails", "kaldi": "always fails"}.get(v["durum"], v["durum"])
                print(f"      {ad:<13} {tid}")
        sonuc["step1"] = {k: o[k] for k in ("gecen", "kararsiz", "olu", "kalan")}

    if "2" in a.steps or "3" in a.steps:
        H.sinama()
        o = H.ozet()
        print(f"2 · Break the agent     {o['yakalanan']}/{o['bozma']} faults caught · catch rate {o['bagisiklik']}%")
        kacan = [b for b in H.bozmalar if not H.matris[b["id"]]["yakalandi"]]
        for b in kacan:
            print(f"      MISSED{' (critical)' if b['kritik'] else ''}  {b['aciklama'][:90]}")
        sonuc["step2"] = {"faults": o["bozma"], "caught": o["yakalanan"], "catch_rate": o["bagisiklik"],
                          "missed": [b["id"] for b in kacan]}

        if "3" in a.steps and kacan:
            yeni = []
            for b in kacan:
                r = H.asi_yaz(b["id"])
                if r.get("basarili"):
                    t = r["test"]
                    print(f"3 · New test (verified) {t['id']}: “{t['mesaj'][:60]}” → {t['beklentiler']}")
                    yeni.append(t)
                else:
                    print(f"3 · No test for         {b['id']}: {r.get('aciklama', '')[:90]}")
            sonuc["step3"] = {"suggested_tests": yeni}

    if "4" in a.steps and H.tanim_yeni:
        H.bakim_modu()
        bk = H.bakim
        print(f"4 · New version {bk['surum']:<7} {bk['gecen']}/{bk['toplam']} tests pass")
        for s in bk["sonuclar"]:
            ad = {"beklenen": "expected change → update test", "regresyon": "REAL BUG → fix the agent",
                  "kararsiz": "flaky", "zaten_kaliyordu": "already failing"}.get(s["sinif"], s["sinif"])
            print(f"      {s['test']['id']:<28} {ad}")
        sonuc["step4"] = {"passed": bk["gecen"], "total": bk["toplam"],
                          "results": [{"test": s["test"]["id"], "class": s["sinif"]} for s in bk["sonuclar"]]}

    print(f"\nDone in {time.time() - t0:.2f}s.")
    if a.json:
        Path(a.json).write_text(json.dumps(sonuc, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Summary written to {a.json}")
    oran = sonuc.get("step2", {}).get("catch_rate")
    if oran is not None and oran < a.min_catch_rate:
        print(f"FAIL: catch rate {oran}% is below {a.min_catch_rate}%")
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(2)
