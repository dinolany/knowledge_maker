r"""A SABLON KINYERŐ — minden kinyerő közös része. Minden kinyerő ebből öröklődik (class ...(Kinyero)), és a hibakezelése
ITT van definiálva, egyformán mindegyikre. A kinyerő csak azt írja meg, ami a típusára jellemző.

Mi jön a sablonból (ne írd felül a kinyerőben):
  osszevet()      a jelöltek összehasonlításának MENETE (több jelöltnél: melyik eset, milyen súlyossággal)
  azonos()        = nincs eltérés (az elteresek() üres)
  talalat()       egy ellenőrzés (ELLENORZESEK) egy hibája, egységes alakban
  ALAP_HIBAK      a hibaesetek, a súlyosságuk és az alapszövegük
  A betöltő (extract.load_kinyerok) leállít, ha egy kinyerő az osszevet() / azonos() / talalat() metódust felülírja,
  vagy a HIBAK-ban súlyosságot ad meg.

Mit ír meg a kinyerő (a sablon menetébe illeszkedik):
  elteresek(a, b) MI nem egyezik két érték között: [nagy("..."), kicsi("..."), ...]; üres lista = azonosak.
                  Alapból: ha a két érték nem egyenlő, egy nagy eltérés („eltérő tartalom”).
  OSSZEHASONLITAS = False   ha a típusnál a jelöltek összevetésének nincs értelme: több jelöltnél nincs
                  elter / kis_elteres, csak tobb_jelolt (info).
  GYUJTO = True   GYŰJTŐ típus (pl. kontaktok, hivatkozások): a tudáselem nem egy választott jelölt, hanem az ÖSSZES
                  jelölt (minden dokumentum) elemeinek egyesítése; az érték elemlista, minden elem a "dokumentumok"
                  listájával (melyik dokumentumokban szerepel). Nincs választás, összevetés, elter / tobb_jelolt / potolt.
  elem_kulcs(x)   gyűjtő típusnál: mikor ugyanaz két elem (alap: a teljes elem); pl. kontaktnál az e-mail-cím.
  HIBAK           (nem kötelező) az alapszöveg felülírása esetenként: {"elter": {"leiras": ..., "szoveg": ...}};
                  egy eset kikapcsolása: {"kis_elteres": None}; a választható eset bekapcsolása: {"potolt": {}}.
  ELLENORZESEK    összevetés más tudáselemmel; a szabály-metódus self.talalat(...) listát ad vissza.

AZ EGYSÉGES MENET (tudas.resolve hajtja végre, folyamatonként és típusonként):
  nincs forrásdokumentum               -> nincs tudáselem, nem hiba: a dokumentáltsági mátrixban jelenik meg
  van dokumentum, de nincs jelölt      -> hianyzik                                       (nagy)
  egy jelölt                           -> az a tudáselem, nincs hiba
  több jelölt                          -> a tudáselem a FORRASOK sorrendjében első forrásé (azonos forrásnál
                                          a frissebbé); a többit osszevet() hasonlítja hozzá:
      OSSZEHASONLITAS = False          -> tobb_jelolt                                    (info)
      egyik sem tér el                 -> tobb_jelolt                                    (info)
      csak kicsi eltérés               -> kis_elteres                                    (kicsi)
      van nagy eltérés                 -> elter                                          (nagy)
      a hibaszöveg {elteresek} része jelöltenként felsorolja, PONTOSAN mi nem egyezik, súlyossággal
      GYUJTO = True                    -> a tudáselem az összes jelölt elemeinek egyesítése (egyesit()), hiba nélkül
  a jelölt egyik folyamathoz sem köthető -> nem_parositott                               (nagy)
  (választható) a tudáselem nem az első forrásból jön -> potolt                         (info)
  ELLENORZESEK: a szabály talalat()-jai, mindegyik a saját súlyosságával (alap: az ellenőrzés "sulyossag"-a,
  ha az sincs: nagy)

Súlyosság: nagy (javítani kell) · kicsi (érdemes ránézni) · info (tájékoztatás). A hibalista eszerint rendezett.

Új típushoz: másold le a kinyerok/_minta.py-t (kidolgozott példa), ne ezt a fájlt.
"""
import json
from dataclasses import dataclass

SULYOSSAGOK = ("nagy", "kicsi", "info")


