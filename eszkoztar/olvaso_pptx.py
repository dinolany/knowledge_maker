"""PPTX olvasó (csak standard könyvtár). Diánként: a dia címe címsor (a nyitódia fő címe a dokumentumcím),
a szövegdobozok bekezdései bekezdések (felsorolásszinttel; egy szövegdoboz = egy 'csoport'), a táblázatok táblázatok,
a diajegyzet 'jegyzet' terület.
Az 'oldal' a dia sorszáma."""
import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET

from eszkoztar.elem import Elem
from eszkoztar.olvaso_docx import _modositva

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CIM = ("title", "ctrTitle")


def _rels(z, resz):
    """{rId: (típus, cél útvonal)} egy rész kapcsolataiból."""
    mappa, nev = posixpath.split(resz)
    try:
        root = ET.fromstring(z.read(f"{mappa}/_rels/{nev}.rels"))
    except KeyError:
        return {}
    return {r.get("Id"): (r.get("Type", "").rsplit("/", 1)[-1],
                          r.get("Target") if r.get("TargetMode") == "External"  # pl. mailto:, https:
                          else posixpath.normpath(posixpath.join(mappa, r.get("Target"))))
            for r in root.iter(PR + "Relationship")}


def _linkek(p, rels):
    """A bekezdés hivatkozásai: [{cim, szoveg, tooltip}] (a szöveghez kötött hivatkozás, pl. mailto:)."""
    out = []
    for r in p.iter(A + "r"):
        h = r.find(f"{A}rPr/{A}hlinkClick")
        cel = rels.get(h.get(R + "id"), (None, None))[1] if h is not None else None
        if cel:
            szoveg = "".join(t.text or "" for t in r.iter(A + "t")).strip()
            if out and out[-1]["cim"] == cel:
                out[-1]["szoveg"] = (out[-1]["szoveg"] + " " + szoveg).strip()
            else:
                out.append({"cim": cel, "szoveg": szoveg, "tooltip": (h.get("tooltip") or "").strip() or None})
    return out


def _bekezdes(p):
    szoveg = re.sub(r"\s+", " ", "".join((n.text or "") if n.tag == A + "t" else " " for n in p.iter()
                                         if n.tag in (A + "t", A + "br"))).strip()
    ppr = p.find(A + "pPr")
    lvl = int(ppr.get("lvl", "0")) if ppr is not None else 0
    rprs = [r.find(A + "rPr") for r in p.iter(A + "r")]
    meretek = [int(x.get("sz")) / 100 for x in rprs if x is not None and x.get("sz")]
    felkover = bool(rprs) and all(x is not None and x.get("b") in ("1", "true") for x in rprs)
    return szoveg, lvl, (max(meretek) if meretek else None), felkover


def _alakzatok(fa):
    """Az alakzatok sorrendben (csoportokba is belenéz)."""
    for el in fa:
        if el.tag == P + "grpSp":
            yield from _alakzatok(el)
        elif el.tag in (P + "sp", P + "graphicFrame"):
            yield el


def _dia(root, oldal, terulet, elso_dia, rels=None):
    rels = rels or {}
    cimek, tobbi = [], []
    fa = root.find(f"{P}cSld/{P}spTree")
    for i, sp in enumerate(_alakzatok(fa if fa is not None else []), start=1):
        csoport = f"{terulet}:{oldal}.{i}"  # egy szövegdoboz = egy csoport
        tbl = sp.find(f".//{A}tbl")
        if tbl is not None:
            trs = [tr for tr in tbl.findall(A + "tr")
                   if any(_bekezdes(p)[0] for tc in tr.findall(A + "tc") for p in tc.iter(A + "p"))]
            rows = [[" ".join(t for t in (_bekezdes(p)[0] for p in tc.iter(A + "p")) if t) for tc in tr.findall(A + "tc")]
                    for tr in trs]
            linkek = [{**l, "sor": ri, "oszlop": ci} for ri, tr in enumerate(trs) for ci, tc in enumerate(tr.findall(A + "tc"))
                      for p in tc.iter(A + "p") for l in _linkek(p, rels)]
            if rows:
                tobbi.append(Elem("tablazat", "\n".join(" | ".join(r) for r in rows), oldal=oldal, terulet=terulet,
                                  sorok=rows, csoport=csoport, linkek=linkek or None))
            continue
        ph = sp.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
        ph_tipus = ph.get("type", "body") if ph is not None else None
        tx = sp.find(P + "txBody")
        if tx is None:
            continue
        bek = [(*b, _linkek(p, rels)) for b, p in ((_bekezdes(p), p) for p in tx.findall(A + "p")) if b[0]]
        if not bek:
            continue
        if ph_tipus in CIM and terulet == "torzs":
            szint = 0 if (ph_tipus == "ctrTitle" and elso_dia) else 1
            cimek.append(Elem("cimsor", " ".join(b[0] for b in bek), szint=szint, oldal=oldal, terulet=terulet,
                              betumeret=bek[0][2], felkover=bek[0][3], csoport=csoport))
            continue
        if terulet == "jegyzet" and ph_tipus not in ("body", None):
            continue  # a jegyzetoldal diaképe, oldalszáma
        felsorolas = ph_tipus in ("body", "obj") and terulet == "torzs"
        for szoveg, lvl, meret, felkover, linkek in bek:
            tobbi.append(Elem("bekezdes", szoveg, oldal=oldal, terulet=terulet, lista=lvl if felsorolas else None,
                              betumeret=meret, felkover=felkover, csoport=csoport, linkek=linkek or None))
    return cimek + tobbi


def olvas(path, cfg):
    elemek = []
    with zipfile.ZipFile(path) as z:
        pres = ET.fromstring(z.read("ppt/presentation.xml"))
        prels = _rels(z, "ppt/presentation.xml")
        lista = pres.find(P + "sldIdLst")
        diak = [prels[s.get(R + "id")][1] for s in (lista if lista is not None else [])]
        for n, dia in enumerate(diak, start=1):
            dia_rels = _rels(z, dia)
            elemek += _dia(ET.fromstring(z.read(dia)), n, "torzs", n == 1, dia_rels)
            for tipus, cel in dia_rels.values():
                if tipus == "notesSlide":
                    elemek += _dia(ET.fromstring(z.read(cel)), n, "jegyzet", False)
        modositva = _modositva(z)
    return elemek, {"oldal_ismert": True, "oldal_nev": "dia", "modositva": modositva}
