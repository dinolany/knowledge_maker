"""Excel (.xlsx, .xlsm) olvasó, csak standard könyvtárral; pl. a BIC mátrix-exportjához.

Munkalaponként (a rejtett munkalapok nélkül):
  címsor (1. szint)  a munkalap neve; így doc.szakasz("Mátrix") a munkalap tartalma
  táblázat           a munkalap kitöltött területe; az üres sorok tagolják külön táblázatokra
Az 'oldal' a munkalap sorszáma. Az egyesített cellák értéke az egyesítés minden cellájába bekerül (így a több
soros fejléc, pl. az objektumtípus az entitások fölött, oszloponként is ott van). A dátumformátumú cella
'ÉÉÉÉ.HH.NN.' alakban jön. A táblázat 'origo' mezője a bal felső cella (sor, oszlop), ebből lesz a cellacím a
helyben (pl. 'Mátrix munkalap, D7 cella').

Elemi eszköz a mátrixhoz: t.matrix(fejlec_sorok=2, cimke_oszlopok=2) (eszkoztar/elem.py).
Kimutatás (pivot tábla, pl. a BIC Matrix Report „Matrix” munkalapja): az értékeit az Excel megnyitáskor számolja,
a fájlban jellemzően nincsenek benne; ezt figyelmeztetés jelzi, a forrás-munkalap nevével (BIC-nél „Data”: lapos
táblázat, soronként egy tevékenység és egy hozzá kapcsolt objektum -> t.sorok_szotar / t.oszlop).
Korlát: a képleteknek az Excel által utoljára elmentett értéke jön (újraszámolás nincs); a régi .xls-t nem olvassa.
"""
import datetime
import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET

from eszkoztar.elem import Elem
from eszkoztar.olvaso_docx import _modositva

S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
DATUM_FORMATUMOK = set(range(14, 23)) | {45, 46, 47}
_CELLA = re.compile(r"([A-Z]+)(\d+)")


def oszlop_betu(i):
    """0 -> A, 25 -> Z, 26 -> AA."""
    s = ""
    i += 1
    while i:
        i, m = divmod(i - 1, 26)
        s = chr(65 + m) + s
    return s


def _oszlop_index(betu):
    n = 0
    for ch in betu:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _cella_poz(ref):
    m = _CELLA.match(ref)
    return int(m.group(2)) - 1, _oszlop_index(m.group(1))


def _megosztott(z):
    try:
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    except KeyError:
        return []
    return ["".join(t.text or "" for t in si.iter(S + "t")) for si in root.findall(S + "si")]


def _datum_stilusok(z):
    """A cellastílusok sorszámai, amelyek dátumot formáznak."""
    try:
        root = ET.fromstring(z.read("xl/styles.xml"))
    except KeyError:
        return set()
    sajat = {int(f.get("numFmtId")) for f in root.iter(S + "numFmt")
             if re.search(r"(y|yy|d|dd|m{1,2}[^a-z]*d|é|nn)", (f.get("formatCode") or "").lower().replace('"', ""))
             and not re.fullmatch(r"[0#,.%\s]+", f.get("formatCode") or "")}
    xfs = root.find(S + "cellXfs")
    return {i for i, xf in enumerate(xfs if xfs is not None else [])
            if int(xf.get("numFmtId", "0")) in DATUM_FORMATUMOK | sajat}


def _ertek(c, megosztott, datum_stilus):
    t = c.get("t")
    if t == "inlineStr":
        return "".join(x.text or "" for x in c.iter(S + "t"))
    v = c.find(S + "v")
    if v is None or v.text is None:
        return ""
    if t == "s":
        return megosztott[int(v.text)]
    if t == "b":
        return "IGAZ" if v.text == "1" else "HAMIS"
    if t in ("str", "e"):
        return v.text
    if int(c.get("s", "0")) in datum_stilus:
        try:
            d = datetime.date(1899, 12, 30) + datetime.timedelta(days=float(v.text))
            return f"{d.year}.{d.month:02d}.{d.day:02d}."
        except (ValueError, OverflowError):
            pass
    sz = float(v.text)
    return str(int(sz)) if sz.is_integer() else v.text


def _munkalap(root, megosztott, datum_stilus):
    racs = {}
    for c in root.iter(S + "c"):
        if c.get("r"):
            racs[_cella_poz(c.get("r"))] = re.sub(r"\s+", " ", _ertek(c, megosztott, datum_stilus)).strip()
    racs = {k: v for k, v in racs.items() if v}
    if not racs:
        return racs
    max_r, max_c = max(r for r, _ in racs), max(c for _, c in racs)
    for m in root.iter(S + "mergeCell"):
        a, b = m.get("ref").split(":") if ":" in m.get("ref") else (m.get("ref"), m.get("ref"))
        (r0, c0), (r1, c1) = _cella_poz(a), _cella_poz(b)
        ertek = racs.get((r0, c0), "")
        if not ertek:  # üres egyesítés: nincs mit szétosztani
            continue
        # a kitöltött területen túl nem: az egész oszlopra/sorra szóló egyesítés (A1:A1048576) különben
        # milliónyi cellát járna végig
        for r in range(r0, min(r1, max_r) + 1):
            for c in range(c0, min(c1, max_c) + 1):
                racs[(r, c)] = ertek
    return racs


