"""Tesztdokumentumok az eszköztár formátumaihoz (fejlesztes/mintak/formatumok/): PDF, szkennelt PDF, PPTX, kép, DOCX
oldaltöréssel / élőfejjel / listával / borítólappal. A forrásmappába nem kerülnek, csak a tesztek használják.

  py fejlesztes/mintak/make_formatumok.py
"""
import math
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent / "formatumok"
FONTOK = Path("C:/Windows/Fonts")


# ---------- PDF (szöveges), kézzel: Helvetica, WinAnsi kódolás ----------

def _pdf_szoveg(s):
    out = []
    for b in s.encode("cp1252"):
        ch = chr(b)
        if ch in "()\\":
            out.append("\\" + ch)
        elif b > 126:
            out.append("\\%03o" % b)
        else:
            out.append(ch)
    return "(" + "".join(out) + ")"


def _t(x, y, s, meret=10, felkover=False):
    return f"BT /{'F2' if felkover else 'F1'} {meret} Tf {x} {y} Td {_pdf_szoveg(s)} Tj ET"


def _tf(x, y, s, meret=10, felkover=False, szog=90):
    """Elforgatott szöveg (szog fokban, az óramutatóval ellentétesen): 90 = alulról felfelé, 270 = felülről lefelé."""
    c, si = round(math.cos(math.radians(szog)), 6), round(math.sin(math.radians(szog)), 6)
    return f"BT /{'F2' if felkover else 'F1'} {meret} Tf {c} {si} {-si} {c} {x} {y} Tm {_pdf_szoveg(s)} Tj ET"


def _vonal(x1, y1, x2, y2):
    return f"0.5 w {x1} {y1} m {x2} {y2} l S"


def pdf_szabalyzat(path):
    fej = _t(72, 815, "Teszt Kft. – Minta", 8)
    oldal1 = [fej,
              _t(72, 740, "Iratkezelési szabályzat", 20, True),
              _t(72, 712, "Azonosító: SZ-TESZT-01"),
              _t(72, 698, "Hatályba lépés: 2025. március 1."),
              _t(72, 684, "Verzió: 2.0"),
              _t(72, 650, "1. Hatály", 14, True),
              _t(72, 630, "A szabályzat hatálya kiterjed a társaság valamennyi munkavállalójára"),
              _t(72, 616, "és a megbízottakra."),
              _t(72, 585, "2. Iktatás", 14, True),
              _t(72, 565, "Az iratot 5 munkanapon belül iktatni kell."),
              _t(72, 545, "• Papír alapú irat: 5 munkanap"),
              _t(72, 531, "• Elektronikus irat: 2 munkanap"),
              _t(280, 30, "1/2. oldal", 8)]
    tabla = [_vonal(72, y, 520, y) for y in (740, 720, 700, 680)] + [_vonal(x, 680, x, 740) for x in (72, 300, 520)]
    oldal2 = [fej, _t(72, 770, "3. Szerepkörök", 14, True), *tabla,
              _t(78, 726, "Folyamat", 10, True), _t(306, 726, "Végrehajtó", 10, True),
              _t(78, 706, "Iratkezelés"), _t(306, 706, "Titkárság (Kovács Anna)"),
              _t(78, 686, "Archiválás"), _t(306, 686, "Irattáros"),
              _t(72, 650, "A táblázat a szerepköröket tartalmazza."),
              _t(280, 30, "2/2. oldal", 8)]
    objs = {1: "<< /Type /Catalog /Pages 2 0 R >>", 2: "<< /Type /Pages /Kids [5 0 R 7 0 R] /Count 2 >>",
            3: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            4: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"}
    for page_id, tartalom in ((5, oldal1), (7, oldal2)):
        stream = "\n".join(tartalom).encode("latin-1")
        objs[page_id] = ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                         f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {page_id + 1} 0 R >>")
        objs[page_id + 1] = stream
    out, offs = bytearray(b"%PDF-1.4\n"), {}
    for i in sorted(objs):
        offs[i] = len(out)
        o = objs[i]
        if isinstance(o, bytes):
            out += f"{i} 0 obj\n<< /Length {len(o)} >>\nstream\n".encode() + o + b"\nendstream\nendobj\n"
        else:
            out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offs[i]:010d} 00000 n \n".encode() for i in sorted(objs))
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info << /ModDate (D:20250215120000) >> >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def pdf_irasa(path, oldalak, linkek=None):
    """Egyszerű szöveges PDF: oldalanként a tartalom (a _t / _vonal parancsok listája), A4, Helvetica.
    linkek: {oldal index: [((x0, y0, x1, y1), "mailto:...")]} hivatkozás-annotációk (PDF-koordinátában)."""
    linkek = linkek or {}
    kids = " ".join(f"{5 + 2 * i} 0 R" for i in range(len(oldalak)))
    objs = {1: "<< /Type /Catalog /Pages 2 0 R >>", 2: f"<< /Type /Pages /Kids [{kids}] /Count {len(oldalak)} >>",
            3: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            4: "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"}
    for i, tartalom in enumerate(oldalak):
        page_id = 5 + 2 * i
        annots = "".join(f"<< /Type /Annot /Subtype /Link /Rect [{x0} {y0} {x1} {y1}] /Border [0 0 0] "
                         f"/A << /S /URI /URI ({uri}) >> >>" for (x0, y0, x1, y1), uri in linkek.get(i, []))
        objs[page_id] = ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                         f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {page_id + 1} 0 R"
                         + (f" /Annots [{annots}]" if annots else "") + " >>")
        objs[page_id + 1] = "\n".join(tartalom).encode("latin-1")
    out, offs = bytearray(b"%PDF-1.4\n"), {}
    for i in sorted(objs):
        offs[i] = len(out)
        o = objs[i]
        if isinstance(o, bytes):
            out += f"{i} 0 obj\n<< /Length {len(o)} >>\nstream\n".encode() + o + b"\nendstream\nendobj\n"
        else:
            out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offs[i]:010d} 00000 n \n".encode() for i in sorted(objs))
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R /Info << /ModDate (D:20250301120000) >> >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def pdf_one_pager(path):
    """PPT-ből generált PDF one pager: két hasáb egymás mellett (balra az összefoglaló, jobbra a kontakt), így az
    egy magasságban lévő sorok nem olvadhatnak össze."""
    bal = ["A folyamat a beérkezett szállítói számlák befogadását,",
           "vizsgálatát és rögzítését írja le a kifizetésig.",
           "A számla a pénzügyi rendszerbe kerül, ahol a",
           "költséghely-gazda jóváhagyja."]
    tartalom = [_t(40, 790, "Számlabefogadás – One pager", 18, True),
                _t(40, 740, "Összefoglaló", 12, True), _t(330, 740, "Kontakt:", 12, True),
                *[_t(40, 722 - 14 * i, s) for i, s in enumerate(bal)],
                _t(330, 722, "Fekete Lili – Pénzügyi igazgató"),
                _t(330, 708, "fekete.lili@pelda.hu | +36 30 123 4567"),
                _t(330, 680, "Számlázási csoport"),  # csoport: az e-mail-cím csak a link mögött van
                _t(330, 640, "Rendszer: SAP", 10)]
    pdf_irasa(path, [tartalom], {0: [((328, 676, 430, 690), "mailto:szamlazas@pelda.hu")]})


