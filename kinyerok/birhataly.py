"""HATÁLY — mikor lépett hatályba a szabályzat (SZ, UT, IE).

A dokumentum elején lévő nagy táblázat „Hatályba lépés” sora; az érték dátum vagy üres. Az üres nem hiba, az is adat. Hiba csak
az, ha ilyen sor sincs. A „Hatályon kívül helyezi” sort nem gyűjtjük: a szabályzat saját korábbi változatára mutat.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy (szabályzat), forma
  2. FORRÁSOK         FORRASOK      SZ, UT, IE
  3. KINYERÉS         hataly(): a táblázat sora (eszkoztar/hataly.py; a dokumentum dátuma is ebből jön)
  4. ÖSSZEHASONLÍTÁS  nincs: két változat dátuma természetesen más; a később hatályba lépett dokumentum számít
  5. HIBALISTA        HIBAK: csak a hianyzik és a nem_parositott
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
from eszkoztar.hataly import hatalyok
from kinyerok._sablon import Jelolt, Kinyero
from kinyerok._targyak import SZABALYZAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Hatály",
    "birtokos": "hatálya",
    "leiras": "Mikor lépett hatályba a szabályzat, a dokumentum elején lévő táblázatból.",
    "targy": SZABALYZAT,
    "forma": "{hatalyba_lepes: ÉÉÉÉ.HH.NN. | None, megjegyzes: ami a dátum helyén állt, ha nem dátum | None}",
}

# ==================================================================================================
# 2. FORRÁSOK
# ==================================================================================================
FORRASOK = [
    {"forras": "sz", "szorzo": 1.0},
    {"forras": "ut", "szorzo": 1.0},
    {"forras": "ie", "szorzo": 1.0},
]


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
        return [Jelolt(targy={}, ertek_szoveg=_szoveg(h), hely=hely, ertek=h)]

    sz = ut = ie = hataly


def _szoveg(h):
    return "Hatályba lépés: " + (h["hatalyba_lepes"] or "nincs megadva" + (f" („{h['megjegyzes']}”)" if h["megjegyzes"] else ""))


# ==================================================================================================
# 5. HIBALISTA — a hibaesetek és a súlyosságuk a sablon kinyerőben vannak. Itt csak az, ami ennél a típusnál más.
# ==================================================================================================
HIBAK = {
    "hianyzik": {
        "leiras": "A szabályzat dokumentuma megvan, de nincs benne „Hatályba lépés” sor.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: a dokumentum megvan ({dokumentumok}), de nincs benne „Hatályba lépés” sor.",
    },
    "elter": None,
    "kis_elteres": None,
    "tobb_jelolt": None,
    "nem_parositott": {
        "leiras": "A dokumentumban van hatály, de nem tudni, melyik szabályzaté: a nevében lévő kódhoz nincs mappa.",
        "szoveg": "A(z) {fajl} dokumentumban van hatály, de a nevében lévő kódhoz (SZ / UT / IE) nincs mappa a BIR-ben.",
    },
}
