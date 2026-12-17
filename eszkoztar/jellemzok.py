"""Egy fájl JELLEMZŐI a kategorizáláshoz (kategorizalas.py): név, méret, oldalszám, címsorok, szöveg, szerkezeti jelek.

A kategóriák feltételei (kategoriak.json, eszkoztar/kategoria.py) és a klaszterezés (eszkoztar/klaszter.py) csak ezt
a lapos rekordot látják, a fájlt nem. Így a rekord gyorsítótárazható: a feltételek átírása után nem kell újraolvasni.

A nagy fájlt sem olvassuk végig: PDF-nél csak az első néhány oldal (kategoriak.json "olvasas"); az oldalszám ettől
még a valódi. Ha a fájl nem olvasható (régi .doc, sérült, időtúllépés): csak a név, a hely és a méret ismert
("olvasott": False), a tartalomra vonatkozó feltételek ilyenkor „nem tudjuk” eredményt adnak.
"""
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from common import norm

VERZIO = 1            # ha a rekord tartalma változik: növelni kell (a gyorsítótár elavul)
SZOVEG_MAX = 30000    # ennyi karakter kerül a rekordba
SZO_PER_OLDAL = 500   # Word: becslés, ha a fájl nem tárolja az oldalszámot
SOK_LEPES = 5
SOK_KEP = 5
KEVES_SZO = 80        # „azon kívül alig van szöveg”: önálló RACI / ábra
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_LEPES = re.compile(r"^\s*(\d{1,2}[.)]\s+\S|(step|lépés)\s+\d+\b|\d{1,2}\.\s*lépés\b)", re.I)
_KITOLTENDO = re.compile(r"_{4,}|\.{6,}|…{2,}|[☐□]")


def alap(path, rel):
    """A megnyitás nélkül is ismert jellemzők."""
    p = Path(rel)
    return {"fajl": rel, "nev": p.stem, "formatum": p.suffix.lower().lstrip("."), "meret": path.stat().st_size,
            "olvasott": False, "hiba": None}


def _word_xml(path):
    """(számozott bekezdések száma, kitölthető mezők száma, a fájlban tárolt oldalszám)"""
    with zipfile.ZipFile(path) as z:
        nevek = set(z.namelist())
        tizedes = set()  # a számozott (nem felsorolásjeles) listák azonosítói
        if "word/numbering.xml" in nevek:
            gy = ET.fromstring(z.read("word/numbering.xml"))
            absz = {a.get(W + "abstractNumId") for a in gy.iter(W + "abstractNum")
                    if any(f.get(W + "val") == "decimal"
                           for lv in a.findall(W + "lvl")[:1] for f in lv.findall(W + "numFmt"))}
            for n in gy.iter(W + "num"):
                a = n.find(W + "abstractNumId")
                if a is not None and a.get(W + "val") in absz:
                    tizedes.add(n.get(W + "numId"))
        body = ET.fromstring(z.read("word/document.xml"))
        szamozott = 0
        for p in body.iter(W + "p"):
            st = p.find(f"{W}pPr/{W}pStyle")
            st = norm(st.get(W + "val", "")) if st is not None else ""
            if st.startswith(("heading", "cmsor", "cimsor", "title")):
                continue
            num = p.find(f"{W}pPr/{W}numPr/{W}numId")
            if (num is not None and num.get(W + "val") in tizedes) or st.startswith(("listnumber", "szamozottlista")):
                szamozott += 1
        mezok = sum(1 for _ in body.iter(W + "sdt")) + sum(1 for _ in body.iter(W + "ffData"))
        oldal = 0
        if "docProps/app.xml" in nevek:
            m = re.search(rb"<Pages>(\d+)</Pages>", z.read("docProps/app.xml"))
            oldal = int(m.group(1)) if m else 0
    return szamozott, mezok, oldal


def _pptx_szamozott(path):
    with zipfile.ZipFile(path) as z:
        return sum(z.read(n).count(b"buAutoNum") for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n))


def _van_raci(doc, oldalak):
    from kinyerok import _raci
    if doc.formatum == "pdf" and (oldalak or 0) > 10:  # a rácsvonal nélküli keresés az egész PDF-et végigolvasná
        return bool(_raci._tablakbol([(t.hely, t.sorok, t.racs) for t in doc.elemek()
                                      if t.tipus == "tablazat" and t.sorok]))
    return bool(_raci.matrix(doc))


