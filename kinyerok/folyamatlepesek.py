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
# 2. FORRÁSOK — prioritási sorrendben. Az érték az ELSŐ forrásé, amelyik megadja.
#    szorzo: mennyire bízunk a forrásban (a tudáselem megbízhatósága)
#    targyat_letrehoz: ennek a forrásnak minden sora egy tudáselem; a többi forrás csak ehhez kapcsolódhat
#    csak_targy: a forrás csak a tárgyat hozza létre (a folyamat létezik), értéket nem ad
# ==================================================================================================
FORRASOK = [
    {"forras": "szabalyzat_matrix", "targyat_letrehoz": True, "csak_targy": True},  # a folyamat létezik
    {"forras": "folyamatleiras", "szorzo": 1.0},                    # ELSŐDLEGES értékforrás: „Lépések” fejezet
]

# --- a kinyeréshez használt nevek ---
# a folyamatleírás ezen című fejezete tartalmazza a lépéseket (sorszám nélkül, kisbetű/ékezet nem számít)
LEPES_FEJEZETEK = ["lépések", "folyamat lépései", "folyamatlépések", "folyamat leírása", "tevékenységek"]
# a folyamatleírás fejlécének címkéje, amely a folyamat nevét adja (config.json metadata_labels kulcsa)
FEJLEC_FOLYAMAT = "folyamat"
# a szabályzat felelősségi mátrixa: ezekből az oszlopokból ismerjük fel (config.json matrix_columns kulcsai)
MATRIX_OSZLOPOK = ["folyamat", "felelos"]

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
    def szabalyzat_matrix(self, doc):
        """Csak a tárgyak: a szabályzatban szereplő folyamatok (a lépéseket nem a szabályzat adja)."""
        szab = {"szabalyzat": doc.azonosito or doc.fajl, "szabalyzat_cim": doc.cim}
        return [Jelolt(targy={**szab, "folyamat": sor["folyamat"]}, ertek_szoveg="", hely=sor["_hely"])
                for sor in doc.tablazat_sorok(MATRIX_OSZLOPOK)]

    def folyamatleiras(self, doc):
        """Folyamatleírás, „Lépések” fejezet: bekezdésenként egy lépés; lépéstáblázatnál soronként."""
        nev = doc.fejlec(FEJLEC_FOLYAMAT)
        if not nev:
            return []
        fz = doc.szakasz(*LEPES_FEJEZETEK)
        if fz.cim is None:
            return [Jelolt(targy={"folyamat": nev}, ertek_szoveg="", hely="nincs „Lépések” fejezet")]
        # bekezdésenként egy lépés; lépéstáblázatnál soronként (fejléc nélkül, cellák " | "-vel)
        return [Jelolt(targy={"folyamat": nev}, ertek_szoveg="\n".join(fz.sorok()), hely=fz.hely)]

    def ertelmez(self, szoveg):
        """A jelölt szövege -> {lepesek: [...]} (soronként egy lépés)."""
        return {"lepesek": [s.strip() for s in szoveg.split("\n") if s.strip()]}

    def ellenoriz(self, doc, forras, jeloltek):
        """Figyelmeztetés a futási riportba (nem a hibalista): a forrásdokumentum hiányossága."""
        if forras == "folyamatleiras":
            return [f"nincs „Lépések” fejezet (keresett címek: {', '.join(LEPES_FEJEZETEK)})"
                    for j in jeloltek if not j.ertek_szoveg]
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
#    Helyőrzők a szövegben: a tárgy mezői ({folyamat}, {szabalyzat}, {szabalyzat_cim}), {targy}, {tipus_birtokos},
#    {fajl}, és esetenként: hianyzik: {forrasok} · elter: {forras}, {forras_fajl}, {ertek}, {elteresek}
#    A „potolt” itt nem fordulhat elő (egyetlen értékforrás van).
# ==================================================================================================
HIBAK = {
    "hianyzik": {
        "leiras": "A szabályzatban szereplő folyamathoz nincs folyamatleírás, vagy nincs benne „Lépések” fejezet.",
        "szoveg": "A(z) „{folyamat}” folyamat ({szabalyzat_cim}, {szabalyzat}) {tipus_birtokos} nincsenek leírva: "
                  "nincs hozzá folyamatleírás „Lépések” fejezettel.",
    },
    "elter": {
        "leiras": "Több folyamatleírás is leírja a folyamat lépéseit, és eltérnek. A tudáselem a frissebbé.",
        "szoveg": "A(z) „{folyamat}” folyamat {tipus_birtokos} nem egyértelműek: a tudáselem a(z) {forras_fajl} "
                  "leírása; ettől eltér: {elteresek}.",
    },
    "nem_parositott": {
        "leiras": "A jelölt egyetlen tudáselemhez sem kapcsolható: a folyamat neve egyik szabályzat mátrixában "
                  "sem szerepel.",
        "szoveg": "A(z) „{folyamat}” folyamat {tipus_birtokos} ({fajl}) nem kapcsolhatók egyetlen tudáselemhez sem: "
                  "a folyamat egyik szabályzat felelősségi mátrixában sem szerepel. Vagy hiányzik a szabályzatból, "
                  "vagy eltér a megnevezés.",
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
