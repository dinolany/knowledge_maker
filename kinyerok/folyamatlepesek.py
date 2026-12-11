"""FOLYAMATLÉPÉSEK — a folyamat lépéseinek leírása EGYBEN (nem lépésenként külön tudáselem).
A végső, kifejtett választ az agent LLM-je írja meg ebből a leírásból.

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
import re
from difflib import SequenceMatcher

from common import norm
from kinyerok._sablon import Jelolt, Kinyero, kicsi, nagy
from kinyerok._bic import bic_folyamat
from kinyerok._raci import matrixok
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
#      több jelölt -> a tudáselem a listában előrébb álló forrásé; a többi jelöltet a sablon összeveti vele
#      nincs       -> nincs tudáselem (hianyzik, ha van forrásdokumentum)          (lásd kinyerok/_sablon.py)
#    Melyik folyamathoz tartozik egy jelölt: ha a dokumentum egy folyamat mappájában van és egy folyamatról szól,
#    ahhoz; különben a jelöltben megadott folyamatnév alapján.
# ==================================================================================================
FORRASOK = [
    {"forras": "bic_word", "szorzo": 1.0},        # ELSŐDLEGES: BIC Word export, „Responsibilities in the process”
    {"forras": "raci", "szorzo": 0.9},            # RACI-mátrix: a sorok a lépések (ami nincs BIC-ben, de van RACI-ja)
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
_ZAROJEL = re.compile(r"\s*\(([^()]*)\)\s*$")
HASONLO = 0.8     # ennyire hasonló két lépés szövege (0-1) -> ugyanaz a lépés, átfogalmazva (kis eltérés)
IDEZET_MAX = 60   # a hibaszövegben ennyi karakter a lépésből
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

    def raci(self, doc):
        """RACI-mátrix (kinyerok/_raci.py): soronként egy lépés, a BIC-hez hasonló jelöléssel:
        "1. Incidens kivizsgálása (A - Információbiztonsági vezető; R - IT üzemeltetés)". A folyamatot a dokumentum
        mappája dönti el."""
        for t, sorok in matrixok(doc)[:1]:  # egy dokumentum egy RACI-mátrixa
            lepesek = [f"{i}. {tev}" + (" (" + "; ".join(f"{', '.join(b)} - {szk}" for szk, b in kiosztas.items()) + ")"
                                        if kiosztas else "")
                       for i, (tev, kiosztas) in enumerate(sorok, start=1)]
            return [Jelolt(targy={}, ertek_szoveg="\n".join(lepesek), hely=t.hely)]
        return []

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
        if forras == "raci" and not jeloltek:
            return ["RACI dokumentum, de nincs benne R / A / C / I betűs mátrix"]
        return []

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS — MI nem egyezik; a menet (elter / kis_elteres / tobb_jelolt) a sablon kinyerőé
    # ==============================================================================================
    def elteresek(self, a, b):
        """Mi nem egyezik két leírás lépései között. A sorszám, kis/nagybetű, ékezet, és a BIC végrehajtó-jelölése
        („(R - Change manager)”, az a szereplőkhöz tartozik) nem számít.
          a lépés szövege kicsit más (legalább 80%-ban egyezik)  -> kicsi (átfogalmazva)
          ugyanazok a lépések, más sorrendben                   -> kicsi
          egy lépés csak az egyik forrásban van                 -> nagy"""
        la, lb = _lepesek(a), _lepesek(b)
        out, par, b_szabad = [], [], list(range(len(lb)))
        for i, ka in enumerate(la):
            j = next((j for j in b_szabad if lb[j] == ka), None)
            if j is None:
                hasonlo = [(SequenceMatcher(None, ka, lb[j]).ratio(), j) for j in b_szabad]
                r, j = max(hasonlo, default=(0, None))
                if j is not None and r >= HASONLO:
                    out.append(kicsi(f"a(z) {i + 1}. lépés átfogalmazva („{_idezet(a, i)}” ↔ „{_idezet(b, j)}”)"))
                else:
                    out.append(nagy(f"a(z) {i + 1}. lépés („{_idezet(a, i)}”) a másik forrásban nincs meg"))
                    continue
            b_szabad.remove(j)
            par.append(j)
        out += [nagy(f"„{_idezet(b, j)}” lépés csak a másik forrásban van") for j in b_szabad]
        if par != sorted(par):
            out.append(kicsi("más a lépések sorrendje"))
        return out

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
        return [self.talalat(" ".join(sz), szereplo=ismert[sz], lepesek=", ".join(lp), szereplok=szereplok)
                for sz, lp in talalt.items()]


def _lepes_kulcs(s):
    """A lépés összevetendő szövege: sorszám, BIC végrehajtó-jelölés, kis/nagybetű, ékezet nélkül."""
    s = _SORSZAM.sub("", s)
    m = _ZAROJEL.search(s)
    if m and all(_RACI.match(x) for x in m.group(1).split(";")):
        s = s[:m.start()]
    return norm(s)


def _lepesek(ertek):
    return [_lepes_kulcs(s) for s in (ertek or {}).get("lepesek", [])]


def _idezet(ertek, i):
    s = _SORSZAM.sub("", ertek["lepesek"][i]).strip()
    return s if len(s) <= IDEZET_MAX else s[:IDEZET_MAX - 1] + "…"


# ==================================================================================================
# 5. HIBALISTA — a hibaesetek, a súlyosságuk és az alapszövegük a sablon kinyerőben vannak (kinyerok/_sablon.py
#    ALAP_HIBAK), minden kinyerőnél ugyanazok. Itt csak az, ami ennél a típusnál más: {"eset": {"leiras", "szoveg"}};
#    kikapcsolás: {"eset": None}; választható eset (potolt): {"potolt": {}}.
# ==================================================================================================
HIBAK = {
    "hianyzik": {"leiras": "A folyamatnak van forrásdokumentuma (BIC export vagy folyamatleírás), de egyikből sem jönnek "
                           "ki a lépések (pl. nincs benne „Responsibilities in the process” tábla vagy „Lépések” fejezet)."},
    "elter": {"leiras": "Több jelölt van, és lényegesen eltérnek: van lépés, amely csak az egyik forrásban szerepel. "
                        "A tudáselem a FORRASOK sorrendjében első forrásé."},
    "kis_elteres": {"leiras": "Több jelölt van, és ugyanazok a lépések, csak átfogalmazva vagy más sorrendben."},
}

# Összevetés más tudáselemmel. vizsgalt: 'tudaselem' (a tudáselem értéke) vagy 'jeloltek' (minden jelölt külön);
# osszevetve: a másik típus, ugyanarra a tárgyra; szabaly: a fenti metódus, amely a hibákat megtalálja
# (self.talalat(...); súlyosság nélkül az itteni "sulyossag" érvényes). Ha a másik tudáselem hiányzik, kimarad.
ELLENORZESEK = {
    "lepes_szereplo_nem_szereplo": {
        "sulyossag": "kicsi",
        "leiras": "A lépésekben említett szereplő nem szerepel a folyamat szereplői között.",
        "vizsgalt": "jeloltek",
        "osszevetve": "folyamatszereplok",
        "szabaly": "szereplok_a_lepesekben",
        "szoveg": "A(z) „{folyamat}” folyamat lépéseiben ({fajl}, {lepesek}. lépés) szerepel: „{szereplo}”, "
                  "de nincs a folyamat szereplői között ({szereplok}).",
    },
}
