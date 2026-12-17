"""Kitalált minta-szabályzatok (DOCX) generálása a teszteléshez — céges adat nélkül.

  py fejlesztes/mintak/make_samples.py              -> a forras/ mappába (a config.json forras_mappa szerint, .zip nélkül)
  py fejlesztes/mintak/make_samples.py --cel MAPPA  -> a megadott mappába

Fejlesztői eszköz, élesbe nem kerül (fejlesztes/csomagol.py kihagyja).

A szerkezet a tipikus szabályzatot utánozza: cím, fejléc (Címke: érték), címsorokkal tagolt
fejezetek, felelősségi mátrix táblázat. Ha a valódi szabályzatok másképp néznek ki,
itt érdemes hozzáigazítani, hogy a teszt reális legyen.
"""
import argparse
import json
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

GYOKER = Path(__file__).resolve().parents[2]  # a program mappája


def alap_cel():
    cfg = json.loads((GYOKER / "config.json").read_text(encoding="utf-8"))
    m = (GYOKER / (cfg.get("forras_mappa") or "forras")).resolve()
    return m.with_suffix("") if m.suffix.lower() == ".zip" else m  # forras.zip -> forras/ mappa

CT = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>"""
RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>"""
DOC_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>"""
NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')


def _style(sid, name, size, bold=True):
    b = "<w:b/>" if bold else ""
    return (f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/>'
            f'<w:pPr><w:spacing w:before="240" w:after="120"/></w:pPr><w:rPr>{b}<w:sz w:val="{size}"/></w:rPr></w:style>')


STYLES = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {NS}>'
          '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:rPr><w:sz w:val="22"/></w:rPr></w:style>'
          + _style("Title", "Title", 36) + _style("Heading1", "heading 1", 28) + _style("Heading2", "heading 2", 24)
          + "</w:styles>")


def p(text, style=None):
    ppr = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f'<w:p>{ppr}<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def table(rows):
    ncol = len(rows[0])
    border = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
                     for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    grid = "".join('<w:gridCol w:w="2300"/>' for _ in range(ncol))
    trs = "".join("<w:tr>" + "".join(f'<w:tc><w:tcPr><w:tcW w:w="2300" w:type="dxa"/></w:tcPr>{p(c)}</w:tc>' for c in r) + "</w:tr>"
                  for r in rows)
    return f'<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblBorders>{border}</w:tblBorders></w:tblPr><w:tblGrid>{grid}</w:tblGrid>{trs}</w:tbl>'


CORE = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dcterms:modified xsi:type="dcterms:W3CDTF">{modified}T09:00:00Z</dcterms:modified></cp:coreProperties>"""


def p_link(elotte, szoveg, rid=None, cel=None, tooltip=None):
    """Bekezdés hivatkozással: rid -> w:hyperlink (a cél a kapcsolatokban), különben HYPERLINK mezőkód a céllal.
    tooltip: a link elemleírása (w:tooltip, illetve a mezőkód \\o kapcsolója)."""
    r = f'<w:r><w:t xml:space="preserve">{escape(elotte)}</w:t></w:r>' if elotte else ""
    t = f'<w:r><w:t xml:space="preserve">{escape(szoveg)}</w:t></w:r>'
    if rid:
        tt = f' w:tooltip="{escape(tooltip)}"' if tooltip else ""
        return f'<w:p>{r}<w:hyperlink r:id="{rid}"{tt}>{t}</w:hyperlink></w:p>'
    return (f'<w:p>{r}<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> HYPERLINK '
            f'"{escape(cel)}"' + (f' \\o "{escape(tooltip)}"' if tooltip else "") + ' </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>{t}'
            '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')


