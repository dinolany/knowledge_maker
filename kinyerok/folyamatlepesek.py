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
from kinyerok import _raci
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
#    ELSŐDLEGES a folyamat RACI-ja: ugyanazok a RACI-források, ugyanabban az elsőbbségi sorrendben, mint a Folyamat
#    RACI tudáselemnél (kinyerok/folyamatraci.py), így a lépések a folyamat kiválasztott RACI-jának sorai. A RACI-n
#    kívüli forrás (a folyamatleírás „Lépések” fejezete) csak ezután, kisebb megbízhatósággal, és összevetjük a
#    RACI-val (elteresek). Két RACI egymás közti eltérése nem itt, hanem a Folyamat RACI hibalistáján van.
FORRASOK = [
    {"forras": "bic_word", "szorzo": 1.0},                                    # 1. BIC export RACI-ja
    {"forras": "folyamatleiras_raci", "szorzo": 1.0, "kotelezo": False},      # 2. folyamatleírásba beszúrt RACI
    {"forras": "raci", "szorzo": 1.0},                                        # 3. RACI dokumentum
    {"forras": "one_pager", "szorzo": 0.9, "kotelezo": False},                # 4. egyéb dokumentum RACI-ja
    {"forras": "felhasznaloi_kezikonyv", "szorzo": 0.9, "kotelezo": False},
    {"forras": "beallitasi_utmutato", "szorzo": 0.9, "kotelezo": False},
    {"forras": "folyamatleiras", "szorzo": 0.5},  # RACI nélkül: a folyamatleírás „Lépések” fejezete
]

# --- a kinyeréshez használt nevek ---
# a folyamatleírás ezen című fejezete tartalmazza a lépéseket (sorszám nélkül, kisbetű/ékezet nem számít)
LEPES_FEJEZETEK = ["lépések", "folyamat lépései", "folyamatlépések", "folyamat leírása", "tevékenységek"]
# a folyamatleírás fejlécének címkéje, amely a folyamat nevét adja (config.json metadata_labels kulcsa)
FEJLEC_FOLYAMAT = "folyamat"
# a BIC végrehajtó-jelölése („R - Igénylő”) az összevetésnél nem számít (a lépés a BIC RACI-jából jön: kinyerok/_raci.py)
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
        """BIC Word export, STRUKTÚRAKÉNT: a „Responsibilities in the process” RACI-jának lépései (kinyerok/_raci.py
        bic_raci), egyszerű szövegként, folytonos sorszámmal; a kiosztás („R - Change manager”) a Folyamat RACI és a
        szereplők része."""
        r = _raci.bic_raci(doc)
        if not r:
            return []
        hely, adat = r
        nev = bic_folyamat(doc)
        return [_raci_jelolt({"folyamat": nev} if nev else {}, hely, adat)]

    def raci(self, doc):
        """RACI-mátrix (kinyerok/_raci.py), STRUKTÚRAKÉNT: a sorok a lépések, egyszerű szövegként, folytonos
        sorszámmal ("1. Incidens bejelentése"), az eredeti tagolás és a betűk nélkül (azok a Folyamat RACI és a
        szereplők részei). A folyamatot a dokumentum mappája dönti el."""
        r = _raci.raci(doc)
        if not r:
            return []
        hely, adat = r
        return [_raci_jelolt({}, hely, adat)]

    def folyamatleiras_raci(self, doc):
        """A folyamatleírásba beszúrt RACI-mátrix sorai (ugyanaz a felismerés, mint a RACI dokumentumnál)."""
        nev = doc.fejlec(FEJLEC_FOLYAMAT)
        return [Jelolt(**{**j.__dict__, "targy": {"folyamat": nev} if nev else {}}) for j in self.raci(doc)]

    # egyéb dokumentum (one pager, kézikönyv, útmutató): ha van benne RACI-mátrix, annak a sorai
    one_pager = felhasznaloi_kezikonyv = beallitasi_utmutato = raci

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
        if a.get("forras") == "raci" and b.get("forras") == "raci":
            return []  # két RACI eltérése a Folyamat RACI hibalistáján van (kinyerok/folyamatraci.py), nem duplán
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


def _raci_jelolt(targy, hely, adat):
    """RACI-ból jött lépések: egyszerű szövegként, folytonos sorszámmal ("1. Incidens bejelentése"), az eredeti
    tagolás és a betűk nélkül (azok a Folyamat RACI és a szereplők részei); "forras": "raci" jelzi, hogy a
    folyamat RACI-jából jön (két RACI eltérését nem itt jelezzük)."""
    lepesek = [f"{i}. {l['lepes']}" for i, l in enumerate(adat["lepesek"], start=1)]
    return Jelolt(targy=targy, ertek={"lepesek": lepesek, "forras": "raci"}, ertek_szoveg="\n".join(lepesek), hely=hely)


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
