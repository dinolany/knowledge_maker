r"""A dokumentum egységes modellje és az ELEMI keresőeszközök. Formátumtól független: a DOCX, PDF, PPTX és
kép (OCR) olvasó ugyanilyen elemeket ad, így egy kinyerő ugyanazokkal az eszközökkel keres bármelyikben.

  Elem        a dokumentum egy darabja: címsor, bekezdés vagy táblázat (oldallal, szinttel, stílussal, hellyel)
  Kijeloles   elemek listája, láncolható szűrőkkel:  doc.oldal(1).bekezdesek().tartalmaz("hatály")
  Talalat     egy kinyert érték + az elem, ahonnan jön + a helye (ez kerül a Jelolt-be)

Példák (a kinyerőben):
  doc.oldal(1).cimkes_ertek("Hatályba lépés")   -> Talalat("2025. március 1.", hely="1. oldal, fejléc")
  doc.oldal(1).datum()                          -> Talalat("2025.03.01.", ...): az első dátum, egységes alakban
  doc.szakasz("Hatály").szoveg()                -> a „Hatály” című fejezet teljes szövege
  doc.cimsorok(szint=1).tartalmaz("mátrix").elso().tartalma().tablazatok().elso()
  doc.elemek().minta(r"(\d+) munkanap")         -> minden találat a csoport értékével és hellyel
"""
import re
from dataclasses import dataclass, field

from common import norm

_SZAMOZAS = re.compile(r"^\s*(\d+(\.\d+)*\.?|[IVXLC]+\.|[a-z]\))\s+", re.I)
CIMKE = re.compile(r"^[^:.]{1,40}:\s+\S")  # 'Címke: érték' sor eleje
TERULET_NEV = {"torzs": "", "elofej": "élőfej", "elolab": "élőláb", "jegyzet": "jegyzet", "abra": "ábra"}
HONAPOK = {"januar": 1, "februar": 2, "marcius": 3, "aprilis": 4, "majus": 5, "junius": 6, "julius": 7,
           "augusztus": 8, "szeptember": 9, "oktober": 10, "november": 11, "december": 12}
_DATUM_SZAM = re.compile(r"\b(\d{4})\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{1,2})\b\.?")
_DATUM_HONAP = re.compile(r"\b(\d{4})\.?\s+([a-zA-ZáéíóöőúüűÁÉÍÓÖŐÚÜŰ]+)\s+(\d{1,2})\b\.?")


def cim_szoveg(s):
    """A cím szövege a sorszámozás nélkül: '2.1. Hatály' -> 'Hatály'."""
    return _SZAMOZAS.sub("", s or "").strip()


def datum_normal(szoveg):
    """Az első dátum a szövegben egységes 'ÉÉÉÉ.HH.NN.' alakban, vagy None.
    Felismeri: 2025.03.01. · 2025-03-01 · 2025/3/1 · 2025. március 1."""
    for m in sorted([*_DATUM_SZAM.finditer(szoveg or ""), *_DATUM_HONAP.finditer(szoveg or "")], key=lambda m: m.start()):
        ev, ho, nap = m.groups()
        ho = int(ho) if ho.isdigit() else HONAPOK.get(norm(ho).rstrip("."))
        if ho and 1 <= ho <= 12 and 1 <= int(nap) <= 31:
            return f"{ev}.{ho:02d}.{int(nap):02d}."
    return None


def _cimkek(cimkek):
    """A keresett címkék normalizálva; egy listát is elfogad."""
    out = []
    for c in cimkek:
        out += [norm(x) for x in c] if isinstance(c, (list, tuple, set)) else [norm(c)]
    return out


# ==================================================================================================