def write_docx(path, title, meta, body, modified="2025-01-15"):
    parts = [p(title, "Title")] + [p(f"{k}: {v}") for k, v in meta]
    linkek = {}
    for kind, content in body:
        if kind in ("link", "mezolink"):  # (előtte, link szövege, cél[, tooltip])
            elotte, szoveg, cel, *tt = content
            tooltip = tt[0] if tt else None
            if kind == "link":
                rid = f"rIdL{len(linkek) + 1}"
                linkek[rid] = cel
                parts.append(p_link(elotte, szoveg, rid=rid, tooltip=tooltip))
            else:
                parts.append(p_link(elotte, szoveg, cel=cel, tooltip=tooltip))
            continue
        if kind == "xml":  # nyers WordprocessingML (pl. egyesített cellás táblázat)
            parts.append(content)
            continue
        if kind == "h1":
            parts.append(p(content, "Heading1"))
        elif kind == "h2":
            parts.append(p(content, "Heading2"))
        elif kind == "table":
            parts.append(table(content))
            parts.append(p(""))
        else:
            parts.append(p(content))
    doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>{"".join(parts)}</w:body></w:document>'
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/_rels/document.xml.rels", DOC_RELS.replace("</Relationships>", "".join(
            f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            f'hyperlink" Target="{escape(cel)}" TargetMode="External"/>' for rid, cel in linkek.items()) + "</Relationships>"))
        z.writestr("word/styles.xml", STYLES)
        z.writestr("word/document.xml", doc)
        z.writestr("docProps/core.xml", CORE.format(modified=modified))


MATRIX_HEAD = ["Folyamat", "Felelős", "Jóváhagyó", "Közreműködő"]

# A Process Landscape: a folyamatlista ebből a mappaszerkezetből jön (config.json folyamatlista). Egy mappa akkor
# folyamat, ha van „<sorszám>_Csatolmányok” almappája.
PL = "01_EDTHU Process Landscape"
BIR = "02_BIR/SZ"
FOLYAMAT_MAPPAK = {
    "szamlabefogadas": f"{PL}/3_Beszerzés/3.1_Beszerzés/3.1.3_Számlabefogadás",
    "szerzodeskotes": f"{PL}/3_Beszerzés/3.1_Beszerzés/3.1.4_Szerződéskötés",
    "torzsadat": f"{PL}/3_Beszerzés/3.1_Beszerzés/3.1.5_Szállítói törzsadat karbantartása",
    "keretszerzodes": f"{PL}/3_Beszerzés/3.1_Beszerzés/3.1.6_Keretszerződések felülvizsgálata",
    "jogosultsag": f"{PL}/5_Deliver/5.1_Consume/5.1.1_Identity/5.1.1.1_Jogosultságkezelés",
    "incidens": f"{PL}/6_Operate & Ensure/6.1_Support/6.1.2_Biztonsági incidenskezelés",
    "erintett": f"{PL}/2_Govern/2.3_Compliance/2.3.1_Érintetti kérelmek kezelése",
    "change": f"{PL}/6_Operate & Ensure/6.2_Assure/6.2.2_Business Continuity/6.2.2.3_Change Management",
    # dokumentum nélküli folyamat: minden típusnál 'hianyzik'
    "havaria": f"{PL}/6_Operate & Ensure/6.2_Assure/6.2.2_Business Continuity/6.2.2.2_Havaria Handling",
}


def csatolmanyok(kod):
    """A folyamat Csatolmányok mappája, pl. '.../3.1.3_Számlabefogadás/3.1.3_Csatolmányok'."""
    mappa = FOLYAMAT_MAPPAK[kod]
    return f"{mappa}/{mappa.rsplit('/', 1)[-1].split('_', 1)[0]}_Csatolmányok"

