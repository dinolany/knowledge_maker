"""HATÁLY — a szabályzat (SZ, UT, IE) hatályba lépése és hatályon kívül helyezése.

Mindkettő a dokumentum elején lévő nagy táblázat egy-egy sora; az érték dátum vagy üres. Az üres nem hiba: az is adat (pl. még
nem helyezték hatályon kívül). Hiba csak az, ha egyik sor sincs meg.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy (szabályzat), forma
  2. FORRÁSOK         FORRASOK      SZ, UT, IE
  3. KINYERÉS         hataly(): a táblázat két sora (eszkoztar/hataly.py; a dokumentum dátuma is ebből jön)
  4. ÖSSZEHASONLÍTÁS  nincs: két változat dátuma természetesen más; a később hatályba lépett dokumentum számít
  5. HIBALISTA        HIBAK: csak a hianyzik és a nem_parositott
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
from eszkoztar.hataly import MEZOK, hatalyok
from kinyerok._sablon import Jelolt, Kinyero
from kinyerok._targyak import SZABALYZAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Hatály",
    "birtokos": "hatálya",
    "leiras": "Mikor lépett hatályba, és mikor helyezték hatályon kívül a szabályzatot, a dokumentum elején lévő táblázatból.",
    "targy": SZABALYZAT,
    "forma": "{hatalyba_lepes: ÉÉÉÉ.HH.NN. | None, hatalyon_kivul: ÉÉÉÉ.HH.NN. | None, megjegyzes: {mező: ami a dátum helyén állt, "
             "ha nem dátum}, nincs_sor: [mező, amelynek sora sincs a táblázatban]}",
}

# ==================================================================================================
# 2. FORRÁSOK
# ==================================================================================================
FORRASOK = [
    {"forras": "sz", "szorzo": 1.0},
    {"forras": "ut", "szorzo": 1.0},
    {"forras": "ie", "szorzo": 1.0},
]

NEVEK = dict(zip(MEZOK, ("Hatályba lépés", "Hatályon kívül helyezés")))


class Birhataly(Kinyero):
    tipus = "birhataly"
    OSSZEHASONLITAS = False

    # ==============================================================================================
    # 3. KINYERÉS — SZ, UT, IE: ugyanaz
    # ==============================================================================================
    def hataly(self, doc):
        h = hatalyok(doc)
        if not h:
            return []
        hely = h.pop("hely")
        return [Jelolt(targy={}, ertek_szoveg="\n".join(f"{NEVEK[m]}: {_szoveg(h, m)}" for m in MEZOK), hely=hely, ertek=h)]

    sz = ut = ie = hataly


def _szoveg(h, m):
    return (h[m] or ("nincs ilyen sor a táblázatban" if m in h["nincs_sor"] else
                     f"nincs dátum („{h['megjegyzes'][m]}”)" if m in h["megjegyzes"] else "nincs megadva"))


# ==================================================================================================
# 5. HIBALISTA — a hibaesetek és a súlyosságuk a sablon kinyerőben vannak. Itt csak az, ami ennél a típusnál más.
# ==================================================================================================
HIBAK = {
    "hianyzik": {
        "leiras": "A szabályzat dokumentuma megvan, de nincs benne se hatályba lépés, se hatályon kívül helyezés sor.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: a dokumentum megvan ({dokumentumok}), de nincs benne se „Hatályba lépés”, se "
                  "„Hatályon kívül helyezés” sor.",
    },
    "elter": None,
    "kis_elteres": None,
    "tobb_jelolt": None,
    "nem_parositott": {
        "leiras": "A dokumentumban van hatály, de nem tudni, melyik szabályzaté: a nevében lévő kódhoz nincs mappa.",
        "szoveg": "A(z) {fajl} dokumentumban van hatály, de a nevében lévő kódhoz (SZ / UT / IE) nincs mappa a BIR-ben.",
    },
}
