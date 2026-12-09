"""Visio-rajz (.vsdx) olvasó, csak standard könyvtárral.

Lapozként (háttérlapok nélkül):
  címsor (1. szint)  a lap neve, pl. „Számlabefogadás”; így doc.szakasz("Számlabefogadás") a lap tartalma
  alakzat            minden feliratos alakzat: szöveg, azonosító, a sablon (master) neve (alakzat_tipus: angol
                     név, pl. 'Process', 'Decision'; stilus: a megjelenített, pl. magyar név), és a sáv, amelyben áll
  kapcsolat          az összekötő vonalak (Connect elemek): melyik alakzatból melyikbe, a vonal felirata (pl. 'igen')
A sávok (swimlane, keresztfunkciós folyamatábra): az alakzat, amelynek sablonneve a config.json vsdx.sav_sablonok
valamelyikét tartalmazza; a sáv felirata (pl. szerepkör) kerül a benne álló alakzatok 'sav' mezőjébe.

Korlát: a régi bináris .vsd fájlt nem olvassa (mentsd .vsdx-ként); a csoportba zárt alakzatok közül a
feliratosak külön alakzatok, de a sávhoz rendelés csak a lap közvetlen alakzataira működik.
"""
import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET

from eszkoztar.elem import Elem
from eszkoztar.olvaso_docx import _modositva

V = "{http://schemas.microsoft.com/office/visio/2012/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
SAV_SABLONOK = ["swimlane", "sav", "lane", "phase"]


def _rels(z, resz):
    mappa, nev = posixpath.split(resz)
    try:
        root = ET.fromstring(z.read(f"{mappa}/_rels/{nev}.rels"))
    except KeyError:
        return {}
    return {r.get("Id"): posixpath.normpath(posixpath.join(mappa, r.get("Target"))) for r in root.iter(PR + "Relationship")}


def _szoveg(shape):
    t = shape.find(V + "Text")
    return re.sub(r"\s+", " ", "".join(t.itertext())).strip() if t is not None else ""


def _cellak(shape):
    return {c.get("N"): c.get("V") for c in shape.findall(V + "Cell")}


def _szam(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _masterek(z):
    """{master azonosító: (angol név, megjelenített név, {alakzat azonosító: cellák})} a sablonokból."""
    try:
        root = ET.fromstring(z.read("visio/masters/masters.xml"))
    except KeyError:
        return {}
    rels = _rels(z, "visio/masters/masters.xml")
    out = {}
    for m in root.iter(V + "Master"):
        geo = {}
        rel = m.find(V + "Rel")
        if rel is not None and rels.get(rel.get(R + "id")):
            try:
                mroot = ET.fromstring(z.read(rels[rel.get(R + "id")]))
                geo = {s.get("ID"): _cellak(s) for s in mroot.iter(V + "Shape")}
            except KeyError:
                pass
        out[m.get("ID")] = (m.get("NameU") or m.get("Name") or "", m.get("Name") or m.get("NameU") or "", geo)
    return out


def _lap(root, n, masterek, sav_sablonok):
    alakzatok, savok, kapcs = [], [], {}
    conn = root.find(V + "Connects")
    for c in (conn if conn is not None else []):
        if c.get("FromCell") in ("BeginX", "EndX"):
            kapcs.setdefault(c.get("FromSheet"), {})[c.get("FromCell")] = c.get("ToSheet")
    shapes = root.find(V + "Shapes")

    def bejar(lista, felso):
        for sh in (lista if lista is not None else []):
            sid = sh.get("ID")
            mnev, mmegj, mgeo = masterek.get(sh.get("Master"), ("", "", {}))
            cell = {**next(iter(mgeo.values()), {}), **_cellak(sh)} if felso else _cellak(sh)
            szoveg = _szoveg(sh)
            if sid in kapcs:  # összekötő vonal
                k = kapcs[sid]
                alakzatok.append(Elem("kapcsolat", szoveg, oldal=n, azonosito=sid, alakzat_tipus=mnev, stilus=mmegj,
                                      forras_id=k.get("BeginX"), cel_id=k.get("EndX")))
                continue
            belso = sh.find(V + "Shapes")
            if any(s in mnev.lower() or s in mmegj.lower() for s in sav_sablonok):
                felirat = szoveg or next((_szoveg(b) for b in (belso if belso is not None else []) if _szoveg(b)), "")
                x, y, w, h = (_szam(cell.get(k)) for k in ("PinX", "PinY", "Width", "Height"))
                if felirat and None not in (x, y, w, h):
                    savok.append((felirat, (x - w / 2, y - h / 2, x + w / 2, y + h / 2)))
                continue
            if szoveg:
                x, y = _szam(cell.get("PinX")), _szam(cell.get("PinY"))
                alakzatok.append(Elem("alakzat", szoveg, oldal=n, azonosito=sid, alakzat_tipus=mnev, stilus=mmegj,
                                      doboz=(x, y, None, None) if felso and x is not None else None))
            bejar(belso, False)

    bejar(shapes, True)
    for e in alakzatok:
        if e.tipus == "alakzat" and e.doboz:
            x, y = e.doboz[0], e.doboz[1]
            e.sav = next((f for f, (x0, y0, x1, y1) in savok if x0 <= x <= x1 and y0 <= y <= y1), None)
    return alakzatok, [f for f, _ in savok]


def olvas(path, cfg):
    sav_sablonok = [s.lower() for s in cfg.get("vsdx", {}).get("sav_sablonok", SAV_SABLONOK)]
    elemek = []
    with zipfile.ZipFile(path) as z:
        masterek = _masterek(z)
        pages = ET.fromstring(z.read("visio/pages/pages.xml"))
        rels = _rels(z, "visio/pages/pages.xml")
        n = 0
        for p in pages.iter(V + "Page"):
            if p.get("Background") in ("1", "true"):
                continue
            n += 1
            rel = p.find(V + "Rel")
            root = ET.fromstring(z.read(rels[rel.get(R + "id")]))
            alakzatok, savok = _lap(root, n, masterek, sav_sablonok)
            elemek.append(Elem("cimsor", p.get("Name") or p.get("NameU") or f"{n}. lap", szint=1, oldal=n))
            elemek += [Elem("bekezdes", f"Sáv: {s}", oldal=n, alakzat_tipus="sav") for s in savok]
            elemek += alakzatok
        modositva = _modositva(z)
    return elemek, {"oldal_ismert": True, "oldal_nev": "lap", "modositva": modositva}