POLICIES = [
    (f"{BIR}/SZ-PU-001_Beszerzesi_szabalyzat.docx", "Beszerzési szabályzat",
     [("Azonosító", "SZ-PU-001"), ("Verzió", "3.1"), ("Hatályba lépés", "2025.03.01."),
      ("Szabályzat gazdája", "Gazdasági igazgató (Kovács Anna)")],
     [("h1", "1. Cél"),
      ("p", "A szabályzat célja, hogy a társaság beszerzései átláthatóan, költséghatékonyan és ellenőrizhető módon történjenek."),
      ("h1", "2. Hatály"),
      ("p", "A szabályzat hatálya kiterjed a társaság valamennyi szervezeti egységére és minden áru- és szolgáltatásbeszerzésre, kivéve az energiabeszerzést."),
      ("h1", "3. Felelősségi mátrix"),
      ("table", [MATRIX_HEAD,
                 ["Beszerzési igény rögzítése", "Igénylő szervezeti egység vezetője", "Költséghely-gazda", "Beszerzési csoport"],
                 ["Árajánlatkérés és szállítóválasztás", "Beszerzési csoportvezető (Nagy Péter)", "Gazdasági igazgató", "Jogi osztály"],
                 ["Szerződéskötés", "Jogi osztályvezető (Szabó Eszter)", "Vezérigazgató", "Beszerzési csoport"],
                 ["Számlabefogadás", "Pénzügyi csoportvezető (Tóth Gábor)", "Gazdasági igazgató", "Igénylő szervezeti egység"],
                 ["Szállítói törzsadat karbantartása", "", "Gazdasági igazgató", "Pénzügyi csoport"],
                 ["Keretszerződések felülvizsgálata", "", "", "Jogi osztály"]]),
      ("h1", "4. Értékhatárok"),
      ("p", "Nettó 500 000 Ft alatti beszerzésnél egy árajánlat elegendő. Nettó 500 000 Ft és 5 000 000 Ft között legalább három írásos árajánlatot kell bekérni. Nettó 5 000 000 Ft felett a beszerzést a Beszerzési Bizottság bírálja el, nyílt ajánlattétel keretében."),
      ("h1", "5. Sürgős beszerzés"),
      ("p", "Halaszthatatlan üzemzavar esetén a beszerzés az árajánlatok bekérése nélkül is elindítható. A sürgős beszerzést 5 munkanapon belül utólag jóvá kell hagyatni a Gazdasági igazgatóval.")]),

    (f"{BIR}/SZ-IT-002_Informatikai_biztonsagi_szabalyzat.docx", "Informatikai biztonsági szabályzat",
     [("Azonosító", "SZ-IT-002"), ("Verzió", "2.0"), ("Hatályba lépés", "2024.09.15."),
      ("Szabályzat gazdája", "Információbiztonsági vezető (Horváth Bence)")],
     [("h1", "1. Cél"),
      ("p", "A szabályzat célja a társaság informatikai rendszereinek és adatainak védelme."),
      ("h1", "2. Felelősségi mátrix"),
      ("table", [MATRIX_HEAD,
                 ["Jogosultságkezelés", "IT üzemeltetési vezető (Kiss Dániel)", "Adatgazda szervezeti egység vezetője", "Service desk"],
                 ["Biztonsági incidenskezelés", "Információbiztonsági vezető (Horváth Bence)", "Vezérigazgató", "IT üzemeltetés"],
                 ["Adatmentés és visszaállítás", "Rendszergazda csoportvezető (Varga Zoltán)", "IT üzemeltetési vezető", ""]]),
      ("h1", "3. Jelszavak"),
      ("p", "A jelszó legalább 12 karakter hosszú, és tartalmaz kis- és nagybetűt, számot és speciális karaktert. A jelszót 90 naponta kötelező megváltoztatni. A jelszót tilos másnak átadni vagy leírva tárolni."),
      ("h1", "4. Jogosultságok igénylése"),
      ("p", "Jogosultságot a Service desk felületén kell igényelni. Az igényt az adatgazda szervezeti egység vezetője hagyja jóvá. Kilépéskor a munkavállaló jogosultságait legkésőbb 1 munkanapon belül vissza kell vonni."),
      ("h1", "5. Biztonsági incidensek bejelentése"),
      ("p", "Biztonsági incidensnek minősül különösen a gyanús e-mail, a vírusfertőzés, a jogosulatlan hozzáférés, valamint a céges eszköz (laptop, mobiltelefon) elvesztése vagy ellopása. Az incidenst haladéktalanul, de legkésőbb 1 órán belül be kell jelenteni a Service desken vagy a biztonsag@example.hu címen."),
      ("h1", "6. Adatmentés"),
      ("p", "A szerverekről naponta inkrementális, hetente teljes mentés készül. A mentéseket 30 napig kell megőrizni. A visszaállítást negyedévente tesztelni kell.")]),

    (f"{BIR}/SZ-HR-003_Kikuldetesi_szabalyzat.docx", "Kiküldetési és utazási szabályzat",
     [("Azonosító", "SZ-HR-003"), ("Verzió", "1.4"), ("Hatályba lépés", "2025.01.01."),
      ("Szabályzat gazdája", "HR igazgató (Molnár Judit)")],
     [("h1", "1. Cél"),
      ("p", "A szabályzat rögzíti a belföldi és külföldi kiküldetések engedélyezésének és elszámolásának rendjét."),
      ("h1", "2. Felelősségi mátrix"),
      ("table", [MATRIX_HEAD,
                 ["Kiküldetés engedélyezése", "Munkavállaló közvetlen vezetője", "HR igazgató (külföldi út esetén)", "HR osztály"],
                 ["Úti költség elszámolása", "Pénzügyi csoportvezető (Tóth Gábor)", "Közvetlen vezető", "Munkavállaló"],
                 ["Szállásfoglalás", "Titkárságvezető (Fehér Lilla)", "", "Szerződött utazási iroda"]]),
      ("h1", "3. Engedélyezés"),
      ("p", "Belföldi kiküldetést legalább 3 munkanappal, külföldi kiküldetést legalább 10 munkanappal az utazás előtt kell engedélyeztetni."),
      ("h1", "4. Elszámolás"),
      ("p", "A kiküldetés költségeit a hazaérkezést követő 15 napon belül kell elszámolni, a számlák eredeti példányával. Saját gépkocsi használata esetén a NAV által közzétett üzemanyagár és 15 Ft/km általános személygépkocsi-normaköltség számolható el.")]),

    (f"{BIR}/SZ-JOG-004_Adatvedelmi_szabalyzat.docx", "Adatvédelmi szabályzat",
     [("Azonosító", "SZ-JOG-004"), ("Verzió", "2.2"), ("Hatályba lépés", "2025.05.25."),
      ("Szabályzat gazdája", "Adatvédelmi tisztviselő (Dr. Balogh Réka)")],
     [("h1", "1. Cél"),
      ("p", "A szabályzat a személyes adatok kezelésének rendjét határozza meg a GDPR előírásainak megfelelően."),
      ("h1", "2. Felelősségi mátrix"),
      ("table", [MATRIX_HEAD,
                 ["Érintetti kérelmek kezelése", "Adatvédelmi tisztviselő (Dr. Balogh Réka)", "Jogi osztályvezető", "Ügyfélszolgálat"],
                 ["Adatvédelmi incidens bejelentése a hatóságnak", "Adatvédelmi tisztviselő (Dr. Balogh Réka)", "Vezérigazgató", "Információbiztonsági vezető"],
                 ["Adatkezelési nyilvántartás vezetése", "Adatvédelmi tisztviselő (Dr. Balogh Réka)", "Jogi osztályvezető", "Szervezeti egységek vezetői"]]),
      ("h1", "3. Érintetti kérelmek"),
      ("p", "Az érintett kérelmére (hozzáférés, helyesbítés, törlés) legkésőbb egy hónapon belül válaszolni kell. A határidő indokolt esetben további két hónappal meghosszabbítható, erről az érintettet tájékoztatni kell."),
      ("h1", "4. Adatvédelmi incidens"),
      ("p", "Az adatvédelmi incidenst a tudomásszerzést követően haladéktalanul jelezni kell az adatvédelmi tisztviselőnek. A hatóság (NAIH) felé a bejelentést legkésőbb 72 órán belül meg kell tenni."),
      ("h1", "5. Megőrzési idők"),
      ("p", "A munkaügyi iratokat a munkaviszony megszűnését követő 50 évig, a számviteli bizonylatokat 8 évig kell megőrizni.")]),
]


