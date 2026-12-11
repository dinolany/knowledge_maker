"""FOLYAMATFELELŐS — aki a folyamat végrehajtásáért felel.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy, forma
  2. FORRÁSOK         FORRASOK      prioritási sorrendben, szorzóval; az érték az első forrásé, amelyik megadja
  3. KINYERÉS         a forrásmetódusok, ugyanabban a sorrendben
  4. ÖSSZEHASONLÍTÁS  elteresek(): MI nem egyezik két forrás értéke között (nagy / kicsi) · és a másik
                      tudáselemmel való összevetés szabálya
  5. HIBALISTA        HIBAK (csak a típusra jellemző szövegek), ELLENORZESEK
A hibakezelés menete (mikor elter / kis_elteres / tobb_jelolt / hianyzik, milyen súlyossággal) a sablon
kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
from common import norm
from kinyerok._sablon import Jelolt, Kinyero
from kinyerok._szemelyek import megnevezes, parse_persons, szemely_elteresek, szerepkor_kulcs
from kinyerok._targyak import FOLYAMAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Folyamatfelelős",
    "birtokos": "folyamatfelelőse",  # a hibaszövegben: „a(z) X folyamat folyamatfelelőse”
    "leiras": "Aki a folyamat végrehajtásáért felel.",
    "targy": FOLYAMAT,  # szabályzat + folyamat (kinyerok/_targyak.py)
    "forma": "egy vagy több {szerepkor, nev}; a cella eredeti szövege is megmarad",
}

# ==================================================================================================
# 2. FORRÁSOK — prioritási sorrendben, szorzóval (a szorzó = a tudáselem megbízhatósága, ha onnan jön).
#    A kinyerő FOLYAMATONKÉNT keres (a folyamatlista: a Process Landscape mappái, eszkoztar/folyamatlista.py):
#      egy jelölt  -> az a tudáselem
#      több jelölt -> a tudáselem a listában előrébb álló forrásé; a többi jelöltet a sablon összeveti vele
#      nincs       -> nincs tudáselem (hianyzik, ha van forrásdokumentum)          (lásd kinyerok/_sablon.py)
#    Melyik folyamathoz tartozik egy jelölt: ha a dokumentum egy folyamat mappájában van és egy folyamatról szól,
#    ahhoz; különben a jelöltben megadott folyamatnév alapján.
# ==================================================================================================
FORRASOK = [
    {"forras": "folyamatleiras", "szorzo": 0.7},  # ELSŐDLEGES: folyamatleírás, fejléc „Folyamatgazda:” sora
]
# A szabályzatok (BIR) felelősségi mátrixa egyelőre NEM forrás: a szabályzat folyamatai nem mindig Process Landscape
# folyamatok.

# --- a kinyeréshez használt nevek ---
# a folyamatleírás fejlécének címkéi (a config.json metadata_labels kulcsai)
FEJLEC_FOLYAMAT, FEJLEC_FELELOS = "folyamat", "felelos"


class Folyamatfelelos(Kinyero):
    tipus = "folyamatfelelos"

    # ==============================================================================================
    # 3. KINYERÉS — forrásonként egy metódus, a FORRASOK neveivel és sorrendjében
    # ==============================================================================================
    def folyamatleiras(self, doc):
        """Folyamatleírás: a fejléc „Folyamatgazda:” sora (a folyamat: a fejléc „Folyamat:” sora, ha nincs, a dokumentum
        mappája)."""
        nev, felelos = doc.fejlec(FEJLEC_FOLYAMAT), doc.fejlec(FEJLEC_FELELOS)
        return [Jelolt(targy={"folyamat": nev} if nev else {}, ertek_szoveg=felelos, hely="fejléc")] if felelos else []

    def ertelmez(self, szoveg):
        """A cella szövege -> [{szerepkor, nev}] (kinyerok/_szemelyek.py)."""
        return parse_persons(szoveg)

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS — MI nem egyezik; a menet (elter / kis_elteres / tobb_jelolt) a sablon kinyerőé
    # ==============================================================================================
    def elteresek(self, a, b):
        """Mi nem egyezik a tudáselem (a) és egy másik jelölt (b) felelőse között, súlyossággal:
          szerepkör egyezik, a név más · a név egyezik, a szerepkör más  -> kicsi
          se a szerepkör, se a név nincs meg a másikban                 -> nagy"""
        return szemely_elteresek(a, b)

    def felelos_a_szereplok_kozott(self, vizsgalt, masik, kornyezet):
        """Összevetés a folyamatszereplők tudáselemmel (ELLENORZESEK -> felelos_nem_szereplo), SZEREPKÖR alapján:
          - a folyamatfelelős szerepköre benne van-e a szereplők között
          - ha a szereplőknél van megadott „felelős” szerep, ugyanaz-e a szerepkör
        A „résztvevő” szerepű szereplő (pl. BIC export) nem mond ellent a felelősnek."""
        out = []
        szereplok = masik["ertek"]
        lista = "; ".join(megnevezes(p) for p in szereplok)
        for p in vizsgalt["ertek"]:
            if szerepkor_kulcs(p) in {szerepkor_kulcs(x) for x in szereplok}:
                continue
            nevvel = [x for x in szereplok if p.get("nev") and x.get("nev") and norm(x["nev"]) == norm(p["nev"])]
            if nevvel:  # a személy megvan, de más szerepkörrel: kis eltérés
                out.append(self.talalat("szerepkor|" + szerepkor_kulcs(p), "kicsi",
                                        problema=f"„{p['nev']}” a szereplők között más szerepkörrel szerepel "
                                                 f"({p.get('szerepkor') or '—'} ↔ {nevvel[0].get('szerepkor') or '—'})"))
            else:  # se a szerepkör, se a név: nagy eltérés
                out.append(self.talalat("nincs|" + szerepkor_kulcs(p), "nagy",
                                        problema=f"„{megnevezes(p)}”: se a szerepköre, se a neve nincs a szereplők "
                                                 f"között ({lista})"))
        megadott = [p for p in szereplok if p.get("szerep") == "felelős"]
        felelos = {szerepkor_kulcs(p) for p in vizsgalt["ertek"]}
        if not out and megadott and {szerepkor_kulcs(p) for p in megadott} != felelos:
            out.append(self.talalat("elter", "nagy", problema="a szereplők között más a felelős: "
                                    + "; ".join(megnevezes(p) for p in megadott)))
        return out


# ==================================================================================================
# 5. HIBALISTA — a hibaesetek, a súlyosságuk és az alapszövegük a sablon kinyerőben vannak (kinyerok/_sablon.py
#    ALAP_HIBAK), minden kinyerőnél ugyanazok. Itt csak az, ami ennél a típusnál más: {"eset": {"leiras", "szoveg"}};
#    kikapcsolás: {"eset": None}; választható eset (potolt): {"potolt": {}}.
# ==================================================================================================
HIBAK = {
    "hianyzik": {"leiras": "A folyamatnak van folyamatleírása, de a fejlécében nincs „Folyamatgazda:” sor."},
    "elter": {"leiras": "Több jelölt van, és lényegesen eltérnek: valamelyik felelős a másik forrásban se a "
                        "szerepkörével, se a nevével nincs meg. A tudáselem a FORRASOK sorrendjében első forrásé."},
    "kis_elteres": {"leiras": "Több jelölt van, és csak kicsit térnek el: ugyanaz a szerepkör más személlyel, vagy "
                              "ugyanaz a személy más szerepkörrel (pozícióval)."},
}

# Összevetés más tudáselemmel. vizsgalt: 'tudaselem' (a tudáselem értéke) vagy 'jeloltek' (minden jelölt külön);
# osszevetve: a másik típus, ugyanarra a tárgyra; szabaly: a fenti metódus, amely a hibákat megtalálja
# (self.talalat(...), mindegyik a saját súlyosságával). Ha a másik tudáselem hiányzik, az ellenőrzés kimarad.
ELLENORZESEK = {
    "felelos_nem_szereplo": {
        "sulyossag": "nagy",
        "leiras": "A folyamatfelelős nincs a folyamatszereplők között: se a szerepköre, se a neve (nagy), vagy a neve "
                  "megvan, de más szerepkörrel (kicsi); vagy a szereplőknél más a megadott felelős (nagy).",
        "vizsgalt": "tudaselem",
        "osszevetve": "folyamatszereplok",
        "szabaly": "felelos_a_szereplok_kozott",
        "szoveg": "A(z) „{folyamat}” folyamat folyamatfelelőse ({fajl}: {ertek}): {problema}.",
    },
}
