"""Dokumentum: egy forrásfájl egyszer beolvasva, formátumtól függetlenül (DOCX, PDF, PPTX, Visio, HTML, kép).

A kinyerők ennek a metódusaival keresnek; a dokumentum szövegét NEM tároljuk az adatbázisban.
"""
import fnmatch
import importlib
import unicodedata
from pathlib import Path

from common import hosszu_ut, norm, sima_ut
from eszkoztar.elem import Kijeloles, cim_szoveg, datum_normal
from eszkoztar.formatumok import FORMATUMOK, KITERJESZTES, REGI_FORMATUM, bekapcsolva, ellenoriz

TAMOGATOTT = KITERJESZTES  # kiterjesztés -> formátum (eszkoztar/formatumok.py)


def forras_fajlok(mappa, cfg=None):
    """A mappa és MINDEN almappája feldolgozható fájljai: támogatott és (ha cfg meg van adva) bekapcsolt formátum;
    a ~$ kezdetű Office zárolási fájlok és a . kezdetű (rejtett) fájlok / mappák nélkül.
    Sorrend: a mappán belüli útvonal szerint."""
    mappa = hosszu_ut(mappa)  # hosszú (\\?\) útvonal: a 260 karakternél hosszabbak is (common.hosszu_ut)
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
    try:  # előtag (\\?\) nélkül vetjük össze: a mappa és a fájl lehet egyik így, másik úgy megadva
        return Path(sima_ut(hosszu_ut(fajl))).relative_to(Path(sima_ut(hosszu_ut(mappa)))).as_posix()
    except ValueError:
        return Path(fajl).name


