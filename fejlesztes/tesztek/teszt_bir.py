"""A szabályzatok (BIR) tesztje: BIR gazda mint kontaktkártya, és a mellékletek a fájljukkal. Szintetikus fájlok, igazi futás.

  py fejlesztes/tesztek/teszt_bir.py [--megtart mappa]      (--megtart: a minta és a kimenet ott marad, megnézhető)
"""
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from _kozos import GYOKER

EREDMENY = []
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def chk(nev, ok, kapott=None):
    EREDMENY.append(bool(ok))
    print(f"{'OK  ' if ok else 'HIBA'} {nev}" + ("" if ok else f"\n      kapott: {kapott}"))


def docx(path, *elemek, datum="2025-01-01"):
    """Minimális Word-fájl. Elem: 'szöveg' | '# címsor' | '- listaelem' | [[cella, ...], ...] táblázat.
    A szövegben: \\n = kézi sortörés; [felirat](cím) = link."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rel = []

    def futas(s):
        return "<w:br/>".join(f'<w:t xml:space="preserve">{escape(x)}</w:t>' for x in s.split("\n"))

    def bek(s, ppr=""):
        out, hol = "", 0
        for m in re.finditer(r"\[([^\]]*)\]\(([^)]*)\)", s):
            rel.append(m.group(2))
            out += f"<w:r>{futas(s[hol:m.start()])}</w:r><w:hyperlink r:id=\"r{len(rel)}\"><w:r>{futas(m.group(1))}</w:r></w:hyperlink>"
            hol = m.end()
        return f"<w:p>{ppr}{out}<w:r>{futas(s[hol:])}</w:r></w:p>"
    test = ""
    for e in elemek:
        if isinstance(e, list):
            test += "<w:tbl>" + "".join("<w:tr>" + "".join(f"<w:tc>{bek(c)}</w:tc>" for c in sor) + "</w:tr>" for sor in e) + "</w:tbl>"
        elif e.startswith("# "):
            test += bek(e[2:], '<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>')
        elif e.startswith("- "):
            test += bek(e[2:], '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>')
        else:
            test += bek(e)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{W}" xmlns:r="{R}"><w:body>{test}</w:body></w:document>')
        z.writestr("word/_rels/document.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
            f'<Relationship Id="r{i}" Type="{R}/hyperlink" Target={quoteattr(c)} TargetMode="External"/>' for i, c in enumerate(rel, 1)) + "</Relationships>")
        z.writestr("docProps/core.xml", '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                   'xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                   f'<dcterms:modified xsi:type="dcterms:W3CDTF">{datum}T08:00:00Z</dcterms:modified></cp:coreProperties>')


def fajl(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")


def fejlec(gazda, **tobbi):
    return [["Azonosító", tobbi.get("kod", "")], ["Hatályba lépés", tobbi.get("hataly", "2025.01.01.")],
            ["Hatályon kívül helyezés", tobbi.get("kivul", "-")], ["BIR gazda", gazda], ["Jóváhagyó", "Nagy Vezér"]]


def mintak(src):
    sz = src / "02_Szabályzat landscape - BIR" / "SZ"
    cs = src / "01_X Process Landscape" / "1.1_Beszerzés" / "1.1_Csatolmányok"
    docx(cs / "Beszerzés folyamatleírás.docx", "Beszerzés folyamatleírás", "Folyamatgazda: Kiss Anna",
         "Kapcsolat: [Kiss Anna](mailto:kiss.anna@pelda.hu)", "Rendelés: [Rendelő portál](https://portal.pelda.hu/rendeles)")

    # SZ-001: e-mail a link mögött; a mellékletek felsorolva, mindegyik másképp köthető
    m = sz / "SZ-001_Beszerzési szabályzat"
    docx(m / "SZ-001 Beszerzési szabályzat.docx", "Beszerzési szabályzat",
         fejlec("[Kiss Anna](mailto:kiss.anna@pelda.hu)\nbeszerzési vezető", kod="SZ-001"),
         "# 1. Cél", "A szabályzat célja. Lásd az 1. számú mellékletet.",
         "Kiss Anna: kiss.anna@pelda.hu", "IT Service Desk: servicedesk@pelda.hu", "[Rendelő portál](http://www.portal.pelda.hu/rendeles/)", "# 5. Mellékletek", "A szabályzathoz az alábbi mellékletek tartoznak:",
         "1. számú melléklet: Igénylő űrlap", "2. sz. melléklet – Szállítói értékelés", "[Árajánlat minta](https://pelda.hu/s/Dok/arajanlat_v2.xlsx?web=1)",
         "UT-034 Raktári kiadás", "5. számú melléklet: Elveszett lista", "6. számú melléklet: Fogalmak",
         "# 6. számú melléklet: Fogalmak", "A fogalmak magyarázata itt van.")
    fajl(m / "Mellékletek" / "1. melléklet Igénylő űrlap.docx")
    fajl(m / "Mellékletek" / "1. melléklet Igénylő űrlap.pdf")            # ugyanaz PDF-ben: egynek számít
    fajl(m / "Mellékletek" / "SZ-001 2. melléklet.xlsx")                  # csak a sorszáma
    fajl(m / "Mellékletek" / "arajanlat_v2.xlsx")
    # SZ-002: több gazda, csak pozíció is; régi változat más gazdával; a mellékletek táblázatban
    m = sz / "SZ-002_Utazási szabályzat"
    docx(m / "SZ-002 Utazási szabályzat.docx", "Utazási szabályzat", [["Szabályzat", "Utazás", "BIR gazda", "Tóth Béla / Varga Éva", "Verzió", "3"], ["Hatályba lépés", "2025.05.01."]],
         "# Mellékletek jegyzéke", [["Sorszám", "Megnevezés"], ["1.", "Utazási elszámolás"], ["2.", "Napidíj táblázat"], ["3.", "Kétes lista"]],
         "# Záró rendelkezések", "Ez már nem melléklet", datum="2025-05-01")
    docx(m / "SZ-002 Utazási szabályzat régi.docx", "Utazási szabályzat", "Korábbi változat, más szöveggel a régi rendről.", "Régi Desk: regi@pelda.hu",
         [["BIR gazda", "Régi Gazda"], ["Hatályba lépés", "2020.01.01."], ["Hatályon kívül helyezés", "2025.04.30."]], datum="2025-06-01")  # később mentették
    fajl(m / "Utazási elszámolás.xlsx")                                   # csak a neve
    fajl(m / "a" / "Kétes lista.xlsx")
    fajl(m / "b" / "Kétes lista régi.xlsx")
    fajl(src / "03_Egyéb" / "Napidíj táblázat.xlsx")                      # másik mappában
    # a valódi névadás: „SZxxx- név”, „SZxxx- név 1. melléklet”, kötőjel nélküli kóddal
    m = sz / "SZ123- Mentési rend"
    docx(m / "SZ123- Mentési rend.docx", "Mentési rend", fejlec("Varga Éva"), "# Mellékletek", [["1. számú melléklet", "Mentési napló"], ["2-es számú melléklet", ""], ["", "Mentési rend kivonata"], ["", "SZ123- Mentési rend"]])
    docx(m / "SZ123- Mentési rend 1. melléklet.docx", "Mentési napló", "Napló: mas@pelda.hu")
    docx(m / "SZ123- Mentési rend 2. számú melléklet.docx", "Lista", "Lista")
    # SZ-003: csak pozíció; nincs melléklet
    docx(sz / "SZ-003_Iratkezelés" / "SZ-003 Iratkezelés.docx", "Iratkezelés", fejlec("Irattári osztályvezető"), "# Mellékletek", "A szabályzatnak nincs melléklete.")
    # SZ-004: üres gazda sor
    docx(sz / "SZ-004_Leltár" / "SZ-004 Leltár.docx", "Leltár", fejlec("", hataly="2020. március 1.", kivul="2024-12-31-től"))
    # UT, az SZ mappájában a saját mappájával; IE; egy UT-fájl, amelyhez nincs mappa
    docx(sz / "SZ-001_Beszerzési szabályzat" / "UT-034_Raktári kiadás" / "UT-034 Raktári kiadás.docx", "Raktári kiadás",
         [["Verzió", "Hatályba lépés", "Hatályon kívül helyezés"], ["1", "2025.01.01.", "-"]], [["BIR gazda", "Név, munkakör"], ["", "Raktári Réka, raktárvezető"]], "# 4. Mellékletek",
         [["Melléklet", "Megnevezés", "Fájl / kód"], ["1-es számú melléklet", "", ""], ["2-es sz. melléklet", "Átvételi lap", "FO-0123"],
          ["SZ-001 1. számú melléklet", "", ""], ["", "Készletív", "raktari_keszlet"], ["", "Elkallódott", "QX-77"], ["", "Kétértelmű", "kozos_resz"]])
    u = sz / "SZ-001_Beszerzési szabályzat" / "UT-034_Raktári kiadás"
    for n in ("UT-034_1_szamu_melleklet.xlsx", "FO_123 lap.pdf", "raktari_keszlet_2025_v3.xlsx", "kozos_resz A.xlsx", "kozos_resz B.xlsx"):
        fajl(u / n)
    docx(src / "02_Szabályzat landscape - BIR" / "IE" / "IE-7_Beléptetés" / "IE-7 Beléptetés.docx", "Beléptetés",
         [["Hatályon kívül helyezett szabályzat", "SZ-777, 2019.01.01."], ["Verzió", "2", "Hatálybalépés dátuma:", "", "Hatályon kívül helyezés dátuma:", "01.02.2026"], ["BIR gazda", "Porta Pál, biztonsági vezető"]],
         "Porta: porta@pelda.hu, https://belepes.pelda.hu/kartya",
         "# Mellékletek", [["SZ-005-M02", "Belépőkártya"], ["UT-034", "Raktár"]])
    fajl(src / "03_Egyéb" / "SZ-005-M02 kártya.pdf")
    # név szerinti összevonás: pontos név (kis/nagybetű nem számít); más ékezet vagy „Dr.” már nem
    for n, g in (("SZ-005_Archiválás", "KISS ANNA"), ("SZ-006_Mentés", "Varga Éva"), ("SZ-007_Naplózás", "Varga Eva"), ("SZ-008_Selejtezés", "Dr. Varga Éva")):
        docx(sz / n / (n.replace("_", " ") + ".docx"), n[7:], fejlec(g, kivul={"SZ-005": "", "SZ-006": "visszavonásig", "SZ-007": "n/a", "SZ-008": "SZ_123 és [UT-900](https://pelda.hu/UT-900) Régi selejtezési utasítás"}.get(n[:6], "–")))
    docx(sz / "SZ-003_Iratkezelés" / "UT-099 Árva utasítás.docx", "Árva", "# Mellékletek", [["1. számú melléklet", "Árva lap"]])


def gazda_tablak():
    """A „Név, munkakör” felirat minden elrendezésben kimarad: [(eset, táblázat, [(név, pozíció)])]."""
    kp = [("Kiss Péter", "beszerzési vezető")]
    v = ["Jóváhagyó", "Nagy Vezér"]
    return [
        ("felirat, alatta a cellában az adat", [["BIR gazda", "Név, munkakör\nKiss Péter, beszerzési vezető"], v], kp),
        ("egy sorban a felirattal (PDF)", [["BIR gazda", "Név, munkakör Kiss Péter, beszerzési vezető"], v], kp),
        ("felirat, az adat a következő sorban", [["BIR gazda", "Név, munkakör"], ["", "Kiss Péter, beszerzési vezető"], v], kp),
        ("ugyanez két oszlopban", [["BIR gazda", "Név", "Munkakör"], ["", "Kiss Péter", "beszerzési vezető"], [*v, ""]], kp),
        ("két gazda a felirat alatt", [["BIR gazda", "Név, munkakör"], ["", "Kiss Péter, beszerzési vezető"], ["", "Bíró Anna, jogász"], v], [*kp, ("Bíró Anna", "jogász")]),
        ("fejléc-sor, alatta felirat, alatta az adat", [["BIR gazda", "Jóváhagyó"], ["Név, munkakör", "Név, munkakör"], ["Kiss Péter, beszerzési vezető", "Nagy Vezér, igazgató"]], kp),
        ("címkézett sorok", [["BIR gazda", "Név: Kiss Péter\nMunkakör: beszerzési vezető"], v], kp),
        ("címkézett cellák egymás alatt", [["BIR gazda", "Név:", "Kiss Péter"], ["", "Munkakör:", "beszerzési vezető"], [*v, ""]], kp),
        ("két gazda egy sorban, munkakörrel", [["BIR gazda", "Kiss Péter, beszerzési vezető / Bíró Anna, jogász"], v], [*kp, ("Bíró Anna", "jogász")]),
        ("vesszős munkakör", [["BIR gazda", "Név, munkakör\nKiss Péter, IT, biztonsági vezető"]], [("Kiss Péter", "IT, biztonsági vezető")]),
        ("nincs felismerhető név: a teljes cella", [["BIR gazda", "Név, munkakör\nNagyné K. Éva, HR vezető"], v], [("Nagyné K. Éva, HR vezető",) * 2]),
        ("csak felirat: nincs gazda", [["BIR gazda", "Név, munkakör"], v], []),
        ("Bíró nem címke", [["BIR gazda", "Bíró Anna"], v], [("Bíró Anna", None)])]


def gazda_teszt():
    sys.path.insert(0, str(GYOKER))
    from eszkoztar import Dokumentum
    from kinyerok.birgazda import Birgazda
    cfg = json.loads((GYOKER / "config.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as t:
        for i, (eset, tabla, var) in enumerate(gazda_tablak()):
            f = Path(t) / f"SZ-{i}.docx"
            docx(f, "Cím", tabla)
            kapott = [(j.ertek[0]["nev"] or j.ertek[0]["megnevezes"], j.ertek[0]["pozicio"]) for j in Birgazda({}, {}).gazda(Dokumentum(f, cfg))]
            chk("gazda: " + eset, kapott == var, kapott)


def hataly_teszt():
    from eszkoztar import Dokumentum
    cfg = json.loads((GYOKER / "config.json").read_text(encoding="utf-8"))
    from eszkoztar.hataly import hatalyok
    L = ["Hatályba lépés", "2025.01.01."]
    with tempfile.TemporaryDirectory() as t:
        for i, (eset, tabla, kodok, vege) in enumerate([
                ("„helyezi”, kód", [L, ["Hatályon kívül helyezi", "SZ-012"]], ["SZ-012"], None),
                ("„helyezi”, kód névvel és dátummal", [L, ["Hatályon kívül helyezi:", "SZ-PU-012 Beszerzés (2019.01.01.)"]], ["SZ-PU-012"], None),
                ("címke fölötte", [["Hatályba lépés", "Hatályon kívül helyezi"], ["2025.01.01.", "UT 34, IE-2"]], ["UT 34", "IE-2"], None),
                ("egymás alatt", [L, ["Hatályon kívül helyezi", "SZ-1"], ["", "SZ-2"], ["Verzió", "SZ-3"]], ["SZ-1", "SZ-2"], None),
                ("a címke cellájában", [L, ["Hatályon kívül helyezi: SZ-5", ""]], ["SZ-5"], None),
                ("más alakú kód", [L, ["Hatályon kívül helyezi", "12/2019. utasítás"]], ["12/2019. utasítás"], None),
                ("üres", [L, ["Hatályon kívül helyezi", "-"]], [], None),
                ("„helyezés”, dátum: a saját vége", [L, ["Hatályon kívül helyezés", "2026.01.01."]], [], "2026.01.01."),
                ("„helyező”: az őt leváltó, nem ez", [L, ["Hatályon kívül helyező szabályzat", "SZ-9"]], [], None)]):
            f = Path(t) / f"SZ-{i}.docx"
            docx(f, "Cím", tabla)
            h = hatalyok(Dokumentum(f, cfg))
            chk("hatályon kívül helyezi: " + eset, [x["kod"] for x in h["hatalyon_kivul_helyezi"]] == kodok and h["hatalyon_kivul"] == vege
                and h["hatalyba_lepes"] == "2025.01.01.", h)


def melleklet_teszt():
    from eszkoztar import Dokumentum
    from kinyerok.birmelleklet import Birmelleklet
    cfg = json.loads((GYOKER / "config.json").read_text(encoding="utf-8"))
    F = ["Azonosító", "Megnevezés", "Melléklet önálló/nem önálló"]
    A, B = ["SZ-012-M01", "Igénylő űrlap", "önálló"], ["SZ-012-M02", "Fogalmak", "Nem önálló"]
    jo = [("SZ-012-M01", "Igénylő űrlap", "önálló"), ("SZ-012-M02", "Fogalmak", "nem önálló")]
    with tempfile.TemporaryDirectory() as t:
        for i, (eset, elemek, var) in enumerate([
                ("mindhárom oszlop; a lábléc és a bevezető nem", ["# 7. MELLÉKLETEK", "Kapcsolódó iratok", [F, A, B], "Belső használatra – 12. oldal", "Minta Zrt."], jo),
                ("a tartalomjegyzék sora nem zavar", ["Mellékletek", "Belső használatra", "# 1. Cél", "Cél.", "# 7. Mellékletek", [F, A, B]], jo),
                ("a következő oldalon folytatódik; a lábléc táblázata nem", ["# 7. Mellékletek", [F, A], "Minta Zrt.", [["Minta Zrt.", "Belső", "3/12"]], [B]], jo),
                ("megismételt fejléc, üres sor", ["# 7. Mellékletek", [F, A, ["", "", ""], ["-", "-", "-"]], [F, B]], jo),
                ("két oszlop, X-szel", ["# 7. Mellékletek", [["Azonosító", "Megnevezés", "Önálló", "Nem önálló"], [*A[:2], "X", ""], [*B[:2], "", "X"]]], jo),
                ("sorszám az azonosító", ["# 7. Mellékletek", [F, ["1. számú melléklet", "Űrlap", "önálló"], ["2.", "Lista", ""]]], [("1. számú melléklet", "Űrlap", "önálló"), ("2.", "Lista", None)]),
                ("a táblázat utáni fejezet már nem", ["# 7. Mellékletek", [F, A, B], "# 8. Záró", [F, ["X-1", "Más", "önálló"]]], jo)]):
            f = Path(t) / f"SZ-{i}.docx"
            docx(f, "Cím", *elemek)
            kapott = [x for j in Birmelleklet({}, {}).mellekletek(Dokumentum(f, cfg)) for x in j.ertek]
            chk("melléklettáblázat: " + eset, [(x["azonosito"], x["megnevezes"], x["onallo"]) for x in kapott] == var, kapott)


def fajta_teszt():
    from kinyerok.birmelleklet import Birmelleklet
    sz = [{"azonosito": a, "nev": n, "mappa": f"B/{t}/{a}_{n}", "kulcs": a, "tipus": t} for a, n, t in
          (("SZ-012", "Beszerzés", "SZ"), ("UT-034", "Raktár", "UT"))]
    m = sz[0]["mappa"]
    fajlok = [f"{m}/SZ-012 Beszerzés.docx", f"{m}/SZ-012 Beszerzés 1. számú melléklet.docx", f"{m}/SZ-012 Beszerzés 2. számú melléklet.docx",
              "B/UT/UT-034_Raktár/UT-034 Raktár.docx", f"{m}/Iratkezelés.docx", "X/4321_EB lap.pdf",
              "B/UT/UT-034_Raktár/UT-034 Raktár 1. melléklet.xlsx", f"{m}/Régi 2. melléklet.docx"]
    korny = {"szabalyzatok": sz, "fajlok": fajlok, "dokumentum": fajlok[0], "horgony": sz[0]}
    for azon, nev, var in (
            ("1. számú melléklet", "Űrlap az UT-034 szerint", ("melléklet", None, fajlok[1], None)),
            ("2. sz. melléklet", "Díjak", ("melléklet", None, fajlok[2], None)),
            ("3. számú melléklet", "Nincs meg", ("melléklet", None, None, None)),
            ("UT-34", "Raktár", ("szabályzat", "UT-34", fajlok[3], "UT-034")),
            ("SZ-777", "Iratkezelés", ("szabályzat", "SZ-777", None, None)),
            ("IE-7", "Beléptetés", ("szabályzat", "IE-7", None, None)),
            ("1234_EB", "Iratkezelés", ("belső űrlap", None, None, None)),
            ("4321_eb", "Lap", ("belső űrlap", None, fajlok[5], None)),
            ("Z9", "Iratkezelés", ("egyéb", None, None, None)),
            ("SZ-012-M01", "Iratkezelés", ("egyéb", None, None, None)),
            ("UT-034 1. számú melléklet", "Lap", ("melléklet", None, fajlok[6], None))):
        from kinyerok.birmelleklet import _sorszam
        s = _sorszam(azon)
        x = {"azonosito": azon, "megnevezes": nev, "onallo": None, "sorszam": s and s[0], "fuggelek": False, "url": None, "cellak": [azon, nev], "belul": False}
        k = Birmelleklet({}, {}).kiegeszit(x, korny)
        chk(f"melléklet fajtája: {azon} -> {var[0]}", (k["fajta"], k["hivatkozott"], k["fajl"], k["szabalyzat"]) == var, k)


def main():
    gazda_teszt()
    fajta_teszt()
    melleklet_teszt()
    hataly_teszt()
    tmp = Path(sys.argv[sys.argv.index("--megtart") + 1] if "--megtart" in sys.argv else tempfile.mkdtemp(prefix="bir_"))
    shutil.rmtree(tmp, ignore_errors=True)
    src, db, ki = tmp / "forras", tmp / "t.db", tmp / "kimenet"

    def extract(**kapcsolok):
        (tmp / "v.json").write_text(json.dumps(kapcsolok), encoding="utf-8")
        r = subprocess.run([sys.executable, str(GYOKER / "extract.py"), str(src), "--db", str(db), "--kimenet", str(ki), "--vezerlo", str(tmp / "v.json")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        con = sqlite3.connect(db)
        te = {k: json.loads(v) for k, v in con.execute("SELECT kulcs, ertek FROM tudaselem")}
        hibak = list(con.execute("SELECT tipus, eset, tudaselem_kulcs, szoveg FROM tudaselem_hiba"))
        kartyak = [json.loads(a) for (a,) in con.execute("SELECT adatok FROM entitas_kartya WHERE tipus IN ('folyamatkontakt', 'birgazda')")]
        con.close()
        html = (ki / "tudasgraf.html").read_text(encoding="utf-8")
        g = json.loads(re.search(r"^const DATA = (.*);$", html, re.M).group(1).replace("<\\/", "</"))
        return r, te, hibak, kartyak, g
    try:
        mintak(src)
        r, te, hibak, kartyak, g = extract()
        chk("lefut", r.returncode == 0, r.stderr[-1500:])
        gazda = {}
        for k, v in te.items():
            if k.startswith("birgazda|"):
                gazda.setdefault(k.split("|")[1], []).append((v["nev"] or v["megnevezes"], v["pozicio"], v["email"], v["szerepkor"]))
        B = "BIR gazda"
        chk("gazda: link mögötti e-mail, a pozíció külön sorban", gazda.get("SZ-001") == [("Kiss Anna", "beszerzési vezető", "kiss.anna@pelda.hu", B)], gazda)
        chk("gazda: két gazda egy cellában; a sor többi címkéje nem számít; a régi változaté nem keveredik bele",
            sorted(x[0] for x in gazda.get("SZ-002", [])) == ["Tóth Béla", "Varga Éva"], gazda.get("SZ-002"))
        chk("gazda: csak pozíció", [x[1] for x in gazda.get("SZ-003", [])] == ["Irattári osztályvezető"], gazda.get("SZ-003"))
        chk("gazda: az UT-ban és az IE-ben is", gazda.get("UT-034") == [("Raktári Réka", "raktárvezető", None, B)]
            and gazda.get("IE-7") == [("Porta Pál", "biztonsági vezető", None, B)], gazda)
        con = sqlite3.connect(db)
        d = {f.rsplit("/", 1)[-1]: x for f, *x in con.execute("SELECT fajl, datum, datum_forras, verzio FROM forrasdokumentum")}
        con.close()
        chk("fejléc táblázatból: címke mellett és címke alatt; dátum nélkül a fájl metaadata",
            d["UT-034 Raktári kiadás.docx"] == ["2025.01.01.", "fejléc", "1"] and d["SZ-002 Utazási szabályzat.docx"] == ["2025.05.01.", "fejléc", "3"]
            and d["IE-7 Beléptetés.docx"][1] == "fájl metaadat", d)
        hat = {k.split("|")[1]: (v["hatalyba_lepes"], v["hatalyon_kivul"], [x["kod"] for x in v["hatalyon_kivul_helyezi"]], list(v["megjegyzes"].values()), v["nincs_sor"]) for k, v in te.items() if k.startswith("birhataly|")}
        chk("hatály: SZ, UT, IE; dátum többféle alakban; „-”, üres, „n/a” = nincs; címke mellett és alatt; más szöveg megjegyzésként", hat == {
            **{k: ("2025.01.01.", None, [], [], []) for k in ("SZ123", "SZ-001", "SZ-003", "SZ-005", "SZ-007", "UT-034")}, "SZ-008": ("2025.01.01.", None, ["SZ_123", "UT-900"], [], []),
            "SZ-002": ("2025.05.01.", None, [], [], ["hatalyon_kivul_helyezi"]), "SZ-004": ("2020.03.01.", "2024.12.31.", [], [], []), "SZ-006": ("2025.01.01.", None, [], ["visszavonásig"], []),
            "IE-7": (None, "2026.02.01.", ["SZ-777"], [], [])}, hat)
        h = {(t, e, k) for t, e, k, _ in hibak if t.startswith("bir")}
        chk("gazda hibái: üres sor, régi változat eltér, kód mappa nélkül; más nincs",
            {x[:2] for x in h} == {("birgazda", "hianyzik"), ("birgazda", "elter"), ("birmelleklet", "nem_parositott")} and len(h) == 3
            and ("birgazda", "hianyzik", "birgazda|SZ-004") in h and ("birgazda", "elter", "birgazda|SZ-002") in h, [x for x in hibak if x[0].startswith("bir")])
        anna = [k for k in kartyak if k["email"] == "kiss.anna@pelda.hu"]
        chk("kártya: a folyamat kontaktja és két szabályzat gazdája egy kártya", len(anna) == 1
            and {f["folyamat"] for f in anna[0]["folyamatok"]} == {"1.1", "SZ-001", "SZ-005"} and len(anna[0]["folyamatok"]) == 4 and anna[0]["pozicio"] == "beszerzési vezető", anna)

        eva = [k for k in kartyak if "varga" in (k["nev"] or "").lower()]
        chk("kártya: e-mail nélkül a pontosan egyező név egy kártya; más ékezet, „Dr.” külön",
            sorted(sorted(f["folyamat"] for f in k["folyamatok"]) for k in eva) == [["SZ-002", "SZ-006", "SZ123"], ["SZ-007"], ["SZ-008"]], eva)

        kap = {(k.split("|")[0], k.split("|")[1], v.get("email") or v.get("url")) for k, v in te.items() if k.startswith(("birkontakt|", "birhivatkozas|"))}
        chk("kontaktok és hivatkozások SZ-ből és IE-ből; a régi változaté nem", kap == {
            ("birkontakt", "SZ-001", "kiss.anna@pelda.hu"), ("birkontakt", "SZ-001", "servicedesk@pelda.hu"), ("birkontakt", "IE-7", "porta@pelda.hu"),
            ("birhivatkozas", "SZ-001", "http://www.portal.pelda.hu/rendeles/"), ("birhivatkozas", "SZ-001", "https://pelda.hu/s/Dok/arajanlat_v2.xlsx?web=1"),
            ("birhivatkozas", "IE-7", "https://belepes.pelda.hu/kartya"), ("birhivatkozas", "SZ-008", "https://pelda.hu/UT-900")}, kap)
        po = [e for e in g["elemek"] if "portal.pelda.hu" in (e.get("kozos") or {}).get("url", "")]
        chk("hivatkozáskártya: a folyamat és a szabályzat ugyanazon linkje egy kártya", len(po) == 1 and len(po[0]["kapcsolatok"]) == 2, po)

        mell = {}
        for k, v in te.items():
            if k.startswith("birmelleklet|"):
                mell.setdefault(k.split("|")[1], {})[v["megnevezes"] or k.split("|")[2]] = ((v["fajl"] or "").rsplit("/", 1)[-1], v["szabalyzat"], v["hogyan"])
        e1 = {"Igénylő űrlap": ("1. melléklet Igénylő űrlap.docx", None, "sorszám"), "Szállítói értékelés": ("SZ-001 2. melléklet.xlsx", None, "sorszám"),
              "Árajánlat minta": ("", None, None), "UT-034 Raktári kiadás": ("UT-034 Raktári kiadás.docx", "UT-034", "kód"),
              "Elveszett lista": ("", None, None), "Fogalmak": ("SZ-001 Beszerzési szabályzat.docx", None, "a szabályzaton belül")}
        for nev, v in e1.items():
            chk(f"melléklet: {nev} -> {v[2] or 'nincs hozzá fájl'}", mell.get("SZ-001", {}).get(nev) == v, mell.get("SZ-001", {}).get(nev))
        chk("melléklet: más nincs a felsorolásban", set(mell.get("SZ-001", {})) == set(e1), mell.get("SZ-001"))
        chk("melléklet: táblázatból; a neve alapján nem keresünk fájlt; a záró fejezet nem az", mell.get("SZ-002") == {
            "Utazási elszámolás": ("", None, None), "Napidíj táblázat": ("", None, None), "Kétes lista": ("", None, None)}, mell.get("SZ-002"))
        chk("melléklet UT-ból: „1-es számú”, másik szabályzat melléklete; részleges fájlnév alapján nem", mell.get("UT-034") == {
            "1 melleklet": ("UT-034_1_szamu_melleklet.xlsx", None, "sorszám"), "Átvételi lap": ("", None, None),
            "SZ-001": ("1. melléklet Igénylő űrlap.docx", None, "kód és sorszám"),
            "Készletív": ("", None, None),
            "Elkallódott": ("", None, None), "Kétértelmű": ("", None, None)}, mell.get("UT-034"))
        chk("melléklet IE-ből, fejléc nélküli táblázat: „SZ-005-M02” nem maga az SZ-005; másik szabályzat", mell.get("IE-7") == {
            "Belépőkártya": ("", None, None),
            "Raktár": ("UT-034 Raktári kiadás.docx", "UT-034", "kód")}, mell.get("IE-7"))
        chk("melléklet: „SZxxx- név 1. melléklet” a szabályzat mellett", mell.get("SZ123") == {
            "Mentési napló": ("SZ123- Mentési rend 1. melléklet.docx", None, "sorszám"), "2 melleklet": ("SZ123- Mentési rend 2. számú melléklet.docx", None, "sorszám"),
            "Mentési rend kivonata": ("", None, None), "SZ123- Mentési rend": ("", None, None)}, mell.get("SZ123"))
        chk("melléklet: a „nincs melléklete” nem tudáselem", set(mell) == {"SZ123", "SZ-001", "SZ-002", "UT-034", "IE-7"}, mell)

        ful = {t["kod"]: t for t in g["fulek"]}
        szab = ful["szabalyzatok"]["objektumok"]
        sz, mappak = {o["nev"]: o for o in szab}, {o["id"] for o in szab}
        minden = {e["id"]: e for e in g["elemek"]}
        t1 = {t["tipus"]: t for t in next(o for n, o in sz.items() if "Beszerzési" in n)["tudaselemek"]}
        a = minden[t1["birgazda"]["elemek"][0]["id"]]
        chk("gráf: a gazda a közös kontaktkártyára mutat, amely a folyamatot és a szabályzatokat is összeköti",
            a["label"] and "1.1" in (o := [k["objektum"] for k in a["kapcsolatok"]]) and len(o) == 4 and set(o) - {"1.1"} <= mappak, a)
        chk("gráf: a melléklet a fájljával, a másik szabályzat a mappájával; a link relatív",
            any(x["melleklet"]["szabalyzat"] in mappak for x in t1["birmelleklet"]["elemek"])
            and g["forras_rel"] == "../forras" and (ki / g["forras_rel"] / t1["birmelleklet"]["elemek"][0]["melleklet"]["fajl"]).exists(), (g["forras_rel"], t1))
        ut = minden["e:birmelleklet|szabalyzat:ut 34"]
        chk("gráf: a mellékletként hivatkozott UT egy pont, minden hivatkozójával és magával az UT-val összekötve",
            {k["objektum"].rsplit("/", 1)[-1][:6] for k in ut["kapcsolatok"]} == {"SZ-001", "UT-034", "IE-7_B"} and ut["szabalyzat"]["megvan"], ut)
        kozos = [{k["objektum"].rsplit("/", 1)[-1][:6] for k in e["kapcsolatok"]} for e in g["elemek"] if e.get("melleklet")]
        chk("gráf: a közös melléklet, és ami maga is szabályzat, összeköti a nagy köröket; a fájl nélküli nem olvad össze",
            {"SZ-001", "UT-034"} in kozos and max(len(k) for k in kozos) == 2, kozos)
        chk("gráf: a folyamatnál nincs szabályzatos típus; a csak-gazda nem kerül a folyamatok közé",
            not any(t["kod"].startswith("bir") for t in ful["folyamatok"]["tipusok"]) and all(t["kod"].startswith("bir") for t in ful["szabalyzatok"]["tipusok"])
            and all(not t["tipus"].startswith("bir") for f in ful["folyamatok"]["objektumok"] for t in f["tudaselemek"])
            and len(ful["folyamatok"]["objektumok"]) == 1 and all(e["kapcsolatok"] for e in g["elemek"]), ful["folyamatok"]["tipusok"])
        chk("gráf: az SZ-nél, az UT-nál és az IE-nél ugyanaz az öt típus", all(len(o["tudaselemek"]) == 5 for o in szab))
        chk("gráf: a hatály a szabályzatnál", t1["birhataly"]["ertek_szoveg"] == "Hatályba lépés: 2025.01.01.\nHatályon kívül helyezi: nincs megadva", t1["birhataly"])
        con = sqlite3.connect(db)
        szk = {json.loads(a)["kod"]: (n, json.loads(a)["szabalyzat"], {(h["szabalyzat"], h["hogyan"]) for h in json.loads(a)["hivatkozok"]})
               for n, a in con.execute("SELECT megnevezes, adatok FROM entitas_kartya WHERE kulcs LIKE '%|szabalyzat:%'")}
        con.close()
        chk("szabályzatkártya az adatbázisban: a kód azonosít; a források között lévő az objektumához kötve", {k: v[1:] for k, v in szk.items()} == {
            "UT-034": ("UT-034", {("SZ-001", "melléklete"), ("IE-7", "melléklete")}), "SZ_123": ("SZ123", {("SZ-008", "hatályon kívül helyezi")}),
            "UT-900": (None, {("SZ-008", "hatályon kívül helyezi")}), "SZ-777": (None, {("IE-7", "hatályon kívül helyezi")})}, szk)
        hk = {e["label"]: ({k["objektum"].rsplit("/", 1)[-1][:6] for k in e["kapcsolatok"]}, e["szabalyzat"]["megvan"], e["szabalyzat"]["url"]) for e in g["elemek"] if e.get("szabalyzat") and any(k["minosito"] == "hatályon kívül helyezi" for k in e["kapcsolatok"])}
        chk("gráf: a hatályon kívül helyezett szabályzat összeköti a kettőt; ha nincs a források között, a kódja a pont", {tuple(sorted(v[0])) + v[1:] for v in hk.values()} == {
            ("SZ-008", "SZ123-", True, None), ("SZ-008", False, "https://pelda.hu/UT-900"), ("IE-7_B", False, None)} and "UT-900 Régi selejtezési utasítás" in hk, hk)
        chk("a kimenetben nincs abszolút útvonal", str(tmp.resolve()).replace("\\", "/").lower() not in (ki / "tudasgraf.html").read_text(encoding="utf-8").lower())
        tb = (ki / "tudasbazis.html").read_text(encoding="utf-8")
        chk("tudasbazis.html: a szabályzat nem folyamat", re.search(r"1 folyamat, 11 szabályzat", tb), re.search(r"Készült.*", tb).group(0))

        fajl(src / "02_Szabályzat landscape - BIR" / "SZ" / "SZ-001_Beszerzési szabályzat" / "5. melléklet.xlsx")
        r, te, *_ = extract()
        chk("újrafutás: az utóbb odatett melléklet fájlját a változatlan szabályzatnál is megtalálja",
            any(v.get("megnevezes") == "Elveszett lista" and (v["fajl"] or "").endswith("5. melléklet.xlsx") for k, v in te.items() if k.startswith("birmell")))
        r, te, _, kartyak, g = extract(kinyerok={"folyamatkontakt": "N"})
        r2, *_, g2 = extract(kinyerok={"birmelleklet": "N"})
        chk("kikapcsolt mellékletnél is kártya a hatályon kívül helyezett szabályzat", r2.returncode == 0 and any(e.get("szabalyzat") for e in g2["elemek"]), r2.stderr[-800:])
        chk("kikapcsolt folyamatkontaktnál is kártya a gazda", r.returncode == 0 and any(k["email"] == "kiss.anna@pelda.hu" for k in kartyak), r.stderr[-800:])
    finally:
        if "--megtart" not in sys.argv:
            shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(EREDMENY)}/{len(EREDMENY)} sikeres")
    sys.exit(0 if all(EREDMENY) else 1)


if __name__ == "__main__":
    main()
