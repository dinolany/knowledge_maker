"""HATÁLY — a szabályzat (SZ, UT, IE) hatályba lépése, és hogy melyik másik szabályzatot helyezi hatályon kívül.

Mindkettő a dokumentum elején lévő nagy táblázat egy-egy sora. A „Hatályba lépés” dátum. A „Hatályon kívül helyezi” egy vagy több
másik szabályzat KÓDJA; az nem biztos, hogy a források között van, és ez nem hiba. Az üres sem hiba: nem vált le semmit. Hiba csak
az, ha egyik sor sincs meg.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy (szabályzat), forma
  2. FORRÁSOK         FORRASOK      SZ, UT, IE
  3. KINYERÉS         hataly(): a táblázat két sora (eszkoztar/hataly.py; a dokumentum dátuma is ebből jön)
  4. ÖSSZEHASONLÍTÁS  nincs: két változat dátuma természetesen más; a később hatályba lépett dokumentum számít
  5. HIBALISTA        HIBAK: csak a hianyzik és a nem_parositott
  6. KÁRTYA           a hivatkozott szabályzat egy kártya, bárhonnan hivatkoznak rá: kinyerok/_szabalyzatkartya.py
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
from eszkoztar.hataly import HELYEZI, hatalyok
from kinyerok._sablon import Jelolt, Kinyero
from kinyerok._szabalyzatkartya import Szabalyzatkartya
from kinyerok._targyak import SZABALYZAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Hatály",
    "birtokos": "hatálya",
    "leiras": "Mikor lépett hatályba a szabályzat, és melyik másikat helyezi hatályon kívül, a dokumentum elején lévő táblázatból.",
    "targy": SZABALYZAT,
    "kartya": "birmelleklet",  # a hivatkozott szabályzat ugyanabba a kártyába kerül, mint a mellékletként hivatkozott
    "forma": "{hatalyba_lepes: ÉÉÉÉ.HH.NN. | None, hatalyon_kivul_helyezi: [{kod, megnevezes, url}], hatalyon_kivul: a saját hatályának "
             "vége, ha a sorban kód helyett dátum áll | None, megjegyzes: {mező: ami az érték helyén állt, ha se dátum, se kód}, nincs_sor: [mező, amelynek sora sincs a táblázatban]}",
}

# ==================================================================================================
# 2. FORRÁSOK
# ==================================================================================================
FORRASOK = [
    {"forras": "sz", "szorzo": 1.0},
    {"forras": "ut", "szorzo": 1.0},
    {"forras": "ie", "szorzo": 1.0},
]


class Birhataly(Szabalyzatkartya, Kinyero):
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
    def nincs(*mezok):
        mj = next((h["megjegyzes"][m] for m in mezok if m in h["megjegyzes"]), None)
        return "nincs ilyen sor a táblázatban" if set(mezok) & set(h["nincs_sor"]) else f"nincs megadva („{mj}”)" if mj else "nincs megadva"
    sorok = [f"Hatályba lépés: {h['hatalyba_lepes'] or nincs('hatalyba_lepes')}"]
    if h["hatalyon_kivul"]:  # kód helyett dátum: a saját hatályának a vége
        sorok.append(f"Hatályon kívül helyezés: {h['hatalyon_kivul']}")
    if h[HELYEZI] or not h["hatalyon_kivul"]:
        sorok.append("Hatályon kívül helyezi: " + ("; ".join(" ".join(filter(None, (x["kod"], x["megnevezes"]))) for x in h[HELYEZI])
                                                   or nincs(HELYEZI, "hatalyon_kivul")))
    return "\n".join(sorok)


# ==================================================================================================
# 5. HIBALISTA — a hibaesetek és a súlyosságuk a sablon kinyerőben vannak. Itt csak az, ami ennél a típusnál más.
# ==================================================================================================
HIBAK = {
    "hianyzik": {
        "leiras": "A szabályzat dokumentuma megvan, de nincs benne se hatályba lépés, se hatályon kívül helyezi sor.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: a dokumentum megvan ({dokumentumok}), de nincs benne se „Hatályba lépés”, se "
                  "„Hatályon kívül helyezi” sor.",
    },
    "elter": None,
    "kis_elteres": None,
    "tobb_jelolt": None,
    "nem_parositott": {
        "leiras": "A dokumentumban van hatály, de nem tudni, melyik szabályzaté: a nevében lévő kódhoz nincs mappa.",
        "szoveg": "A(z) {fajl} dokumentumban van hatály, de a nevében lévő kódhoz (SZ / UT / IE) nincs mappa a BIR-ben.",
    },
}
