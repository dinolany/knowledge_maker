"""SZABÁLYZATKONTAKT — a szabályzatok (SZ, UT, IE) dokumentumaiban lévő kontaktok.

Ugyanaz a kinyerés, mint a folyamatoknál (kinyerok/folyamatkontakt.py): ugyanúgy ismeri fel, ugyanaz a megbízhatóság, és
UGYANABBA A KÁRTYÁBA kerül: ugyanaz az e-mail-cím egy kártya, akár folyamat, akár szabályzat dokumentumában van.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy (szabályzat), forma, melyik típus kártyájába kerül
  2. FORRÁSOK         FORRASOK      SZ, UT, IE (a mellékletek nem)
  3. KINYERÉS         a folyamatkontakt kontaktok() metódusa
  4. ÖSSZEHASONLÍTÁS  EGY_DOKUMENTUM: ha több változat van a mappában, a legfrissebb számít
  5. HIBALISTA        HIBAK: minden eset kikapcsolva
  6. KÁRTYA           a folyamatkontakt kártyái
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
from kinyerok._targyak import SZABALYZAT
from kinyerok.folyamatkontakt import DEFINICIO as _ALAP
from kinyerok.folyamatkontakt import KARTYA_HIBAK, Folyamatkontakt  # noqa: F401  (KARTYA_HIBAK: a betöltő olvassa)

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Szabályzat kontaktjai",
    "birtokos": "kontaktjai",
    "leiras": "A szabályzat dokumentumában e-mail-címmel megadott személyek és csoportok.",
    "targy": SZABALYZAT,
    "kartya": "folyamatkontakt",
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


class Birkontakt(Folyamatkontakt):
    tipus = "birkontakt"
    GYUJTO = True
    EGY_DOKUMENTUM = True

    # ==============================================================================================
    # 3. KINYERÉS — SZ, UT, IE: ugyanaz
    # ==============================================================================================
    sz = ut = ie = Folyamatkontakt.kontaktok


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