# ---------- kép és szkennelt PDF (Pillow, valódi betűkészlettel) ----------

def _kep(sorok, meret=(1240, 1754)):
    img = Image.new("RGB", meret, "white")
    d = ImageDraw.Draw(img)
    y = 120
    for szoveg, px, felkover, kihagyas in sorok:
        f = ImageFont.truetype(str(FONTOK / ("arialbd.ttf" if felkover else "arial.ttf")), px)
        d.text((120, y), szoveg, font=f, fill="black")
        y += int(px * 1.5) + kihagyas
    return img


def kep_feljegyzes(path):
    _kep([("Feljegyzés", 64, True, 30),
          ("Tárgy: Selejtezési határidő", 30, False, 0),
          ("Kelt: 2025. október 7.", 30, False, 40),
          ("A lejárt iratokat évente egyszer, december 31-ig kell selejtezni.", 30, False, 0),
          ("A selejtezésről jegyzőkönyv készül.", 30, False, 0)], (1600, 900)).save(path)


def pdf_szkennelt(path):
    _kep([("Iratkezelési szabályzat", 60, True, 30),
          ("Azonosító: SZ-TESZT-03", 30, False, 0),
          ("Hatályba lépés: 2025.06.01.", 30, False, 40),
          ("1. Hatály", 44, True, 10),
          ("A szabályzat minden munkavállalóra vonatkozik.", 30, False, 0)]).save(path, "PDF", resolution=150)


# ---------- PPTX (minimális, kézzel) ----------

_A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
_P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
_R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def _sp(ph, bekezdesek):
    ph_xml = f'<p:ph type="{ph}"/>' if ph else ""
    ps = "".join(f'<a:p><a:pPr lvl="{lvl}"/><a:r><a:rPr lang="hu-HU" sz="{sz}"/><a:t>{t}</a:t></a:r></a:p>'
                 for t, lvl, sz in bekezdesek)
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="x"/><p:cNvSpPr/><p:nvPr>{ph_xml}</p:nvPr></p:nvSpPr>'
            f'<p:spPr/><p:txBody><a:bodyPr/>{ps}</p:txBody></p:sp>')


def _tbl(sorok):
    trs = "".join("<a:tr>" + "".join(f"<a:tc><a:txBody><a:bodyPr/><a:p><a:r><a:t>{c}</a:t></a:r></a:p></a:txBody></a:tc>"
                                      for c in r) + "</a:tr>" for r in sorok)
    return ('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="9" name="t"/><p:cNvGraphicFramePr/><p:nvPr/>'
            f'</p:nvGraphicFramePr><p:xfrm/><a:graphic><a:graphicData><a:tbl>{trs}</a:tbl></a:graphicData></a:graphic>'
            '</p:graphicFrame>')


def _dia(alakzatok):
    return (f'<?xml version="1.0" encoding="UTF-8"?><p:sld {_A} {_P} {_R}><p:cSld><p:spTree>'
            f'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
            f'{"".join(alakzatok)}</p:spTree></p:cSld></p:sld>')