@dataclass(eq=False)
class Elem:
    """A dokumentum egy darabja.
    tipus      'cimsor' | 'bekezdes' | 'tablazat' | ábráknál (Visio): 'alakzat' | 'kapcsolat'
    szoveg     a szöveg (táblázatnál a sorok, cellák ' | '-vel)
    szint      címsornál: 0 = dokumentumcím, 1 = főfejezet, 2 = alfejezet, ...
    oldal      oldal / dia sorszáma (None, ha a formátum nem tárolja, pl. oldaltörés nélküli DOCX)
    terulet    'torzs' | 'elofej' | 'elolab' | 'jegyzet' (diajegyzet)
    stilus     Word-stílus neve, PDF-betűtípus
    betumeret  pontban (DOCX, PDF, PPTX), képnél a sormagasság pixelben
    felkover   minden szöveg félkövér-e
    lista      felsorolás / számozott lista szintje (0, 1, ...), None = nem listaelem
    sorok      táblázatnál a cellák: [[...], ...]
    bizonyossag  OCR-nél a felismerés átlagos bizonyossága (0-1)
    ábráknál:
    azonosito      az alakzat azonosítója a rajzon
    alakzat_tipus  a sablon (master) neve, pl. 'Process', 'Decision', 'Swimlane' (a magyar név a 'stilus'-ban)
    sav            alakzatnál: a sáv (swimlane) felirata, amelyben áll, pl. a szerepkör
    csoport    ami összetartozik: PPTX-nél egy szövegdoboz, PDF-nél egy hasáb-blokk (None: nem ismert, pl. DOCX)
    linkek     a szövegben lévő hivatkozások (PPTX, PDF): [{"cim": "mailto:x@y.hu", "szoveg": a látható szöveg, "tooltip": a link
               elemleírása (képernyőtipp), ha van}];
               táblázatnál a cella is ("sor", "oszlop", 0-tól)
    forras, cel    kapcsolatnál: a két összekötött alakzat (Elem)"""
    tipus: str
    szoveg: str = ""
    szint: int | None = None
    oldal: int | None = None
    terulet: str = "torzs"
    stilus: str = ""
    betumeret: float | None = None
    felkover: bool = False
    lista: int | None = None
    sorok: list | None = None
    doboz: tuple | None = None
    csoport: str | None = None   # egy szövegdoboz (PPTX) / egy hasáb-blokk (PDF) elemei közös azonosítóval
    racs: list | None = None     # táblázatnál (DOCX): soronként minden rácsoszlopra az őt lefedő (egyesített) cella
                                 # első oszlopa; így a szöveg nélküli rácshely is tudja, melyik cellához tartozik
    linkek: list | None = None   # hivatkozások: [{cim, szoveg, (táblázatnál) sor, oszlop}]
    bizonyossag: float | None = None
    azonosito: str | None = None
    alakzat_tipus: str = ""
    sav: str | None = None
    forras_id: str | None = None
    cel_id: str | None = None
    origo: tuple | None = None   # táblázatnál (Excel): a bal felső cella (sor, oszlop), 0-tól
    munkalap: str | None = None
    cella_sorok: dict | None = None  # táblázatnál (DOCX): {(sor, oszlop): a cella bekezdései külön sorban}, ahol több van
    # a Dokumentum tölti ki
    forras: "Elem | None" = field(default=None, repr=False)
    cel: "Elem | None" = field(default=None, repr=False)
    index: int = -1
    fejezet: "Elem | None" = field(default=None, repr=False)
    tabla_sorszam: int | None = None
    doc: object = field(default=None, repr=False)

    # ---------- milyen elem ----------
    @property
    def cimsor(self):
        return self.tipus == "cimsor"

    @property
    def cim(self):
        """Címsornál a cím a sorszámozás nélkül."""
        return cim_szoveg(self.szoveg) if self.cimsor else None

    @property
    def hely(self):
        """Ember által olvasható hely: '2. oldal, „3. Hatály” fejezet' · '1. táblázat' · 'élőláb'."""
        r = []
        if self.oldal is not None and self.doc is not None and self.doc.oldal_ismert:
            r.append(f"{self.oldal}. {self.doc.oldal_nev}")
        if self.terulet != "torzs":
            r.append(TERULET_NEV[self.terulet])
        elif self.tipus == "tablazat":
            r.append(f"{self.tabla_sorszam}. táblázat")
        elif self.tipus == "alakzat":
            r.append(f"„{self.szoveg[:50]}” alakzat" if self.szoveg else f"{self.alakzat_tipus or 'alakzat'} #{self.azonosito}")
        elif self.tipus == "kapcsolat":
            r.append(f"kapcsolat: {self.forras.szoveg[:30] if self.forras else '?'} -> {self.cel.szoveg[:30] if self.cel else '?'}")
        elif self.cimsor:
            r.append(f"„{self.szoveg}” cím")
        elif self.fejezet is not None:
            r.append(f"„{self.fejezet.szoveg}” fejezet")
        else:
            r.append("fejléc")
        return ", ".join(r)

    # ---------- navigáció ----------
    def _sor(self):
        return [e for e in self.doc._elemek if e.terulet == self.terulet]

    def utana(self):
        """Az elem utáni elemek (ugyanazon a területen), sorrendben."""
        return Kijeloles([e for e in self._sor() if e.index > self.index], self.doc)

    def elotte(self):
        """Az elem előtti elemek, sorrendben."""
        return Kijeloles([e for e in self._sor() if e.index < self.index], self.doc)

    def kovetkezo(self):
        """A következő elem, vagy None."""
        return next(iter(self.utana()), None)

    def tartalma(self):
        """Címsornál a fejezet tartalma: a következő azonos vagy magasabb szintű címsorig (az alfejezetekkel).
        Más elemnél önmaga."""
        if not self.cimsor:
            return Kijeloles([self], self.doc)
        out = []
        for e in self.utana():
            if e.cimsor and (e.szint or 0) <= (self.szint or 0):
                break
            out.append(e)
        return Kijeloles(out, self.doc, hely=f"„{self.szoveg}” fejezet", cim=self)

    # ---------- ábra: alakzatok és kapcsolatok ----------
    def kimeno(self):
        """Az alakzatból kiinduló kapcsolatok."""
        return Kijeloles([e for e in self.doc._elemek if e.tipus == "kapcsolat" and e.forras is self], self.doc)

    def bejovo(self):
        """Az alakzatba érkező kapcsolatok."""
        return Kijeloles([e for e in self.doc._elemek if e.tipus == "kapcsolat" and e.cel is self], self.doc)

    def kovetkezok(self):
        """A folyamatban utána következő alakzatok (a kimenő kapcsolatok végpontjai)."""
        return Kijeloles([k.cel for k in self.kimeno() if k.cel is not None], self.doc)

    def elozok(self):
        """A folyamatban előtte álló alakzatok."""
        return Kijeloles([k.forras for k in self.bejovo() if k.forras is not None], self.doc)

    # ---------- táblázat ----------
    def cella_hely(self, sor, oszlop=None):
        """A táblázat egy sorának / cellájának helye (0-tól számozva): Excelnél cellacímmel ('Mátrix munkalap, D7
        cella'), máshol a táblázat sorával ('1. táblázat, 3. sor')."""
        if self.origo is None:
            return f"{self.hely}, {sor + 1}. sor"
        from eszkoztar.olvaso_xlsx import oszlop_betu
        r, c = self.origo[0] + sor + 1, self.origo[1] + (oszlop or 0)
        return f"„{self.munkalap}” munkalap, " + (f"{oszlop_betu(c)}{r} cella" if oszlop is not None else f"{r}. sor")

    def matrix(self, fejlec_sorok=1, cimke_oszlopok=1, ures=False):
        """Kereszttábla (mátrix) bejárása: minden kitöltött belső cella egy kapcsolat a sora és az oszlopa között.
        fejlec_sorok   hány sor a fejléc (pl. 2: fölül az objektumtípus, alatta az entitás neve)
        cimke_oszlopok hány oszlop a sorcímke (pl. 2: objektumtípus + tevékenység)
        Visszatérés: [MatrixCella(sor=[sorcímkék], oszlop=[fejlécszintek fentről lefelé], ertek, hely)]."""
        out = []
        fej = self.sorok[:fejlec_sorok]
        for ri, r in enumerate(self.sorok[fejlec_sorok:], start=fejlec_sorok):
            cimke = [c.strip() for c in r[:cimke_oszlopok]]
            for ci in range(cimke_oszlopok, len(r)):
                ertek = r[ci].strip()
                if ertek or ures:
                    out.append(MatrixCella([x for x in cimke], [f[ci].strip() if ci < len(f) else "" for f in fej],
                                           ertek, self.cella_hely(ri, ci), self))
        return out

    @property
    def fejlec(self):
        """Táblázat első sora."""
        return self.sorok[0] if self.sorok else []

    def oszlop_index(self, *nevek):
        """Az oszlop sorszáma a fejléc alapján (kisbetű/ékezet nem számít; több változat is megadható)."""
        keres = _cimkek(nevek)
        return next((i for i, h in enumerate(self.fejlec) if norm(h) in keres), None)

    def oszlop(self, *nevek):
        """Egy oszlop értékei (a fejléc nélkül): [Talalat]."""
        i = self.oszlop_index(*nevek)
        if i is None:
            return []
        return [Talalat(r[i].strip(), self, self.cella_hely(n - 1, i)) for n, r in enumerate(self.sorok[1:], start=2)
                if i < len(r) and r[i].strip()]

    def sorok_szotar(self, oszlopok):
        """A táblázat sorai szótárként: oszlopok = {"kulcs": ["fejléc változat", ...], ...}.
        Csak ha minden oszlop megvan; a sor helye a "_hely" kulcson."""
        idx = {k: self.oszlop_index(*v) for k, v in oszlopok.items()}
        if any(i is None for i in idx.values()):
            return []
        return [{**{k: (r[i].strip() if i < len(r) else "") for k, i in idx.items()}, "_hely": self.cella_hely(n - 1)}
                for n, r in enumerate(self.sorok[1:], start=2)]

    def cella(self, sor, oszlop):
        """Kereszttábla: annak a sornak az értéke, amelynek első cellája 'sor', az 'oszlop' oszlopban."""
        i = self.oszlop_index(oszlop)
        for n, r in enumerate(self.sorok[1:], start=2):
            if r and norm(r[0]) in _cimkek([sor]) and i is not None and i < len(r):
                return Talalat(r[i].strip(), self, self.cella_hely(n - 1, i))
        return None

    def __str__(self):
        jel = {"cimsor": f"CÍM{self.szint}", "bekezdes": "bek", "tablazat": "TÁBLA", "alakzat": "ALAKZAT",
               "kapcsolat": "KAPCS"}[self.tipus]
        return f"[{jel}] {self.szoveg[:80]}"