@dataclass
class Jelolt:
    """Egy kinyert állítás (szövegként, vagy ha a forrás struktúra, kész adatként is).
    targy: amire vonatkozik, a típus definíciójának tárgymezőivel, pl. {"folyamat": "Számlabefogadás"}
    ertek_szoveg: a forrás szövege változtatás nélkül (üres = a forrás említi a tárgyat, de értéket nem ad)
    hely: hol találtuk (pl. "1. táblázat, 5. sor" vagy "fejléc")"""
    targy: dict
    ertek_szoveg: str
    hely: str = ""
    ertek: object = None  # KÉSZ ADAT: ha a forrás eleve struktúra (pl. RACI-mátrix), a kinyerő a strukturált értéket
                          # adja, és nincs ertelmez(); az ertek_szoveg ekkor csak a megjelenítéshez kell
    szorzo: float = 1.0   # a forrás szorzóján felül (pl. a PDF-be rajzolt ábra a rajzból következtetett: 0.8)


def nagy(leiras):
    """Nagy eltérés: a két forrás lényegében mást mond (pl. egy szereplő csak az egyikben van)."""
    return {"sulyossag": "nagy", "leiras": leiras}


def kicsi(leiras):
    """Kis eltérés: ugyanarról szólnak, egy részlet más (pl. ugyanaz a szerepkör, más személy)."""
    return {"sulyossag": "kicsi", "leiras": leiras}


