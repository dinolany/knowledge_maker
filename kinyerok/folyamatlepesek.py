"""FOLYAMATLÉPÉSEK — a folyamat lépéseinek leírása EGYBEN (nem lépésenként külön tudáselem).
A végső, kifejtett választ az agent LLM-je írja meg ebből a leírásból.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy, forma
  2. FORRÁSOK         FORRASOK      prioritási sorrendben, szorzóval; az érték az első forrásé, amelyik megadja
  3. KINYERÉS         a forrásmetódusok, ugyanabban a sorrendben
  4. ÖSSZEHASONLÍTÁS  azonos(): mikor egyezik két forrás értéke · és a másik tudáselemmel való összevetés szabálya
  5. HIBALISTA        HIBAK, ELLENORZESEK: mi kerül a hibalistára, milyen szöveggel
"""
import re

from common import norm
from extract import Jelolt, Kinyero
from kinyerok._bic import bic_folyamat
from kinyerok._targyak import FOLYAMAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Folyamatlépések",
    "birtokos": "lépései",  # a hibaszövegben: „a(z) X folyamat lépései”
    "leiras": "A folyamat lépéseinek leírása egyben (nem lépésenként külön tudáselem). A végső, kifejtett választ "
              "az agent LLM-je írja meg ebből.",
    "targy": FOLYAMAT,  # szabályzat + folyamat (kinyerok/_targyak.py), ugyanaz, mint a folyamatfelelősnél
    "forma": "{lepesek: [szöveg, ...]} a fejezet sorrendjében; a forrás eredeti szövege soronként is megmarad",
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
    {"forras": "bic_word", "szorzo": 1.0},        # ELSŐDLEGES: BIC Word export, „Responsibilities in the process”
    {"forras": "folyamatleiras", "szorzo": 0.7},  # folyamatleírás, „Lépések” fejezet
]

# --- a kinyeréshez használt nevek ---
# a folyamatleírás ezen című fejezete tartalmazza a lépéseket (sorszám nélkül, kisbetű/ékezet nem számít)
LEPES_FEJEZETEK = ["lépések", "folyamat lépései", "folyamatlépések", "folyamat leírása", "tevékenységek"]
# a folyamatleírás fejlécének címkéje, amely a folyamat nevét adja (config.json metadata_labels kulcsa)
FEJLEC_FOLYAMAT = "folyamat"
# BIC Word export: a lépések fejezete (táblázat: lépés | „R - szerepkör”); a fejlécsor első cellája
BIC_LEPES_FEJEZETEK = ["responsibilities in the process"]
BIC_FEJLEC = ["process step", "folyamatlépés", "lépés"]
_RACI = re.compile(r"^\s*[RACI](\s*[,/]\s*[RACI])*\s*[-–:]\s*\S")  # "R - Igénylő", "A, R - Change manager"

_SORSZAM = re.compile(r"^\s*(\d+[.)]|[-–•*])\s*")
_SORSZAM_SZAM = re.compile(r"^\s*(\d+)[.)]")
TOLDALEK_MAX = 5  # "osztálynak" = "osztály" + "nak"; de "osztályvezető" nem "osztály" ragozott alakja


def _szo_illik(szo, minta):
    """A szöveg szava a minta ragozott alakja-e (pl. 'osztalynak' ~ 'osztaly', 'csoportot' ~ 'csoport')."""
    return szo.startswith(minta) and len(szo) - len(minta) <= TOLDALEK_MAX


def _emlitett(szavak, ismert):
    """A szövegben (szólista) említett ismert szereplők; a hosszabb megnevezés elsőbbséget kap,
    és egy szó csak egy szereplőhöz tartozhat ('jogi osztályvezető' nem egyben 'jogi osztály' is)."""
    foglalt, out = set(), []
    for minta in sorted(ismert, key=len, reverse=True):
        n = len(minta)
        for i in range(len(szavak) - n + 1):
            hely = set(range(i, i + n))
            if not hely & foglalt and all(_szo_illik(szavak[i + j], minta[j]) for j in range(n)):
                foglalt |= hely
                if minta not in out:
                    out.append(minta)
    return out