def _hajtogat(s):
    """Kisbetű, ékezet nélkül, / elválasztással: a típusminták így a kis-nagybetűtől és az ékezettől függetlenek."""
    s = unicodedata.normalize("NFKD", s.replace("\\", "/").lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def _illeszkedik(fajl, minta):
    ut = _hajtogat(fajl)
    p = _hajtogat(minta)
    if "/" in p:
        return fnmatch.fnmatchcase(ut, p) or fnmatch.fnmatchcase("/" + ut, p)
    return fnmatch.fnmatchcase(ut.rsplit("/", 1)[-1], p)


def rogzitett_tipus(fajl, cfg):
    """(típus, minta) a config.json rogzitett_tipusok szerint, vagy (None, None). Ezt a típust a tartalom szerinti
    felismerés NEM írja felül (pl. a BIR mappa és az SZ-/IE-/UT- számú dokumentumok: mindig szabályzat, akkor is,
    ha egy címsoruk „Beállítások”)."""
    for tipus, patterns in cfg.get("rogzitett_tipusok", {}).items():
        for pat in patterns:
            if _illeszkedik(fajl, pat):
                return tipus, pat
    return None, None


def doc_type(fajl, cfg):
    """A dokumentumtípus a config.json dokumentum_tipusok mintái szerint; az első illeszkedő típus nyer,
    ha egyik sem illeszkedik: 'szabalyzat'.
    fajl: a forrásmappán belüli útvonal (pl. 'Folyamatleírások/Pénzügy/x.docx').
    Minta / jellel: a teljes útvonalra illeszkedik, a * mappahatáron át is (pl. 'Folyamatleírások/*' = minden,
    ami a Folyamatleírások mappában vagy annak almappáiban van; '*/BIC/*' = bármilyen mélységű BIC mappában, a legfelsőben is).
    Minta / nélkül: csak a fájlnévre (pl. 'FL-*')."""
    rogzitett, _ = rogzitett_tipus(fajl, cfg)
    if rogzitett:
        return rogzitett
    for tipus, patterns in cfg.get("dokumentum_tipusok", {}).items():
        for pat in patterns:
            if _illeszkedik(fajl, pat):
                return tipus
    return "szabalyzat"


ELEJE_ELEMEK = 25  # az 'eleje' feltétel ennyi elemet néz a törzs elejéről (borító, bevezető)


def _szabalyai(szabaly):
    """Egy típus szabálya lehet egyetlen szabály (dict) vagy több (lista): ilyenkor elég, ha egy illeszkedik."""
    return szabaly if isinstance(szabaly, list) else [szabaly]


def _tartalmaz(szoveg, kifejezesek):
    """Az első kifejezés, amely benne van a szövegben (kisbetű, ékezet, írásjel nem számít), vagy None."""
    sz = f" {norm(szoveg)} "
    return next((k for k in kifejezesek if f" {norm(k)}" in sz), None)


def szabaly_indoka(doc, szabaly):
    """Ha a szabály illeszkedik a dokumentumra: rövid indoklás (mi illeszkedett), különben None.
    Egy szabályon belül MINDEN megadott feltételnek teljesülnie kell:
      formatumok          a dokumentum formátuma ezek egyike (ha nincs megadva: bármilyen formátum)
      cim                 a dokumentum címe tartalmazza valamelyik kifejezést (szó elejétől; 'beállítás' ~ 'beállítása')
      eleje               a dokumentum eleje (az első ELEJE_ELEMEK elem: borító, bevezető) tartalmazza valamelyiket
      cimsorok            MINDEN felsorolt címsor megvan (pontos egyezés, sorszám nélkül)
      cimsorok_barmelyik  a címsorok közül legalább 'legalabb' (alapból 1) tartalmazza valamelyik kifejezést
      nem                 kizáró kifejezések: ha a cím tartalmazza valamelyiket, a szabály nem illeszkedik"""
    if doc.formatum not in szabaly.get("formatumok", [doc.formatum]):
        return None
    indok = []
    if "nem" in szabaly and _tartalmaz(doc.cim, szabaly["nem"]):
        return None
    if "cim" in szabaly:
        k = _tartalmaz(doc.cim, szabaly["cim"])
        if not k:
            return None
        indok.append(f"a címében: „{k}”")
    if "eleje" in szabaly:
        k = _tartalmaz(" ".join(e.szoveg for e in doc.elemek().elso_n(ELEJE_ELEMEK)), szabaly["eleje"])
        if not k:
            return None
        indok.append(f"az elején: „{k}”")
    if "cimsorok" in szabaly:
        if not all(doc.cimsorok().egyezik(c) for c in szabaly["cimsorok"]):
            return None
        indok.append("címsorok: " + ", ".join(f"„{c}”" for c in szabaly["cimsorok"]))
    if "cimsorok_barmelyik" in szabaly:
        talalt = [e.szoveg for e in doc.cimsorok() if (e.szint or 0) > 0
                  and _tartalmaz(cim_szoveg(e.szoveg), szabaly["cimsorok_barmelyik"])]
        if len(talalt) < szabaly.get("legalabb", 1):
            return None
        indok.append("címsorok: " + ", ".join(f"„{c}”" for c in talalt[:5]))
    return "; ".join(indok) or "illeszkedik"


def tipus_tartalombol(doc, cfg):
    """A dokumentumtípus a TARTALOM szerint (config.json tartalom_szerinti_tipusok): (típus, indoklás) vagy (None, None).
    Fordulókban: előbb minden típus 1. szabálya (a config sorrendjében), aztán minden típus 2. szabálya, ...
    Így az erősebb jel (pl. a cím) minden típusnál megelőzi a gyengébbet (pl. a címsorokat): ha egy beállítási
    útmutató bevezetője megemlíti a felhasználói kézikönyvet, attól még a címe dönt.
    Ha illeszkedik, felülírja az útvonal szerinti típust.
    Pl. a BIC Word export: Cím4-es 'Process graphic' és 'Description of used resources' fejezet;
    egy útmutató: a címében 'beállítási útmutató', vagy legalább két címsora 'Konfiguráció', 'Telepítés', ..."""
    tipusok = [(t, _szabalyai(sz)) for t, sz in cfg.get("tartalom_szerinti_tipusok", {}).items()]
    for fordulo in range(max((len(sz) for _, sz in tipusok), default=0)):
        for tipus, szabalyok in tipusok:
            if fordulo < len(szabalyok):
                indok = szabaly_indoka(doc, szabalyok[fordulo])
                if indok:
                    return tipus, indok
    return None, None


def tipus_fajlhoz(path, relativ, cfg):
    """(típus, indoklás) úgy, ahogy a feldolgozás is látja: ha a formátumára van tartalom szerinti szabály,
    beolvassa (a tartalom dönt), különben csak az útvonal (gyors, a fájlt nem nyitja meg)."""
    ext = Path(path).suffix.lower()
    rogzitett, minta = rogzitett_tipus(relativ, cfg)
    if rogzitett:
        return rogzitett, f"rögzített típus (útvonal / fájlnév: {minta})"
    if any(KITERJESZTES.get(ext) in sz.get("formatumok", [KITERJESZTES.get(ext)])
           for szabaly in cfg.get("tartalom_szerinti_tipusok", {}).values() for sz in _szabalyai(szabaly)):
        doc = Dokumentum(path, cfg, relativ=relativ)
        return doc.tipus, doc.tipus_indok
    return doc_type(relativ, cfg), "útvonal / fájlnév szerint"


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
        self.path, self.cfg = hosszu_ut(path), cfg  # hosszú (\\?\) útvonal: a 260 karakternél hosszabb is nyílik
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
        # beágyazott Visio-rajz (az ábrája az 'abra' területre) és a képek listája (eszkoztar/beagyazott.py)
        self.beagyazasok = []
        if self.formatum in ("docx", "pptx", "xlsx"):
            from eszkoztar.beagyazott import beagyazasok
            be, self.beagyazasok = beagyazasok(self.path, cfg)
            elemek = list(elemek) + be
        self.meta = meta
        self.figyelmeztetesek = meta.get("figyelmeztetesek", [])  # pl. kimaradt szkennelt oldal
        self.oldal_ismert = meta.get("oldal_ismert", False)
        self.oldal_nev = meta.get("oldal_nev", "oldal")
        self.modositva = meta.get("modositva")
        self.ocr_oldalak = meta.get("ocr_oldalak", [])  # OCR-rel olvasott oldalak (szkennelt PDF)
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
        # a tartalom (cím, eleje, címsorok) felülírja az útvonal szerinti típust (pl. BIC export, útmutató),
        # kivéve a rögzített típust (config.json rogzitett_tipusok, pl. BIR mappa, SZ-/IE-/UT- szám: szabályzat)
        rogzitett, minta = rogzitett_tipus(self.fajl, cfg)
        if rogzitett:
            self.tipus, self.tipus_indok = rogzitett, f"rögzített típus (útvonal / fájlnév: {minta})"
        else:
            tipus, indok = tipus_tartalombol(self, cfg)
            self.tipus, self.tipus_indok = ((tipus, "tartalom: " + indok) if tipus
                                            else (self.tipus, "útvonal / fájlnév szerint"))
        self.azonosito = self.fejlec("azonosito")
        self.verzio = self.fejlec("verzio")
        self.gazda = self.fejlec("gazda")
        if self.tipus != "szabalyzat":  # folyamatdokumentum: a módosítás dátuma (fejléc, vagy a fájl metaadata)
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
        return {"tipus": self.tipus, "tipus_indok": self.tipus_indok, "cim": self.cim, "azonosito": self.azonosito, "verzio": self.verzio,
                "gazda": self.gazda, "datum": self.datum, "datum_forras": self.datum_forras}
