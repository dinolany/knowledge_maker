"""Az objektumlista: minden, aminek a dokumentumait együtt kezeljük. A folyamatok (eszkoztar/folyamatlista.py) mellett,
velük egyenrangúan a szabályzatok és a security irányelvek. Mind a MAPPASZERKEZETBŐL jön (config.json "objektumlista"):

  02_BIR/SZ/SZ-012_Beszerzés/...                 SZ    szabályzat
  02_BIR/UT/UT-..., IE/IE-...                    UT, IE   a hierarchiában SZ > UT > IE
  03_EDTHU CSLC landscape/ISS/<számozott mappa>  ISS ┐ security irányelvek, egymással egyenrangúak
  03_EDTHU CSLC landscape/CSD/<számozott mappa>  CSD ┘

Egy szabály: {"tipus", "terulet": a választható nézet neve (eszkoztar/matrix.py), "gyoker": a terület mappájának neve (minta), "ag": a terület alatti mappa neve, vagy hiányzik,
"mappa": az objektum mappanevének mintája (reguláris kifejezés)}. Objektum a LEGFELSŐ illeszkedő mappa; ami alatta van,
az az ő dokumentuma (ha egy másik objektum is van benne, azé, ami közelebb van a fájlhoz).
A szülő (melyik UT melyik SZ alá tartozik) csak akkor ismert, ha az egyik mappája a másikban van; különben a
dokumentumok szövegéből derül ki, azt még nem nyerjük ki.
"""
import re
from pathlib import PurePosixPath

from common import hosszu_ut, norm
from eszkoztar.folyamatlista import _illik, folyamatok, kihagyott_mappa, szetvalaszt

FOLYAMAT = "FOLYAMAT"
FOLYAMAT_TERULET, EGYEB = "Folyamat landscape", "Egyéb mappák"


def teruletek(cfg):
    """[(terület neve, a mappája mintája)]: a Process Landscape, majd az objektumlista területei, a config sorrendjében."""
    gy = (cfg.get("folyamatlista") or {}).get("gyoker")
    return list(dict.fromkeys(([(FOLYAMAT_TERULET, gy)] if gy else [])
                              + [(sz["terulet"], sz["gyoker"]) for sz in cfg.get("objektumlista", [])]))


def fajl_terulete(fajl, cfg):
    """Melyik terület mappájában van a fájl (akkor is, ha egyik objektumhoz sem tartozik), különben EGYEB."""
    return next((t for r in PurePosixPath(fajl).parts[:-1] for t, gy in teruletek(cfg) if _illik(r, gy)), EGYEB)


def objektum_nev(o):
    return o["nev"] if not o["azonosito"] or o["nev"].startswith(o["azonosito"]) else f"{o['azonosito']} {o['nev']}"


def _ag(nev, ag):
    """A mappa neve az ág: 'ISS', '01_ISS', 'ISS - Standards', 'ISS-ek' (önálló szóként szerepel benne)."""
    return norm(ag) in norm(nev).split()


def _nev(mappanev, tipus):
    """(azonosító, név): 'SZ-PU-001_Beszerzés' -> ('SZ-PU-001', 'Beszerzés'); '3.2_Access control' -> ('3.2', ...)."""
    m = re.match(rf"\s*({re.escape(tipus)}[-_ ]?[\w.-]*?\d+(?:[.-]\d+)*)(?:[\s_.-]+(.*))?$", mappanev, re.I)
    if m:
        return m.group(1), (m.group(2) or "").strip() or mappanev
    return szetvalaszt(mappanev)


def objektumok(forras_mappa, cfg):
    """[{tipus, azonosito, nev, mappa, terulet, csoport, szulo: a befoglaló objektum mappája | None}], a folyamatokkal együtt,
    típus, azon belül mappa szerint."""
    out = [{"tipus": FOLYAMAT, "azonosito": f["azonosito"], "nev": f["nev"], "mappa": f["mappa"], "szulo": None,
            "terulet": FOLYAMAT_TERULET, "csoport": f["terulet"] or ""}
           for f in folyamatok(forras_mappa, cfg)]
    alap = hosszu_ut(forras_mappa)
    mappak = sorted(PurePosixPath(p.relative_to(alap).as_posix()) for p in alap.rglob("*") if p.is_dir()
                   and not kihagyott_mappa(p.relative_to(alap).as_posix(), cfg))
    for sz in cfg.get("objektumlista", []):
        minta, talalt = re.compile(sz["mappa"], re.I), set()
        for m in mappak:
            gy = next((i for i, r in enumerate(m.parts[:-1]) if _illik(r, sz["gyoker"])), None)
            if gy is None or not minta.search(m.name) or any(s in talalt for s in m.parents):
                continue
            if sz.get("ag"):  # az ág mappája a terület és az objektum között van, és maga nem objektum
                if _ag(m.name, sz["ag"]) and not any(_ag(r, sz["ag"]) for r in m.parts[gy + 1:-1]):
                    continue
                if not any(_ag(r, sz["ag"]) for r in m.parts[gy + 1:-1]):
                    continue
            talalt.add(m)
            azon, nev = _nev(m.name, sz["tipus"])
            out.append({"tipus": sz["tipus"], "azonosito": azon, "nev": nev, "mappa": str(m), "szulo": None,
                        "terulet": sz["terulet"], "csoport": sz["tipus"]})
    ismert = {o["mappa"]: o for o in out}
    for o in out:
        o["szulo"] = next((str(s) for s in PurePosixPath(o["mappa"]).parents
                           if str(s) in ismert and ismert[str(s)]["tipus"] != o["tipus"]), None)
    return out


def fajl_objektuma(fajl, lista):
    """Az objektum, amelyhez a fájl tartozik (a legközelebbi befoglaló mappa), vagy None."""
    ismert = {o["mappa"]: o for o in lista}
    return next((ismert[str(s)] for s in PurePosixPath(fajl.replace("\\", "/")).parents if str(s) in ismert), None)