def _tablak(racs):
    """A kitöltött cellák -> táblázatok: az üres sorok mentén tagolva, mindegyik a saját kitöltött oszlopaival."""
    if not racs:
        return []
    sor_oszlopai = {}
    for r, c in racs:
        sor_oszlopai.setdefault(r, set()).add(c)
    sorok = sorted(sor_oszlopai)
    blokkok, akt = [], [sorok[0]]
    for r in sorok[1:]:
        if r == akt[-1] + 1:
            akt.append(r)
        else:
            blokkok.append(akt)
            akt = [r]
    blokkok.append(akt)
    out = []
    for b in blokkok:
        c0 = min(min(sor_oszlopai[r]) for r in b)
        c1 = max(max(sor_oszlopai[r]) for r in b)
        rows = [[racs.get((r, c), "") for c in range(c0, c1 + 1)] for r in range(b[0], b[-1] + 1)]
        out.append(((b[0], c0), rows))
    return out


def _rels(z, resz):
    """Egy rész (pl. xl/worksheets/sheet1.xml) kapcsolatai: [(típus vége, célútvonal)]."""
    utv = posixpath.join(posixpath.dirname(resz), "_rels", posixpath.basename(resz) + ".rels")
    try:
        root = ET.fromstring(z.read(utv))
    except KeyError:
        return []
    out = []
    for r in root.iter(PR + "Relationship"):
        cel = r.get("Target")
        cel = cel.lstrip("/") if cel.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(resz), cel))
        out.append((r.get("Type").rsplit("/", 1)[-1], cel))
    return out


def _kimutatas_forrasa(z, lap_resz):
    """Ha a munkalapon kimutatás (pivot tábla) van: a forrásadatok munkalapjainak neve (lehet üres lista);
    ha nincs kimutatás: None."""
    pivotok = [c for t, c in _rels(z, lap_resz) if t == "pivotTable"]
    if not pivotok:
        return None
    forras = []
    for pv in pivotok:
        for t, c in _rels(z, pv):
            if t == "pivotCacheDefinition":
                try:
                    ws = ET.fromstring(z.read(c)).find(f"{S}cacheSource/{S}worksheetSource")
                except KeyError:
                    ws = None
                if ws is not None and ws.get("sheet") and ws.get("sheet") not in forras:
                    forras.append(ws.get("sheet"))
    return forras


def olvas(path, cfg):
    elemek, figy = [], []
    with zipfile.ZipFile(path) as z:
        megosztott, datum_stilus = _megosztott(z), _datum_stilusok(z)
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).iter(PR + "Relationship")}
        n = 0
        for sh in wb.iter(S + "sheet"):
            if sh.get("state") in ("hidden", "veryHidden"):
                continue
            cel = rels[sh.get(R + "id")]
            cel = cel.lstrip("/") if cel.startswith("/") else posixpath.normpath(posixpath.join("xl", cel))
            n += 1
            nev = sh.get("name")
            elemek.append(Elem("cimsor", nev, szint=1, oldal=n))
            forras = _kimutatas_forrasa(z, cel)
            if forras is not None:
                figy.append(f"„{nev}” munkalap: kimutatás (pivot tábla); az értékeit az Excel megnyitáskor számolja, "
                            "a fájlban nincsenek benne, vagy nem frissek. Az adatok forrása: "
                            + (", ".join(f"„{f}” munkalap" for f in forras) if forras else "nem derül ki a fájlból"))
            for origo, rows in _tablak(_munkalap(ET.fromstring(z.read(cel)), megosztott, datum_stilus)):
                if len(rows) == 1 and len([c for c in rows[0] if c]) == 1:  # magányos cella: bekezdés
                    elemek.append(Elem("bekezdes", next(c for c in rows[0] if c), oldal=n, origo=origo,
                                       munkalap=nev))
                else:
                    elemek.append(Elem("tablazat", "\n".join(" | ".join(r) for r in rows), oldal=n, sorok=rows,
                                       origo=origo, munkalap=nev))
        modositva = _modositva(z)
    return elemek, {"oldal_ismert": True, "oldal_nev": "munkalap", "modositva": modositva,
                     "figyelmeztetesek": figy}
