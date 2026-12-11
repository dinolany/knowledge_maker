"""FOLYAMATSZEREPLŐK — a folyamat szereplői: SZEREPKÖRÖK, mindegyik a folyamatban betöltött szerepével.

A szereplőt a szerepköre azonosítja (pl. „Change manager”, „Jogi osztályvezető”). Ha a forrás egy személy nevét
is megadja, az kiegészítő információ: ha két forrásban ugyanannál a szerepkörnél más a név, az csak kis eltérés.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO   megnevezés, tárgy, forma
  2. FORRÁSOK         FORRASOK    prioritási sorrendben, szorzóval; az érték az első forrásé, amelyik megadja
  3. KINYERÉS         a forrásmetódusok, ugyanabban a sorrendben
  4. ÖSSZEHASONLÍTÁS  elteresek(): MI nem egyezik két forrás értéke között (nagy / kicsi)
  5. HIBALISTA        HIBAK (csak a típusra jellemző szövegek), ELLENORZESEK
A hibakezelés menete (mikor elter / kis_elteres / tobb_jelolt / hianyzik, milyen súlyossággal) a sablon
kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
from common import norm
from kinyerok._sablon import Jelolt, Kinyero
from kinyerok._bic import bic_folyamat
from kinyerok import _raci
from kinyerok._targyak import FOLYAMAT
from kinyerok._szemelyek import parse_persons, szemely_elteresek

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Folyamatszereplők",
    "birtokos": "szereplői",  # a hibaszövegben: „a(z) X folyamat szereplői”
    "leiras": "A folyamat összes szereplője (szerepköre), mindegyik a folyamatban betöltött szerepével.",
    "targy": FOLYAMAT,  # szabályzat + folyamat (kinyerok/_targyak.py)
    "forma": "[{szerep, szerepkor, nev}]; szerep: felelős | végrehajtó | jóváhagyó | közreműködő | tájékoztatandó | résztvevő. "
             "A szöveg soronként 'Szerep: szerepkör (név)'.",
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
#    ELSŐDLEGES a folyamat RACI-ja: ugyanazok a RACI-források, ugyanabban az elsőbbségi sorrendben, mint a Folyamat
#    RACI tudáselemnél (kinyerok/folyamatraci.py), így a szereplők a folyamat kiválasztott RACI-jának szerepkör-
#    oszlopai, a szerep a betűkből. A RACI-n kívüli forrás (folyamatleírás „Szereplők” fejezete) csak ezután, kisebb
#    megbízhatósággal, és összevetjük a RACI-val. Két RACI egymás közti eltérése a Folyamat RACI hibalistáján van.
FORRASOK = [
    {"forras": "bic_word", "szorzo": 1.0},                                    # 1. BIC export RACI-ja
    {"forras": "folyamatleiras_raci", "szorzo": 1.0, "kotelezo": False},      # 2. folyamatleírásba beszúrt RACI
    {"forras": "raci", "szorzo": 1.0},                                        # 3. RACI dokumentum
    {"forras": "one_pager", "szorzo": 0.9, "kotelezo": False},                # 4. egyéb dokumentum RACI-ja
    {"forras": "felhasznaloi_kezikonyv", "szorzo": 0.9, "kotelezo": False},
    {"forras": "beallitasi_utmutato", "szorzo": 0.9, "kotelezo": False},
    {"forras": "folyamatleiras", "szorzo": 0.5},  # RACI nélkül: a folyamatleírás „Szereplők” fejezete
]
# A szabályzatok (BIR) felelősségi mátrixa egyelőre NEM forrás: a szabályzat folyamatai nem mindig Process Landscape
# folyamatok.

# --- a kinyeréshez használt nevek ---
# BIC Word export: a szereplők fejezete; a tábla fejlécsorának szavai (ezt a sort kihagyjuk); a szerep neve
# (a BIC erőforráslistája nem mond felelős / jóváhagyó szerepet, csak a szerepköröket)
BIC_SZEREPLO_FEJEZETEK = ["description of used resources"]
BIC_FEJLEC = ["role", "szerepkör"]
BIC_SZEREP = "Résztvevő"
# folyamatleírás: a szereplő-fejezet címei, a táblázat oszlopai, és a fejléc címkéje, amely a folyamat nevét adja
SZEREPLO_FEJEZETEK = ["szereplők", "résztvevők", "szerepkörök"]
OSZLOP_SZEREPLO = ["szereplő", "résztvevő", "szerepkör", "munkakör"]
OSZLOP_SZEREP = ["szerep", "szerepe", "feladat", "felelősség"]
FEJLEC_FOLYAMAT = "folyamat"

# a szerep egységes neve (normalizált előtag -> név), hogy a források összevethetők legyenek
_SZEREP_NEV = [("felel", "felelős"), ("vegrehajt", "végrehajtó"), ("jovahagy", "jóváhagyó"), ("engedely", "jóváhagyó"),
               ("kozremuk", "közreműködő"), ("bevont", "közreműködő"), ("tajekoztat", "tájékoztatandó"),
               ("resztvevo", "résztvevő")]


def szerep_nev(s):
    n = norm(s)
    return next((nev for elotag, nev in _SZEREP_NEV if n.startswith(elotag)), (s or "").strip().lower())


def _raci_jelolt(targy, hely, adat):
    """RACI-ból jött szereplők: szerepkörönként a legerősebb betű szerinti szerep (A jóváhagyó > R végrehajtó >
    C közreműködő > I tájékoztatandó), a fejléc sorrendjében; "forras": "raci" jelzi, hogy a folyamat RACI-jából
    jön (két RACI eltérését nem itt jelezzük)."""
    ertek = [{**p, "forras": "raci"} for p in _raci.szereplok(adat)]
    return Jelolt(targy=targy, ertek=ertek, hely=hely,
                  ertek_szoveg="\n".join(f"{p['szerep'].capitalize()}: {p['szerepkor']}" for p in ertek))


class Folyamatszereplok(Kinyero):
    tipus = "folyamatszereplok"

    # ==============================================================================================
    # 3. KINYERÉS — forrásonként egy metódus, a FORRASOK neveivel és sorrendjében
    # ==============================================================================================
    def bic_word(self, doc):
        """BIC Word export, STRUKTÚRAKÉNT: ha van „Responsibilities in the process” RACI (kinyerok/_raci.py
        bic_raci), CSAK abból: szerepkörönként a legerősebb betű szerinti szerep (A > R > C > I). Ha nincs RACI,
        a „Description of used resources” táblázat (Role | leírás) szerepkörei, „résztvevő”-ként.
        A folyamat neve a dokumentum címe, a sorszám nélkül ("6.2.2.3.1 Change Management" -> "Change Management")."""
        nev = bic_folyamat(doc)
        if not nev:
            return []
        r = _raci.bic_raci(doc)
        if r:
            return [_raci_jelolt({"folyamat": nev}, *r)]
        ertek = []
        fz = doc.szakasz(*BIC_SZEREPLO_FEJEZETEK)
        megvan = {norm(p["szerepkor"]) for p in ertek}
        for t in fz.tablazatok():
            for sor in t.sorok:  # 1. cella: a szerepkör, 2.: a leírása (nem kell)
                szerepkor = sor[0].strip() if sor else ""
                if szerepkor and norm(szerepkor) not in {norm(f) for f in BIC_FEJLEC} and norm(szerepkor) not in megvan:
                    ertek.append({"szerep": szerep_nev(BIC_SZEREP), "szerepkor": szerepkor, "nev": None})
                    megvan.add(norm(szerepkor))
        if not ertek:
            return []
        return [Jelolt(targy={"folyamat": nev}, ertek=ertek, hely=fz.hely,
                       ertek_szoveg="\n".join(f"{p['szerep'].capitalize()}: {p['szerepkor']}" for p in ertek))]

    def raci(self, doc):
        """RACI-mátrix (kinyerok/_raci.py), STRUKTÚRAKÉNT (nincs szöveggé lapítás és újraértelmezés): minden
        szerepkör egy szereplő, a szerepe a legerősebb betűje szerint (A jóváhagyó > R végrehajtó > C közreműködő >
        I tájékoztatandó). A folyamatot a dokumentum mappája dönti el."""
        r = _raci.raci(doc)
        return [_raci_jelolt({}, *r)] if r else []

    def folyamatleiras_raci(self, doc):
        """A folyamatleírásba beszúrt RACI-mátrix szerepkör-oszlopai (ugyanaz a felismerés, mint a RACI dokumentumnál)."""
        nev = doc.fejlec(FEJLEC_FOLYAMAT)
        return [Jelolt(**{**j.__dict__, "targy": {"folyamat": nev} if nev else {}}) for j in self.raci(doc)]

    # egyéb dokumentum (one pager, kézikönyv, útmutató): ha van benne RACI-mátrix, annak a szerepkör-oszlopai
    one_pager = felhasznaloi_kezikonyv = beallitasi_utmutato = raci

    def folyamatleiras(self, doc):
        """Folyamatleírás, „Szereplők” fejezet: táblázat (Szereplő | Szerep) vagy 'Szerep: szereplő' bekezdések."""
        nev = doc.fejlec(FEJLEC_FOLYAMAT)
        fz = doc.szakasz(*SZEREPLO_FEJEZETEK)
        if fz.cim is None:
            return []
        sorok = []
        for t in fz.tablazatok():
            tabla = t.sorok
            fej = [norm(c) for c in tabla[0]]
            i_sz = next((i for i, h in enumerate(fej) if any(norm(o) in h for o in OSZLOP_SZEREPLO)), 0)
            i_r = next((i for i, h in enumerate(fej) if i != i_sz and any(h.startswith(norm(o)) for o in OSZLOP_SZEREP)), 1)
            for r in tabla[1:]:
                if len(r) > max(i_sz, i_r) and r[i_sz].strip():
                    sorok.append(f"{r[i_r].strip() or 'szereplő'}: {r[i_sz].strip()}")
        sorok += [e.szoveg for e in fz.bekezdesek() if ":" in e.szoveg]  # "Jóváhagyó: Vezérigazgató" bekezdések
        return [Jelolt(targy={"folyamat": nev} if nev else {}, ertek_szoveg="\n".join(sorok), hely=fz.hely)]

    def ertelmez(self, szoveg):
        """A jelölt szövege ('Szerep: szerepkör (név)' soronként) -> [{szerep, szerepkor, nev}]."""
        out = []
        for sor in szoveg.split("\n"):
            if ":" not in sor:
                continue
            szerep, kik = sor.split(":", 1)
            out += [{"szerep": szerep_nev(szerep), **p} for p in parse_persons(kik)]
        return out

    def ellenoriz(self, doc, forras, jeloltek):
        """Figyelmeztetés a futási riportba (nem a hibalista): a forrásdokumentum hiányossága."""
        if forras == "bic_word" and not jeloltek:
            return ["BIC Word export, de nincs „Description of used resources” táblázat szerepkörökkel"]
        if forras == "raci" and not jeloltek:
            return ["RACI dokumentum, de nincs benne R / A / C / I betűs mátrix"]
        return []

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS — MI nem egyezik; a menet (elter / kis_elteres / tobb_jelolt) a sablon kinyerőé
    # ==============================================================================================
    def elteresek(self, a, b):
        """Mi nem egyezik két forrás szereplői között, súlyossággal (a szereplőt a SZEREPKÖRE azonosítja):
          szerepkör egyezik, más a személy, vagy más a szerep · a név egyezik, más a szerepkör -> kicsi
          egy szereplő se szerepkörrel, se névvel nincs meg a másik forrásban                 -> nagy
        A szerep (felelős / jóváhagyó / ...) csak akkor számít, ha mindkét forrás megadja: a BIC export
        „résztvevő”-je nem mond ellent a konkrét szerepnek. Ha az egyik forrás nem ad nevet, az nem eltérés."""
        if a and b and all(p.get("forras") == "raci" for p in a + b):
            return []  # két RACI eltérése a Folyamat RACI hibalistáján van (kinyerok/folyamatraci.py), nem duplán
        return szemely_elteresek(a, b, szerep=True)


# ==================================================================================================
# 5. HIBALISTA — a hibaesetek, a súlyosságuk és az alapszövegük a sablon kinyerőben vannak (kinyerok/_sablon.py
#    ALAP_HIBAK), minden kinyerőnél ugyanazok. Itt csak az, ami ennél a típusnál más: {"eset": {"leiras", "szoveg"}};
#    kikapcsolás: {"eset": None}; választható eset (potolt): {"potolt": {}}.
# ==================================================================================================
HIBAK = {
    "hianyzik": {"leiras": "A folyamatnak van forrásdokumentuma (BIC export vagy folyamatleírás), de egyikből sem "
                           "jönnek ki a szereplők (nincs „Description of used resources” tábla vagy „Szereplők” fejezet)."},
    "elter": {"leiras": "Több jelölt van, és lényegesen eltérnek: valamelyik szereplő a másik forrásban se a "
                        "szerepkörével, se a nevével nincs meg. A tudáselem a FORRASOK sorrendjében első forrásé."},
    "kis_elteres": {"leiras": "Több jelölt van, és csak kicsit térnek el: ugyanaz a szerepkör más személlyel vagy más "
                              "szereppel, vagy ugyanaz a személy más szerepkörrel (pozícióval)."},
}