# ==================================================================================================

@dataclass
class MatrixCella:
    """A mátrix egy kitöltött cellája: sor (a sor címkéi, pl. [objektumtípus, tevékenység]), oszlop (a fejléc
    szintjei, pl. [objektumtípus, entitás]), ertek (a cella, pl. 'végrehajtja' / 'X'), hely (cellacím)."""
    sor: list
    oszlop: list
    ertek: str
    hely: str
    elem: "Elem" = field(default=None, repr=False)


@dataclass
class Talalat:
    """Egy kinyert érték: ertek (szöveg), elem (ahonnan jön), hely (ez kerül a Jelolt.hely-be)."""
    ertek: str
    elem: Elem
    hely: str
    egyezes: object = field(default=None, repr=False)  # minta()-nál a regex match

    def __str__(self):
        return self.ertek


class Kijeloles:
    """Elemek láncolható kijelölése. Minden szűrő új Kijeloles-t ad; üres kijelölés hamis (if not ...)."""

    def __init__(self, elemek, doc, hely=None, cim=None):
        self._e, self.doc, self._hely, self.cim = list(elemek), doc, hely, cim

    # ---------- lista-viselkedés ----------
    def __iter__(self):
        return iter(self._e)

    def __len__(self):
        return len(self._e)

    def __bool__(self):
        return bool(self._e)

    def __getitem__(self, i):
        return self._e[i]

    def __repr__(self):
        return f"Kijeloles({len(self._e)} elem)" + "".join(f"\n  {e.hely}: {e}" for e in self._e[:20])

    def _uj(self, elemek):
        return Kijeloles(elemek, self.doc)

    @property
    def hely(self):
        """A kijelölés helye: fejezetnél a fejezet, egyébként az első elemé."""
        return self._hely or (self._e[0].hely if self._e else "")

    # ---------- szűrők: milyen elem ----------
    def cimsorok(self, szint=None, legfeljebb=None):
        """Címsorok; szint = pontosan ez a szint, legfeljebb = ennél nem mélyebb (0 = dokumentumcím)."""
        return self._uj(e for e in self._e if e.cimsor and (szint is None or e.szint == szint)
                        and (legfeljebb is None or (e.szint or 0) <= legfeljebb))

    def bekezdesek(self):
        return self._uj(e for e in self._e if e.tipus == "bekezdes")

    def tablazatok(self):
        return self._uj(e for e in self._e if e.tipus == "tablazat")

    def listaelemek(self, szint=None):
        """Felsorolás / számozott lista elemei."""
        return self._uj(e for e in self._e if e.lista is not None and (szint is None or e.lista == szint))

    def alakzatok(self, *tipusok):
        """Ábra alakzatai; tipusok = a sablon nevének része (angol vagy magyar), pl. alakzatok("process", "folyamat")."""
        keres = _cimkek(tipusok)
        return self._uj(e for e in self._e if e.tipus == "alakzat"
                        and (not keres or any(k in norm(e.alakzat_tipus) or k in norm(e.stilus) for k in keres)))

    def kapcsolatok(self):
        return self._uj(e for e in self._e if e.tipus == "kapcsolat")

    def savban(self, *savok):
        """Az alakzatok, amelyek a megadott sáv(ok)ban (swimlane) állnak."""
        keres = _cimkek(savok)
        return self._uj(e for e in self._e if e.sav and norm(e.sav) in keres)

    def folyamat_sorrend(self):
        """A kijelölt alakzatok a folyamat sorrendjében: a kezdő alakzatoktól (amelyekbe nem fut kapcsolat)
        a kapcsolatok mentén; elágazásnál a kapcsolatok sorrendjében, körnél az első bejárás számít.
        Ami nincs összekötve, a végére kerül, eredeti sorrendben."""
        alak = [e for e in self._e if e.tipus == "alakzat"]
        bent = set(map(id, alak))
        kezdok = [e for e in alak if not any(k.forras is not None and id(k.forras) in bent for k in e.bejovo())]
        out, latott, sor = [], set(), list(kezdok)
        while sor:
            e = sor.pop(0)
            if id(e) in latott:
                continue
            latott.add(id(e))
            out.append(e)
            sor += [k for k in e.kovetkezok() if id(k) in bent and id(k) not in latott]
        out += [e for e in alak if id(e) not in latott]
        return self._uj(out)

    def felkoverek(self):
        return self._uj(e for e in self._e if e.felkover)

    def stilus(self, *nevek):
        keres = _cimkek(nevek)
        return self._uj(e for e in self._e if norm(e.stilus) in keres)

    # ---------- szűrők: hol ----------
    def oldalon(self, *oldalak):
        return self._uj(e for e in self._e if e.oldal in oldalak)

    def teruleten(self, *teruletek):
        return self._uj(e for e in self._e if e.terulet in teruletek)

    def elso_n(self, n):
        return self._uj(self._e[:n])

    # ---------- szűrők: mi van benne (kisbetű / ékezet nem számít) ----------
    def tartalmaz(self, *szovegek):
        """Amelyik elem szövegében benne van valamelyik megadott szöveg."""
        keres = _cimkek(szovegek)
        return self._uj(e for e in self._e if any(k in norm(e.szoveg) for k in keres))

    def egyezik(self, *szovegek):
        """Amelyik elem szövege (címsornál a sorszámozás nélkül) pontosan valamelyik megadott szöveg."""
        keres = _cimkek(szovegek)
        return self._uj(e for e in self._e if norm(cim_szoveg(e.szoveg)) in keres)

    def illeszkedik(self, minta, flags=re.IGNORECASE):
        """Amelyik elem szövegére illeszkedik a reguláris kifejezés."""
        rx = re.compile(minta, flags)
        return self._uj(e for e in self._e if rx.search(e.szoveg))

    def szur(self, feltetel):
        """Tetszőleges feltétel: szur(lambda e: e.betumeret and e.betumeret > 14)."""
        return self._uj(e for e in self._e if feltetel(e))

    # ---------- egy elem ----------
    def elso(self):
        return self._e[0] if self._e else None

    def utolso(self):
        return self._e[-1] if self._e else None

    def n(self, i):
        """Az i-edik elem (1-től számozva), vagy None."""
        return self._e[i - 1] if 0 < i <= len(self._e) else None

    # ---------- kinyerés ----------
    def szoveg(self, elvalaszto="\n"):
        return elvalaszto.join(e.szoveg for e in self._e if e.szoveg)

    def sorok(self):
        """A kijelölés soronként, kinyerésre készen: bekezdésenként egy sor, táblázatnál soronként egy
        (a fejléc nélkül, a cellák ' | '-vel)."""
        out = []
        for e in self._e:
            if e.tipus == "tablazat":
                out += [" | ".join(c.strip() for c in r if c.strip()) for r in e.sorok[1:]]
            elif e.szoveg:
                out.append(e.szoveg)
        return [s for s in out if s]

    def cimkes_ertekek(self, *cimkek):
        """Minden 'Címke: érték' találat. Három elrendezést ismer fel:
          bekezdés   'Hatályba lépés: 2025.03.01.'
          két sor    'Hatályba lépés' (külön bekezdés), alatta az érték
          táblázat   a címke egy cellában, az érték a mellette (vagy alatta) lévő cellában"""
        keres = _cimkek(cimkek)
        out = []
        for e in self._e:
            if e.tipus == "tablazat":
                for ri, r in enumerate(e.sorok):
                    for ci, c in enumerate(r):
                        if norm(c) not in keres:
                            continue
                        if ci + 1 < len(r) and r[ci + 1].strip():
                            out.append(Talalat(r[ci + 1].strip(), e, e.cella_hely(ri, ci + 1)))
                        elif ri + 1 < len(e.sorok) and ci < len(e.sorok[ri + 1]) and e.sorok[ri + 1][ci].strip():
                            out.append(Talalat(e.sorok[ri + 1][ci].strip(), e, e.cella_hely(ri + 1, ci)))
            elif ":" in e.szoveg:
                cimke, ertek = e.szoveg.split(":", 1)
                if norm(cimke) in keres and ertek.strip():
                    out.append(Talalat(ertek.strip(), e, e.hely))
            elif norm(e.szoveg) in keres:
                k = e.kovetkezo()
                if k is not None and k.tipus == "bekezdes" and k.szoveg:
                    out.append(Talalat(k.szoveg.strip(), k, k.hely))
        return out

    def cimkes_ertek(self, *cimkek):
        """Az első 'Címke: érték' találat (lásd cimkes_ertekek), vagy None."""
        return next(iter(self.cimkes_ertekek(*cimkek)), None)

    def cimkes_blokkok(self, *cimkek, belso=(), legfeljebb=10):
        """'Címke' + az alatta lévő TÖBB sor (pl. Kontakt: név, e-mail, telefon), soronként: [Talalat], az érték a
        sorok '\n'-nel. Amit összegyűjt a címke után:
          - a címke sorában a ':' utáni rész (ha van)
          - a következő bekezdések UGYANABBAN a csoportban (PPTX: szövegdoboz, PDF: hasáb-blokk); ha a címke egyedül
            áll a csoportjában (külön dobozban), a következő csoport bekezdései
          - csoport nélkül (DOCX) a következő bekezdések
        Megáll: címsornál, táblázatnál, egy másik 'Címke: érték' sornál (kivéve a 'belso' címkéket, pl. 'E-mail:',
        'Tel:'), és 'legfeljebb' sor után. Táblázatban: a címke melletti / alatti cella (mint cimkes_ertekek)."""
        keres, belso = _cimkek(cimkek), set(_cimkek(belso))
        out = []
        for e in self._e:
            if e.tipus == "tablazat":
                out += [t for t in self._uj([e]).cimkes_ertekek(*cimkek)]
                continue
            cimke, _, ertek = e.szoveg.partition(":")
            if norm(cimke if ertek or e.szoveg.rstrip().endswith(":") else e.szoveg) not in keres:
                continue
            sorok = [ertek.strip()] if ertek.strip() else []
            csoport, elso = e.csoport, True
            for k in e.utana():
                if len(sorok) >= legfeljebb or k.tipus != "bekezdes" or k.terulet != e.terulet:
                    break
                if k.csoport != csoport:
                    if not (elso and not sorok and csoport is not None):
                        break
                    csoport = k.csoport  # a címke külön dobozban: az érték a következő doboz
                c = k.szoveg.split(":", 1)[0]
                if CIMKE.match(k.szoveg) and norm(c) not in belso:
                    break
                sorok.append(k.szoveg.strip())
                elso = False
            if sorok:
                out.append(Talalat("\n".join(sorok), e, e.hely))
        return out

    def minta(self, minta, csoport=None, flags=re.IGNORECASE):
        """Reguláris kifejezés minden találata: [Talalat]. Az érték a 'csoport' (alapból az első csoport,
        ha van, különben a teljes egyezés). Táblázatban soronként keres."""
        rx = re.compile(minta, flags)
        out = []
        for e in self._e:
            darabok = ([(e.cella_hely(n - 1), " | ".join(r)) for n, r in enumerate(e.sorok, start=1)]
                       if e.tipus == "tablazat" else [(e.hely, e.szoveg)])
            for hely, sz in darabok:
                for m in rx.finditer(sz):
                    cs = csoport if csoport is not None else (1 if m.groups() else 0)
                    out.append(Talalat((m.group(cs) or "").strip(), e, hely, m))
        return out

    def datumok(self):
        """Minden dátum a kijelölésben, egységes 'ÉÉÉÉ.HH.NN.' alakban: [Talalat]."""
        out = []
        for t in self.minta(_DATUM_SZAM.pattern + "|" + _DATUM_HONAP.pattern, csoport=0):
            d = datum_normal(t.ertek)
            if d:
                out.append(Talalat(d, t.elem, t.hely, t.egyezes))
        return out

    def datum(self):
        """Az első dátum (lásd datumok), vagy None."""
        return next(iter(self.datumok()), None)