class Folyamatlepesek(Kinyero):
    tipus = "folyamatlepesek"

    # ==============================================================================================
    # 3. KINYERÉS — forrásonként egy metódus, a FORRASOK neveivel és sorrendjében
    # ==============================================================================================
    def bic_word(self, doc):
        """BIC Word export, „Responsibilities in the process” táblázat: soronként egy lépés, a végrehajtójával
        („R - Change manager”). Egy sor a jelöltben: "3. Change jóváhagyása (R - Change jóváhagyó)"."""
        fz = doc.szakasz(*BIC_LEPES_FEJEZETEK)
        if fz.cim is None:
            return []
        lepesek = []
        for t in fz.tablazatok():
            for r in t.sorok:
                cellak = [c.strip() for c in r if c and c.strip()]
                if not cellak or norm(cellak[0]) in (norm(f) for f in BIC_FEJLEC):
                    continue
                raci = [c for c in cellak if _RACI.match(c)]
                szoveg = [c for c in cellak if c not in raci]
                if szoveg:
                    lepesek.append(f"{len(lepesek) + 1}. {' '.join(szoveg)}" + (f" ({'; '.join(raci)})" if raci else ""))
        nev = bic_folyamat(doc)
        return [Jelolt(targy={"folyamat": nev} if nev else {}, ertek_szoveg="\n".join(lepesek), hely=fz.hely)]

    def folyamatleiras(self, doc):
        """Folyamatleírás, „Lépések” fejezet: bekezdésenként egy lépés; lépéstáblázatnál soronként."""
        nev = doc.fejlec(FEJLEC_FOLYAMAT)  # ha nincs, a dokumentum mappája dönti el a folyamatot
        fz = doc.szakasz(*LEPES_FEJEZETEK)
        if fz.cim is None:
            return []
        # bekezdésenként egy lépés; lépéstáblázatnál soronként (fejléc nélkül, cellák " | "-vel)
        return [Jelolt(targy={"folyamat": nev} if nev else {}, ertek_szoveg="\n".join(fz.sorok()), hely=fz.hely)]

    def ertelmez(self, szoveg):
        """A jelölt szövege -> {lepesek: [...]} (soronként egy lépés)."""
        return {"lepesek": [s.strip() for s in szoveg.split("\n") if s.strip()]}

    def ellenoriz(self, doc, forras, jeloltek):
        """Figyelmeztetés a futási riportba (nem a hibalista): a forrásdokumentum hiányossága."""
        if forras == "bic_word" and not jeloltek:
            return ["BIC Word export, de nincs „Responsibilities in the process” táblázat"]
        return []

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS
    # ==============================================================================================
    def azonos(self, a, b):
        """Két leírás azonos, ha a lépések szövege (sorszám, kis/nagybetű, ékezet nélkül) ugyanaz.
        Ha nem azonos -> „elter” a hibalistán."""
        def kulcs(v):
            return [norm(_SORSZAM.sub("", s)) for s in (v or {}).get("lepesek", [])]
        return kulcs(a) == kulcs(b)

    def szereplok_a_lepesekben(self, vizsgalt, masik, kornyezet):
        """Összevetés a folyamatszereplők tudáselemmel (ELLENORZESEK -> lepes_szereplo_nem_szereplo): a lépésekben
        említett szereplők benne vannak-e a folyamat szereplői között.

        Melyik szó szereplő? Az, amelyik BÁRMELY folyamat szereplői között előfordul (szerepkör vagy név),
        pl. "Jogi osztály", "Költséghely-gazda". Más szót (pl. "szállító") nem tekintünk szereplőnek.
        Egy találat = egy szereplő, aki a lépésekben szerepel, de ennek a folyamatnak nem szereplője."""
        ismert = {}  # szereplő szavai -> megnevezése, az összes folyamat szereplőiből
        for e in kornyezet["tudaselemek"]:
            if e["tipus"] == masik["tipus"] and e["ertek"]:
                for p in e["ertek"]:
                    for nev in (p.get("szerepkor"), p.get("nev")):
                        if nev and norm(nev):
                            ismert.setdefault(tuple(norm(nev).split()), nev)
        sajat = {tuple(norm(n).split()) for p in masik["ertek"] for n in (p.get("szerepkor"), p.get("nev")) if n}
        talalt = {}  # szereplő -> lépések sorszáma
        for i, lepes in enumerate(vizsgalt["ertek"]["lepesek"], start=1):
            m = _SORSZAM_SZAM.match(lepes)
            sorszam = m.group(1) if m else str(i)
            for szavak in _emlitett(norm(lepes).split(), ismert):
                if szavak not in sajat:
                    talalt.setdefault(szavak, []).append(sorszam)
        szereplok = "; ".join(f"{p['szerep']}: {p.get('szerepkor') or ''}{' (' + p['nev'] + ')' if p.get('nev') else ''}"
                              for p in masik["ertek"])
        return [{"kulcs": " ".join(sz), "szereplo": ismert[sz], "lepesek": ", ".join(lp), "szereplok": szereplok}
                for sz, lp in talalt.items()]