class Kinyero:
    """Egy tudáselem-típus kinyerője. Alosztály: kinyerok/<tipus_kod>.py.

    Kötelező: tipus = a típuskód (a fájl neve), és minden forráshoz (a modul FORRASOK listája)
    egy azonos nevű metódus: def <forras>(self, doc) -> list[Jelolt].
    Felülírható: ertelmez (szöveg -> strukturált érték), elteresek (mi nem egyezik két érték között),
    ellenoriz (figyelmeztetések a futási riportba), OSSZEHASONLITAS."""
    tipus = None
    OSSZEHASONLITAS = True  # False: a jelölteket nem vetjük össze, több jelöltnél csak tobb_jelolt (info)
    GYUJTO = False          # True: a tudáselem az összes jelölt elemeinek egyesítése (pl. kontaktok, hivatkozások)
    ROGZITETT = ("osszevet", "azonos", "talalat", "egyesit")  # a sablon menete: a kinyerő nem írhatja felül

    def __init__(self, definicio, reg):
        self.definicio, self.reg = definicio, reg

    # ---------- 3. KINYERÉS ----------
    def kinyer(self, doc, forras):
        method = getattr(self, forras, None)
        if not callable(method):
            raise NotImplementedError(f"{type(self).__name__}: hiányzik a '{forras}' forrás metódusa")
        return list(method(doc))

    def ertelmez(self, szoveg):
        return szoveg

    def ellenoriz(self, doc, forras, jeloltek):
        return []

    # ---------- 4. ÖSSZEHASONLÍTÁS ----------
    def elteresek(self, a, b):
        """A tudáselem értéke (a) és egy másik jelölt értéke (b) között MI nem egyezik: [nagy(...), kicsi(...)].
        Üres lista: azonosak. Alap: ha nem egyenlők, egy nagy eltérés. A kinyerő ezt írja felül, hogy a hibalista
        pontosan megmondja a különbséget."""
        return [] if a == b else [nagy("eltérő tartalom")]

    def azonos(self, a, b):
        """Két érték azonos, ha nincs köztük eltérés (rögzített: az elteresek() dönt)."""
        return not self.elteresek(a, b)

    def osszevet(self, ertek, tobbi):
        """A jelöltek összehasonlítása, egységesen minden típusra (rögzített).
        ertek: a tudáselem értéke · tobbi: a többi jelölt értéke.
        Eredmény: {"eset": tobb_jelolt | kis_elteres | elter, "sulyossag": info | kicsi | nagy,
                   "elteresek": [a tobbi minden eleméhez az eltérések listája]}"""
        if not self.OSSZEHASONLITAS:
            return {"eset": "tobb_jelolt", "sulyossag": "info", "elteresek": [[] for _ in tobbi]}
        diffs = []
        for b in tobbi:
            d = list(self.elteresek(ertek, b))
            rossz = [x for x in d if not isinstance(x, dict) or x.get("sulyossag") not in ("nagy", "kicsi")
                     or not x.get("leiras")]
            if rossz:
                raise RuntimeError(f"{type(self).__name__}.elteresek(): minden eltérés nagy(\"...\") vagy "
                                   f"kicsi(\"...\") legyen, nem: {rossz[0]!r}")
            diffs.append(d)
        osszes = [x["sulyossag"] for d in diffs for x in d]
        if "nagy" in osszes:
            eset, suly = "elter", "nagy"
        elif osszes:
            eset, suly = "kis_elteres", "kicsi"
        else:
            eset, suly = "tobb_jelolt", "info"
        return {"eset": eset, "sulyossag": suly, "elteresek": diffs}

    def elem_kulcs(self, elem):
        """Gyűjtő típusnál: mikor ugyanaz két listaelem (alap: minden mezője egyezik). Felülírható."""
        return json.dumps(elem, sort_keys=True, ensure_ascii=False)

    def elem_szoveg(self, elem):
        """Gyűjtő típusnál egy elem (egy tudáselem) szövege a listákban. Felülírható."""
        return " – ".join(str(v) for k, v in elem.items() if v and k not in ("dokumentumok", "elofordulasok"))

    def elem_megbizhatosag(self, elem, szorzo):
        """Gyűjtő típusnál egy elem (egy tudáselem) megbízhatósága; szorzo: a legjobb forrásáé (FORRASOK). Felülírható."""
        return szorzo

    EGY_DOKUMENTUM = False  # gyűjtő típus: csak a legjobb (a FORRASOK szerint első, azon belül a legfrissebb) dokumentum
                            # elemei számítanak; a többi dokumentumot összeveti vele (HIBAK: elter, kis_elteres, tobb_jelolt)

    def kiegeszit(self, elem, kornyezet):
        """Gyűjtő típusnál egy elem kiegészítése a feloldáskor, amikor már minden ismert. kornyezet: {"horgony": a folyamat /
        szabályzat, "dokumentum": a forrás fájlja, "fajlok": a forrás összes fájlja, "szabalyzatok": a szabályzatok listája}.
        Felülírható, pl. a melléklet fájljának megkeresése."""
        return elem

    ELOFORDULAS_MEZOK = ()  # gyűjtő típus: ezek a mezők előfordulásonként is megmaradnak (pl. az eredeti címke)

    def egyesit(self, jeloltek):
        """Gyűjtő típus (rögzített): [(érték: elemlista, dokumentum, hely), ...] a FORRASOK sorrendjében -> egy
        elemlista. Ugyanaz az elem (elem_kulcs) egyszer szerepel; ha egy mezője üres, egy későbbi előfordulás kitöltheti
        (pl. a telefonszám csak a másik dokumentumban van). Minden elemhez:
          dokumentumok   az összes dokumentum, ahol szerepel
          elofordulasok  [{dokumentum, hely, + ELOFORDULAS_MEZOK}]: hol pontosan, és ott milyen címkével / formában"""
        out, hol = [], {}
        for ertek, dok, hely in jeloltek:
            for elem in ertek or []:
                k = self.elem_kulcs(elem)
                if k not in hol:
                    hol[k] = {**elem, "dokumentumok": [], "elofordulasok": []}
                    out.append(hol[k])
                x = hol[k]
                for m, v in elem.items():
                    if v and not x.get(m):
                        x[m] = v
                if dok not in x["dokumentumok"]:
                    x["dokumentumok"].append(dok)
                elo = {"dokumentum": dok, "hely": hely, **{m: elem.get(m) for m in self.ELOFORDULAS_MEZOK}}
                if elo not in x["elofordulasok"]:
                    x["elofordulasok"].append(elo)
        return out

    def talalat(self, kulcs, sulyossag=None, **helyorzok):
        """Egy ellenőrzés (ELLENORZESEK) egy hibája, egységes alakban (rögzített).
        kulcs: megkülönbözteti a hibákat · sulyossag: nagy | kicsi | info (None: az ellenőrzés "sulyossag"-a)
        helyorzok: a hibaszöveg helyőrzői"""
        if sulyossag is not None and sulyossag not in SULYOSSAGOK:
            raise ValueError(f"{type(self).__name__}.talalat(): ismeretlen súlyosság: {sulyossag!r}")
        return {"kulcs": str(kulcs), "sulyossag": sulyossag, **helyorzok}


