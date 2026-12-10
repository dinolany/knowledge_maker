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
# 2. FORRÁSOK — prioritási sorrendben. Az érték az ELSŐ forrásé, amelyik megadja (ha az első nem az, „pótolt”).
#    szorzo: mennyire bízunk a forrásban (a tudáselem megbízhatósága)
#    targyat_letrehoz: ennek a forrásnak minden sora egy tudáselem (akkor is, ha üres); a többi forrás csak
#                      ehhez kapcsolódhat, a folyamat neve alapján
# ==================================================================================================
FORRASOK = [
    {"forras": "szabalyzat_matrix", "szorzo": 1.0, "targyat_letrehoz": True},  # ELSŐDLEGES: szabályzat, mátrix
    {"forras": "folyamatleiras", "szorzo": 0.7},                             # folyamatleírás, fejléc
]

# --- a kinyeréshez használt nevek ---
# a mátrixot ezekről az oszlopokról ismerjük fel (a config.json matrix_columns kulcsai)
MATRIX_OSZLOPOK = ["folyamat", "felelos"]
# a folyamatleírás fejlécének címkéi (a config.json metadata_labels kulcsai)
FEJLEC_FOLYAMAT, FEJLEC_FELELOS = "folyamat", "felelos"


class Folyamatfelelos(Kinyero):
    tipus = "folyamatfelelos"

    # ==============================================================================================
    # 3. KINYERÉS — forrásonként egy metódus, a FORRASOK neveivel és sorrendjében
    # ==============================================================================================
    def szabalyzat_matrix(self, doc):
        """Szabályzat, felelősségi mátrix: soronként a „Felelős” oszlop (üres cella is jelölt: a folyamat létezik)."""
        szab = {"szabalyzat": doc.azonosito or doc.fajl, "szabalyzat_cim": doc.cim}
        return [Jelolt(targy={**szab, "folyamat": sor["folyamat"]}, ertek_szoveg=sor["felelos"], hely=sor["_hely"])
                for sor in doc.tablazat_sorok(MATRIX_OSZLOPOK)]

    def folyamatleiras(self, doc):
        """Folyamatleírás: a fejléc „Folyamat:” + „Folyamatgazda:” sora, és ha van, a dokumentum mátrixa."""
        out = []
        nev = doc.fejlec(FEJLEC_FOLYAMAT)
        if nev:
            out.append(Jelolt(targy={"folyamat": nev}, ertek_szoveg=doc.fejlec(FEJLEC_FELELOS) or "", hely="fejléc"))
        out += [Jelolt(targy={"folyamat": sor["folyamat"]}, ertek_szoveg=sor["felelos"], hely=sor["_hely"])
                for sor in doc.tablazat_sorok(MATRIX_OSZLOPOK)]  # ha a folyamatleírásban is van mátrix
        return out

    def ertelmez(self, szoveg):
        """A cella szövege -> [{szerepkor, nev}] (kinyerok/_szemelyek.py)."""
        return parse_persons(szoveg)

    def ellenoriz(self, doc, forras, jeloltek):
        """Figyelmeztetés a futási riportba (nem a hibalista): a forrásdokumentum hiányossága."""
        w = []
        if forras == "szabalyzat_matrix":
            if not jeloltek:
                w.append("nem található felelősségi mátrix (folyamat + felelős oszlopú táblázat)")
            w += [f"üres felelős: {j.targy['folyamat']}" for j in jeloltek if not j.ertek_szoveg.strip()]
        elif forras == "folyamatleiras" and not jeloltek:
            w.append("folyamatleírás, de nincs benne folyamat (fejléc 'Folyamat:' sor vagy mátrix táblázat)")
        return w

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
#    Helyőrzők a szövegben: a tárgy mezői ({folyamat}, {szabalyzat}, {szabalyzat_cim}), {targy}, {tipus_birtokos},
#    {fajl}, és esetenként: hianyzik: {forrasok} · potolt: {forras}, {datum_megnevezes}, {datum}, {ertek}
#    · elter: {forras}, {forras_fajl}, {ertek}, {elteresek}
# ==================================================================================================
HIBAK = {
    "hianyzik": {
        "leiras": "Egyik forrás sem adja meg az értéket (NaN).",
        "szoveg": "A(z) „{folyamat}” folyamat {tipus_birtokos} egyik forrásban sincs megadva ({forrasok}). "
                  "Szabályzat: {szabalyzat_cim} ({szabalyzat}).",
    },
    "potolt": {
        "leiras": "Az elsődleges forrás nem adja meg, az értéket alacsonyabb megbízhatóságú forrásból vettük.",
        "szoveg": "A(z) {szabalyzat_cim} ({szabalyzat}) nem nevezi meg, ki a(z) „{folyamat}” folyamat "
                  "{tipus_birtokos}; a(z) {forras} ({fajl}, {datum_megnevezes}: {datum}) szerint: {ertek}.",
    },
    "elter": {
        "leiras": "Van a tudáselem értékétől eltérő jelölt. A tudáselem értéke a magasabb rendű forrásé.",
        "szoveg": "A(z) „{folyamat}” folyamat {tipus_birtokos} nem egyértelmű: a tudáselem értéke ({forras}, "
                  "{forras_fajl}): {ertek}; ettől eltér: {elteresek}.",
    },
    "nem_parositott": {
        "leiras": "A jelölt egyetlen tudáselemhez sem kapcsolható: a folyamat neve egyik szabályzat mátrixában "
                  "sem szerepel.",
        "szoveg": "A(z) „{folyamat}” folyamatra ({fajl}) van jelölt, de egyik szabályzat felelősségi mátrixában "
                  "sem szerepel. Vagy hiányzik a szabályzatból, vagy eltér a megnevezés.",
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