# Folyamatleírások: alacsonyabb megbízhatóságú forrás (a tudaselemek.json szerint 70%).
# (fájlnév, cím, fejléc, törzs, a Word fájl saját módosítási dátuma)
FOLYAMATLEIRASOK = [
    # pótolja a szabályzatból hiányzó felelőst
    (csatolmanyok("torzsadat") + "/FL-PU-01_Szallitoi_torzsadat_folyamatleiras.docx", "Folyamatleírás – Szállítói törzsadat karbantartása",
     [("Folyamat", "Szállítói törzsadat karbantartása"), ("Folyamatgazda", "Beszerzési csoport (Molnár Réka)"),
      ("Jóváhagyó", "Gazdasági igazgató"), ("Utolsó módosítás", "2025.11.20.")],
     [("h1", "1. Lépések"),
      ("p", "1. Az igénylő kitölti a szállítói adatlapot, és csatolja a cégkivonatot."),
      ("p", "2. A beszerzési csoport ellenőrzi a cégadatokat a cégnyilvántartásban."),
      ("p", "3. Új szállító felvételekor a bankszámlaszámot két független munkatárs ellenőrzi (négy szem elve)."),
      ("p", "4. A pénzügyi csoport rögzíti a szállítót az ERP rendszerben."),
      # a felelős (Beszerzési csoport) nincs a szereplők között -> felelos_nem_szereplo
      ("h1", "2. Szereplők"),
      ("table", [["Szereplő", "Szerep"], ["Gazdasági igazgató", "Jóváhagyó"], ["Pénzügyi csoport", "Közreműködő"]])],
     "2025-11-20"),
    # a frissebb a kettő közül (lásd a régit lent): ez a tudáselem
    (csatolmanyok("szamlabefogadas") + "/FL-PU-02_Szamlabefogadas_folyamatleiras.docx", "Folyamatleírás – Számlabefogadás",
     [("Folyamat", "Számlabefogadás"), ("Folyamatgazda", "Pénzügyi csoportvezető (Fekete Lili)"),
      ("Utolsó módosítás", "2024.06.03.")],
     [("h1", "1. Lépések"),
      ("p", "1. A beérkezett számlát a pénzügyi csoport iktatja."),
      ("p", "2. A számlát egyezteti a megrendeléssel és az átvételi jegyzőkönyvvel."),
      ("p", "3. Eltérés esetén a jogi osztályvezető véleményezi, és a számlát hiánypótlásra visszaküldik a szállítónak."),
      ("p", "4. Az egyeztetett számlát a költséghely-gazda igazolja, majd utalásra kerül."),
      ("h1", "2. Szereplők"),
      ("table", [["Szereplő", "Szerep"],
                 ["Pénzügyi csoportvezető (Fekete Lili)", "Felelős"],
                 ["Költséghely-gazda", "Jóváhagyó"],
                 ["Pénzügyi csoport", "Közreműködő"]]),
      # kontakt és hivatkozások (gyűjtő típusok): a one pageren is szereplő kontakt egyszer, két dokumentummal
      ("h1", "3. Kapcsolódó információk"),
      ("p", "Kérdés esetén: Fekete Lili, fekete.lili@pelda.hu"),
      ("link", ("Hibás számla bejelentése: ", "Számlázási csoport", "mailto:szamlazas@pelda.hu")),
      ("p", "A rögzítés lépései itt érhetők el: https://pelda.sharepoint.com/sites/penzugy/szamlarogzites.docx"),
      ("link", ("", "Szállítói portál", "https://portal.pelda.hu/szallitok")),
      ("mezolink", ("Jóváhagyási útmutató: ", "megnyitás", "https://wiki.pelda.hu/jovahagyas")),
      # a link látható szövege maga az URL; a megnevezés csak a tooltipben van
      ("link", ("", "https://pelda.sharepoint.com/sites/penzugy/kezikonyv", "https://pelda.sharepoint.com/sites/penzugy/kezikonyv",
                "Számlázási kézikönyv"))],
     "2024-06-03"),
    # ugyanannak a folyamatnak egy régebbi leírása, más felelőssel -> két jelölt, eltérnek: 'elter'
    (csatolmanyok("szamlabefogadas") + "/Részletes leírás/Számlabefogadás folyamatleírás 2022.docx",
     "Folyamatleírás – Számlabefogadás (2022)",
     [("Folyamat", "Számlabefogadás"), ("Folyamatgazda", "Pénzügyi csoportvezető (Tóth Gábor)"),
      ("Utolsó módosítás", "2022.03.01.")],
     [("h1", "1. Bevezetés"), ("p", "A számlák befogadásának rendje.")],
     "2022-03-01"),
    # TELJES PÉLDA: felelős, lépések, szereplők; a szereplők egyeznek a BIC exporttal
    (csatolmanyok("szerzodeskotes") + "/Részletes leírás/FL-PU-03_Szerzodeskotes_folyamatleiras.docx", "Folyamatleírás – Szerződéskötés",
     [("Folyamat", "Szerződéskötés"), ("Folyamatgazda", "Jogi osztályvezető (Szabó Eszter)"),
      ("Utolsó módosítás", "2025.09.10.")],
     [("h1", "1. Lépések"),
      ("p", "1. A beszerzési csoport megküldi a nyertes ajánlatot és a szerződés adatait a jogi osztályvezetőnek."),
      ("p", "2. A jogi osztályvezető elkészíti vagy véleményezi a szerződéstervezetet."),
      ("p", "3. A beszerzési csoport egyezteti a tervezetet a szállítóval."),
      ("p", "4. A vezérigazgató jóváhagyja és aláírja a szerződést."),
      ("p", "5. A beszerzési csoport iktatja a szerződést, és rögzíti a szerződés-nyilvántartásban."),
      ("h1", "2. Szereplők"),
      ("table", [["Szereplő", "Szerep"],
                 ["Jogi osztályvezető (Szabó Eszter)", "Felelős"],
                 ["Vezérigazgató", "Jóváhagyó"],
                 ["Beszerzési csoport", "Közreműködő"]]),
      # beszúrt RACI-mátrix: a BIC export RACI-jától eltér (aláírás: A, nem R; a jogi osztályvezető I) ->
      # folyamatraci kis_elteres, a tudáselem a BIC-é (elsőbbség: BIC > folyamatleírás > RACI dokumentum > egyéb)
      ("h1", "3. RACI"),
      ("table", [["Tevékenység", "Jogi osztályvezető", "Vezérigazgató", "Beszerzési csoport"],
                 ["Szerződéstervezet elkészítése", "R", "", ""],
                 ["Szerződés aláírása", "I", "A", ""],
                 ["Szerződés iktatása", "", "", "R"]])],
     "2025-09-10"),
    # nincs a Process Landscape-ben (a mappáján kívül van, és nincs ilyen folyamat) -> nem_parositott;
    # nincs dátum a fejlécben -> a fájl metaadata
    ("Egyéb/FL-PE-01_Penztarkezeles_folyamatleiras.docx", "Folyamatleírás – Pénztárkezelés",
     [("Folyamat", "Pénztárkezelés"), ("Folyamatgazda", "Pénztáros (Balogh Ildikó)")],
     [("h1", "1. Lépések"),
      ("p", "A pénztár napi zárását a pénztáros végzi, a pénztárjelentést a pénzügyi csoportvezető ellenjegyzi.")],
     "2023-02-14"),
    # nincs „Folyamat:” sor a fejlécben: a folyamatot a mappája adja (5.1.1.1 Jogosultságkezelés)
    (csatolmanyok("jogosultsag") + "/Részletes leírás/Jogosultság igénylés leírás.docx", "Jogosultság igénylése",
     [("Utolsó módosítás", "2025.10.01.")],
     [("h1", "1. Lépések"),
      ("p", "1. A munkavállaló a Service desk felületén igényli a jogosultságot."),
      ("p", "2. Az adatgazda szervezeti egység vezetője jóváhagyja az igényt."),
      ("p", "3. Az IT üzemeltetés beállítja a jogosultságot.")],
     "2025-10-01"),
]


