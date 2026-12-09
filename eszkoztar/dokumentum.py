"""Dokumentum: egy forrásfájl egyszer beolvasva, formátumtól függetlenül (DOCX, PDF, PPTX, Visio, HTML, kép).

A kinyerők ennek a metódusaival keresnek; a dokumentum szövegét NEM tároljuk az adatbázisban.
"""
import fnmatch
import importlib
import unicodedata
from pathlib import Path

from common import norm
from eszkoztar.elem import Kijeloles, cim_szoveg, datum_normal
from eszkoztar.formatumok import FORMATUMOK, KITERJESZTES, REGI_FORMATUM, bekapcsolva, ellenoriz

TAMOGATOTT = KITERJESZTES  # kiterjesztés -> formátum (eszkoztar/formatumok.py)


def forras_fajlok(mappa, cfg=None):
    """A mappa és MINDEN almappája feldolgozható fájljai: támogatott és (ha cfg meg van adva) bekapcsolt formátum;
    a ~$ kezdetű Office zárolási fájlok és a . kezdetű (rejtett) fájlok / mappák nélkül.
    Sorrend: a mappán belüli útvonal szerint."""
    mappa = Path(mappa)
    out = []
    for f in mappa.rglob("*"):
        resz = f.relative_to(mappa).parts
        if (f.is_file() and f.suffix.lower() in KITERJESZTES and not f.name.startswith("~$")
                and not any(r.startswith(".") for r in resz)
                and (cfg is None or bekapcsolva(cfg, KITERJESZTES[f.suffix.lower()]))):
            out.append(f)
    return sorted(out, key=lambda f: relativ_ut(f, mappa).lower())


def relativ_ut(fajl, mappa):
    """A fájl útvonala a forrásmappán belül, / elválasztással (pl. 'Szabályzatok/Pénzügy/SZ-PU-001.pdf');
    ez azonosítja a dokumentumot az adatbázisban. Ha a fájl nincs a mappán belül: csak a neve."""
    try:
        return Path(fajl).resolve().relative_to(Path(mappa).resolve()).as_posix()
    except ValueError:
        return Path(fajl).name