def pptx_kepzes(path):
    diak = [_dia([_sp("ctrTitle", [("Adatvédelmi képzés", 0, 4400)]), _sp("subTitle", [("2025. tavasz", 0, 2000)])]),
            _dia([_sp("title", [("Hatály", 0, 3200)]),
                  _sp("body", [("A szabályzat hatálya: minden munkavállaló", 0, 2000),
                               ("Kivétel: külső alvállalkozók", 1, 1800)]),
                  _tbl([["Szerepkör", "Személy"], ["Adatvédelmi tisztviselő", "Dr. Balogh Réka"]])]),
            _dia([_sp("title", [("Határidők", 0, 3200)]), _sp("body", [("Incidens bejelentése: 72 óra", 0, 2000)])])]
    jegyzet = (f'<?xml version="1.0" encoding="UTF-8"?><p:notes {_A} {_P} {_R}><p:cSld><p:spTree>'
               f'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
               f'{_sp("sldImg", [])}{_sp("body", [("Előadói jegyzet: a 72 óra naptári nap szerint értendő.", 0, 1200)])}'
               '</p:spTree></p:cSld></p:notes>')
    rels = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("ppt/presentation.xml", f'<?xml version="1.0" encoding="UTF-8"?><p:presentation {_P} {_R}><p:sldIdLst>'
                   + "".join(f'<p:sldId id="{256 + i}" r:id="rId{i}"/>' for i in range(1, 4)) + "</p:sldIdLst></p:presentation>")
        z.writestr("ppt/_rels/presentation.xml.rels", rels + "".join(
            f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" '
            f'Target="slides/slide{i}.xml"/>' for i in range(1, 4)) + "</Relationships>")
        for i, d in enumerate(diak, start=1):
            z.writestr(f"ppt/slides/slide{i}.xml", d)
        z.writestr("ppt/slides/_rels/slide3.xml.rels", rels + '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide3.xml"/></Relationships>')
        z.writestr("ppt/notesSlides/notesSlide3.xml", jegyzet)


def pptx_irasa(path, diak, linkek=None):
    """Egyszerű PPTX a megadott diákkal (a _dia(...) kimenetei). linkek: {dia sorszáma: {rId: "mailto:..."}}."""
    linkek = linkek or {}
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("ppt/presentation.xml", f'<?xml version="1.0" encoding="UTF-8"?><p:presentation {_P} {_R}><p:sldIdLst>'
                   + "".join(f'<p:sldId id="{256 + i}" r:id="rId{i}"/>' for i in range(1, len(diak) + 1))
                   + "</p:sldIdLst></p:presentation>")
        z.writestr("ppt/_rels/presentation.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns='
                   '"http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
                       f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                       f'slide" Target="slides/slide{i}.xml"/>' for i in range(1, len(diak) + 1)) + "</Relationships>")
        for i, d in enumerate(diak, start=1):
            z.writestr(f"ppt/slides/slide{i}.xml", d)
            if linkek.get(i):
                z.writestr(f"ppt/slides/_rels/slide{i}.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships '
                           'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
                               f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                               f'relationships/hyperlink" Target="{cel}" TargetMode="External"/>'
                               for rid, cel in linkek[i].items()) + "</Relationships>")


def _sp_linkkel(sorok):
    """Szövegdoboz, amelynek soraiban hivatkozás is lehet: [[(szöveg, rId vagy None[, tooltip]), ...], ...]."""
    def hl(rid, tt=None):
        return (f'<a:hlinkClick r:id="{rid}"' + (f' tooltip="{tt}"' if tt else "") + "/>") if rid else ""
    ps = "".join("<a:p>" + "".join(
        f'<a:r><a:rPr lang="hu-HU" sz="1200">' + hl(*x[1:]) + f"</a:rPr><a:t>{x[0]}</a:t></a:r>"
        for x in sor) + "</a:p>" for sor in sorok)
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="3" name="y"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr/><p:txBody><a:bodyPr/>{ps}</p:txBody></p:sp>')


def pptx_one_pager(path):
    """One pager PPTX: a „Kontakt” címke KÜLÖN szövegdobozban, a kontaktok a következő dobozban, soronként
    (név (szerepkör), e-mail, telefon); utána egy másik doboz, ami már nem kontakt."""
    pptx_irasa(path, [_dia([
        _sp("title", [("Change Management – One pager", 0, 2800)]),
        _sp(None, [("Összefoglaló", 0, 1600),
                   ("A változtatások igénylésének, jóváhagyásának és bevezetésének folyamata.", 0, 1200)]),
        _sp(None, [("Kontakt", 0, 1600)]),
        _sp(None, [("Kovács Béla (Change manager)", 0, 1200), ("E-mail: kovacs.bela@pelda.hu", 0, 1200),
                   ("Tel: +36 1 234 5678", 0, 1200), ("Nagy Éva", 0, 1200), ("nagy.eva@pelda.hu", 0, 1200)]),
        _sp(None, [("Kulcsrendszer: ServiceNow", 0, 1200)]),
        # csoport: a megnevezés fölötte, a látható cím a link mögötti címtől eltér (Kontakt_ előtag)
        _sp_linkkel([[("Change Advisory Board", None)], [("Kontakt_cab@pelda.hu", "rId7")]]),
        # csoport: a cím csak a link mögött van, a látható szöveg a megnevezés
        _sp_linkkel([[("Hibabejelentés: ", None), ("Service Desk", "rId8", "IT Service Desk – hibabejelentés")]]),
    ])], {1: {"rId7": "mailto:cab@pelda.hu", "rId8": "mailto:servicedesk@pelda.hu?subject=Change"}})


