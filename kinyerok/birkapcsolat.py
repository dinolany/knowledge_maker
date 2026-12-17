"""SZABÁLYZAT KAPCSOLATAI — az SZ, UT és IE dokumentumok „Hivatkozások és kapcsolatok” fejezetének felsorolásai.

Gyűjtő típus: egy felsorolásjel (bulletpont) = egy tudáselem, azzal együtt, hogy melyik felsorolásban áll. A feloldáskor
(kiegeszit()) derül ki, melyik szabályzat (SZ, UT, IE) objektumára és melyik dokumentumra mutat. Itt vannak a MÁS szabályzatokra
való hivatkozások; a „Mellékletek” fejezet (kinyerok/birmelleklet.py) a szabályzat saját mellékleteiről szól.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy (szabályzat), forma, melyik típus kártyájába kerül
  2. FORRÁSOK         FORRASOK      SZ, UT, IE
  3. KINYERÉS         kapcsolatok(): a fejezet, azon belül a felsorolások címe és pontjai
  4. ÖSSZEHASONLÍTÁS  EGY_DOKUMENTUM: a legfrissebb változat felsorolása számít; elem_kulcs()
  +  MEGFELELTETÉS    kiegeszit() -> megfeleltet(): SZ / UT / IE kód · melléklet sorszáma · _EB kód · pontosan egyező név
  5. HIBALISTA        HIBAK: csak a nem_parositott
  6. KÁRTYA           a hivatkozott SZ / UT / IE egy kártya: kinyerok/_szabalyzatkartya.py (a mellékletekével közös);
                      a jogszabály (a száma szerint) és a kollektív szerződés is egy kártya, bárhány szabályzat hivatkozik rá
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
import re
from pathlib import PurePosixPath

from common import norm
from eszkoztar.elem import cim_szoveg
from eszkoztar.objektumlista import KOD, kod_kulcs
from kinyerok import _horgonyok as hg
from kinyerok import birmelleklet as bm
from kinyerok._egyezes import kulso_dokumentumok
from kinyerok._sablon import Jelolt, Kinyero
from kinyerok._szabalyzatkartya import Szabalyzatkartya, azonos, sajat_kod
from kinyerok._targyak import SZABALYZAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Szabályzat kapcsolatai",
    "birtokos": "kapcsolatai",
    "leiras": "A szabályzat „Hivatkozások és kapcsolatok” fejezetének felsorolásai, pontonként, a hivatkozott szabályzattal és dokumentummal összekötve.",
    "targy": SZABALYZAT,
    "kartya": "birmelleklet",  # a hivatkozott szabályzat kártyája közös a mellékletekével
    "forma": "{csoport: a felsorolás címe | None, megnevezes: a pont szövege, url, kapcsolodok: [{kod: SZ / UT / IE kód | None, szabalyzat: az "
             "objektum kulcsa | None, fajl: a dokumentum | None, hogyan: miből tudjuk}], "
             "kulso: [{kulcs, nev}]: jogszabály, kollektív szerződés, dokumentumok, elofordulasok} (egy pont = egy tudáselem)",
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
# a fejezet címe (sorszám nélkül): „Hivatkozások és kapcsolatok”, „Kapcsolatok, hivatkozások”
FEJEZET = re.compile(r"^(?:hivatkozasok|hivatkozas) (?:es )?(?:kapcsolatok|kapcsolat|kapcsolodasok)$|^(?:kapcsolatok|kapcsolodasok) (?:es )?hivatkozasok$")
JEL = re.compile(r"^\s*(?:[•\-–—▪●○*·]|\d{1,2}[.)](?!\s*(?:sz[aá]m|sz\.|§|évi|mell|függ|csat))|[a-z]\))\s+", re.I)  # a pont jele, ha a szövegben van (PDF, kézzel írt)
URES = re.compile(r"^(?:nincs|nincsen|nincsenek|nem relevans|nem ertelmezheto|n a|na)?$")  # a pont, amiben nincs adat („-”, „Nincs.”)
LISTASTILUS = re.compile(r"\b(?:list|lista|felsorolas)")  # Word: a stílus adja a pontot („List Bullet”, „Felsorolás”)
FOSORSZAM = re.compile(r"^\s*(\d{1,2})\.?\s")


class Birkapcsolat(Szabalyzatkartya, Kinyero):
    tipus = "birkapcsolat"
    GYUJTO = True
    EGY_DOKUMENTUM = True
    ELOFORDULAS_MEZOK = ("csoport", "link")

    # ==============================================================================================
    # 3. KINYERÉS
    # ==============================================================================================
    def kapcsolatok(self, doc):
        """Az első nem üres ilyen fejezet pontjai (a tartalomjegyzék sora üres)."""
        elemek = [e for e in doc.elemek() if e.tipus == "tablazat" or (e.szoveg or "").strip()]
        for i, e in enumerate(elemek):
            if e.tipus == "tablazat" or not FEJEZET.match(norm(cim_szoveg(e.szoveg))):
                continue
            out, latott = [], set()
            for x, hely in _pontok(e, elemek[i + 1:]):
                if self.elem_kulcs(x) not in latott:
                    latott.add(self.elem_kulcs(x))
                    out.append(Jelolt(targy={}, ertek_szoveg=x["megnevezes"], hely=hely, ertek=[x]))
            if out:
                return out
        return []

    sz = ut = ie = kapcsolatok

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS — ugyanaz a pont: ugyanabban a felsorolásban ugyanaz a szöveg
    # ==============================================================================================
    def elem_kulcs(self, x):
        return norm(" ".join(r for r in (x.get("csoport"), x["megnevezes"]) if r))

    def elem_szoveg(self, x):
        hova = [f"{k['kod'] or ''}{' ' if k['kod'] else ''}{'(' + k['fajl'] + ')' if k['fajl'] else '' if k['szabalyzat'] else '(nincs az állományban)'}".strip()
                for k in x.get("kapcsolodok") or []]
        return (f"{x['csoport']}: " if x.get("csoport") else "") + x["megnevezes"] + (" → " + "; ".join(hova) if hova else "")

    # ==============================================================================================
    # MEGFELELTETÉS: melyik szabályzat, melyik dokumentum
    # ==============================================================================================
    def kiegeszit(self, x, kornyezet):
        return {**x, "kapcsolodok": megfeleltet(x["megnevezes"], kornyezet["horgony"], kornyezet), "kulso": kulso_dokumentumok(x["megnevezes"])}


def _listaelem(e):
    return e.tipus != "tablazat" and not e.cimsor and (e.lista is not None or bool(JEL.match(e.szoveg)) or bool(LISTASTILUS.search(norm(e.stilus or ""))))


def _pontok(cim, elemek):
    """A fejezet pontjai: [({csoport, megnevezes, url, link}, hely)]. A felsorolás címe: alcím, félkövér vagy kettősponttal
    végződő sor, vagy a közvetlenül a felsorolás előtt álló sor. Ha a pontok nem felsorolásként vannak formázva: soronként egy."""
    out, csoport = [], None
    szam = FOSORSZAM.match(cim.szoveg)

    def pont(szoveg, linkek, hely):
        szoveg = re.sub(r"\s+", " ", JEL.sub("", szoveg)).strip(" ;,")
        if URES.match(norm(szoveg)):
            return
        url = bm._link(linkek) or next((m.group(0) for m in [hg.URL.search(szoveg)] if m), None)
        out.append(({"csoport": csoport, "megnevezes": szoveg, "url": url, "link": bool(url)}, hely))

    for j, e in enumerate(elemek):
        kov = elemek[j + 1] if j + 1 < len(elemek) else None
        if e.tipus == "tablazat":  # táblázatban: soronként egy pont
            for ri, sor in enumerate(e.sorok):
                cellak = list(dict.fromkeys(c.strip() for c in sor if c.strip()))
                if ri == 0 and len(e.sorok) > 1 and all(norm(c) in bm.FEJLEC_SZAVAK for c in cellak):
                    continue
                pont(" – ".join(cellak), [l for l in e.linkek or [] if l.get("sor") == ri], e.cella_hely(ri))
            continue
        n = norm(cim_szoveg(e.szoveg))
        alcim = re.match(r"^\s*\d+\.\d+", e.szoveg)  # „8.1. Jogszabályok”
        m = FOSORSZAM.match(e.szoveg)
        if bm.FEJEZET.match(n) or e.cimsor and not alcim and (not cim.cimsor or (e.szint or 0) <= (cim.szint or 0)):
            break  # a következő fejezet
        if not cim.cimsor and e.felkover and not alcim and (szam and m and int(m.group(1)) > int(szam.group(1)) or not kov or not _listaelem(kov)):
            break
        lista = _listaelem(e)
        if e.cimsor or e.felkover and (not lista or kov and _listaelem(kov) and not kov.felkover) or not lista and (
                e.szoveg.rstrip().endswith(":") or kov and _listaelem(kov) and not KOD.search(e.szoveg)):
            csoport = re.sub(r"\s+", " ", cim_szoveg(e.szoveg)).strip(" :")
        elif lista or KOD.search(e.szoveg) or e.linkek or not e.szoveg.rstrip().endswith(".") and len(e.szoveg.split()) <= bm.MONDAT_SZO:
            pont(e.szoveg, e.linkek, e.hely)
    return out


def megfeleltet(szoveg, szabalyzat, kornyezet):
    """[{kod, szabalyzat, fajl, hogyan}]: mire mutat a pont. Csak egyértelmű találat, ebben a sorrendben:
      1. SZ / UT / IE kód(ok) bárhol a szövegben: az az objektum és a dokumentuma (egy pontban több is lehet). Ha a forrásokban nincs
         ilyen, a kódja akkor is megmarad. „SZ-012 1. számú melléklet”: az SZ-012 objektuma, a dokumentum a melléklete.
         A saját kódja nem hivatkozás
      2. kód nélkül „1. számú melléklet”: a saját melléklete;  „1234_EB”: a belső űrlap fájlja
      3. a szöveg PONTOSAN egy szabályzat vagy egy dokumentum neve (kis/nagybetű, ékezet, írásjel nem számít)
    A jogszabályt és a kollektív szerződést a kulso_dokumentumok() ismeri fel (kinyerok/_egyezes.py); minden más szövegként marad meg."""
    lista, dok = kornyezet["szabalyzatok"], kornyezet["dokumentum"]
    sorszam = bm._sorszam(szoveg)
    alap = {"azonosito": szoveg, "megnevezes": None, "sorszam": sorszam and sorszam[0], "fuggelek": bool(sorszam and sorszam[1]), "hivatkozott": None}

    def fajl(fajta, **tobbi):
        return bm.fajl_keres({**alap, "fajta": fajta, **tobbi}, szabalyzat, kornyezet)[0]

    def obj(kod):
        o = next((o for o in lista if o["azonosito"] and azonos(o["azonosito"], kod)), None)
        rovid = re.sub(r"[-_ .](?:19|20)\d\d$", "", kod)  # „SZ-012-2024”: a végén az évszám
        return o or (obj(rovid) if rovid != kod else None)
    kodok = {}
    for m in KOD.finditer(bm.SORSZAM.sub(" ", szoveg)):
        o = obj(m.group(0))
        if o is not szabalyzat and (o or not sajat_kod(m.group(0), szabalyzat)):
            kodok.setdefault(o["kulcs"] if o else kod_kulcs(m.group(0)), (o["azonosito"] if o else m.group(0), o))
    if kodok:
        egy = len(kodok) == 1 and sorszam
        return [{"kod": kod, "szabalyzat": o["kulcs"] if o else None, "hogyan": "kód",
                 "fajl": fajl(bm.MELLEKLET, azonosito=f"{kod} {sorszam[2].group(0)}") if egy else fajl(bm.SZABALYZATRA, hivatkozott=kod)} for kod, o in kodok.values()]
    if sorszam or bm.URLAP_KOD.search(szoveg):
        f = fajl(bm.URLAP if bm.URLAP_KOD.search(szoveg) else bm.MELLEKLET)
        return [{"kod": None, "szabalyzat": None, "fajl": f, "hogyan": "sorszám" if sorszam else "kód"}] if f else []
    nev = norm(szoveg)
    jo = [o for o in lista if o is not szabalyzat and norm(o["nev"]) == nev]
    if len(jo) == 1:
        kod = jo[0]["azonosito"] or jo[0]["nev"]
        return [{"kod": kod, "szabalyzat": jo[0]["kulcs"], "fajl": fajl(bm.SZABALYZATRA, hivatkozott=kod), "hogyan": "név"}]
    f = bm._egy([f for f in kornyezet["fajlok"] if f != dok and nev in (norm(PurePosixPath(f).stem), norm(PurePosixPath(f).name))])
    return [{"kod": None, "szabalyzat": None, "fajl": f, "hogyan": "név"}] if f else []


# ==================================================================================================
# 5. HIBALISTA — nem kötelező adat, és a forrásokban nem szereplő hivatkozás a tudáselemben látszik: ezek nem hibák
# ==================================================================================================
HIBAK = {
    "hianyzik": None,
    "elter": None,
    "kis_elteres": None,
    "tobb_jelolt": None,
    "nem_parositott": {
        "leiras": "A dokumentumban van „Hivatkozások és kapcsolatok” fejezet, de nem tudni, melyik szabályzaté: a nevében lévő kódhoz nincs mappa.",
        "szoveg": "A(z) {fajl} dokumentumban van „Hivatkozások és kapcsolatok” fejezet, de a nevében lévő kódhoz (SZ / UT / IE) nincs mappa a BIR-ben.",
    },
}
