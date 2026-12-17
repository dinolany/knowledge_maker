"""A folyamatlista: a tudásbázis horgonya. Minden tudáselem egy folyamathoz tartozik, és minden folyamat ebből a
listából jön, nem a dokumentumokból.

A lista a Process Landscape MAPPASZERKEZETÉBŐL készül (config.json "folyamatlista"):
  gyoker            a Process Landscape mappa neve (minta, pl. "*Process Landscape" = "01_EDTHU Process Landscape")
  csatolmany_mappa  a folyamat mappáját erről ismerjük fel: van ilyen nevű almappája (pl. "*_Csatolmány*")

Egy folyamat mappája pl. '6_Operate & Ensure/6.2_Assure/6.2.2_Business Continuity/6.2.2.3_Change Management':
  azonosito  6.2.2.3              a mappanév eleji sorszám
  nev        Change Management    a mappanév a sorszám nélkül
  terulet    6_Operate & Ensure / 6.2_Assure / 6.2.2_Business Continuity
  mappa      a folyamat mappája a forrásmappán belül (ami alatta van, az a folyamat dokumentuma)
"""
import fnmatch
import re
from pathlib import Path

from common import hosszu_ut, norm
from eszkoztar.dokumentum import _hajtogat

_SORSZAM = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?[\s_.-]*")  # "6.2.2.3_", "6.2.2.3.1 ", "3.1.4 "


def szetvalaszt(nev):
    """'6.2.2.3_Change Management' -> ('6.2.2.3', 'Change Management'); sorszám nélkül: (None, nev)."""
    m = _SORSZAM.match(nev or "")
    if m and m.end() < len(nev):
        return m.group(1), nev[m.end():].strip()
    return None, (nev or "").strip()


def nev_kulcs(nev):
    """A folyamatnév összevetéshez: sorszám, kisbetű, ékezet és írásjel nélkül."""
    return norm(szetvalaszt(nev)[1])


def folyamat_kulcs(f):
    """A folyamat kulcsa a tudáselem kulcsában: a sorszáma, ha van, különben a normalizált neve."""
    return f["azonosito"] or nev_kulcs(f["nev"])


def _illik(nev, minta):
    return fnmatch.fnmatchcase(_hajtogat(nev), _hajtogat(minta))


def kihagyott_mappa(mappa, cfg):
    """A kihagyandó mappa útvonala (vezerlo.json "kihagyott_mappak"), amelyben ez a mappa van, vagy amelyik ő maga;
    különben None. mappa: a forráson belüli útvonal. Kis-nagybetű, ékezet, a név eleji sorszám nem számít.
      "Régi*"      ilyen nevű mappa bárhol
      "/Archív*"   csak a főszinten, a landscape-ek mellett (egyik landscape-ben sincs benne)
      "02_BIR/SZ/Régi"   pontosan ez a mappa, útvonallal"""
    mintak = (cfg or {}).get("kihagyott_mappak") or []
    if not mintak:
        return None
    reszek = [r for r in mappa.replace("\\", "/").split("/") if r]
    gyokerek = [(cfg.get("folyamatlista") or {}).get("gyoker")] + [o["gyoker"] for o in cfg.get("objektumlista", [])]
    for i, r in enumerate(reszek):
        ut, fent = "/".join(reszek[:i + 1]), not any(gy and _illik(x, gy) for x in reszek[:i] for gy in gyokerek)
        for m in mintak:
            m = m.replace("\\", "/").rstrip("/")
            nev = m.lstrip("/")
            if "/" in nev:
                jo = _illik(ut, nev) or _illik(ut, "*/" + nev)
            else:
                jo = nev and (fent or not m.startswith("/")) and (_illik(r, nev) or _illik(szetvalaszt(r)[1], nev))
            if jo:
                return ut
    return None


def folyamatok(forras_mappa, cfg):
    """A folyamatlista a forrásmappa szerkezetéből: [{azonosito, nev, terulet, mappa}], a mappa szerint rendezve.
    Ha nincs beállítva, vagy nincs Process Landscape mappa: üres lista."""
    beall = cfg.get("folyamatlista") or {}
    if not beall.get("gyoker") or not forras_mappa:
        return []
    alap = hosszu_ut(forras_mappa)  # a 260 karakternél hosszabb útvonal is (common.hosszu_ut)
    out = []
    for gyoker in sorted(p for p in alap.rglob("*") if p.is_dir() and _illik(p.name, beall["gyoker"])):
        for mappa in sorted([gyoker] + [p for p in gyoker.rglob("*") if p.is_dir()]):
            if not any(c.is_dir() and _illik(c.name, beall.get("csatolmany_mappa", "*_Csatolmány*"))
                       for c in mappa.iterdir()):
                continue
            if mappa == gyoker:
                continue
            azonosito, nev = szetvalaszt(mappa.name)
            rel = mappa.relative_to(alap).as_posix()
            if kihagyott_mappa(rel, cfg):
                continue
            out.append({"azonosito": azonosito, "nev": nev, "mappa": rel,
                        "terulet": " / ".join(mappa.relative_to(gyoker).parts[:-1]) or None})
    return out


def mappa_folyamata(fajl, lista):
    """A fájl folyamata: a legmélyebb folyamatmappa, amely alatt van (fajl: a forrásmappán belüli útvonal), vagy None."""
    ut = fajl.replace("\\", "/")
    talalt = [f for f in lista if ut.startswith(f["mappa"] + "/")]
    return max(talalt, key=lambda f: len(f["mappa"])) if talalt else None