BIC_STYLES = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {NS}>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
              '<w:style w:type="paragraph" w:styleId="Heading4"><w:name w:val="heading 4"/>'
              '<w:pPr><w:outlineLvl w:val="3"/></w:pPr></w:style></w:styles>')


def write_bic_docx(path, cim, felelos, szerepkorok, lepesek, modified="2025-10-22"):
    """A BIC Word export szerkezete (egy valódi export --szerkezet kimenete alapján): cím a Process Landscape
    sorszámával, adattábla, Cím4-es fejezetek (a folyamatábra helyén nincs kép), RACI-tábla, erőforrás-tábla."""
    h4 = lambda t: p(t, "Heading4")  # noqa: E731
    parts = [p(cim),
             table([["Responsible", felelos], ["Examiner", ""], ["Author", "Minta, Péter"],
                    ["Last modified", "October 22, 2025, 11:38:47 AM"]]),
             h4("Process overview"),
             h4("Process graphic"),
             h4("Responsibilities in the process"),
             p("R=Responsible, A=Accountable, C=Consulted, I=Information; Interfaces to other processes are in bold font."),
             table([["Process step", "", ""]] + [["", lepes, f"R - {ki}"] for lepes, ki in lepesek]),
             h4("Process steps with further information"),
             p("There is no further information available."),
             h4("Description of used resources"),
             table([["Role", ""]] + [[sz, leiras] for sz, leiras in szerepkorok])]
    doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>{"".join(parts)}</w:body></w:document>'
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr("_rels/.rels", RELS)
        z.writestr("word/_rels/document.xml.rels", DOC_RELS)
        z.writestr("word/styles.xml", BIC_STYLES)
        z.writestr("word/document.xml", doc)
        z.writestr("docProps/core.xml", CORE.format(modified=modified))