# ---------- 5. HIBALISTA: a hibaesetek, mindegyik kinyerőnél ugyanazok ----------
# Helyőrzők mindegyikben: {targy} (pl. „Change Management” folyamat (6.2.2.3)), {folyamat}, {folyamat_azonosito},
# {tipus_birtokos} (pl. „szereplői”), {tipus_megnevezes} (pl. „folyamatszereplők”), {fajl}; és esetenként:
#   hianyzik: {forrasok}, {dokumentumok}
#   elter / kis_elteres: {forras}, {forras_fajl}, {ertek}, {darab}, {elteresek}
#   tobb_jelolt: {forras}, {forras_fajl}, {ertek}, {darab}, {tovabbi}
#   potolt: {forras}, {datum_megnevezes}, {datum}, {ertek}
ALAP_HIBAK = {
    "hianyzik": {
        "sulyossag": "nagy",
        "leiras": "A folyamatnak van forrásdokumentuma, de egyikből sem jön ki az adat. (Ha nincs forrásdokumentuma, "
                  "az nem hiba, hanem a dokumentáltsági mátrixban jelenik meg.)",
        "szoveg": "A(z) {targy} {tipus_birtokos}: a forrásdokumentum megvan ({dokumentumok}), de nem található "
                  "benne. Ha a folyamatnak nincs forrásdokumentuma, az nem itt, hanem a dokumentáltsági mátrixban "
                  "jelenik meg.",
    },
    "elter": {
        "sulyossag": "nagy",
        "leiras": "Több jelölt van, és lényegesen eltérnek (van nagy eltérés). A tudáselem a FORRASOK sorrendjében "
                  "első forrásé.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: több forrás, eltérő tartalommal. A tudáselem a(z) {forras} "
                  "({forras_fajl}) szerint: {ertek}. Ami nem egyezik: {elteresek}.",
    },
    "kis_elteres": {
        "sulyossag": "kicsi",
        "leiras": "Több jelölt van, és csak kicsit térnek el (csak kis eltérés). A tudáselem a FORRASOK sorrendjében "
                  "első forrásé.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: kis eltérés a források között. A tudáselem a(z) {forras} "
                  "({forras_fajl}) szerint: {ertek}. Ami nem egyezik: {elteresek}.",
    },
    "tobb_jelolt": {
        "sulyossag": "info",
        "leiras": "Több jelölt van, és egyeznek (vagy a típusnál nincs összevetés). A tudáselem a FORRASOK sorrendjében "
                  "első forrásé.",
        "szoveg": "A(z) {targy} {tipus_birtokos}: {darab} forrás adja meg. A tudáselem a(z) {forras} ({forras_fajl}) "
                  "szerint; további: {tovabbi}.",
    },
    "nem_parositott": {
        "sulyossag": "nagy",
        "leiras": "A jelölt egyik folyamathoz sem kapcsolható: a dokumentum nincs folyamat mappájában (vagy több "
                  "folyamatról szól), és a benne szereplő folyamatnév nincs a Process Landscape-ben.",
        "szoveg": "A(z) {fajl} dokumentum a(z) „{folyamat}” folyamatra ad adatot ({tipus_megnevezes}), de ilyen nevű "
                  "folyamat nincs a Process Landscape-ben. Vagy hiányzik a folyamatmappa, vagy eltér a megnevezés.",
    },
}
# választható: csak akkor kerül a listára, ha a kinyerő HIBAK része felsorolja ({"potolt": {}})
VALASZTHATO_HIBAK = {
    "potolt": {
        "sulyossag": "info",
        "leiras": "A tudáselem nem az elsődleges forrásból jön (az nem adja meg), hanem egy későbbiből.",
        "szoveg": "A(z) {targy} {tipus_birtokos} a(z) {forras} alapján ({datum_megnevezes}: {datum}): {ertek}.",
    },
}


def hiba_definiciok(kod, sajat):
    """A típus hibaesetei: ALAP_HIBAK + a kinyerő HIBAK része (szöveg felülírása, kikapcsolás, választható eset).
    A súlyosság a sablonban rögzített: a kinyerő nem adhatja meg."""
    sajat = sajat or {}
    ismert = {**ALAP_HIBAK, **VALASZTHATO_HIBAK}
    out = {}
    for eset, alap in ismert.items():
        if eset in VALASZTHATO_HIBAK and eset not in sajat:
            continue
        x = sajat.get(eset, {})
        if eset in sajat and x is None:  # kikapcsolva
            continue
        if not isinstance(x, dict):
            raise RuntimeError(f"kinyerok/{kod}.py, HIBAK[{eset!r}]: dict vagy None legyen")
        tilos = set(x) - {"leiras", "szoveg"}
        if tilos:
            raise RuntimeError(f"kinyerok/{kod}.py, HIBAK[{eset!r}]: csak 'leiras' és 'szoveg' adható meg "
                               f"(a súlyosság a kinyerok/_sablon.py-ban rögzített); ezt nem: {', '.join(sorted(tilos))}")
        out[eset] = {**alap, **x}
    ismeretlen = set(sajat) - set(ismert)
    if ismeretlen:
        raise RuntimeError(f"kinyerok/{kod}.py, HIBAK: ismeretlen eset: {', '.join(sorted(ismeretlen))} "
                           f"(lehet: {', '.join(ismert)})")
    return out