# ==================================================================================================
# 5. HIBALISTA — csak az itt felsorolt eset kerül a listára; egy eset törlésével kikapcsolható.
#    Helyőrzők: {targy} (pl. „Change Management” folyamat (6.2.2.3)), {folyamat}, {folyamat_azonosito},
#    {tipus_birtokos}, {fajl}, és esetenként: hianyzik: {forrasok} · elter: {forras}, {forras_fajl}, {ertek},
#    {elteresek} · tobb_jelolt: {darab}, {forras}, {forras_fajl}, {ertek}, {tovabbi}
# ==================================================================================================
HIBAK = {
    "hianyzik": {
        "leiras": "A folyamatnak van forrásdokumentuma (BIC export vagy folyamatleírás), de egyikből sem jönnek ki "
                  "a lépések (pl. nincs benne „Responsibilities in the process” tábla vagy „Lépések” fejezet).",
        "szoveg": "A(z) {targy} {tipus_birtokos}: a forrásdokumentum megvan ({dokumentumok}), de nem található "
                  "benne. Ha a folyamatnak nincs forrásdokumentuma, az nem itt, hanem a dokumentáltsági mátrixban "
                  "jelenik meg.",
    },
    "elter": {
        "leiras": "Több jelölt van, és eltérnek egymástól. A tudáselem a FORRASOK sorrendjében első forrásé.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: több forrás, eltérő tartalommal. A tudáselem a(z) {forras} "
                  "({forras_fajl}) szerint; ettől eltér: {elteresek}.",
    },
    "tobb_jelolt": {
        "leiras": "Több jelölt van, és egyeznek. A tudáselem a FORRASOK sorrendjében első forrásé.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: {darab} forrás adja meg, egyező tartalommal. A tudáselem a(z) "
                  "{forras} ({forras_fajl}) szerint; további: {tovabbi}.",
    },
    "nem_parositott": {
        "leiras": "A jelölt egyik folyamathoz sem kapcsolható: a dokumentum nincs folyamat mappájában (vagy több "
                  "folyamatról szól), és a benne szereplő folyamatnév nincs a Process Landscape-ben.",
        "szoveg": "A(z) {fajl} dokumentum „{folyamat}” folyamatra ad lépéseket, de ilyen nevű folyamat nincs a "
                  "Process Landscape-ben. Vagy hiányzik a folyamatmappa, vagy eltér a megnevezés.",
    },
}

# Összevetés más tudáselemmel. vizsgalt: 'tudaselem' (a tudáselem értéke) vagy 'jeloltek' (minden jelölt külön);
# osszevetve: a másik típus, ugyanarra a tárgyra; szabaly: a fenti metódus, amely a hibákat megtalálja.
# Ha a másik tudáselem hiányzik (NaN), az ellenőrzés kimarad (azt a másik típus 'hianyzik' hibája jelzi).
ELLENORZESEK = {
    "lepes_szereplo_nem_szereplo": {
        "leiras": "A lépésekben említett szereplő nem szerepel a folyamat szereplői között.",
        "vizsgalt": "jeloltek",
        "osszevetve": "folyamatszereplok",
        "szabaly": "szereplok_a_lepesekben",
        "szoveg": "A(z) „{folyamat}” folyamat lépéseiben ({fajl}, {lepesek}. lépés) szerepel: „{szereplo}”, "
                  "de nincs a folyamat szereplői között ({szereplok}).",
    },
}
