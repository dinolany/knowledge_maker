"""FOLYAMATSZEREPLŐK — a folyamat szereplői: SZEREPKÖRÖK, mindegyik a folyamatban betöltött szerepével.

A szereplőt a szerepköre azonosítja (pl. „Change manager”, „Jogi osztályvezető”). Ha a forrás egy személy nevét
is megadja, az csak kiegészítő információ: az összehasonlításban nem számít.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO   megnevezés, tárgy, forma
  2. FORRÁSOK         FORRASOK    prioritási sorrendben, szorzóval; az érték az első forrásé, amelyik megadja
  3. KINYERÉS         a forrásmetódusok, ugyanabban a sorrendben
  4. ÖSSZEHASONLÍTÁS  azonos(): mikor egyezik két forrás értéke
  5. HIBALISTA        HIBAK: mi kerül a hibalistára, milyen szöveggel
"""
import re

from common import norm
from extract import Jelolt, Kinyero
from kinyerok._targyak import FOLYAMAT
from kinyerok._szemelyek import parse_persons, szerepkor_kulcs

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Folyamatszereplők",
    "birtokos": "szereplői",  # a hibaszövegben: „a(z) X folyamat szereplői”
    "leiras": "A folyamat összes szereplője (szerepköre), mindegyik a folyamatban betöltött szerepével.",
    "targy": FOLYAMAT,  # szabályzat + folyamat (kinyerok/_targyak.py)
    "forma": "[{szerep, szerepkor, nev}]; szerep: felelős | jóváhagyó | közreműködő | tájékoztatandó | résztvevő. "
             "A szöveg soronként 'Szerep: szerepkör (név)'.",
}

# ==================================================================================================
# 2. FORRÁSOK — prioritási sorrendben. Az érték az ELSŐ forrásé, amelyik megadja (ha az első nem az, „pótolt”).
#    szorzo: mennyire bízunk a forrásban (a tudáselem megbízhatósága)
#    targyat_letrehoz: ennek a forrásnak minden sora egy tudáselem (akkor is, ha üres); a többi forrás csak
#                      ehhez kapcsolódhat, a folyamat neve alapján
# ==================================================================================================
FORRASOK = [
    {"forras": "bic_word", "szorzo": 1.0},                                   # ELSŐDLEGES: BIC Word export
    {"forras": "szabalyzat_matrix", "szorzo": 1.0, "targyat_letrehoz": True},  # szabályzat, felelősségi mátrix
    {"forras": "folyamatleiras", "szorzo": 0.7},                             # folyamatleírás, „Szereplők” fejezet
]

# --- a kinyeréshez használt nevek ---
# BIC Word export: a szereplők fejezete; a tábla fejlécsorának szavai (ezt a sort kihagyjuk); a szerep neve
# (a BIC erőforráslistája nem mond felelős / jóváhagyó szerepet, csak a szerepköröket)
BIC_SZEREPLO_FEJEZETEK = ["description of used resources"]
BIC_FEJLEC = ["role", "szerepkör"]
BIC_SZEREP = "Résztvevő"
_PL_SORSZAM = re.compile(r"^\d+(\.\d+)*\.?\s+")  # "6.2.2.3.1 " a cím elején
# szabályzat: a mátrix szereplő-oszlopai (config.json matrix_columns kulcsai) és a szerep neve; a mátrixot a
# MATRIX_OSZLOPOK oszlopokról ismerjük fel
MATRIX_SZEREPEK = {"felelos": "Felelős", "jovahagyo": "Jóváhagyó", "kozremukodo": "Közreműködő"}
MATRIX_OSZLOPOK = ["folyamat", "felelos"]
# folyamatleírás: a szereplő-fejezet címei, a táblázat oszlopai, és a fejléc címkéje, amely a folyamat nevét adja
SZEREPLO_FEJEZETEK = ["szereplők", "résztvevők", "szerepkörök"]
OSZLOP_SZEREPLO = ["szereplő", "résztvevő", "szerepkör", "munkakör"]
OSZLOP_SZEREP = ["szerep", "szerepe", "feladat", "felelősség"]
FEJLEC_FOLYAMAT = "folyamat"

# a szerep egységes neve (normalizált előtag -> név), hogy a források összevethetők legyenek
_SZEREP_NEV = [("felel", "felelős"), ("vegrehajt", "felelős"), ("jovahagy", "jóváhagyó"), ("engedely", "jóváhagyó"),
               ("kozremuk", "közreműködő"), ("bevont", "közreműködő"), ("tajekoztat", "tájékoztatandó"),
               ("resztvevo", "résztvevő")]
# ez a szerep nem mond semmit a felelősségről: az összehasonlításban nem eltérés, ha a másik forrás pontosabb
ALTALANOS_SZEREP = "résztvevő"


def szerep_nev(s):
    n = norm(s)
    return next((nev for elotag, nev in _SZEREP_NEV if n.startswith(elotag)), (s or "").strip().lower())


def bic_folyamat(doc):
    """A BIC export folyamatneve: a dokumentum címe a Process Landscape sorszáma nélkül."""
    return _PL_SORSZAM.sub("", doc.cim or "").strip()


