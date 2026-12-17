"""SZABÁLYZAT MELLÉKLETEI — az SZ, UT és IE dokumentumok „Mellékletek” fejezetében, jellemzően táblázatban felsorolt mellékletek, a FÁJLJUKKAL összekötve.

Gyűjtő típus: egy melléklet = egy tudáselem. A kinyerő kiolvassa a felsorolást, majd a feloldáskor (kiegeszit()) a forrás
összes fájlja között megkeresi, melyik dokumentum az. CSAK három szabály van, a melléklet fajtája szerint (fajl_keres()): a sorszáma,
a másik szabályzat kódja, a belső űrlap kódja. Más alapján (név, link, részleges fájlnév) szándékosan nem keres semmit.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy (szabályzat), forma
  2. FORRÁSOK         FORRASOK      SZ, UT, IE
  3. KINYERÉS         mellekletek(): a fejezet megkeresése, soronként / táblázatsoronként egy melléklet
  4. ÖSSZEHASONLÍTÁS  EGY_DOKUMENTUM: a legfrissebb változat felsorolása számít; elem_kulcs()
  +  FÁJL KERESÉSE    kiegeszit() -> fajl_keres(): sorszám · SZ / UT / IE kód · _EB kód
  5. HIBALISTA        HIBAK: csak a nem_parositott
  6. KÁRTYA           a másik SZ / UT / IE egy kártya, bárhonnan hivatkoznak rá: kinyerok/_szabalyzatkartya.py
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
import re
import unicodedata
from pathlib import PurePosixPath

from common import norm
from eszkoztar.elem import cim_szoveg
from eszkoztar.objektumlista import KOD, fajl_objektuma, fajl_szabalyzata, kod_kulcs, szabalyzat_kodok
from kinyerok import _horgonyok as hg
from kinyerok._sablon import Jelolt, Kinyero
from kinyerok._szabalyzatkartya import Szabalyzatkartya, azonos, sajat_kod
from kinyerok._targyak import SZABALYZAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Szabályzat mellékletei",
    "birtokos": "mellékletei",
    "leiras": "A szabályzat „Mellékletek” fejezetében felsorolt mellékletek, mindegyik a fájljával, ha egyértelműen megtalálható.",
    "targy": SZABALYZAT,
    "forma": "{fajta: melléklet | szabályzat | belső űrlap | egyéb, hivatkozott: a másik SZ / UT / IE kódja | None, "
             "azonosito, megnevezes, onallo: „önálló” | „nem önálló” | None, sorszam, url, fajl: a melléklet dokumentuma | None, szabalyzat: ha a melléklet egy másik szabályzat, "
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
_M = r"(mell[eé]klet\w*|mell(?!\w)|f[uü]ggel[eé]k\w*|csatolm[aá]ny\w*)"
SORSZAM = re.compile(r"(?<!\w)(?:(\d{1,3}|[IVX]{1,5})\s*[.\-/)]*\s*(?:(?:[aeoö]s|ás)\s+)?(?:sz(?:[aá]m[uú]|\.|\b)\.?\s*)?(?:(?:szab[aá]lyzat|utas[ií]t[aá]s)[\s\-]*)?" + _M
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

# --- a melléklet fajtája (az azonosítója alapján) ---
MELLEKLET = "melléklet"      # „1. számú melléklet”: a szabályzat mappájában lévő, ilyen sorszámú dokumentum
SZABALYZATRA = "szabályzat"  # „SZ-012”, „UT-034”, „IE-7”: egy másik szabályzat; a kódja alapján ahhoz az objektumhoz kötjük
URLAP = "belső űrlap"        # „1234_EB”: jellemzően nincs az állományban, ezért a hiánya nem feltűnő
EGYEB = "egyéb"              # bármi más: nem keresünk hozzá semmit
URLAP_KOD = re.compile(r"(?<![^\W_])[^\W_][\w.\-]*_eb(?![^\W_])", re.I)

# --- a fájl kereséséhez ---
TOLTELEK = {"a", "az", "es", "sz", "szamu", "melleklet", "mellekletek", "melleklete", "fuggelek", "fuggeleke", "csatolmany", "v",
            "ver", "verzio", "final", "vegleges", "alairt"}
FORMATUM_SORREND = [".docx", ".xlsx", ".xlsm", ".pptx", ".vsdx", ".doc", ".xls", ".ppt", ".html", ".htm", ".pdf"]  # több formátumnál az első


class Birmelleklet(Szabalyzatkartya, Kinyero):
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
        fejezetek = [(i, e) for i, e in enumerate(elemek) if (e.tipus == "bekezdes" or e.cimsor) and FEJEZET.match(norm(cim_szoveg(e.szoveg)))]
        for i, e in fejezetek:  # a szabványos táblázat (Azonosító | Megnevezés | Melléklet önálló / nem önálló): csak a sorai számítanak
            if tetelek := _szabvanyos(e, elemek, i):
                return self._jeloltek(tetelek, set())
        tetelek, vege = [], 0
        for i, e in fejezetek:  # ha nincs ilyen: az első nem üres ilyen fejezet (a tartalomjegyzék sora üres)
            tetelek, v = _fejezet(e, elemek, i)
            if tetelek:
                vege = v
                break
        cimek = [(x, e) for e in elemek[vege:] if (e.cimsor or e.felkover) and e.tipus != "tablazat"
                 and (x := _tetel(e.szoveg)) and _sorszam(e.szoveg)]
        if not tetelek:
            tetelek = [(x, e.hely) for x, e in cimek]
        return self._jeloltek(tetelek, {_szamkulcs(x) for x, _ in cimek})

    def _jeloltek(self, tetelek, belul):  # belul: amelyiknek a szövege magában a szabályzatban van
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
                else "nincs az állományban" if x.get("fajta") in (SZABALYZATRA, URLAP)
                else "nem keresünk hozzá fájlt" if x.get("fajta") == EGYEB else "a fájlja nem található")
        jel = ", ".join(j for j in (x.get("fajta"), x.get("onallo")) if j)
        return f"{_nev(x)}{' (' + jel + ')' if jel else ''} → {hova}"

    # ==============================================================================================
    # A MELLÉKLET FÁJLJA
    # ==============================================================================================
    def kiegeszit(self, x, kornyezet):
        fajta, hivatkozott = _fajta(x, kornyezet["horgony"], kornyezet["szabalyzatok"])
        x = {**x, "fajta": fajta, "hivatkozott": hivatkozott}
        fajl, szab, hogyan = fajl_keres(x, kornyezet["horgony"], kornyezet)
        miert = _miert_nincs(x, kornyezet["horgony"], kornyezet) if fajta == MELLEKLET and not fajl else None
        return {**x, "fajl": fajl, "szabalyzat": szab, "hogyan": hogyan, "miert_nincs": miert}


def _nev(x):
    if x.get("azonosito") and not x["azonosito"].rstrip(".").isdigit():
        return ": ".join(dict.fromkeys(r for r in (x["azonosito"], x.get("megnevezes")) if r))
    szam = f"{x['sorszam']}. {'függelék' if x.get('fuggelek') else 'melléklet'}" if x.get("sorszam") else ""
    return ": ".join(r for r in (szam, x.get("megnevezes")) if r)


def _szamkulcs(x):
    return x["sorszam"], x["fuggelek"]


ROMAI = {r: n for n, r in enumerate("I II III IV V VI VII VIII IX X XI XII XIII XIV XV".split(), 1)}


def _sorszam(szoveg):
    """(sorszám szövegként, függelék-e, a találat) vagy None."""
    m = SORSZAM.search(unicodedata.normalize("NFC", szoveg or ""))  # a Mac-ről feltöltött fájlnévben az ékezet külön jel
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
    out, tablabol = [], False
    for j, e in enumerate(elemek[i + 1:], i + 1):
        sorszam = _sorszam(e.szoveg) if e.tipus != "tablazat" else None
        if cim.cimsor and e.cimsor and (e.szint or 0) <= (cim.szint or 0) and not sorszam:
            return out, j  # a következő fejezet; az „1. számú melléklet” című fejezet még a felsorolás
        if not cim.cimsor and not sorszam and (e.cimsor or (e.tipus == "bekezdes" and e.felkover)):
            return out, j
        if e.tipus == "tablazat":
            out += (sorok := _tabla(e))
            tablabol = tablabol or bool(sorok)
        elif e.tipus == "bekezdes" or e.cimsor:
            if sorszam and any(_szamkulcs(x) == sorszam[:2] for x, _ in out):
                return out, j  # már felsoroltuk: itt a melléklet szövege kezdődik
            if out and out[-1][0].get("cimsor") and not sorszam:
                continue  # az „1. számú melléklet” című fejezet szövege
            url, x = _link(e.linkek), _tetel(e.szoveg)
            if not url and NINCS.search(norm(e.szoveg)):
                continue
            if not (x["sorszam"] or url or e.lista is not None) and (
                    tablabol or e.szoveg.rstrip().endswith((":", ".")) or len(e.szoveg.split()) > MONDAT_SZO):
                continue  # bevezető vagy magyarázó mondat; táblázat után bármilyen sima szöveg (pl. lábléc)
            if x["megnevezes"] or x["sorszam"]:
                out.append(({**x, "url": url, **({"cimsor": True} if e.cimsor else {})}, e.hely))
    return out, len(elemek)


def _oszlopok(sor):
    """A szabványos táblázat oszlopai a fejlécsorból: {"azonosito", "nev", "onallo": [(oszlop, fajta)]}, vagy None, ha ez nem az.
    Az önálló / nem önálló lehet egy oszlop (az értéke a szöveg) vagy kettő (X-szel jelölve)."""
    ki = {"azonosito": None, "nev": None, "onallo": []}
    for i, c in enumerate(sor):
        n = norm(c)
        if len(n) > 60:
            return None
        if re.search(r"\bonallo", n):
            nem, igen = re.search(r"\bnem onallo", n), re.search(r"(?<!nem )\bonallo", n)
            ki["onallo"].append((i, None if nem and igen or not nem and "nem" not in "".join(map(norm, sor)) else "nem önálló" if nem else "önálló"))
        elif ki["azonosito"] is None and re.search(r"\bazonosito", n):
            ki["azonosito"] = i
        elif ki["nev"] is None and re.search(r"\bmegnevez|\bneve?\b|\bcime?\b", n):
            ki["nev"] = i
    return ki if ki["nev"] is not None and (ki["azonosito"] is not None or ki["onallo"]) else None


def _onallo(sor, oszlopok):
    """'önálló' | 'nem önálló' | a cella szövege, ha más áll benne | None."""
    for i, fajta in oszlopok:
        n = norm(sor[i])
        if not n:
            continue
        if fajta and not re.search(r"\bonallo|\bigen|\bnem", n):  # két oszlop, X-szel jelölve
            return fajta
        if fajta and n == "nem":
            continue
        if re.search(r"\bnem\b", n):
            return "nem önálló"
        return (fajta or "önálló") if re.search(r"\bonallo|\bigen", n) else sor[i].strip()
    return None


def _szabvanyos(cim, elemek, i):
    """Az „Azonosító | Megnevezés | Melléklet önálló / nem önálló” táblázat sorai: [(tétel, hely)]; üres, ha a fejezetben nincs
    ilyen. Ami a táblázaton kívül van (bevezető, élőfej- vagy láblécdarab), nem számít. A következő oldalon fejléc nélkül
    folytatódó táblázat (PDF) is ide tartozik, ha ugyanannyi oszlopa van, és a sorában ott az önálló / nem önálló."""
    out, oszlopok, szel = [], None, 0
    for e in elemek[i + 1:]:
        if e.cimsor and (not cim.cimsor or (e.szint or 0) <= (cim.szint or 0)) and not _sorszam(e.szoveg):
            break
        if e.tipus != "tablazat":
            continue
        uj = next(((ri, o) for ri, sor in enumerate(e.sorok[:3]) if (o := _oszlopok(sor))), None)
        if uj:
            kezdet, (oszlopok, szel) = uj[0] + 1, (uj[1], len(e.sorok[0]))
        elif oszlopok and len(e.sorok[0]) == szel:
            kezdet = 0
        else:
            continue
        for ri, sor in enumerate(e.sorok[kezdet:], kezdet):
            if _oszlopok(sor):  # az oldal tetején megismételt fejléc
                continue
            onallo = _onallo(sor, oszlopok["onallo"])
            if not uj and onallo not in ("önálló", "nem önálló"):
                continue
            azon = re.sub(r"\s+", " ", sor[oszlopok["azonosito"]]).strip() if oszlopok["azonosito"] is not None else ""
            nev = re.sub(r"\s+", " ", sor[oszlopok["nev"]]).strip()
            azon, nev = (x if re.search(r"\w", x) else "" for x in (azon, nev))
            if not (azon or nev) or NINCS.search(norm(nev)):
                continue
            t, szam = _tetel(nev), _sorszam(azon) or _sorszam(nev)
            if not szam and (m := re.fullmatch(r"(\d{1,3})\s*\.?\s*(?:sz(?:[aá]m[uú])?\.?)?", azon, re.I)):  # „1.”, „1. sz.”, „1. számú”
                szam = (str(int(m.group(1))), False)
            url = _link([l for l in e.linkek or [] if l.get("sor") == ri]) or next((m.group(0) for c in sor if (m := hg.URL.search(c))), None)
            out.append(({"azonosito": azon or None, "megnevezes": t["megnevezes"] or nev or None, "onallo": onallo, "sorszam": szam[0] if szam else None,
                         "fuggelek": bool(szam and szam[1]), "url": url,
                         "cellak": [c for c in (azon, nev) if c and len(c) <= CELLA_MAX and not re.fullmatch(r"\d{1,3}\.?", c)]}, e.cella_hely(ri)))
    return out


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


def _kod_cellak(x):
    """A sor cellái, amelyekben a kód magát a mellékletet jelöli, nem csak említés („1. számú melléklet | Űrlap az SZ-012 szerint”)."""
    azon, nev = x.get("azonosito"), x.get("megnevezes")
    if azon:
        return [azon] if _sorszam(azon) or KOD.search(azon) or URLAP_KOD.search(azon) else [azon, *([nev] if nev and KOD.match(nev) else [])]
    cellak = [c for c in [*(x.get("cellak") or []), nev] if c]
    return [c for c in cellak if not x.get("sorszam") or KOD.match(c) or URLAP_KOD.search(c)]


def _fajta(x, szabalyzat, lista=()):
    """(fajta, a hivatkozott másik szabályzat kódja | None)."""
    for c in _kod_cellak(x):
        if URLAP_KOD.search(c):
            return URLAP, None
        for m in KOD.finditer(c):
            if _fajl_sorszam(c):  # „SZ-012 1. számú melléklet”: annak a melléklete
                return MELLEKLET, None
            if KOD_UTAN.match(c, m.end()):  # „SZ-012-M01”: nem maga az SZ-012
                continue
            if not sajat_kod(m.group(0), szabalyzat) or any(o is not szabalyzat and azonos(o["azonosito"] or "", m.group(0)) for o in lista):
                return SZABALYZATRA, m.group(0)
    return MELLEKLET if x.get("sorszam") else EGYEB, None


def _fajl_sorszam(nev):
    """(sorszám, függelék-e) egy fájlnévből vagy cellából, vagy None: 'UT-034_1_szamu_melleklet' -> ('1', False)."""
    s = _sorszam(re.sub(r"\((\d{1,3})\)", r"\1", nev.replace("_", " ")))  # „melléklet (1)” is
    return s[:2] if s else None


def _darabok(szoveg):
    """A szöveg betű- és számdarabjai: 'FO-0123_Űrlap.xlsx' -> ['fo', '123', 'urlap']; így a 'FO 123' is ráillik."""
    s = re.sub(r"\.(docx?|xls[xm]?|pptx?|vsdx?|pdf|html?)$", "", (szoveg or "").strip(), flags=re.I)
    return [str(int(x)) if x.isdigit() else x for x in re.findall(r"[a-z]+|\d+", norm(s))]


def _szavak(szoveg):
    """A név tartalmi szavai: sorszám, kód, dátum és töltelékszavak nélkül."""
    s = SORSZAM.sub(" ", KOD.sub(" ", (szoveg or "").replace("_", " ")))
    return [w for w in norm(s).split() if w not in TOLTELEK and not re.fullmatch(r"v?\d+", w)]


def _egy(fajlok):
    """Az egyetlen fájl; ugyanaz a név több formátumban (Word és PDF) egynek számít, a szerkeszthető az első. Több különböző: None."""
    if len({str(PurePosixPath(f).with_suffix("")).lower() for f in fajlok}) != 1:
        return None
    return min(fajlok, key=_rang)


def _rang(f):
    s = PurePosixPath(f).suffix.lower()
    return FORMATUM_SORREND.index(s) if s in FORMATUM_SORREND else len(FORMATUM_SORREND)


def fajl_keres(x, szabalyzat, kornyezet):
    """(fájl | None, a hivatkozott másik szabályzat kulcsa | None, miből tudjuk | None). A fajtája szerint, és semmi más alapján:
      melléklet    „1. számú melléklet”: a szabályzat mappájában az ilyen sorszámú dokumentum („<szabályzat neve> 1. számú
                   melléklet”); ha kód is van előtte („SZ-012 1. számú melléklet”), annak a szabályzatnak a melléklete. Ha a
                   szövege magában a szabályzatban van (ilyen című fejezet), a szabályzat dokumentuma
      szabályzat   „UT-034”: a kódja szerint az a szabályzat, és a dokumentuma
      belső űrlap  „1234_EB”: amelyik fájl nevében benne van a kódja
      egyéb        semmi
    Ha több különböző fájl is illik: egyik sem. Az azonos sorszámú mellékletek közül: _valaszt()."""
    lista, dok = kornyezet["szabalyzatok"], kornyezet["dokumentum"]
    tobbi = [f for f in kornyezet["fajlok"] if f != dok]
    if x["fajta"] == URLAP:
        kod = next(m.group(0) for c in _kod_cellak(x) if (m := URLAP_KOD.search(c)))
        k = " " + " ".join(_darabok(kod)) + " "
        f = _egy([f for f in tobbi if k in " " + " ".join(_darabok(PurePosixPath(f).name)) + " "])
        return f, None, "kód" if f else None
    if x["fajta"] == SZABALYZATRA:
        kod = kod_kulcs(x["hivatkozott"])
        masik = next((o for o in lista if o["azonosito"] and azonos(o["azonosito"], x["hivatkozott"])), None)
        jo = [f for f in tobbi if szabalyzat_kodok(PurePosixPath(f).stem)[:1] == [kod] and not _fajl_sorszam(PurePosixPath(f).stem)]
        f = _egy([f for f in jo if masik and f.startswith(masik["mappa"] + "/")] or jo)
        return f, masik["kulcs"] if masik else None, "kód" if f or masik else None
    if x["fajta"] != MELLEKLET:
        return None, None, None
    ove, szam = _kie(x, szabalyzat, lista)
    f = _valaszt([f for f in _mellekletei(ove, lista, tobbi) if _fajl_sorszam(PurePosixPath(f).stem) == szam], dok if ove is szabalyzat else None, ove)
    if f:
        return f, None, "sorszám" if ove is szabalyzat else "kód és sorszám"
    return (dok, None, "a szabályzaton belül") if x.get("belul") else (None, None, None)


def _kie(x, szabalyzat, lista):
    """(melyik szabályzat melléklete, (sorszám, függelék-e)). „SZ-012 1. számú melléklet”, „SZ-012-1. számú melléklet”: az SZ-012-é."""
    for c in _kod_cellak(x):
        if szam := _fajl_sorszam(c):
            if m := KOD.search(SORSZAM.sub(" ", c.replace("_", " ")).strip(" -_./")):
                return next((o for o in lista if o["azonosito"] and azonos(o["azonosito"], m.group(0))), None), szam
            break
    return szabalyzat, (x["sorszam"], bool(x.get("fuggelek")))


def _mellekletei(szabalyzat, lista, fajlok):
    """A szabályzat sorszámozott mellékletfájljai: a mappájában (vagy ha ott nincs, máshol a kódjával a nevében)."""
    def ove(f):
        o = fajl_szabalyzata(f, lista)
        if o is None and fajl_objektuma(f, lista) is szabalyzat:  # a mappájában van, de a nevében ismeretlen, ugyanilyen fajta kód áll
            return szabalyzat_kodok(PurePosixPath(f).stem)[0].split()[0] == kod_kulcs(szabalyzat["azonosito"] or "-").split()[0]
        return o is szabalyzat
    if not szabalyzat:
        return []
    jo = [f for f in fajlok if _fajl_sorszam(PurePosixPath(f).stem) and ove(f)]
    return [f for f in jo if f.startswith(szabalyzat["mappa"] + "/")] or jo


REGI = re.compile(r"\b(regi|archiv\w*|korabbi\w*|elavult\w*|old|archive|hatalytalan\w*)\b")
VALTOZAT = re.compile(r"(?<![a-z0-9])v(?:er(?:zio)?)?[\s._]*(\d+(?:\.\d+)*)", re.I)


def _valtozat(f):
    """„SZ-012 Beszerzés v6.1” -> (6, 1), vagy None."""
    m = VALTOZAT.search(PurePosixPath(f).stem)
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def _valaszt(fajlok, dok, szabalyzat):
    """Több azonos sorszámú melléklet közül (régi és új változat, aláírt példány, Word és PDF) az, amelyik kell, vagy None. Sorban
    szűkít, amíg marad jelölt: nem régi / archív mappában; a nevében benne van a szabályzat neve; ugyanaz a változatszám, mint a
    szabályzaté, különben a legnagyobb. Ami ezután csak aláírásban, másolatszámban vagy formátumban tér el, egynek számít."""
    def szukit(jo):
        nonlocal fajlok
        fajlok = jo or fajlok
    if len(fajlok) > 1:
        szukit([f for f in fajlok if not REGI.search(norm(f.replace("_", " ")))])
        cim = set(_szavak(szabalyzat["nev"]))
        szukit([f for f in fajlok if cim and cim <= set(_szavak(PurePosixPath(f).stem))])
        v = {f: _valtozat(f) for f in fajlok}
        if dok and _valtozat(dok):
            szukit([f for f in fajlok if v[f] == _valtozat(dok)])
        if len({v[f] for f in fajlok}) > 1:
            legujabb = max(x for x in (v[f] for f in fajlok) if x)
            szukit([f for f in fajlok if v[f] == legujabb])

    def alap(f):
        return " ".join(d for d in _darabok(re.sub(r"\(\d\)\s*$", "", PurePosixPath(f).stem) + ".docx") if d not in {"alairt", "signed", "final", "vegleges", "masolat"})
    if len({alap(f) for f in fajlok}) != 1:
        return None
    return min(fajlok, key=lambda f: (_rang(f), len(f), f))


def _miert_nincs(x, szabalyzat, kornyezet):
    """Miért nincs fájlja a sorszámos mellékletnek: érthető szöveg, a látott fájlnevekkel."""
    def nevek(fs):
        return ", ".join(f"„{PurePosixPath(f).name}”" for f in fs[:5]) + (f" és még {len(fs) - 5}" if len(fs) > 5 else "")
    ove, szam = _kie(x, szabalyzat, kornyezet["szabalyzatok"])
    if not ove:
        return "a hivatkozott szabályzat nincs a források között"
    mind = _mellekletei(ove, kornyezet["szabalyzatok"], [f for f in kornyezet["fajlok"] if f != kornyezet["dokumentum"]])
    jo = [f for f in mind if _fajl_sorszam(PurePosixPath(f).stem) == szam]
    if jo:
        return "több ilyen sorszámú fájl is van: " + nevek(jo)
    if mind:
        return f"nincs {szam[0]}. sorszámú fájl; a szabályzat sorszámozott mellékletei: " + nevek(mind)
    tobbi = [f for f in kornyezet["fajlok"] if f != kornyezet["dokumentum"] and f.startswith(ove["mappa"] + "/")]
    return "a szabályzat mappájában nincs sorszámozott melléklet" + (f"; ami ott van: {nevek(tobbi)}" if tobbi else ", más fájl sincs ott")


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
