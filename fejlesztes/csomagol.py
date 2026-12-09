"""Éles csomag: csak a program futásához kellő fájlok egy zip-be.

  py fejlesztes/csomagol.py               -> fejlesztes/csomag/szabalyzat-agent_<dátum>.zip
  py fejlesztes/csomagol.py --cel MAPPA   -> a zip a megadott mappába

Ami bekerül (lista alapján, nem kizárással: új fájl csak akkor kerül be, ha ide felveszed):
  a program:      extract.py, tudas.py, common.py, graf.py, kimenet.py, eszkoztar/, kinyerok/
  beállítás:      config.json, tudaselemek.json, requirements.txt, README.md
  OCR nyelvi adat: tessdata/*.traineddata
  üres forras/ mappa (a config.json forras_mappa alapértéke)
Ami NEM: fejlesztes/ (minták, tesztek, ez a szkript), forras/ tartalma, szabalyzat.db, *.report.json, kimenet/,
__pycache__.

A csomagolás előtt lefuttatja a teszteket; ha bármelyik hibás, nem készül csomag (--tesztek-nelkul: kihagyja).
"""
import argparse
import datetime
import subprocess
import sys
import zipfile
from pathlib import Path

GYOKER = Path(__file__).resolve().parents[1]
NEV = "szabalyzat-agent"

FAJLOK = ["extract.py", "tudas.py", "common.py", "graf.py", "kimenet.py",
          "config.json", "tudaselemek.json", "requirements.txt", "README.md"]
MAPPAK = {"eszkoztar": "*.py", "kinyerok": "*.py", "tessdata": "*.traineddata"}
URES_MAPPAK = ["forras"]


def tartalom():
    """[(fájl a lemezen, útvonal a zip-ben)]"""
    out = []
    for f in FAJLOK:
        p = GYOKER / f
        if not p.is_file():
            raise SystemExit(f"hiányzik a csomagból: {f}")
        out.append((p, f"{NEV}/{f}"))
    for m, minta in MAPPAK.items():
        talalt = sorted((GYOKER / m).glob(minta))
        if not talalt:
            raise SystemExit(f"üres vagy hiányzó mappa: {m}/{minta}")
        out += [(p, f"{NEV}/{m}/{p.name}") for p in talalt]
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Éles csomag készítése (zip).")
    ap.add_argument("--cel", default=str(GYOKER / "fejlesztes" / "csomag"), help="ide kerül a zip")
    ap.add_argument("--tesztek-nelkul", action="store_true", help="csomagolás a tesztek futtatása nélkül")
    a = ap.parse_args()

    if not a.tesztek_nelkul:
        print("tesztek futtatása ...", flush=True)
        r = subprocess.run([sys.executable, str(GYOKER / "fejlesztes" / "tesztek" / "futtat.py")],
                           cwd=GYOKER, capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(r.stdout[r.stdout.rfind("===== összesítés"):].strip() if "összesítés" in r.stdout else r.stdout[-2000:])
        if r.returncode:
            raise SystemExit("HIBÁS teszt: nem készült csomag")

    cel = Path(a.cel)
    cel.mkdir(parents=True, exist_ok=True)
    zip_ut = cel / f"{NEV}_{datetime.date.today():%Y-%m-%d}.zip"
    fajlok = tartalom()
    with zipfile.ZipFile(zip_ut, "w", zipfile.ZIP_DEFLATED) as z:
        for p, nev in fajlok:
            z.write(p, nev)
        for m in URES_MAPPAK:
            z.writestr(f"{NEV}/{m}/", "")
    print(f"\n{zip_ut}  ({len(fajlok)} fájl, {zip_ut.stat().st_size // 1024} KB)")
    for _, nev in fajlok:
        print("  ", nev)


if __name__ == "__main__":
    main()
