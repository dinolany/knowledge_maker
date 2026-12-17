"""SZABÁLYZAT MELLÉKLETEI — az SZ, UT és IE dokumentumok „Mellékletek” fejezetében, jellemzően táblázatban felsorolt mellékletek, a FÁJLJUKKAL összekötve.

Gyűjtő típus: egy melléklet = egy tudáselem. A kinyerő kiolvassa a felsorolást, majd a feloldáskor (kiegeszit()) a forrás
összes fájlja között megkeresi, melyik dokumentum az. Csak akkor köti össze, ha EGYÉRTELMŰ; különben „a fájlja nem található”.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy (szabályzat), forma
  2. FORRÁSOK         FORRASOK      SZ, UT, IE
  3. KINYERÉS         mellekletek(): a fejezet megkeresése, soronként / táblázatsoronként egy melléklet
  4. ÖSSZEHASONLÍTÁS  EGY_DOKUMENTUM: a legfrissebb változat felsorolása számít; elem_kulcs()
  +  FÁJL KERESÉSE    kiegeszit() -> fajl_keres(): link · kód · sorszám és név · részleges fájlnév · belül
  5. HIBALISTA        HIBAK: csak a nem_parositott
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
import re
from pathlib import PurePosixPath
from urllib.parse import parse_qsl, unquote, urlsplit

from common import norm
from eszkoztar.elem import cim_szoveg
from eszkoztar.objektumlista import KOD, fajl_szabalyzata, kod_kulcs, szabalyzat_kodok
from kinyerok import _horgonyok as hg
from kinyerok._sablon import Jelolt, Kinyero
from kinyerok._targyak import SZABALYZAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Szabályzat mellékletei",
    "birtokos": "mellékletei",
    "leiras": "A szabályzat „Mellékletek” fejezetében felsorolt mellékletek, mindegyik a fájljával, ha egyértelműen megtalálható.",
    "targy": SZABALYZAT,
    "forma": "{sorszam, megnevezes, url, fajl: a melléklet dokumentuma | None, szabalyzat: ha a melléklet egy másik szabályzat, "
             "annak a kulcsa | None, hogyan: miből tudjuk, dokumentumok, elofordulasok} (egy melléklet = egy tudáselem)",
}

# ==================================================================================================
# 2. FORRÁSOK
# ==================================================================================================
FORRASOK = [
    {"forras": "sz", "szorzo": 1.0},
    {"forras": "ut", "szorzo": 1.0},
    {"forras": "ie", "szorzo": 1.0},
]

# --- a kinyeréshez használt nevek ---
# a fejezet címe (sorszám nélkül): „Mellékletek”, „Mellékletek jegyzéke”, „A szabályzat mellékletei”, „Függelékek”
FEJEZET = re.compile(r"^(?:az? )?(?:szabalyzat |szabalyzathoz )?(?:kapcsolodo |csatolt )?(?:mellekletek|melleklet|mellekletei|"
                     r"fuggelekek|fuggelek|fuggelekei)(?: (?:es )?(?:mellekletek|fuggelekek))?(?: (?:jegyzeke|listaja|felsorolasa))?$")
# „1. számú melléklet”, „1-es számú melléklet”, „1.sz. melléklet”, „I. melléklet”, „Melléklet 1”, „2. függelék”; fájlnévben
# ékezet nélkül és rövidítve is: „1_szamu_melleklet”, „1. mell.”
_M = r"(mell[eé]klet\w*|mell(?!\w)|f[uü]ggel[eé]k\w*)"
SORSZAM = re.compile(r"(?<!\w)(?:(\d{1,3}|[IVX]{1,5})\s*[.\-/)]*\s*(?:(?:[aeoö]s|ás)\s+)?(?:sz(?:[aá]m[uú]|\.|\b)\.?\s*)?" + _M
                     + r"|" + _M + r"[\s_.\-]*(\d{1,3}))(?!\w)", re.I)
SZAMOZOTT = re.compile(r"^\s*(\d{1,3})\s*[.)]\s+(?=\S)")
NINCS = re.compile(r"\b(nincs|nincsen|nincsenek|nem tartozik|nem kapcsolodik|nem rendelkezik)\b")
FEJLEC_SZAVAK = {"sorszam", "ssz", "megnevezes", "megnevezese", "cim", "cime", "nev", "neve", "melleklet", "mellekletek",
                 "melleklet neve", "melleklet szama", "melleklet cime", "melleklet megnevezese", "melleklet sorszama", "azonosito",
                 "kod", "targy", "szam", "link", "elerhetoseg", "hivatkozas", "megjegyzes", "fajl", "fajlnev", "fajl neve",
                 "file", "file nev", "file neve", "dokumentum", "dokumentum neve", "dokumentum kodja", "dokumentum azonosito",
                 "melleklet kodja", "melleklet azonosito", "tipus", "formatum", "verzio", "leiras"}
FEJLEC_SZO = re.compile(r"\b(megnevez\w*|neve?|cime?|kod\w*|sorszam\w*|azonosito\w*)\b")  # ismeretlen oszlopok mellett is fejléc
CELLA_MAX = 120  # ennél hosszabb cella leírás, nem fájlnév vagy kód
MONDAT_SZO = 18  # ennél több szóból álló sor sorszám és link nélkül nem melléklet, hanem magyarázat

# --- a fájl kereséséhez ---
TOLTELEK = {"a", "az", "es", "sz", "szamu", "melleklet", "mellekletek", "melleklete", "fuggelek", "fuggeleke", "csatolmany", "v",
            "ver", "verzio", "final", "vegleges", "alairt"}
FORMATUM_SORREND = [".docx", ".xlsx", ".xlsm", ".pptx", ".vsdx", ".doc", ".xls", ".ppt", ".html", ".htm", ".pdf"]  # több formátumnál az első


class Birmelleklet(Kinyero):
    tipus = "birmelleklet"
    GYUJTO = True
    EGY_DOKUMENTUM = True
    ELOFORDULAS_MEZOK = ("megnevezes", "link")

    # ==============================================================================================
    # 3. KINYERÉS
    # ==============================================================================================
    def mellekletek(self, doc):
        """A „Mellékletek” fejezet sorai; ha nincs ilyen fejezet (vagy üres), az „1. számú melléklet: …” alakú címsorok."""
        elemek = list(doc.elemek())
        tetelek, vege = [], 0
        for i, e in enumerate(elemek):  # az első nem üres ilyen fejezet (a tartalomjegyzék sora üres)
            if (e.tipus == "bekezdes" or e.cimsor) and FEJEZET.match(norm(cim_szoveg(e.szoveg))):
                tetelek, v = _fejezet(e, elemek, i)
                if tetelek:
                    vege = v
                    break
        cimek = [(x, e) for e in elemek[vege:] if (e.cimsor or e.felkover) and e.tipus != "tablazat"
                 and (x := _tetel(e.szoveg)) and _sorszam(e.szoveg)]
        if not tetelek:
            tetelek = [(x, e.hely) for x, e in cimek]
        belul = {_szamkulcs(x) for x, _ in cimek}  # a melléklet szövege magában a szabályzatban van
        out, latott = [], set()
        for x, hely in tetelek:
            x = {**x, "link": bool(x.get("url")), "url": x.get("url"), "belul": bool(x["sorszam"]) and _szamkulcs(x) in belul}
            if self.elem_kulcs(x) not in latott:
                latott.add(self.elem_kulcs(x))
                out.append(Jelolt(targy={}, ertek_szoveg=_nev(x), hely=hely, ertek=[x]))
        return out

    sz = ut = ie = mellekletek

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS — ugyanaz a melléklet: ugyanaz a sorszám és megnevezés
    # ==============================================================================================
    def elem_kulcs(self, x):
        return norm(_nev(x))

    def elem_szoveg(self, x):
        hova = (f"fájl: {x['fajl']}" if x.get("fajl") else f"lásd: {x['szabalyzat']}" if x.get("szabalyzat")
                else "a fájlja nem található")
        return f"{_nev(x)} → {hova}"

    # ==============================================================================================
    # A MELLÉKLET FÁJLJA
    # ==============================================================================================
    def kiegeszit(self, x, kornyezet):
        fajl, szab, hogyan = fajl_keres(x, kornyezet["horgony"], kornyezet)
        return {**x, "fajl": fajl, "szabalyzat": szab, "hogyan": hogyan}


def _nev(x):
    szam = f"{x['sorszam']}. {'függelék' if x.get('fuggelek') else 'melléklet'}" if x.get("sorszam") else ""
    return ": ".join(r for r in (szam, x.get("megnevezes")) if r)


def _szamkulcs(x):
    return x["sorszam"], x["fuggelek"]


ROMAI = {r: n for n, r in enumerate("I II III IV V VI VII VIII IX X XI XII XIII XIV XV".split(), 1)}


def _sorszam(szoveg):
    """(sorszám szövegként, függelék-e, a találat) vagy None."""
    m = SORSZAM.search(szoveg or "")
    if not m:
        return None
    sz = m.group(1) or m.group(4)
    n = int(sz) if sz.isdigit() else ROMAI.get(sz.upper())
    return (str(n), norm(m.group(2) or m.group(3)).startswith("f"), m) if n else None


def _tetel(szoveg):
    """Egy sor -> {sorszam, megnevezes, fuggelek}: '1. számú melléklet – Igénylő űrlap' -> ('1', 'Igénylő űrlap')."""
    s, szam, fugg, kod = szoveg.strip(), None, False, None
    cellak = [s] if len(s) <= CELLA_MAX else []
    t = _sorszam(s)
    if t:
        szam, fugg = t[0], t[1]
        elotte, utana = s[:t[2].start()], s[t[2].end():]
        if m := KOD.match(elotte.strip()):  # „SZ-012 1. melléklet”: a kód csak akkor a név, ha nincs más
            kod, elotte = m.group(0), elotte.strip()[m.end():]
        s = f"{elotte} {utana}"
    elif m := SZAMOZOTT.match(s):
        szam, s = str(int(m.group(1))), s[m.end():]
    s = re.sub(r"\(\s*\)", " ", s)
    return {"sorszam": szam, "megnevezes": re.sub(r"\s+", " ", s).strip(" :–—-.,;/_•·") or kod, "fuggelek": fugg,
            "cellak": cellak}


def _link(linkek):
    return next((l["cim"] for l in linkek or [] if not hg.mailto(l["cim"]) and not l["cim"].startswith("#")), None)


def _fejezet(cim, elemek, i):
    """A fejezet mellékletei: ([(tétel, hely)], hányadik elemnél ér véget)."""
    out = []
    for j, e in enumerate(elemek[i + 1:], i + 1):
        sorszam = _sorszam(e.szoveg) if e.tipus != "tablazat" else None
        if cim.cimsor and e.cimsor and (e.szint or 0) <= (cim.szint or 0) and not sorszam:
            return out, j  # a következő fejezet; az „1. számú melléklet” című fejezet még a felsorolás
        if not cim.cimsor and not sorszam and (e.cimsor or (e.tipus == "bekezdes" and e.felkover)):
            return out, j
        if e.tipus == "tablazat":
            out += _tabla(e)
        elif e.tipus == "bekezdes" or e.cimsor:
            if sorszam and any(_szamkulcs(x) == sorszam[:2] for x, _ in out):
                return out, j  # már felsoroltuk: itt a melléklet szövege kezdődik
            if out and out[-1][0].get("cimsor") and not sorszam:
                continue  # az „1. számú melléklet” című fejezet szövege
            url, x = _link(e.linkek), _tetel(e.szoveg)
            if not url and NINCS.search(norm(e.szoveg)):
                continue
            if not (x["sorszam"] or url or e.lista is not None) and (
                    e.szoveg.rstrip().endswith((":", ".")) or len(e.szoveg.split()) > MONDAT_SZO):
                continue  # bevezető vagy magyarázó mondat
            if x["megnevezes"] or x["sorszam"]:
                out.append(({**x, "url": url, **({"cimsor": True} if e.cimsor else {})}, e.hely))
    return out, len(elemek)


def _tabla(e):
    """Táblázat: soronként egy melléklet; a sorszám és a megnevezés külön cellában is lehet."""
    out, nevoszlop = [], None
    for ri, sor in enumerate(e.sorok):
        cellak = [c.strip() for c in sor]
        teli = [c for c in cellak if c]
        if ri == 0 and (all(norm(c) in FEJLEC_SZAVAK or not norm(c) for c in teli)
                        or len(teli) > 1 and len(e.sorok) > 1 and not re.search(r"\d", "".join(teli))
                        and any(norm(c) in FEJLEC_SZAVAK and FEJLEC_SZO.search(norm(c)) for c in teli)):
            nevoszlop = next((i for i, c in enumerate(cellak) if re.search(r"megnevez|\bcim|\bnev|neve|targy", norm(c))), None)
            continue
        szam, fugg, nevek = None, False, []
        for ci, c in enumerate(cellak):
            if not c:
                continue
            if szam is None and re.fullmatch(r"\d{1,3}\.?", c):
                szam = str(int(c.rstrip(".")))
                continue
            x = _tetel(c)
            if x["sorszam"] and szam is None:
                szam, fugg = x["sorszam"], x["fuggelek"]
            if x["megnevezes"] and not hg.URL.match(c):
                nevek.append((ci, x["megnevezes"]))
        # a név: a megnevezés oszlopa; ha nincs ilyen, az első, ami nem puszta kód vagy fájlnév
        nev = next((n for ci, n in nevek if ci == nevoszlop), None) or next(
            (n for _, n in nevek if not _kodszeru(n)), nevek[0][1] if nevek else None)
        url = _link([l for l in e.linkek or [] if l.get("sor") == ri]) or next(
            (m.group(0) for c in teli if (m := hg.URL.search(c))), None)
        if (nev or szam) and not NINCS.search(norm(nev)):
            out.append(({"sorszam": szam, "megnevezes": nev, "fuggelek": fugg, "url": url,
                         "cellak": [c for c in teli if len(c) <= CELLA_MAX and not re.fullmatch(r"\d{1,3}\.?", c)]}, e.cella_hely(ri)))
    return out


# ---------- a fájl keresése: csak egyértelmű találat ----------
def _kodszeru(szoveg):
    """'SZ-012-M01', 'FO_123', 'urlap_v2.xlsx': egyetlen, számot tartalmazó szó."""
    return " " not in szoveg.strip() and bool(re.search(r"\d", szoveg))


KOD_UTAN = re.compile(r"[-_./][A-Za-z]{1,4}[-_.]?\d")  # a szabályzat kódja után a melléklet jele: „SZ-012-M01”


def _fajl_sorszam(nev):
    """(sorszám, függelék-e) egy fájlnévből vagy cellából, vagy None: 'UT-034_1_szamu_melleklet' -> ('1', False)."""
    s = _sorszam(nev.replace("_", " "))
    return s[:2] if s else None


def _darabok(szoveg):
    """A szöveg betű- és számdarabjai: 'FO-0123_Űrlap.xlsx' -> ['fo', '123', 'urlap']; így a 'FO 123' is ráillik."""
    s = re.sub(r"\.(docx?|xls[xm]?|pptx?|vsdx?|pdf|html?)$", "", (szoveg or "").strip(), flags=re.I)
    return [str(int(x)) if x.isdigit() else x for x in re.findall(r"[a-z]+|\d+", norm(s))]


def _resze(reszlet, fajlok, sajat):
    """Azok a fájlok, amelyeknek a nevében egyben szerepel a részlet (részleges fájlnév vagy kód). Ha a részlet csak töltelék
    és szám („1. melléklet”), semmi; a szabályzat mappáján kívül szigorúbb: legalább két szó, vagy hosszabb kód."""
    d = _darabok(reszlet)
    szavak = [x for x in d if not x.isdigit() and x not in TOLTELEK]
    szamok = re.findall(r"\d+", reszlet)
    if sajat and not (any(len(x) > 2 for x in szavak) or szavak and szamok):
        return []
    kod = not _fajl_sorszam(reszlet) and sum(len(x) for x in d if not x.isdigit()) >= 2 and any(len(x) >= 2 for x in szamok)
    if not sajat and not (len([x for x in szavak if len(x) > 2]) >= 2 or kod and len(reszlet.split()) <= 2):
        return []
    k = " " + " ".join(d) + " "
    return [f for f in fajlok if k in " " + " ".join(_darabok(PurePosixPath(f).name)) + " "]


def _szavak(szoveg):
    """A név tartalmi szavai: sorszám, kód, dátum és töltelékszavak nélkül."""
    s = SORSZAM.sub(" ", KOD.sub(" ", (szoveg or "").replace("_", " ")))
    return [w for w in norm(s).split() if w not in TOLTELEK and not re.fullmatch(r"v?\d+", w)]


def _egy(fajlok):
    """Az egyetlen fájl; ugyanaz a név több formátumban (Word és PDF) egynek számít, a szerkeszthető az első. Több különböző: None."""
    if len({str(PurePosixPath(f).with_suffix("")).lower() for f in fajlok}) != 1:
        return None

    def rang(f):
        s = PurePosixPath(f).suffix.lower()
        return FORMATUM_SORREND.index(s) if s in FORMATUM_SORREND else len(FORMATUM_SORREND)
    return min(fajlok, key=rang)


def _link_fajlja(url, fajlok):
    """A link célja a forrás fájljai között: azonos fájlnév; ha több ilyen van, az, amelyiknek a mappája is jobban egyezik."""
    u = urlsplit(url.replace("\\", "/"))
    for ut in [v for k, v in parse_qsl(u.query) if k.lower() in ("id", "file", "sourcedoc")] + [unquote(u.path)]:
        if not PurePosixPath(ut).suffix:
            continue
        reszek = [norm(r) for r in PurePosixPath(ut).parts][::-1]
        jo = {}
        for f in fajlok:
            fr = [norm(r) for r in PurePosixPath(f).parts][::-1]
            n = next((i for i, (a, b) in enumerate(zip(reszek, fr)) if a != b), min(len(reszek), len(fr)))
            if n:
                jo.setdefault(n, []).append(f)
        if jo and len(jo[max(jo)]) == 1:
            return jo[max(jo)][0]
    return None


def fajl_keres(x, szabalyzat, kornyezet):
    """(fájl | None, a hivatkozott másik szabályzat kulcsa | None, miből tudjuk | None). Sorrendben:
      1. link            a felsorolásban link van, és ilyen fájl van a forrásban
      2. kód             a sorban egy másik szabályzat kódja áll (pl. „UT-034 …”): az a szabályzat és a dokumentuma; sorszámmal
                         („SZ-012 1. számú melléklet”) annak a szabályzatnak a melléklete
      3. sorszám         a szabályzat mappájában: a sorszám és a név; vagy csak a sorszám, ha a fájl neve nem mond ellent
      4. név             a szabályzat mappájában, majd az egész forrásban (ott csak a teljes név)
      5. részleges név   a sor valamelyik cellája (részleges fájlnév vagy kód) egyben szerepel a fájl nevében
      6. belül           a melléklet szövege magában a szabályzat dokumentumában van
    Ha egy lépésnél több különböző fájl is illik, az a lépés nem dönt."""
    lista, dok, mappa = kornyezet["szabalyzatok"], kornyezet["dokumentum"], szabalyzat["mappa"] + "/"
    tobbi = [f for f in kornyezet["fajlok"] if f != dok]
    if x.get("url") and (f := _link_fajlja(x["url"], tobbi)):
        return f, None, "link"
    sajat_kod, cellak = kod_kulcs(szabalyzat["azonosito"] or ""), [c for c in [*(x.get("cellak") or []), x.get("megnevezes")] if c]
    kodok = [(kod_kulcs(m.group(0)), _fajl_sorszam(c), KOD_UTAN.match(c, m.end()) and re.match(r"\S+", c[m.start():]).group(0))
             for c in cellak for m in KOD.finditer(c)]
    for kod, szam, teljes in dict.fromkeys(kodok):
        if kod == sajat_kod:
            continue
        if teljes:  # „SZ-012-M01”: nem maga az SZ-012, hanem a mellékletének a kódja
            if f := _egy(_resze(teljes, tobbi, False)):
                return f, None, "részleges fájlnév vagy kód"
            continue
        masik = next((o for o in lista if o["azonosito"] and kod_kulcs(o["azonosito"]) == kod), None)
        if szam:  # „SZ-012 1. számú melléklet”: nem maga az SZ-012, hanem a melléklete
            jo = [f for f in tobbi if _fajl_sorszam(PurePosixPath(f).stem) == szam
                  and (kod in szabalyzat_kodok(PurePosixPath(f).stem) or masik and fajl_szabalyzata(f, lista) is masik)]
            if f := _egy(jo):
                return f, None, "kód és sorszám"
            continue
        jo = [f for f in tobbi if szabalyzat_kodok(PurePosixPath(f).stem)[:1] == [kod] and not _fajl_sorszam(PurePosixPath(f).stem)]
        f = _egy([f for f in jo if masik and f.startswith(masik["mappa"] + "/")] or jo)
        if f or masik:
            return f, masik["kulcs"] if masik else None, "kód"
    # a szabályzat mappája; a saját dokumentuma (más formátumban, régi változatban) nem melléklet
    sajat, dok_szavak = [], _szavak(PurePosixPath(dok).stem)
    ove = [f for f in tobbi if fajl_szabalyzata(f, lista) is szabalyzat]
    # a kódja szerint az övé, de máshol van (pl. az UT melléklete az SZ mappájában): csak ha a sajátjában egy sincs
    for f in [f for f in ove if f.startswith(mappa)] or ove:
        nev = PurePosixPath(f).stem.replace("_", " ")
        szam = _fajl_sorszam(nev)
        if not szam and "mellekl" in norm(f[len(mappa):].rpartition("/")[0]) and (m := re.match(r"0*(\d{1,3})(?=[\s.)-])", nev)):
            szam = (m.group(1), False)  # „Mellékletek/1_Űrlap.xlsx”
        if szam or _szavak(nev) != dok_szavak:
            sajat.append((f, szam, _szavak(nev)))
    szavak, cim = _szavak(x.get("megnevezes")), set(_szavak(szabalyzat["nev"])) | set(dok_szavak)
    if x.get("sorszam"):
        jo = [(f, w) for f, sz, w in sajat if sz == (x["sorszam"], bool(x.get("fuggelek")))]
        nev_szerint = [f for f, w in jo if set(szavak) & (set(w) - cim)]
        if f := _egy(nev_szerint):
            return f, None, "sorszám és név"
        # „SZ-012 Beszerzés 1. melléklet”: a szabályzat neve a fájl nevében nem mond ellent a melléklet nevének
        if not nev_szerint and (f := _egy([f for f, w in jo if not szavak or not set(w) - cim])):
            return f, None, "sorszám"
    # minden fájl neve a szabályzat nevével kezdődik („SZ-055 Iratkezelés 1. számú melléklet”): az semmit nem azonosít, csak a többi szó
    def egyedi(szavak):
        return [w for w in szavak if w not in cim]
    nev_jo = [(f, egyedi(w)) for f, sz, w in sajat if not (sz and x.get("sorszam") and sz[0] != x["sorszam"])]
    teljes, szavak = szavak, egyedi(szavak)
    if szavak:
        if f := _egy([f for f, w in nev_jo if w == szavak]):
            return f, None, "név"
        if f := _egy([f for f, w in nev_jo if len(set(w) & set(szavak)) >= 2 and (set(w) <= set(szavak) or set(szavak) <= set(w))]):
            return f, None, "név (részben)"
    for c in cellak:
        if egyedi(_szavak(c)) and (f := _egy(_resze(c, [f for f, _ in nev_jo], True))):
            return f, None, "részleges fájlnév vagy kód"
    if szavak:
        if len(teljes) >= 2 and (f := _egy([f for f in tobbi if not f.startswith(mappa) and _szavak(PurePosixPath(f).stem) == teljes])):
            return f, None, "név, másik mappában"
    for c in cellak:
        if f := _egy([f for f in _resze(c, tobbi, False) if fajl_szabalyzata(f, lista) is not szabalyzat]):
            return f, None, "részleges fájlnév vagy kód, másik mappában"
    if x.get("belul"):
        return dok, None, "a szabályzaton belül"
    return None, None, None


# ==================================================================================================
# 5. HIBALISTA — nem minden szabályzatnak van melléklete, és a hiányzó fájl a tudáselemben látszik: ezek nem hibák
# ==================================================================================================
HIBAK = {
    "hianyzik": None,
    "elter": None,
    "kis_elteres": None,
    "tobb_jelolt": None,
    "nem_parositott": {
        "leiras": "A dokumentumban vannak mellékletek, de nem tudni, melyik szabályzaté: a nevében lévő kódhoz nincs mappa.",
        "szoveg": "A(z) {fajl} dokumentumban vannak mellékletek, de a nevében lévő kódhoz (SZ / UT / IE) nincs mappa a BIR-ben.",
    },
}
