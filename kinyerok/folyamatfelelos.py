"""FOLYAMATFELELŐS — aki a folyamat végrehajtásáért felel.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy, forma
  2. FORRÁSOK         FORRASOK      prioritási sorrendben, szorzóval; az érték az első forrásé, amelyik megadja
  3. KINYERÉS         a forrásmetódusok, ugyanabban a sorrendben
  4. ÖSSZEHASONLÍTÁS  azonos(): mikor egyezik két forrás értéke · és a másik tudáselemmel való összevetés szabálya
  5. HIBALISTA        HIBAK, ELLENORZESEK: mi kerül a hibalistára, milyen szöveggel
"""
from extract import Jelolt, Kinyero
from kinyerok._szemelyek import megnevezes, parse_persons, same_persons, szerepkor_kulcs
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
#      több jelölt -> a tudáselem a listában előrébb álló forrásé; a hibalistára kerül (elter / tobb_jelolt)
#      nincs       -> nincs tudáselem; a hibalistára kerül (hianyzik)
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
    # 4. ÖSSZEHASONLÍTÁS
    # ==============================================================================================
    def azonos(self, a, b):
        """A tudáselem értéke és egy másik jelölt ugyanazt a felelőst adja-e. Ha mindkettőben van személynév,
        a nevek számítanak, különben a szerepkörök. Ha nem azonos -> „elter” a hibalistán."""
        return same_persons(a, b)

    def felelos_a_szereplok_kozott(self, vizsgalt, masik, kornyezet):
        """Összevetés a folyamatszereplők tudáselemmel (ELLENORZESEK -> felelos_nem_szereplo), SZEREPKÖR alapján:
          - a folyamatfelelős szerepköre benne van-e a szereplők között
          - ha a szereplőknél van megadott „felelős” szerep, ugyanaz-e a szerepkör
        A „résztvevő” szerepű szereplő (pl. BIC export) nem mond ellent a felelősnek."""
        felelos = {szerepkor_kulcs(p) for p in vizsgalt["ertek"]}
        szereplok = {szerepkor_kulcs(p) for p in masik["ertek"]}
        if not felelos <= szereplok:
            return [{"kulcs": "nincs", "problema": "nincs a szereplők között ("
                     + "; ".join(megnevezes(p) for p in masik["ertek"]) + ")"}]
        megadott = [p for p in masik["ertek"] if p.get("szerep") == "felelős"]
        if megadott and {szerepkor_kulcs(p) for p in megadott} != felelos:
            return [{"kulcs": "elter", "problema": "a szereplők között más a felelős: "
                     + "; ".join(megnevezes(p) for p in megadott)}]
        return []


# ==================================================================================================
# 5. HIBALISTA — csak az itt felsorolt eset kerül a listára; egy eset törlésével kikapcsolható.
#    Helyőrzők: {targy} (pl. „Change Management” folyamat (6.2.2.3)), {folyamat}, {folyamat_azonosito},
#    {tipus_birtokos}, {fajl}, és esetenként: hianyzik: {forrasok} · elter: {forras}, {forras_fajl}, {ertek},
#    {elteresek} · tobb_jelolt: {darab}, {forras}, {forras_fajl}, {ertek}, {tovabbi}
# ==================================================================================================
HIBAK = {
    "hianyzik": {
        "leiras": "A folyamatnak van forrásdokumentuma, de egyikből sem jön ki a felelős.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: a forrásdokumentum megvan ({dokumentumok}), de nem található "
                  "benne. Ha a folyamatnak nincs forrásdokumentuma, az nem itt, hanem a dokumentáltsági mátrixban "
                  "jelenik meg.",
    },
    "elter": {
        "leiras": "Több jelölt van, és eltérnek egymástól. A tudáselem a FORRASOK sorrendjében első forrásé.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: több forrás, eltérő tartalommal. A tudáselem a(z) {forras} "
                  "({forras_fajl}) szerint: {ertek}; ettől eltér: {elteresek}.",
    },
    "tobb_jelolt": {
        "leiras": "Több jelölt van, és egyeznek. A tudáselem a FORRASOK sorrendjében első forrásé.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: {darab} forrás adja meg, egyező tartalommal. A tudáselem a(z) "
                  "{forras} ({forras_fajl}) szerint; további: {tovabbi}.",
    },
    "nem_parositott": {
        "leiras": "A jelölt egyik folyamathoz sem kapcsolható: a dokumentum nincs folyamat mappájában (vagy több "
                  "folyamatról szól), és a benne szereplő folyamatnév nincs a Process Landscape-ben.",
        "szoveg": "A(z) {fajl} dokumentum „{folyamat}” folyamatra ad felelőst, de ilyen nevű folyamat nincs a "
                  "Process Landscape-ben. Vagy hiányzik a folyamatmappa, vagy eltér a megnevezés.",
    },
}

# Összevetés más tudáselemmel. vizsgalt: 'tudaselem' (a tudáselem értéke) vagy 'jeloltek' (minden jelölt külön);
# osszevetve: a másik típus, ugyanarra a tárgyra; szabaly: a fenti metódus, amely a hibákat megtalálja.
# Ha a másik tudáselem hiányzik (NaN), az ellenőrzés kimarad (azt a másik típus 'hianyzik' hibája jelzi).
ELLENORZESEK = {
    "felelos_nem_szereplo": {
        "leiras": "A folyamatfelelős szerepköre nincs a folyamatszereplők között, vagy a szereplőknél más a felelős.",
        "vizsgalt": "tudaselem",
        "osszevetve": "folyamatszereplok",
        "szabaly": "felelos_a_szereplok_kozott",
        "szoveg": "A(z) „{folyamat}” folyamat folyamatfelelőse ({fajl}: {ertek}): {problema}.",
    },
}
