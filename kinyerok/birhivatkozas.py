"""SZABÁLYZAT HIVATKOZÁSAI — a szabályzatok (SZ, UT, IE) dokumentumaiban lévő hivatkozások (weboldal, SharePoint, fájl).

Ugyanaz a kinyerés, mint a folyamatoknál (kinyerok/folyamathivatkozas.py): ugyanúgy ismeri fel, ugyanaz a megbízhatóság, és
UGYANABBA A KÁRTYÁBA kerül: ugyanaz az URL egy kártya, akár folyamat, akár szabályzat dokumentumában van.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy (szabályzat), forma, melyik típus kártyájába kerül
  2. FORRÁSOK         FORRASOK      SZ, UT, IE (a mellékletek nem)
  3. KINYERÉS         a folyamathivatkozas hivatkozasok() metódusa
  4. ÖSSZEHASONLÍTÁS  EGY_DOKUMENTUM: ha több változat van a mappában, a legfrissebb számít
  5. HIBALISTA        HIBAK: minden eset kikapcsolva
  6. KÁRTYA           a folyamathivatkozas kártyái
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
from kinyerok._targyak import SZABALYZAT
from kinyerok.folyamathivatkozas import DEFINICIO as _ALAP
from kinyerok.folyamathivatkozas import KARTYA_HIBAK, Folyamathivatkozas  # noqa: F401  (KARTYA_HIBAK: a betöltő olvassa)

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Szabályzat hivatkozásai",
    "birtokos": "hivatkozásai",
    "leiras": "A szabályzat dokumentumában lévő hivatkozások (weboldal, SharePoint, fájl, alkalmazás).",
    "targy": SZABALYZAT,
    "kartya": "folyamathivatkozas",
    "forma": _ALAP["forma"],
}

# ==================================================================================================
# 2. FORRÁSOK
# ==================================================================================================
FORRASOK = [
    {"forras": "sz", "szorzo": 1.0},
    {"forras": "ut", "szorzo": 1.0},
    {"forras": "ie", "szorzo": 1.0},
]


class Birhivatkozas(Folyamathivatkozas):
    tipus = "birhivatkozas"
    GYUJTO = True
    EGY_DOKUMENTUM = True

    # ==============================================================================================
    # 3. KINYERÉS — SZ, UT, IE: ugyanaz
    # ==============================================================================================
    sz = ut = ie = Folyamathivatkozas.hivatkozasok


# ==================================================================================================
# 5. HIBALISTA — nem kötelező adat: ha nincs, az nem hiba
# ==================================================================================================
HIBAK = {
    "hianyzik": None,
    "elter": None,
    "kis_elteres": None,
    "tobb_jelolt": None,
    "nem_parositott": None,
}