def _hajtogat(s):
    """Kisbetű, ékezet nélkül, / elválasztással: a típusminták így a kis-nagybetűtől és az ékezettől függetlenek."""
    s = unicodedata.normalize("NFKD", s.replace("\\", "/").lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def doc_type(fajl, cfg):
    """A dokumentumtípus a config.json dokumentum_tipusok mintái szerint; az első illeszkedő típus nyer,
    ha egyik sem illeszkedik: 'szabalyzat'.
    fajl: a forrásmappán belüli útvonal (pl. 'Folyamatleírások/Pénzügy/x.docx').
    Minta / jellel: a teljes útvonalra illeszkedik, a * mappahatáron át is (pl. 'Folyamatleírások/*' = minden,
    ami a Folyamatleírások mappában vagy annak almappáiban van; '*/BIC/*' = bármilyen mélységű BIC mappában, a legfelsőben is).
    Minta / nélkül: csak a fájlnévre (pl. 'FL-*')."""
    ut = _hajtogat(fajl)
    nev = ut.rsplit("/", 1)[-1]
    for tipus, patterns in cfg.get("dokumentum_tipusok", {}).items():
        for pat in patterns:
            p = _hajtogat(pat)
            if ("/" in p and (fnmatch.fnmatchcase(ut, p) or fnmatch.fnmatchcase("/" + ut, p))) \
                    or ("/" not in p and fnmatch.fnmatchcase(nev, p)):
                return tipus
    return "szabalyzat"


def _olvaso(formatum):
    return importlib.import_module(f"eszkoztar.{FORMATUMOK[formatum]['olvaso']}")


class Dokumentum:
    """Egy forrásdokumentum. Belépési pontok a kereséshez (mind Kijeloles-t ad, lásd eszkoztar/elem.py):

      doc.elemek()        a törzs összes eleme sorrendben
      doc.oldal(1)        egy (vagy több) oldal / dia elemei
      doc.cimsorok()      a címsorok
      doc.szakasz("Hatály", "Hatálya")   az első így című fejezet tartalma
      doc.elofej() / doc.elolab() / doc.jegyzetek()   élőfej, élőláb, diajegyzetek
    """

    def __init__(self, path, cfg, relativ=None):
        """relativ: a fájl útvonala a forrásmappán belül (ez lesz doc.fajl, és ebből jön a típus); alapból a neve."""
        self.path, self.cfg = Path(path), cfg
        self.fajl = relativ or self.path.name
        ext = self.path.suffix.lower()
        if ext in REGI_FORMATUM:
            raise ValueError(f"régi bináris formátum ({ext}): mentsd {REGI_FORMATUM[ext]} formátumban")
        if ext not in TAMOGATOTT:
            raise ValueError(f"nem támogatott formátum: {ext} (támogatott: {', '.join(sorted(TAMOGATOTT))})")
        self.formatum = KITERJESZTES[ext]
        ellenoriz(cfg, self.formatum, self.fajl)  # kikapcsolt formátum / hiányzó csomag: érthető hiba
        self.tipus = doc_type(self.fajl, cfg)
        elemek, meta = _olvaso(self.formatum).olvas(self.path, cfg)
        self.figyelmeztetesek = meta.get("figyelmeztetesek", [])  # pl. kimaradt szkennelt oldal
        self.oldal_ismert = meta.get("oldal_ismert", False)
        self.oldal_nev = meta.get("oldal_nev", "oldal")
        self.modositva = meta.get("modositva")
        self._elemek = elemek
        fejezetek, tabla = [], 0  # fejezetek: a nyitott címsorok veremként
        for i, e in enumerate(elemek):
            e.index, e.doc = i, self
            if e.terulet != "torzs":
                continue
            if e.cimsor:
                while fejezetek and (fejezetek[-1].szint or 0) >= (e.szint or 0):
                    fejezetek.pop()
                e.fejezet = fejezetek[-1] if fejezetek else None
                if (e.szint or 0) > 0:
                    fejezetek.append(e)
            else:
                e.fejezet = fejezetek[-1] if fejezetek else None
            if e.tipus == "tablazat":
                tabla += 1
                e.tabla_sorszam = tabla

        # ábra: a kapcsolatok végpontjai (azonosító -> alakzat, oldalanként)
        alakzat = {(e.oldal, e.azonosito): e for e in elemek if e.tipus == "alakzat"}
        for e in elemek:
            if e.tipus == "kapcsolat":
                e.forras, e.cel = alakzat.get((e.oldal, e.forras_id)), alakzat.get((e.oldal, e.cel_id))

        # dokumentumcím és a fejléc 'Címke: érték' sorai (a törzs elején, az első fejezetcím előtt)
        self.fejlec_sorok, cim = [], None
        for e in self.elemek():
            if e.cimsor and (e.szint or 0) > 0:
                break
            if e.cimsor:
                cim = cim or e.szoveg
            elif e.tipus == "bekezdes":
                if ":" in e.szoveg:
                    label, value = e.szoveg.split(":", 1)
                    self.fejlec_sorok.append((label.strip(), value.strip()))
                elif cim is None:
                    cim = e.szoveg
        self.cim = cim or self.path.stem
        self.azonosito = self.fejlec("azonosito")
        self.verzio = self.fejlec("verzio")
        self.gazda = self.fejlec("gazda")
        if self.tipus == "folyamatleiras":
            self.datum, self.datum_forras = self.fejlec("modositva"), "fejléc"
            if not self.datum:
                self.datum, self.datum_forras = self.modositva, "fájl metaadat"
        else:
            self.datum, self.datum_forras = self.fejlec("hatalyba_lepes"), "fejléc"
        self.datum = datum_normal(self.datum) or self.datum  # egységes ÉÉÉÉ.HH.NN. alak, ha felismerhető

    # ---------- belépési pontok (Kijeloles) ----------
    def elemek(self, terulet="torzs"):
        """A törzs (vagy a megadott terület) elemei sorrendben."""
        return Kijeloles([e for e in self._elemek if e.terulet == terulet], self)

    def mind(self):
        """Minden elem, élőfejjel, élőlábbal, jegyzetekkel együtt."""
        return Kijeloles(self._elemek, self)

    def oldal(self, *oldalak):
        """Az oldal(ak) / dia(k) törzselemei. Ha a formátum nem tárolja az oldalakat (oldaltörés nélküli DOCX),
        üres kijelölést ad: ilyenkor a doc.elemek().elso_n(...) vagy a fejezetcím a jobb támpont."""
        return self.elemek().oldalon(*oldalak)

    @property
    def oldalszam(self):
        return max((e.oldal for e in self._elemek if e.oldal), default=None)

    def cimsorok(self, szint=None, legfeljebb=None):
        return self.elemek().cimsorok(szint, legfeljebb)

    def szakasz(self, *cimek, szint=None):
        """Az első fejezet, amelynek címe (sorszám nélkül, kisbetű/ékezet nélkül) tartalmazza valamelyik
        megadott címet; a tartalma a következő azonos vagy magasabb szintű címsorig. Nincs ilyen: üres kijelölés."""
        keres = [norm(c) for c in cimek]
        for e in self.cimsorok(szint=szint):
            if (e.szint or 0) > 0 and any(k in norm(cim_szoveg(e.szoveg)) for k in keres):
                return e.tartalma()
        return Kijeloles([], self)

    def elofej(self):
        return self.elemek("elofej")

    def elolab(self):
        return self.elemek("elolab")

    def jegyzetek(self):
        return self.elemek("jegyzet")

    # ---------- a config.json-ra épülő kényelmi eszközök ----------
    def fejlec_cimkevel(self, cimkek):
        """A fejléc 'Címke: érték' sorából az érték, ha a címke (kisbetű, ékezet nélkül) a listában van."""
        wanted = {norm(c) for c in cimkek}
        return next((v for label, v in self.fejlec_sorok if norm(label) in wanted), None)

    def fejlec(self, kulcs):
        """Fejlécérték a config.json metadata_labels[kulcs] címkéi szerint."""
        return self.fejlec_cimkevel(self.cfg["metadata_labels"].get(kulcs, [kulcs]))

    def tablazat_sorok(self, oszlopok):
        """Azoknak a táblázatoknak a sorai, amelyek fejlécében megvan minden kért oszlop
        (config.json matrix_columns kulcsai). Az első kért oszlop a tárgy: üres értéknél a sort kihagyja.
        Minden sor: {oszlopkulcs: cella, ..., "_hely": "2. táblázat, 4. sor"}."""
        out = []
        for t in self.elemek().tablazatok():
            colmap = self.oszlopok(t.fejlec)
            if not all(o in colmap for o in oszlopok):
                continue
            for n, r in enumerate(t.sorok[1:], start=2):
                sor = {k: (r[i].strip() if i < len(r) else "") for k, i in colmap.items()}
                if sor[oszlopok[0]]:
                    sor["_hely"] = f"{t.hely}, {n}. sor"
                    out.append(sor)
        return out

    def oszlopok(self, fejlec_sor):
        """Egy táblázat fejlécsorából: {oszlopkulcs: index} a config.json matrix_columns szerint."""
        colmap = {}
        for i, h in enumerate(fejlec_sor):
            for key, syns in self.cfg["matrix_columns"].items():
                if key not in colmap and norm(h) in (norm(s) for s in syns):
                    colmap[key] = i
                    break
        return colmap

    # ---------- régi, egyszerű hozzáférés (a korábbi kinyerőkhöz) ----------
    def bekezdesek(self):
        """[(hely, szöveg, stílus)] — a törzs bekezdései és címsorai; a hely a fejezet."""
        return [(f"„{e.szoveg}” fejezet" if e.cimsor and (e.szint or 0) > 0 else
                 (f"„{e.fejezet.szoveg}” fejezet" if e.fejezet else "fejléc"), e.szoveg, e.stilus)
                for e in self.elemek() if e.tipus != "tablazat" and e.szoveg]

    def tablak(self):
        """[(hely, sorok)] — minden táblázat nyersen."""
        return [(t.hely, t.sorok) for t in self.elemek().tablazatok()]

    def keres(self, minta, flags=None):
        """Mintakeresés a bekezdésekben: [(match, hely, bekezdés)]. (Újabb: doc.elemek().minta(...))"""
        import re
        rx = re.compile(minta, re.IGNORECASE if flags is None else flags)
        return [(m, hely, text) for hely, text, _ in self.bekezdesek() for m in rx.finditer(text)]

    def azonositas(self):
        return {"tipus": self.tipus, "cim": self.cim, "azonosito": self.azonosito, "verzio": self.verzio,
                "gazda": self.gazda, "datum": self.datum, "datum_forras": self.datum_forras}
