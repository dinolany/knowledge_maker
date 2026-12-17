"""Az összes teszt egymás után, külön folyamatban; a végén összesítés.

  py fejlesztes/tesztek/futtat.py

A tesztek a projekt kódját használják, de semmit nem írnak bele: ideiglenes adatbázissal dolgoznak, a valódi
szabalyzat.db-hez, a forras/ és a kimenet/ mappához nem nyúlnak. A mintafájlok: fejlesztes/mintak/.
"""
import subprocess
import sys
from pathlib import Path

ITT = Path(__file__).resolve().parent
TESZTEK = ["teszt_eszkoztar.py", "teszt_tudasbazis.py", "teszt_frissites.py", "teszt_kategoriak.py", "teszt_bir.py"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    eredmeny = {}
    for t in TESZTEK:
        print(f"\n===== {t} =====", flush=True)
        r = subprocess.run([sys.executable, str(ITT / t)], cwd=ITT.parent)
        eredmeny[t] = r.returncode == 0
    print("\n===== összesítés =====")
    for t, ok in eredmeny.items():
        print(f"{'OK  ' if ok else 'HIBA'} {t}")
    sys.exit(0 if all(eredmeny.values()) else 1)


if __name__ == "__main__":
    main()
