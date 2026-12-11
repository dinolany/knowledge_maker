"""DOCX olvasó (csak standard könyvtár). Elemek: címsor, bekezdés, táblázat; élőfej, élőláb.

Címsor: a stílus a config.json heading_styles-ban (stílusazonosító vagy -név), vagy a bekezdésnek / a stílusának
vázlatszintje van (így a magyar és az angol Word címsorstílusait is felismeri), vagy (ha be van kapcsolva)
számozott rövid sor ('2.1 Hatály').

Oldalszám: a Word mentéskor jelöli, hol tört oldalt (lastRenderedPageBreak); ha ilyen nincs, a kézi oldaltörések
számítanak. Ha egyik sincs (pl. programmal készült fájl), az oldalszám nem ismert.
"""
import re
import zipfile
from xml.etree import ElementTree as ET

from eszkoztar.elem import Elem

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
NUM_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(\S.*)$")


def _text(el):
    out = []
    for node in el.iter():
        if node.tag == W + "t":
            out.append(node.text or "")
        elif node.tag in (W + "tab", W + "br"):
            out.append(" ")
    return re.sub(r"\s+", " ", "".join(out)).strip()


_MEZO_LINK = re.compile(r'HYPERLINK\s+"([^"]+)"')
_MEZO_TOOLTIP = re.compile(r'\\o\s+"([^"]*)"')  # HYPERLINK "cél" \o "tooltip"


def _linkek(el, linkcel):
    """A bekezdés hivatkozásai: [{cim, szoveg, tooltip}]: a w:hyperlink elemek (a cél a kapcsolatokból, a tooltip a
    w:tooltip) és a HYPERLINK mezőkódok (pl. HYPERLINK "mailto:x@y.hu" \\o "tooltip")."""
    out = []
    for h in el.iter(W + "hyperlink"):
        cel = linkcel.get(h.get(R + "id"))
        if cel:
            out.append({"cim": cel, "szoveg": _text(h), "tooltip": (h.get(W + "tooltip") or "").strip() or None})
    # mezőkód: begin -> instrText (HYPERLINK "cél") -> separate -> a látható szöveg -> end
    kod, latszo, allapot = "", [], None
    for n in el.iter():
        if n.tag == W + "fldChar":
            t = n.get(W + "fldCharType")
            if t == "begin":
                kod, latszo, allapot = "", [], "kod"
            elif t == "separate":
                allapot = "szoveg"
            elif t == "end" and allapot:
                m = _MEZO_LINK.search(kod)
                if m:
                    t = _MEZO_TOOLTIP.search(kod)
                    out.append({"cim": m.group(1), "szoveg": "".join(latszo).strip(),
                                "tooltip": (t.group(1).strip() or None) if t else None})
                allapot = None
        elif n.tag == W + "instrText" and allapot == "kod":
            kod += n.text or ""
        elif n.tag == W + "t" and allapot == "szoveg":
            latszo.append(n.text or "")
    return out


def _cell_text(tc):
    return " ".join(t for t in (_text(p) for p in tc.iter(W + "p")) if t)


def _igaz(el):
    return el is not None and el.get(W + "val", "true") not in ("0", "false", "off")


def _stilusok(z):
    """{stílusazonosító: (név, vázlatszint vagy None)} a styles.xml-ből, az öröklést (basedOn) követve."""
    try:
        root = ET.fromstring(z.read("word/styles.xml"))
    except KeyError:
        return {}
    nyers = {}
    for s in root.iter(W + "style"):
        sid = s.get(W + "styleId")
        nev = s.find(W + "name")
        ol = s.find(f"{W}pPr/{W}outlineLvl")
        alap = s.find(W + "basedOn")
        nyers[sid] = (nev.get(W + "val") if nev is not None else sid,
                      int(ol.get(W + "val")) if ol is not None else None,
                      alap.get(W + "val") if alap is not None else None)
    out = {}
    for sid, (nev, ol, alap) in nyers.items():
        seen = {sid}
        while ol is None and alap in nyers and alap not in seen:
            seen.add(alap)
            ol, alap = nyers[alap][1], nyers[alap][2]
        out[sid] = (nev, ol)
    return out


def _szint(style, style_nev, outline, szoveg, cfg):
    hs = cfg.get("heading_styles", {})
    if style in hs:
        return hs[style]
    if style_nev in hs:
        return hs[style_nev]
    if outline is not None and outline < 9:
        return outline + 1
    if cfg.get("numbered_heading_fallback"):
        m = NUM_RE.match(szoveg)
        if m and len(szoveg) <= 80 and not szoveg.endswith("."):
            return len(m.group(1).split("."))
    return None


def _blokkok(parent):
    """A törzs bekezdései és táblázatai sorrendben; a tartalomvezérlők (pl. borítólap) belsejével együtt."""
    for el in parent:
        if el.tag in (W + "p", W + "tbl"):
            yield el
        elif el.tag in (W + "sdt", W + "customXml"):
            yield from _blokkok(el.find(W + "sdtContent") if el.tag == W + "sdt" else el)