# BIC Word exportok: (útvonal a célmappán belül, cím, Responsible, [(szerepkör, leírás)], [(lépés, végrehajtó)])
BIC_EXPORTOK = [
    (FOLYAMAT_MAPPAK["szerzodeskotes"] + "/3.1.4.1 Szerződéskötés.docx", "3.1.4.1 Szerződéskötés", "Beszerzési folyamatgazda",
     [("Jogi osztályvezető", "Felel a szerződés tartalmáért."),
      ("Vezérigazgató", "Jóváhagyja és aláírja a szerződést."),
      ("Beszerzési csoport", "Előkészíti és iktatja a szerződést.")],
     [("Szerződéstervezet elkészítése", "Jogi osztályvezető"), ("Szerződés aláírása", "Vezérigazgató"),
      ("Szerződés iktatása", "Beszerzési csoport")]),
    # egyik szabályzatban sem szereplő folyamat: a tudáselem a BIC exportból (a folyamatlista hozza létre a folyamatot)
    (FOLYAMAT_MAPPAK["change"] + "/6.2.2.3.1 Change Management.docx", "6.2.2.3.1 Change Management",
     "EDTHU_Process_Governance",
     [("Change jóváhagyó", "Jóváhagyja vagy elutasítja a tervezett változtatásokat."),
      ("Change manager", "Felelős a változások irányításáért és koordinálásáért."),
      ("Igénylő", "Kezdeményezi az üzleti vagy IT igényeket.")],
     [("Change jegy nyitása", "Igénylő"), ("Change jóváhagyása", "Change jóváhagyó")]),
]