class Folyamatszereplok(Kinyero):
    tipus = "folyamatszereplok"

    # ==============================================================================================
    # 3. KINYERÉS — forrásonként egy metódus, a FORRASOK neveivel és sorrendjében
    # ==============================================================================================
    def bic_word(self, doc):
        """BIC Word export, „Description of used resources” tábla (Role | leírás): minden sor egy szerepkör.
        A folyamat neve a dokumentum címe, a sorszám nélkül ("6.2.2.3.1 Change Management" -> "Change Management")."""
        nev = bic_folyamat(doc)
        fz = doc.szakasz(*BIC_SZEREPLO_FEJEZETEK)
        if not nev or not fz:
            return []
        sorok = []
        for t in fz.tablazatok():
            for r in t.sorok:  # 1. cella: a szerepkör, 2.: a leírása (nem kell)
                szerepkor = r[0].strip() if r else ""
                if szerepkor and norm(szerepkor) not in (norm(f) for f in BIC_FEJLEC):
                    sorok.append(f"{BIC_SZEREP}: {szerepkor}")
        return [Jelolt(targy={"folyamat": nev}, ertek_szoveg="\n".join(sorok), hely=fz.hely)]

    def szabalyzat_matrix(self, doc):
        """Szabályzat, felelősségi mátrix: soronként a Felelős / Jóváhagyó / Közreműködő oszlop
        (üres sor is jelölt: a folyamat létezik)."""
        szab = {"szabalyzat": doc.azonosito or doc.fajl, "szabalyzat_cim": doc.cim}
        out = []
        for sor in doc.tablazat_sorok(MATRIX_OSZLOPOK):
            sorok = [f"{cimke}: {sor[k]}" for k, cimke in MATRIX_SZEREPEK.items() if sor.get(k)]
            out.append(Jelolt(targy={**szab, "folyamat": sor["folyamat"]}, ertek_szoveg="\n".join(sorok),
                              hely=sor["_hely"]))
        return out

    def folyamatleiras(self, doc):
        """Folyamatleírás, „Szereplők” fejezet: táblázat (Szereplő | Szerep) vagy 'Szerep: szereplő' bekezdések."""
        nev = doc.fejlec(FEJLEC_FOLYAMAT)
        fz = doc.szakasz(*SZEREPLO_FEJEZETEK) if nev else None
        if not fz:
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
        return [Jelolt(targy={"folyamat": nev}, ertek_szoveg="\n".join(sorok), hely=fz.hely)]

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
        if forras == "szabalyzat_matrix":
            return [f"nincs megadva szereplő: {j.targy['folyamat']}" for j in jeloltek if not j.ertek_szoveg]
        return []

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS — a tudáselem értékét (az első forrásét) ezzel vetjük össze a többi jelölttel.
    #    Ha nem azonos -> „elter” a hibalistán.
    # ==============================================================================================
    def azonos(self, a, b):
        """Két forrás ugyanazokat a szereplőket adja-e.
          - a szereplőt a SZEREPKÖRE azonosítja; a személy neve nem számít
          - mindkét forrásban ugyanazok a szerepkörök kellenek (se több, se kevesebb)
          - a szerep (felelős / jóváhagyó / ...) csak akkor számít, ha mindkét forrás megadja: a BIC export
            „résztvevő”-je nem eltérés a szabályzat „felelős”-éhez képest"""
        sa, sb = _szerepek(a), _szerepek(b)
        if set(sa) != set(sb):
            return False
        return all(sa[k] == sb[k] for k in sa if sa[k] and sb[k])


def _szerepek(ertek):
    """{szerepkör: a konkrét szerepei (a „résztvevő” nélkül)}"""
    out = {}
    for p in ertek or []:
        out.setdefault(szerepkor_kulcs(p), set())
        if p.get("szerep") and p["szerep"] != ALTALANOS_SZEREP:
            out[szerepkor_kulcs(p)].add(p["szerep"])
    return out


# ==================================================================================================
# 5. HIBALISTA — csak az itt felsorolt eset kerül a listára; egy eset törlésével kikapcsolható.
#    Helyőrzők a szövegben: a tárgy mezői ({folyamat}, {szabalyzat}, {szabalyzat_cim}), {targy}, {tipus_birtokos},
#    {fajl}, és esetenként: hianyzik: {forrasok} · potolt: {forras}, {datum_megnevezes}, {datum}, {ertek}
#    · elter: {forras}, {forras_fajl}, {ertek}, {elteresek}
# ==================================================================================================
HIBAK = {
    "hianyzik": {
        "leiras": "A folyamatnak egyik forrás sem adja meg a szereplőit.",
        "szoveg": "A(z) „{folyamat}” folyamat ({szabalyzat_cim}, {szabalyzat}) {tipus_birtokos} egyik forrásban "
                  "sincsenek megadva ({forrasok}).",
    },
    "potolt": {
        "leiras": "Nincs a folyamathoz BIC Word export (vagy nem ad szereplőt), az értéket a következő forrásból vettük.",
        "szoveg": "A(z) „{folyamat}” folyamat ({szabalyzat_cim}, {szabalyzat}) szereplőit BIC export nem adja meg; "
                  "a(z) {forras} ({fajl}, {datum_megnevezes}: {datum}) szerint: {ertek}.",
    },
    "elter": {
        "leiras": "A források más szerepköröket adnak meg, vagy ugyanannak a szerepkörnek más a szerepe "
                  "(ha mindkét forrás megadja). A tudáselem az első forrás szerinti.",
        "szoveg": "A(z) „{folyamat}” folyamat {tipus_birtokos} nem egyértelműek: a(z) {forras} ({forras_fajl}) "
                  "szerint: {ertek}; ettől eltér: {elteresek}.",
    },
    "nem_parositott": {
        "leiras": "A jelölt egyetlen tudáselemhez sem kapcsolható: a folyamat neve egyik szabályzat mátrixában "
                  "sem szerepel.",
        "szoveg": "A(z) „{folyamat}” folyamat {tipus_birtokos} ({fajl}) nem kapcsolhatók egyetlen tudáselemhez sem: "
                  "a folyamat egyik szabályzat felelősségi mátrixában sem szerepel. Vagy hiányzik a szabályzatból, "
                  "vagy eltér a megnevezés.",
    },
}