# ---------- DOCX: oldaltörés, élőfej/élőláb, lista, borítólap (tartalomvezérlő), saját címsorstílus ----------

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' + _R


def _wp(t, style=None, num=None, br=False, bold=False):
    ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") + (
        f'<w:numPr><w:ilvl w:val="{num}"/><w:numId w:val="1"/></w:numPr>' if num is not None else "")
    rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return (f"<w:p><w:pPr>{ppr}</w:pPr>" + ('<w:r><w:br w:type="page"/></w:r>' if br else "")
            + f"<w:r>{rpr}<w:t xml:space=\"preserve\">{t}</w:t></w:r></w:p>")


def docx_oldaltores(path):
    body = (
        "<w:sdt><w:sdtPr/><w:sdtContent>" + _wp("Adatkezelési tájékoztató", "Title")
        + _wp("Azonosító: SZ-TESZT-02") + "</w:sdtContent></w:sdt>"
        + _wp("1. Hatály", "Heading1") + _wp("A tájékoztató az ügyfelekre vonatkozik.")
        + "<w:tbl>" + "".join(f"<w:tr><w:tc>{_wp(a)}</w:tc><w:tc>{_wp(b)}</w:tc></w:tr>"
                              for a, b in (("Hatályba lépés", "2025.01.15."), ("Felelős", "Adatvédelmi tisztviselő")))
        + "</w:tbl>"
        + _wp("2. Kezelt adatok", "SajatFejezet", br=True)
        + _wp("Név", num=0) + _wp("E-mail cím", num=0) + _wp("Céges e-mail cím", num=1)
        + _wp("Megőrzési idő: 5 év", bold=True))
    styles = (f'<?xml version="1.0" encoding="UTF-8"?><w:styles {_W}>'
              '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>'
              '<w:style w:type="paragraph" w:styleId="SajatFejezet"><w:name w:val="Saját fejezet"/><w:basedOn w:val="Heading1"/></w:style>'
              "</w:styles>")
    rels = ('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>'
            "</Relationships>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:document {_W}><w:body>{body}</w:body></w:document>')
        z.writestr("word/styles.xml", styles)
        z.writestr("word/_rels/document.xml.rels", rels)
        z.writestr("word/header1.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:hdr {_W}>{_wp("Bizalmas – belső használatra")}</w:hdr>')
        z.writestr("word/footer1.xml", f'<?xml version="1.0" encoding="UTF-8"?><w:ftr {_W}>{_wp("Teszt Kft.")}</w:ftr>')


# ---------- Visio (VSDX): folyamatábra sávokkal (keresztfunkciós) ----------

_V = 'xmlns="http://schemas.microsoft.com/office/visio/2012/main" ' + _R


def _vshape(sid, master, szoveg="", pin=None, meret=None):
    cellak = ""
    if pin:
        cellak += f'<Cell N="PinX" V="{pin[0]}"/><Cell N="PinY" V="{pin[1]}"/>'
    if meret:
        cellak += f'<Cell N="Width" V="{meret[0]}"/><Cell N="Height" V="{meret[1]}"/>'
    return f'<Shape ID="{sid}" Type="Shape" Master="{master}">{cellak}' + (f"<Text>{szoveg}</Text>" if szoveg else "") + "</Shape>"


def vsdx_folyamat(path):
    masters = [("1", "Process", "Folyamat"), ("2", "Decision", "Döntés"), ("3", "Start/End", "Kezdet/vég"),
               ("4", "Dynamic connector", "Dinamikus összekötő"), ("5", "Swimlane", "Sáv")]
    alakzatok = [_vshape(20, 5, "Pénzügyi csoport", (4.25, 7), (8.5, 2)), _vshape(21, 5, "Gazdasági igazgató", (4.25, 4.5), (8.5, 3)),
                 _vshape(1, 3, "Számla beérkezik", (1, 7)), _vshape(2, 1, "Számla iktatása", (3, 7)),
                 _vshape(3, 2, "Egyezik a megrendeléssel?", (5, 7)), _vshape(4, 1, "Utalás jóváhagyása", (5, 4.5)),
                 _vshape(5, 1, "Visszaküldés a szállítónak", (7, 7)),
                 _vshape(10, 4), _vshape(11, 4), _vshape(12, 4, "igen"), _vshape(13, 4, "nem")]
    kapcs = [(10, 1, 2), (11, 2, 3), (12, 3, 4), (13, 3, 5)]
    connects = "".join(f'<Connect FromSheet="{k}" FromCell="BeginX" ToSheet="{a}"/><Connect FromSheet="{k}" FromCell="EndX" ToSheet="{b}"/>'
                       for k, a, b in kapcs)
    lap1 = f'<?xml version="1.0" encoding="UTF-8"?><PageContents {_V}><Shapes>{"".join(alakzatok)}</Shapes><Connects>{connects}</Connects></PageContents>'
    lap2 = f'<?xml version="1.0" encoding="UTF-8"?><PageContents {_V}><Shapes>{_vshape(1, 1, "Háttér logó")}</Shapes></PageContents>'
    rels = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("visio/masters/masters.xml", f'<?xml version="1.0" encoding="UTF-8"?><Masters {_V}>'
                   + "".join(f'<Master ID="{i}" NameU="{u}" Name="{n}"/>' for i, u, n in masters) + "</Masters>")
        z.writestr("visio/pages/pages.xml", f'<?xml version="1.0" encoding="UTF-8"?><Pages {_V}>'
                   '<Page ID="0" NameU="Szamlabefogadas" Name="Számlabefogadás"><Rel r:id="rId1"/></Page>'
                   '<Page ID="1" NameU="Hatter" Name="Háttér" Background="1"><Rel r:id="rId2"/></Page></Pages>')
        z.writestr("visio/pages/_rels/pages.xml.rels", rels
                   + '<Relationship Id="rId1" Type="http://schemas.microsoft.com/visio/2010/relationships/page" Target="page1.xml"/>'
                   + '<Relationship Id="rId2" Type="http://schemas.microsoft.com/visio/2010/relationships/page" Target="page2.xml"/>'
                   + "</Relationships>")
        z.writestr("visio/pages/page1.xml", lap1)
        z.writestr("visio/pages/page2.xml", lap2)


# ---------- HTML: folyamatmodellező-export jellegű oldal (Windows-1250 kódolással) ----------

def html_export(path):
    html = """<!DOCTYPE html><html><head><meta charset="windows-1250"><title>Számlabefogadás – folyamatleírás</title>
<style>body { font-family: Arial }</style><script>var menu = "Kezdőlap";</script></head><body>
<nav><ul><li>Kezdőlap</li><li>Folyamatok</li></ul></nav>
<header>Folyamatmodell-export</header>
<h1>Számlabefogadás</h1>
<table class="attr"><tr><th>Folyamatgazda</th><td>Pénzügyi csoportvezető (Tóth Gábor)</td></tr>
<tr><th>Utolsó módosítás</th><td>2025.04.02.</td></tr></table>
<h2>Folyamatábra</h2><img src="abra.png" usemap="#m" alt=""><map name="m">
<area href="#f1" title="Számla iktatása"><area href="#f2" title="Utalás jóváhagyása"></map>
<h2>Lépések</h2><ol><li>A számlát a <b>pénzügyi csoport</b> iktatja.</li>
<li>Egyeztetés<ul><li>a megrendeléssel</li><li>az átvételi jegyzőkönyvvel</li></ul></li><li>Utalás.</li></ol>
<h2>Szereplők</h2><table><tr><th>Szereplő</th><th>Szerep</th></tr><tr><td>Pénzügyi csoport</td><td>Végrehajtó</td></tr></table>
<p><strong>Megjegyzés:</strong> az export automatikus.</p>
<footer>Exportálva: 2025.04.02.</footer></body></html>"""
    path.write_bytes(html.encode("cp1250"))


# ---------- XLSX: BIC-szerű mátrix-export (objektumtípus / entitás fejléc, tevékenység sorok) ----------

_X = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" ' + _R


def _xlap(cellak, egyesitesek=()):
    """cellak: {"A1": "szöveg" | ("dátum", sorszám)}; a szövegek inline sztringek."""
    sorok = {}
    for ref, v in cellak.items():
        sorok.setdefault(int("".join(ch for ch in ref if ch.isdigit())), []).append((ref, v))
    xml = ""
    for r in sorted(sorok):
        cs = ""
        for ref, v in sorok[r]:
            if isinstance(v, tuple):
                cs += f'<c r="{ref}" s="1"><v>{v[1]}</v></c>'
            else:
                cs += f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
        xml += f'<row r="{r}">{cs}</row>'
    m = "".join(f'<mergeCell ref="{e}"/>' for e in egyesitesek)
    return (f'<?xml version="1.0" encoding="UTF-8"?><worksheet {_X}><sheetData>{xml}</sheetData>'
            + (f"<mergeCells>{m}</mergeCells>" if m else "") + "</worksheet>")


def xlsx_bic_matrix(path):
    matrix = _xlap({
        "A1": "Számlabefogadás – folyamatmátrix",
        "A3": "Exportálva:", "B3": ("dátum", 45748),
        "A5": "Objektumtípus", "B5": "Tevékenység", "C5": "Szervezeti egység", "E5": "Dokumentum",
        "C6": "Pénzügyi csoport", "D6": "Gazdasági igazgató", "E6": "Számla",
        "A7": "Tevékenység", "B7": "Számla iktatása", "C7": "végrehajtja", "E7": "létrehozza",
        "B8": "Utalás jóváhagyása", "D8": "jóváhagyja", "E8": "felhasználja",
    }, egyesitesek=("A5:A6", "B5:B6", "C5:D5", "A7:A8"))
    objektumok = _xlap({"A1": "Entitás", "B1": "Objektumtípus",
                        "A2": "Pénzügyi csoport", "B2": "Szervezeti egység",
                        "A3": "Számla", "B3": "Dokumentum"})
    rejtett = _xlap({"A1": "belső segédadat"})
    _xlsx(path, [("Mátrix", matrix, None), ("Objektumok", objektumok, None), ("Segéd", rejtett, "hidden")])


def _xlsx(path, lapok, kimutatasok=(), lap_linkek=None):
    """lapok: [(név, munkalap-XML, állapot)]; kimutatasok: [(munkalap sorszáma 1-től, forrás-munkalap neve)];
    lap_linkek: {munkalap sorszáma 1-től: {rId: külső cél}} (a munkalap hivatkozásainak kapcsolatai)."""
    rels = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    t = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("xl/workbook.xml", f'<?xml version="1.0" encoding="UTF-8"?><workbook {_X}><sheets>'
                   + "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"' + (f' state="{s}"' if s else "") + "/>"
                             for i, (n, _, s) in enumerate(lapok, start=1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", rels + "".join(
            f'<Relationship Id="rId{i}" Type="{t}worksheet" Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(lapok) + 1)) + "</Relationships>")
        z.writestr("xl/styles.xml", f'<?xml version="1.0" encoding="UTF-8"?><styleSheet {_X}><cellXfs count="2">'
                   '<xf numFmtId="0"/><xf numFmtId="14" applyNumberFormat="1"/></cellXfs></styleSheet>')
        for i, (_, lap, _) in enumerate(lapok, start=1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", lap)
        for lap_i, celok in (lap_linkek or {}).items():
            z.writestr(f"xl/worksheets/_rels/sheet{lap_i}.xml.rels", rels + "".join(
                f'<Relationship Id="{rid}" Type="{t}hyperlink" Target="{cel}" TargetMode="External"/>'
                for rid, cel in celok.items()) + "</Relationships>")
        for k, (lap_i, forras) in enumerate(kimutatasok, start=1):
            z.writestr(f"xl/worksheets/_rels/sheet{lap_i}.xml.rels", rels
                       + f'<Relationship Id="rId1" Type="{t}pivotTable" Target="../pivotTables/pivotTable{k}.xml"/></Relationships>')
            z.writestr(f"xl/pivotTables/pivotTable{k}.xml", f'<?xml version="1.0" encoding="UTF-8"?><pivotTableDefinition {_X} name="P{k}"/>')
            z.writestr(f"xl/pivotTables/_rels/pivotTable{k}.xml.rels", rels
                       + f'<Relationship Id="rId1" Type="{t}pivotCacheDefinition" Target="../pivotCache/pivotCacheDefinition{k}.xml"/></Relationships>')
            z.writestr(f"xl/pivotCache/pivotCacheDefinition{k}.xml", f'<?xml version="1.0" encoding="UTF-8"?><pivotCacheDefinition {_X}>'
                       f'<cacheSource type="worksheet"><worksheetSource ref="A1:J4" sheet="{forras}"/></cacheSource></pivotCacheDefinition>')


def xlsx_raci(path):
    """RACI-mátrix egy BIC-ben meg nem rajzolt folyamathoz (szereplők és lépések forrása), a valódi RACI-k
    nehézségeivel: jelmagyarázat-táblázat előtte (nem mátrix), két soros fejléc („Szerepkörök” egyesített cella, alatta
    a nevek), sorszám-oszlop („1.1”), kisbetű és zárójel („i”, „(C)”), üres sor a mátrix közepén (folytatás).
    Alatta hivatkozások: cellára tett (látható szöveg + tooltip), mailto: egy csoport nevén, HYPERLINK() képlet, és
    egy munkafüzeten belüli (nem kell)."""
    c = lambda ref, v: f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    sor = lambda r, *cs: f'<row r="{r}">' + "".join(cs) + "</row>"
    lap = (f'<?xml version="1.0" encoding="UTF-8"?><worksheet {_X}><sheetData>'
           + sor(1, c("A1", "Jelmagyarázat"))
           + sor(2, c("A2", "R"), c("B2", "Felelős (végrehajtja)"))
           + sor(3, c("A3", "A"), c("B3", "Jóváhagyó"))
           + sor(4, c("A4", "C"), c("B4", "Közreműködő"))
           + sor(5, c("A5", "I"), c("B5", "Tájékoztatandó"))
           + sor(7, c("A7", "Biztonsági incidenskezelés – RACI"))
           + sor(8, c("A8", "#"), c("B8", "Tevékenység"), c("C8", "Szerepkörök"))
           + sor(9, c("C9", "Információbiztonsági vezető"), c("D9", "IT üzemeltetés"), c("E9", "Service Desk"))
           + sor(10, c("A10", "1.1"), c("B10", "Incidens bejelentése"), c("D10", "i"), c("E10", "R"))
           + sor(11, c("A11", "1.2"), c("B11", "Incidens kivizsgálása"), c("C11", "A"), c("D11", "R"), c("E11", "I"))
           + sor(13, c("A13", "1.3"), c("B13", "Incidens lezárása"), c("C13", "A/R"), c("D13", "(C)"), c("E13", "I"))
           + sor(15, c("A15", "Kapcsolódó anyagok"))
           + sor(16, c("A16", "Incidenskezelési eljárásrend"), c("B16", "Biztonsági csoport"),
                 '<c r="C16" t="str"><f>HYPERLINK("https://wiki.pelda.hu/incidens","Incidens wiki")</f><v>Incidens wiki</v></c>',
                 c("D16", "Lásd: Data"))
           + '</sheetData><mergeCells><mergeCell ref="C8:E8"/></mergeCells><hyperlinks>'
           '<hyperlink ref="A16" r:id="rId1" tooltip="Az incidenskezelés részletes eljárásrendje"/>'
           '<hyperlink ref="B16" r:id="rId2"/>'
           '<hyperlink ref="D16" location="Data!A1" display="Lásd: Data"/>'
           '</hyperlinks></worksheet>')
    _xlsx(path, [("RACI", lap, None)], lap_linkek={1: {"rId1": "https://pelda.sharepoint.com/sites/it/incidens_eljarasrend.docx",
                                                        "rId2": "mailto:biztonsag@pelda.hu"}})


def pdf_raci(path):
    """RACI-mátrix PDF-ben, RÁCSVONALAK NÉLKÜL (csak a szöveg oszlopai igazítanak), előtte jelmagyarázat-sorok."""
    x = [72, 250, 360, 470]
    sorok = [["Tevékenység", "Jogi osztály", "Ügyfélszolgálat", "Compliance csapat"],
             ["1. Kérelem befogadása", "I", "R", ""],
             ["2. Kérelem kivizsgálása", "R", "", "A"],
             ["3. Válasz megküldése", "C", "R", "A"]]
    tartalom = [_t(72, 790, "Érintetti kérelmek kezelése – RACI", 14, True),
                _t(72, 765, "R = végrehajtja, A = jóváhagyja, C = konzultál, I = tájékoztatják", 9)]
    for i, r in enumerate(sorok):
        tartalom += [_t(x[j], 720 - 22 * i, v, 10, i == 0) for j, v in enumerate(r) if v]
    pdf_irasa(path, [tartalom])


def pdf_raci_forgatott(path, racs=True, szogek=(90, 90, 270, 90), tordelt=False):
    """RACI-mátrix PDF-ben, ELFORGATOTT oszlopfejlécekkel (keskeny szerepkör-oszlopok, a fejléc 90° / 270°-ban);
    racs: rácsvonalakkal (vonalas táblázat) vagy anélkül; tordelt: a két szavas fejléc két forgatott sorban."""
    szerepek = ["Jogi osztály", "Ügyfélszolgálat", "Compliance csapat", "IT üzemeltetés"]
    lepesek = [("1. Kérelem befogadása", ["I", "R", "", ""]), ("2. Kérelem kivizsgálása", ["R", "", "A", "C"]),
               ("3. Válasz megküldése", ["C", "R", "A", ""])]
    x0, w, top, fejm, sm = 272, 24, 740, 110, 18
    t = [_t(72, 790, "Érintetti kérelmek – RACI", 14, True),
         _t(72, 765, "R = végrehajtja, A = jóváhagyja, C = konzultál, I = tájékoztatják", 9)]
    xs = [72, x0] + [x0 + w * (i + 1) for i in range(len(szerepek))]
    ys = [top, top - fejm] + [top - fejm - sm * (i + 1) for i in range(len(lepesek))]
    if racs:
        t += [_vonal(xs[0], y, xs[-1], y) for y in ys] + [_vonal(x, ys[0], x, ys[-1]) for x in xs]
    t.append(_t(76, top - fejm + 5, "Tevékenység", 10, True))
    for i, (sz, g) in enumerate(zip(szerepek, szogek)):
        cx = x0 + w * i + w / 2
        sorok = sz.split(" ", 1) if tordelt and " " in sz else [sz]
        for k, s in enumerate(sorok):
            off = (k - (len(sorok) - 1) / 2) * 10
            t.append(_tf(cx + 3 + off, top - fejm + 4, s, 9, True, 90) if g == 90
                     else _tf(cx - 3 - off, top - 4, s, 9, True, 270))
    for r, (l, betuk) in enumerate(lepesek):
        y = top - fejm - sm * (r + 1) + 5
        t.append(_t(76, y, l, 10))
        t += [_t(x0 + w * i + 9, y, b, 10) for i, b in enumerate(betuk) if b]
    pdf_irasa(path, [t])


def _teglalap(x, y, w, h):
    return f"0.8 w {x} {y} {w} {h} re S"


def pdf_folyamatabra(path):
    """Folyamatábra PDF-be rajzolva (vektorosan, mint egy Visio / BIC PDF-export): két sáv 90°-os szerepkör-
    felirattal, téglalap lépések, rombusz döntés („igen” / „nem” ágakkal), lekerekített kezdet / vég, nyilak
    nyílheggyel, egy megtört nyíl, amely visszavezet egy korábbi lépéshez (hurok)."""
    def sokszog(pts, kitolt=False): return "0.8 w " + " ".join(f"{x} {y} {'m' if i == 0 else 'l'}" for i, (x, y) in enumerate(pts)) + (" h f" if kitolt else " h S")
    def tort(pts): return "0.8 w " + " ".join(f"{x} {y} {'m' if i == 0 else 'l'}" for i, (x, y) in enumerate(pts)) + " S"
    def kerek(x, y, w, h, r=8):
        k = 0.55 * r
        return (f"0.8 w {x + r} {y} m {x + w - r} {y} l {x + w - r + k} {y} {x + w} {y + r - k} {x + w} {y + r} c "
                f"{x + w} {y + h - r} l {x + w} {y + h - r + k} {x + w - r + k} {y + h} {x + w - r} {y + h} c "
                f"{x + r} {y + h} l {x + r - k} {y + h} {x} {y + h - r + k} {x} {y + h - r} c "
                f"{x} {y + r} l {x} {y + r - k} {x + r - k} {y} {x + r} {y} c h S")
    def nyil(pts):  # megtört vonal + nyílhegy a végén
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        d = math.hypot(x2 - x1, y2 - y1); ux, uy = (x2 - x1) / d, (y2 - y1) / d
        b = (x2 - 7 * ux, y2 - 7 * uy)
        return [tort(pts), sokszog([(x2, y2), (b[0] - 3 * uy, b[1] + 3 * ux), (b[0] + 3 * uy, b[1] - 3 * ux)], kitolt=True)]
    def doboz(t, x, y, w, h, szoveg, fajta="p"):
        if fajta == "p": t.append(_teglalap(x, y, w, h))
        elif fajta == "k": t.append(kerek(x, y, w, h))
        else: t.append(sokszog([(x + w / 2, y), (x + w, y + h / 2), (x + w / 2, y + h), (x, y + h / 2)]))
        sorok = szoveg.split("\n")
        for i, s in enumerate(sorok):
            t.append(_t(x + w / 2 - len(s) * 2.2, y + h / 2 + 3 - i * 10 + (len(sorok) - 1) * 5, s, 8))
        return (x, y, w, h)
    t = [_t(60, 800, "Számlabefogadás – folyamatábra", 14, True)]
    # két sáv: Pénzügyi csoport (felső), Gazdasági igazgató (alsó), a felirat 90°-ban a bal szélen
    t += [_teglalap(40, 480, 520, 260), _teglalap(40, 330, 520, 150)]
    t += [_teglalap(40, 480, 22, 260), _teglalap(40, 330, 22, 150)]
    t += [_tf(55, 560, "Pénzügyi csoport", 9, True, 90), _tf(55, 360, "Gazdasági igazgató", 9, True, 90)]
    A = doboz(t, 80, 690, 90, 30, "Számla beérkezik", "k")
    B = doboz(t, 220, 690, 100, 30, "Számla iktatása")
    C = doboz(t, 220, 580, 100, 60, "Egyezik a\nmegrendeléssel?", "d")
    D = doboz(t, 380, 495, 120, 30, "Visszaküldés a\nszállítónak")
    E = doboz(t, 220, 400, 100, 30, "Utalás jóváhagyása")
    F = doboz(t, 400, 400, 80, 30, "Lezárva", "k")
    t += nyil([(170, 705), (220, 705)])
    t += nyil([(270, 690), (270, 640)])
    t += nyil([(320, 610), (440, 610), (440, 525)]); t.append(_t(380, 614, "nem", 8))
    t += nyil([(270, 580), (270, 430)]); t.append(_t(274, 500, "igen", 8))
    t += nyil([(500, 510), (530, 510), (530, 730), (300, 730), (300, 720)])  # hurok: vissza az iktatáshoz
    t += nyil([(320, 415), (400, 415)])
    pdf_irasa(path, [t])


def xlsx_bic_process_matrix(path):
    """A BIC Process Matrix / Matrix Report felépítése a gyártói leírás szerint: kiértékelő munkalapok (kimutatás),
    'Data' (lapos táblázat: diagram, tevékenység, hozzá kapcsolt objektum, Entity ID, Occurrence ID), 'Matrix'
    (kimutatás). Az oszlopnevek feltételezettek (a leírás nem sorolja fel őket); valódi exporttal pontosítandó."""
    fej = ["Diagram", "Diagram ID", "Activity", "Activity Entity ID", "Object type", "Symbol type", "Object",
           "Entity ID", "Occurrence ID", "Relationship"]
    adat = [["Számlabefogadás", "D-001", "Számla iktatása", "E-101", "Role", "Szerepkör", "Pénzügyi csoport",
             "E-201", "O-301", "carries out"],
            ["Számlabefogadás", "D-001", "Számla iktatása", "E-101", "Application", "Alkalmazás", "SAP FI",
             "E-202", "O-302", "supports"],
            ["Számlabefogadás", "D-001", "Utalás jóváhagyása", "E-102", "Role", "Szerepkör", "Gazdasági igazgató",
             "E-203", "O-303", "approves"]]
    cellak = {}
    for ri, sor in enumerate([fej] + adat, start=1):
        for ci, v in enumerate(sor):
            cellak[f"{chr(65 + ci)}{ri}"] = v
    ures = _xlap({})
    lapok = [(n, ures, None) for n in ("Application usage", "Document usage", "RACI mapping", "Risk occurrences",
                                       "Diagram metrics")]
    lapok += [("Data", _xlap(cellak), None), ("Matrix", ures, None)]
    _xlsx(path, lapok, kimutatasok=[(i, "Data") for i in (1, 2, 3, 4, 5, 7)])


def main():
    OUT.mkdir(exist_ok=True)
    xlsx_bic_matrix(OUT / "BIC_matrix_export.xlsx")
    xlsx_bic_process_matrix(OUT / "BIC_Process_Matrix_minta.xlsx")
    vsdx_folyamat(OUT / "folyamatabra.vsdx")
    html_export(OUT / "FL-HTML_Szamlabefogadas_export.html")
    pdf_szabalyzat(OUT / "SZ-TESZT-01_Iratkezelesi_szabalyzat.pdf")
    pdf_szkennelt(OUT / "SZ-TESZT-03_szkennelt.pdf")
    kep_feljegyzes(OUT / "feljegyzes.png")
    pptx_kepzes(OUT / "kepzes.pptx")
    pptx_one_pager(OUT / "Change Management one pager.pptx")
    pdf_one_pager(OUT / "Szamlabefogadas_one_pager.pdf")
    docx_oldaltores(OUT / "SZ-TESZT-02_Adatkezelesi_tajekoztato.docx")
    print(f"{OUT}: " + ", ".join(sorted(f.name for f in OUT.iterdir())))


if __name__ == "__main__":
    main()