def _oldaltores(el, renderelt):
    """(előtte, utána): hány oldaltörés van az elem első szövege előtt és után."""
    elotte = utana = 0
    volt_szoveg = False
    for node in el.iter():
        if node.tag == W + "t" and (node.text or "").strip():
            volt_szoveg = True
        tores = (node.tag == W + "lastRenderedPageBreak") if renderelt else \
            (node.tag == W + "br" and node.get(W + "type") == "page") or node.tag == W + "pageBreakBefore"
        if tores:
            if volt_szoveg:
                utana += 1
            else:
                elotte += 1
    return elotte, utana


def _elemek(parent, cfg, stilusok, terulet, renderelt, oldal_kezdet=1, linkcel=None):
    out, oldal, tores_volt, linkcel = [], oldal_kezdet, False, linkcel or {}
    for el in _blokkok(parent):
        elotte, utana = _oldaltores(el, renderelt) if terulet == "torzs" else (0, 0)
        oldal += elotte
        tores_volt |= bool(elotte or utana)
        if el.tag == W + "tbl":
            trs = [tr for tr in el.findall(W + "tr") if any(_cell_text(tc).strip() for tc in tr.findall(W + "tc"))]
            rows = [[_cell_text(tc) for tc in tr.findall(W + "tc")] for tr in trs]
            linkek = [{**l, "sor": ri, "oszlop": ci} for ri, tr in enumerate(trs)
                      for ci, tc in enumerate(tr.findall(W + "tc")) for l in _linkek(tc, linkcel)]
            if rows:
                out.append(Elem("tablazat", "\n".join(" | ".join(r) for r in rows), oldal=oldal, terulet=terulet,
                                sorok=rows, linkek=linkek or None))
        else:
            szoveg = _text(el)
            if szoveg:
                ppr = el.find(W + "pPr")
                style, outline, lista = "", None, None
                if ppr is not None:
                    ps = ppr.find(W + "pStyle")
                    style = ps.get(W + "val", "") if ps is not None else ""
                    ol = ppr.find(W + "outlineLvl")
                    outline = int(ol.get(W + "val", "9")) if ol is not None else None
                    num = ppr.find(W + "numPr")
                    if num is not None and num.find(W + "ilvl") is not None:
                        lista = int(num.find(W + "ilvl").get(W + "val", "0"))
                    elif num is not None:
                        lista = 0
                style_nev, style_ol = stilusok.get(style, (style, None))
                futasok = [r for r in el.iter(W + "r") if "".join(t.text or "" for t in r.iter(W + "t")).strip()]
                felkover = bool(futasok) and all(_igaz(r.find(f"{W}rPr/{W}b")) for r in futasok)
                meretek = [int(sz.get(W + "val")) / 2 for r in futasok for sz in r.iter(W + "sz") if sz.get(W + "val")]
                szint = _szint(style, style_nev, outline if outline is not None else style_ol, szoveg, cfg)
                out.append(Elem("cimsor" if szint is not None else "bekezdes", szoveg, szint=szint, oldal=oldal,
                                terulet=terulet, stilus=style_nev or style, felkover=felkover, lista=lista,
                                betumeret=max(meretek) if meretek else None, linkek=_linkek(el, linkcel) or None))
        oldal += utana
    return out, tores_volt


def _modositva(z):
    try:
        root = ET.fromstring(z.read("docProps/core.xml"))
    except KeyError:
        return None
    el = root.find("{http://purl.org/dc/terms/}modified")
    return el.text[:10] if el is not None and el.text else None


def olvas(path, cfg):
    with zipfile.ZipFile(path) as z:
        nyers = z.read("word/document.xml")
        renderelt = b"lastRenderedPageBreak" in nyers
        stilusok = _stilusok(z)
        body = ET.fromstring(nyers).find(W + "body")
        try:
            rels = ET.fromstring(z.read("word/_rels/document.xml.rels"))
        except KeyError:
            rels = None
        linkcel = {r.get("Id"): r.get("Target") for r in (rels if rels is not None else [])
                   if r.get("Type", "").endswith("/hyperlink")}
        elemek, tores_volt = _elemek(body, cfg, stilusok, "torzs", renderelt, linkcel=linkcel)
        # élőfej / élőláb: a dokumentum kapcsolatai közül (első oldali, páros, alap változat is)
        latott = set()
        for rel in (rels if rels is not None else []):
            tipus = rel.get("Type", "").rsplit("/", 1)[-1]
            if tipus not in ("header", "footer"):
                continue
            try:
                root = ET.fromstring(z.read("word/" + rel.get("Target").lstrip("/").removeprefix("word/")))
            except KeyError:
                continue
            for e in _elemek(root, cfg, stilusok, "elofej" if tipus == "header" else "elolab", False)[0]:
                if (e.terulet, e.szoveg) not in latott:
                    latott.add((e.terulet, e.szoveg))
                    e.oldal = None
                    if e.cimsor:  # élőfejben nincs fejezet
                        e.tipus, e.szint = "bekezdes", None
                    elemek.append(e)
        modositva = _modositva(z)
    if not tores_volt:
        for e in elemek:
            e.oldal = None
    return elemek, {"oldal_ismert": tores_volt, "oldal_nev": "oldal", "modositva": modositva}


def read_modified(path):
    """A Word/PowerPoint fájl saját metaadatából az utolsó módosítás dátuma (docProps/core.xml)."""
    try:
        with zipfile.ZipFile(path) as z:
            return _modositva(z)
    except (zipfile.BadZipFile, ET.ParseError):
        return None