def main(cel=None, csendes=False):
    """A minta-szabályzatok, -folyamatleírások és BIC exportok legyártása a cel mappába; visszatérés: a mappa."""
    OUT = Path(cel) if cel else alap_cel()
    OUT.mkdir(parents=True, exist_ok=True)
    for kod in FOLYAMAT_MAPPAK:
        (OUT / csatolmanyok(kod)).mkdir(parents=True, exist_ok=True)
    for fname, title, meta, body in POLICIES:
        write_docx(OUT / fname, title, meta, body)
        csendes or print("  ", OUT / fname)
    for fname, title, meta, body, modified in FOLYAMATLEIRASOK:
        write_docx(OUT / fname, title, meta, body, modified=modified)
        csendes or print("  ", OUT / fname)
    for fname, cim, felelos, szerepkorok, lepesek in BIC_EXPORTOK:
        write_bic_docx(OUT / fname, cim, felelos, szerepkorok, lepesek)
        csendes or print("  ", OUT / fname)
    # one pagerek (a kontakt forrása): PPTX és PPT-ből generált PDF, a folyamat Csatolmányok mappájában
    from make_formatumok import pdf_folyamatabra, pdf_one_pager, pdf_raci, pptx_one_pager, vsdx_folyamat, xlsx_raci
    for fname, gyart in ((csatolmanyok("change") + "/Change Management one pager.pptx", pptx_one_pager),
                         # BIC-ben meg nem rajzolt folyamat, csak RACI-ja van: szereplők és lépések a RACI-ból
                         (csatolmanyok("incidens") + "/Biztonsági incidenskezelés RACI.xlsx", xlsx_raci),
                         (csatolmanyok("erintett") + "/Érintetti kérelmek RACI.pdf", pdf_raci),
                         (csatolmanyok("szamlabefogadas") + "/Szamlabefogadas_one_pager.pdf", pdf_one_pager),
                         # folyamatábra: Visio (a fájlban tárolt szerkezet) és egy PDF-be rajzolt, ETTŐL ELTÉRŐ ábra
                         # (van benne „Lezárva” lépés és egy hurok) -> Folyamat ábra a Visióból, 'elter' a hibalistán
                         (FOLYAMAT_MAPPAK["szamlabefogadas"] + "/Számlabefogadás folyamatábra.vsdx", vsdx_folyamat),
                         (FOLYAMAT_MAPPAK["szamlabefogadas"] + "/Számlabefogadás Folyamatábra.pdf", pdf_folyamatabra)):
        gyart(OUT / fname)
        csendes or print("  ", OUT / fname)
    return OUT


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Kitalált minta-dokumentumok a program kipróbálásához.")
    ap.add_argument("--cel", help="célmappa (alapból a config.json forras_mappa)")
    main(ap.parse_args().cel)
