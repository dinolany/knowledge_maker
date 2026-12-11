"""FOLYAMAT RACI — a folyamat RACI-mátrixa EGYBEN, adatként: ki (szerepkör) melyik lépésben R / A / C / I.

A RACI nem szöveg: a dokumentumba csomagolt „adatbázis” (egy beszúrt táblázat). Ezért a kinyerő nem szöveget ad
tovább értelmezésre, hanem a kész struktúrát (Jelolt.ertek); a szöveg csak a megjelenítéshez van. A folyamat
szereplői és lépései ugyanebből a struktúrából is jönnek (kinyerok/folyamatszereplok.py, folyamatlepesek.py).

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO
  2. FORRÁSOK         FORRASOK, elsőbbségi sorrendben: BIC Word export (RACI lista alakban) > folyamatleírás
                      (beszúrt RACI-mátrix) > RACI dokumentum > egyéb dokumentum (one pager, kézikönyv, útmutató)
  3. KINYERÉS         bic_word(), folyamatleiras_raci(), raci(), ...: a RACI felismerése (kinyerok/_raci.py) -> kész adat
  4. ÖSSZEHASONLÍTÁS  elteresek(): ha egy folyamatnak több RACI-ja van, és eltérnek -> hiba (elter / kis_elteres)
  5. HIBALISTA        HIBAK
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
from common import norm
from kinyerok import _raci
from kinyerok._bic import bic_folyamat
from kinyerok._sablon import Jelolt, Kinyero, kicsi, nagy
from kinyerok._targyak import FOLYAMAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Folyamat RACI",
    "birtokos": "RACI-mátrixa",  # a hibaszövegben: „a(z) X folyamat RACI-mátrixa”
    "leiras": "A folyamat RACI-mátrixa egyben: a lépések, a szerepkörök, és lépésenként szerepkörönként a betű "
              "(R: végrehajtja, A: jóváhagyja / végső felelős, C: konzultál, I: tájékoztatják).",
    "targy": FOLYAMAT,
    "opcionalis": True,  # nem minden folyamatnak van RACI-ja (a BIC-ben rajzoltnak nem kell): a hiánya nem
                         # dokumentációs hiány a dokumentáltsági mátrixban
    "forma": '{"szerepkorok": [szerepkör, ...], "lepesek": [{"lepes": tevékenység, "kiosztas": {szerepkör: betűk}}]}; '
             "a betűk RACI-sorrendben (pl. „RA”). A szöveg csak megjelenítés: soronként „1. lépés — R: szerepkör; …”.",
}

# ==================================================================================================
# 2. FORRÁSOK
# ==================================================================================================
# A sorrend az elsőbbség: ha egy folyamatnak több RACI-ja van, a tudáselem az elsőé, a többi csak összevetésre kell
# (eltérésnél hiba). A szorzó a megbízhatóság: a RACI struktúra, ha felismerhető, pontos; az egyéb dokumentumokban
# (kézikönyv, útmutató, one pager) a mátrix inkább csak másolat / kivonat, ezért kisebb.
# kotelezo=False: a dokumentumban nem kötelező RACI (ha nincs benne, az nem hiba, és nem dokumentációs hiány).
FORRASOK = [
    {"forras": "bic_word", "szorzo": 1.0},                                    # 1. BIC Word export
    {"forras": "folyamatleiras_raci", "szorzo": 1.0, "kotelezo": False},      # 2. folyamatleírásba beszúrt RACI
    {"forras": "raci", "szorzo": 1.0},                                        # 3. a RACI dokumentum (mátrix)
    {"forras": "one_pager", "szorzo": 0.9, "kotelezo": False},                # 4. egyéb dokumentum, benne RACI
    {"forras": "felhasznaloi_kezikonyv", "szorzo": 0.9, "kotelezo": False},
    {"forras": "beallitasi_utmutato", "szorzo": 0.9, "kotelezo": False},
]


class Folyamatraci(Kinyero):
    tipus = "folyamatraci"

    # ==============================================================================================
    # 3. KINYERÉS — struktúraként (Jelolt.ertek), nem szövegként
    # ==============================================================================================
    def bic_word(self, doc):
        """BIC Word export: a „Responsibilities in the process” táblázat (lépés | „R - szerepkör”) RACI-ként,
        kész adatként (kinyerok/_raci.py bic_raci)."""
        r = _raci.bic_raci(doc)
        nev = bic_folyamat(doc)
        if not r:
            return []
        hely, adat = r
        return [Jelolt(targy={"folyamat": nev} if nev else {}, ertek_szoveg=_raci.szoveg(adat), hely=hely, ertek=adat)]

    def raci(self, doc):
        """A RACI-mátrix (kinyerok/_raci.py: Excel, Word egyesített cellákkal, PDF rácsvonallal vagy anélkül, HTML)
        kész adatként. A folyamatot a dokumentum mappája dönti el."""
        r = _raci.raci(doc)
        if not r:
            return []
        hely, adat = r
        return [Jelolt(targy={}, ertek_szoveg=_raci.szoveg(adat), hely=hely, ertek=adat)]

    def folyamatleiras_raci(self, doc):
        """A folyamatleírásba beszúrt RACI-mátrix (bárhol a dokumentumban; ugyanaz a felismerés, mint a RACI
        dokumentumnál). A folyamat a fejléc „Folyamat:” sorából, ha nincs: a dokumentum mappájából."""
        nev = doc.fejlec("folyamat")
        return [Jelolt(**{**j.__dict__, "targy": {"folyamat": nev} if nev else {}}) for j in self.raci(doc)]

    # egyéb dokumentum (one pager, kézikönyv, útmutató): ha van benne RACI-mátrix, az is jelölt
    one_pager = felhasznaloi_kezikonyv = beallitasi_utmutato = raci

    def ellenoriz(self, doc, forras, jeloltek):
        if forras == "raci" and not jeloltek:
            return ["RACI dokumentum, de nincs benne R / A / C / I betűs mátrix (legalább 2 szerepkör-oszlop)"]
        return []

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS — ha egy folyamatnak több RACI dokumentuma van
    # ==============================================================================================
    def elteresek(self, a, b):
        """Lépésenként (a lépés neve szerint) a kiosztás: más betű egy szerepkörnél, vagy a betű csak az egyik
        RACI-ban van -> kicsi; egy lépés vagy egy szerepkör csak az egyikben van -> nagy."""
        la = {norm(l["lepes"]): l for l in a["lepesek"]}
        lb = {norm(l["lepes"]): l for l in b["lepesek"]}
        out = [nagy(f"„{la[k]['lepes']}” lépés csak a tudáselemben van") for k in la if k not in lb]
        out += [nagy(f"„{lb[k]['lepes']}” lépés csak a másik RACI-ban van") for k in lb if k not in la]
        sza, szb = {norm(x) for x in a["szerepkorok"]}, {norm(x) for x in b["szerepkorok"]}
        out += [nagy(f"„{x}” szerepkör csak a tudáselemben van") for x in a["szerepkorok"] if norm(x) not in szb]
        out += [nagy(f"„{x}” szerepkör csak a másik RACI-ban van") for x in b["szerepkorok"] if norm(x) not in sza]
        for k in la.keys() & lb.keys():
            ka = {norm(sz): (sz, bt) for sz, bt in la[k]["kiosztas"].items()}
            kb = {norm(sz): (sz, bt) for sz, bt in lb[k]["kiosztas"].items()}
            for x in list(ka) + [x for x in kb if x not in ka]:
                sz = (ka.get(x) or kb[x])[0]
                bta, btb = (ka.get(x) or (None, "–"))[1], (kb.get(x) or (None, "–"))[1]
                if bta != btb:  # más betű, vagy a betű csak az egyikben van („–”: nincs kiosztva)
                    out.append(kicsi(f"„{la[k]['lepes']}”: {sz} {bta} ↔ {btb}"))
        return out


# ==================================================================================================
# 5. HIBALISTA — csak a típusra jellemző szövegek (kinyerok/_sablon.py ALAP_HIBAK)
# ==================================================================================================
HIBAK = {
    "elter": {"leiras": "A folyamatnak több RACI-ja van (BIC export, folyamatleírás, RACI dokumentum, egyéb), és "
                        "lényegesen eltérnek: egy lépés vagy szerepkör csak az egyikben van. A tudáselem az elsőbbségi "
                        "sorrendben első forrásé: BIC > folyamatleírás > RACI dokumentum > egyéb.",
              "szoveg": "A(z) {targy}: {darab} RACI-t találtunk, és eltérnek. A tudáselem a(z) {forras} "
                        "({forras_fajl}) szerint. Ami nem egyezik: {elteresek}."},
    "kis_elteres": {"leiras": "A folyamatnak több RACI-ja van, ugyanazokkal a lépésekkel és szerepkörökkel, de "
                              "valahol más a betű (pl. R helyett A). A tudáselem az elsőbbségi sorrendben első forrásé: "
                              "BIC > folyamatleírás > RACI dokumentum > egyéb.",
                    "szoveg": "A(z) {targy}: {darab} RACI-t találtunk, eltérő kiosztással. A tudáselem "
                              "a(z) {forras} ({forras_fajl}) szerint. Ami nem egyezik: {elteresek}."},
    "hianyzik": {"leiras": "A folyamatnak van RACI dokumentuma, de nem ismerhető fel benne a RACI-mátrix "
                           "(R / A / C / I betűk, legalább 2 szerepkör-oszlop, fölöttük a szerepkörök nevei)."},
}