def tartalmi(doc, path):
    """A beolvasott dokumentum (Dokumentum) jellemzői."""
    torzs = list(doc.elemek())
    szovegek = [e.szoveg or "" for e in torzs]
    szavak = sum(len(s.split()) for s in szovegek)
    tabla_szavak = sum(len((e.szoveg or "").split()) for e in torzs if e.tipus == "tablazat")
    szamozott = sum(1 for e in torzs if e.tipus == "bekezdes" and _LEPES.match(e.szoveg or ""))
    mezok, kepek = 0, sum("kép" in b["tipus"] for b in doc.beagyazasok)
    oldalak = doc.meta.get("oldalszam") or (doc.oldalszam if doc.formatum in ("pptx", "vsdx", "kep") else None)
    if doc.formatum == "docx":
        auto, mezok, tarolt = _word_xml(path)
        szamozott = max(szamozott, auto)
        oldalak = max(tarolt, math.ceil(szavak / SZO_PER_OLDAL), 1)
    elif doc.formatum == "pptx":
        szamozott = max(szamozott, _pptx_szamozott(path))
    elif doc.formatum == "pdf":
        kepek = doc.meta.get("kepek", 0)
    cellak = [c for e in torzs if e.tipus == "tablazat" for r in e.sorok or [] for c in r]
    ures = sum(not (c or "").strip() for c in cellak)
    raci = _van_raci(doc, oldalak)
    alakzatok = [e for e in doc._elemek if e.tipus == "alakzat"]
    abra = len(alakzatok) >= 2 and any(e.tipus == "kapcsolat" for e in doc._elemek)
    # a rajz feliratai nem „más szöveg”: Visiónál a törzsben vannak, PDF-nél az ábra a törzs szövegét ismétli
    feliratok = sum(len((e.szoveg or "").split()) for e in doc._elemek if e.tipus in ("alakzat", "kapcsolat")
                    and (e.terulet == "torzs" or doc.formatum == "pdf"))
    cimkek = {norm(s.split(":", 1)[0]) for s in szovegek if ":" in s[:40]}
    cimkek |= {norm(c) for e in torzs if e.tipus == "tablazat" and e.sorok for c in e.sorok[0] if c and len(c) <= 40}
    return {
        "olvasott": True, "cim": doc.cim if doc.cim != doc.path.stem and len(doc.cim) <= 150 else "",
        "cimsorok": [e.cim for e in torzs if e.cimsor and (e.szint or 0) > 0 and e.cim][:80],
        "cimkek": sorted(c for c in cimkek if c)[:60],
        "szoveg": norm(" \n ".join(szovegek))[:SZOVEG_MAX], "szavak": szavak, "oldalak": oldalak,
        "kepek": kepek, "szamozott": szamozott,
        "jelek": {
            "szamozott_lepesek": szamozott >= SOK_LEPES,
            "sok_kep": kepek >= SOK_KEP,
            "kitoltendo": bool(mezok or any(_KITOLTENDO.search(s) for s in szovegek)
                               or (ures >= 4 and ures >= 0.3 * len(cellak))),
            "raci": raci, "abra": abra,
            "csak_raci": raci and szavak - tabla_szavak <= KEVES_SZO,
            "csak_abra": abra and szavak - feliratok <= KEVES_SZO}}


def jellemzok(path, rel, cfg, olvasas):
    """A fájl teljes jellemzőrekordja. Olvasási hiba nem állítja meg: a rekord "hiba" mezője mondja meg."""
    from eszkoztar.dokumentum import Dokumentum
    j = alap(path, rel)
    nagy = j["meret"] > olvasas.get("nagy_mb", 5) * 1024 * 1024
    oldal = olvasas.get("pdf_oldal_nagy" if nagy else "pdf_oldal", 10)
    cfg = {**cfg, "pdf": {**cfg.get("pdf", {}), "max_oldal": oldal, "max_ocr": olvasas.get("ocr_oldal", 1)}}
    try:
        j.update(tartalmi(Dokumentum(path, cfg, relativ=rel, tipus=("", "")), path))
    except Exception as e:
        j["hiba"] = str(e) or type(e).__name__
    return j
