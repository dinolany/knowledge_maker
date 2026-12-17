"""A kategorizáló futás tesztje (kategorizalas.py): szintetikus fájlok egy ideiglenes mappában, igazi futással.

  py fejlesztes/tesztek/teszt_kategoriak.py
"""
import csv
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from _kozos import GYOKER

from eszkoztar.kategoria import betolt, teljes_datum
from eszkoztar.klaszter import csoportosit

EREDMENY = []


def chk(nev, ok, kapott=None):
    EREDMENY.append(bool(ok))
    print(f"{'OK  ' if ok else 'HIBA'} {nev}" + ("" if ok else f"\n      kapott: {kapott}"))


def docx(path, *bekezdesek, oldal=1, toltelek=0):
    """Minimális Word-fájl. '# x' = Címsor 1. toltelek: ennyi MB tömöríthetetlen kép."""
    path.parent.mkdir(parents=True, exist_ok=True)
    p = "".join(f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>{escape(b[2:])}</w:t></w:r></w:p>'
                if b.startswith("# ") else f"<w:p><w:r><w:t>{escape(b)}</w:t></w:r></w:p>" for b in bekezdesek)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body>{p}</w:body></w:document>")
        z.writestr("docProps/app.xml", f"<Properties><Pages>{oldal}</Pages></Properties>")
        if toltelek:
            z.writestr("word/media/image1.png", os.urandom(toltelek * 1024 * 1024))


def futtat(src, ki, *tobbi):
    r = subprocess.run([sys.executable, str(GYOKER / "kategorizalas.py"), str(src), "--kimenet", str(ki), *tobbi],
                       capture_output=True, text=True, encoding="utf-8", cwd=ki.parent)
    sorok = {}
    if (ki / "kategoriak.csv").exists():
        with open(ki / "kategoriak.csv", encoding="utf-8-sig", newline="") as f:
            sorok = {s["fájl"].rsplit("/", 1)[-1]: s for s in csv.DictReader(f, delimiter=";")}
    return r, sorok


LEPESEK = [f"{i}. Kattintson a gombra" for i in range(1, 7)]

VART = {  # fájlnév: (kategória, biztos?)
    "Heti meeting minutes 20260101.docx": ("Jegyzőkönyv", "igen"),
    "Egyeztetés jegyzőkönyv.docx": ("Jegyzőkönyv", "igen"),                 # dátum nincs, a tartalma az
    "Meeting minutes sablon 20260101.docx": ("Jegyzőkönyv + Kérvény / űrlap", "igen"),
    "Emlékeztető a jelszócseréről.docx": ("BESOROLATLAN", ""),              # nincs dátum, nincs napirend: majdnem
    "Beléptetés one pager.docx": ("One pager", "igen"),
    "Hosszú one pager.docx": ("BESOROLATLAN", ""),                          # 12 oldal: majdnem
    "Szabadságkérelem.docx": ("Kérvény / űrlap", "igen"),
    "Régi igénylőlap.doc": ("Kérvény / űrlap", "csak a név alapján"),
    "Kérelem kezelése leírás.docx": ("BESOROLATLAN", ""),
    "Platform information.docx": ("BESOROLATLAN", ""),                      # a „form” csak egész szó
    "VPN telepítési útmutató.docx": ("Admin / beállítási útmutató", "igen"),
    "PortalUserGuide.docx": ("User guide", "igen"),                         # nagybetűknél szétvágva
    "Portál használata.docx": ("User guide", "igen"),                       # csak a tartalma alapján
    "Útmutató a rendhez.docx": ("BESOROLATLAN", ""),                        # puszta „útmutató”, jel nélkül: majdnem
    "Nagy felhasználói kézikönyv.docx": ("Nagy felhasználói segédlet (5 MB felett)", "igen"),
    "Nagy képes melléklet.docx": ("BESOROLATLAN", ""),                      # a méret önmagában nem elég
    "SZ-IT-009 felhasználói segédlet.docx": ("User guide + SZ (szabályzat)", "igen"),         # hibrid: szabályzatszám is
}


def forras(m):
    docx(m / "A" / "Heti meeting minutes 20260101.docx", "Megbeszélés", "Szó esett a tervekről.")
    docx(m / "A" / "Egyeztetés jegyzőkönyv.docx", "Egyeztetés", "Résztvevők: ketten", "Napirend: tervek")
    docx(m / "A" / "Meeting minutes sablon 20260101.docx", "Megbeszélés", "Résztvevők: …", "Napirend: …")
    docx(m / "A" / "Emlékeztető a jelszócseréről.docx", "Jelszócsere", "Havonta cserélendő.")
    docx(m / "A" / "Beléptetés one pager.docx", "Beléptetés", "Rövid szöveg.")
    docx(m / "A" / "Hosszú one pager.docx", "Beléptetés", "Rövid szöveg.", oldal=12)
    docx(m / "B" / "Szabadságkérelem.docx", "Kérelem", "Név: ________", "Aláírás: ________")
    (m / "B" / "Régi igénylőlap.doc").write_bytes(b"\xd0\xcf\x11\xe0 regi")
    docx(m / "B" / "Kérelem kezelése leírás.docx", "Leírás", "Szöveg.")
    docx(m / "B" / "Platform information.docx", "Platform", "Szöveg.")
    docx(m / "C" / "VPN telepítési útmutató.docx", "VPN", *LEPESEK)
    docx(m / "C" / "PortalUserGuide.docx", "Portal", "Text.")
    docx(m / "C" / "Portál használata.docx", "Portál", "# Bejelentkezés", *LEPESEK)
    docx(m / "C" / "Útmutató a rendhez.docx", "Rend", "Szöveg.")
    docx(m / "C" / "Nagy felhasználói kézikönyv.docx", "Kézikönyv", "Szöveg.", oldal=80, toltelek=6)
    docx(m / "C" / "Nagy képes melléklet.docx", "Melléklet", "Szöveg.", oldal=80, toltelek=6)
    docx(m / "C" / "SZ-IT-009 felhasználói segédlet.docx", "Segédlet", "Szöveg.")
    # egyforma fajtájú, ismeretlen típus, más-más folyamat mappájában: egy csoport kell legyen
    for t in ("Leltár", "Beszerzés", "Képzés", "Utazás"):
        docx(m / f"1.{len(t)}_{t}" / f"{t} kockázatértékelés.docx", f"{t} kockázatértékelés", "# Kockázatok", "# Valószínűség",
             "# Intézkedések", "Szöveg.", oldal=4)
    (m / "D").mkdir()
    (m / "D" / "~$zarolt.docx").write_bytes(b"x")
    (m / "D" / "serult.docx").write_bytes(b"nem zip")


def objektum_teszt(tmp):
    """Szabályzatok és security irányelvek a mappaszerkezetből."""
    o = tmp / "obj"
    bir, cslc = o / "02_BIR", o / "03_EDTHU CSLC landscape"
    fajl = {
        bir / "SZ" / "SZ-012_Beszerzés" / "SZ-012 Beszerzés.docx": ("SZ", "SZ-012 Beszerzés", "SZ (szabályzat)"),
        bir / "SZ" / "SZ-012_Beszerzés" / "Mellékletek" / "SZ-012 1. melléklet.docx": ("SZ", "SZ-012 Beszerzés", "Szabályzat melléklet"),
        bir / "SZ" / "SZ-PU-001" / "Utazási szabályzat.docx": ("SZ", "SZ-PU-001", "SZ (szabályzat)"),
        bir / "SZ" / "SZ-PU-001" / "UT-034 Elszámolás" / "UT-034 Elszámolás.docx": ("UT", "UT-034 Elszámolás", "UT (szabályzat alatti)"),
        bir / "IE" / "IE-7 Rend" / "IE-7 Rend.docx": ("IE", "IE-7 Rend", "IE (UT alatti)"),
        bir / "SZ" / "gazdátlan.docx": ("", "", "BESOROLATLAN"),
        cslc / "01_ISS" / "3.2_Access control" / "ISS Access.docx": ("ISS", "3.2 Access control", "User guide + ISS (security irányelv)"),
        cslc / "01_ISS" / "3.2_Access control" / "01_Régi" / "x.docx": ("ISS", "3.2 Access control", "BESOROLATLAN"),
        cslc / "CSD" / "04 Backup" / "CSD-04.docx": ("CSD", "04 Backup", "CSD (security irányelv)"),
        o / "01_X Process Landscape" / "1.1_Próba" / "1.1_Csatolmányok" / "y.docx": ("FOLYAMAT", "1.1 Próba", "BESOROLATLAN"),
    }
    for p in fajl:
        docx(p, "Valami", "Szöveg.")
    r, s = futtat(o, tmp / "ki3")
    kapott = {p.name: tuple(s.get(p.name, {}).get(k) for k in ("objektum típusa", "objektum", "kategória")) for p in fajl}
    chk("objektumok: SZ, UT, IE, ISS, CSD és folyamat a mappákból, a fájl a legközelebbihez tartozik; a kategóriák is jók",
        kapott == {p.name: v for p, v in fajl.items()}, (kapott, r.stderr[-300:]))
    chk("objektumok: az összesítésben, és a befoglaló szabályzat látszik az UT-nál",
        all(x in r.stdout for x in ("2 SZ", "1 UT", "1 IE", "1 ISS", "1 CSD", "1 FOLYAMAT", "tartozó fájl: 1"))
        and '"ebben":"SZ-PU-001"' in (tmp / "ki3" / "kategoriak.html").read_text(encoding="utf-8"), r.stdout)
    ob = {t["nev"]: t for t in json.loads((tmp / "ki3" / "objektumok.json").read_text(encoding="utf-8"))}
    szab = {x["nev"]: x for x in ob["Szabályzat landscape"]["objektumok"]}
    chk("gráf füleihez: objektumok a befoglalójukkal, kategóriánként a dokumentumaik, és ami objektumon kívül van",
        list(ob) == ["Folyamat landscape", "Szabályzat landscape", "Security landscape"] and len(szab) == 4 and len(ob["Security landscape"]["objektumok"]) == 2
        and szab["UT-034 Elszámolás"]["szulo"] == szab["SZ-PU-001"]["id"]
        and [d[1] for d in szab["SZ-012 Beszerzés"]["dok"]] == [["Szabályzat melléklet"], ["SZ"]]
        and [d[0] for d in ob["Szabályzat landscape"]["kivul"]] == ["02_BIR/SZ/gazdátlan.docx"], ob)
    docx(o / "Egyéb" / "z.docx", "Valami")
    futtat(o, tmp / "ki3")
    mx = json.loads((tmp / "ki3" / "kategoriak.html").read_text(encoding="utf-8").split("var MATRIX=", 1)[1].split(";\n", 1)[0])
    chk("mátrix: választható területek, az objektumok számával",
        [(m["nev"], m["db"]) for m in mx] == [("Folyamat landscape", 1), ("Szabályzat landscape", 4), ("Security landscape", 2), ("Egyéb mappák", 0)],
        [(m["nev"], m["db"]) for m in mx])
    chk("mátrix: minden fájl pontosan egyszer, a BIR-ben az objektumon kívüli is",
        sorted(f[0] for m in mx for s in m["sorok"] for f in s["f"]) == sorted([p.name for p in fajl] + ["z.docx"])
        and [f[0] for f in mx[1]["sorok"][-1]["f"]] == ["gazdátlan.docx"]
        and all(x < len(m["oszlopok"]) for m in mx for s in m["sorok"] for f in s["f"] for x in f[2]), mx)


def extract_teszt(tmp):
    """Az extract.py egy futásban: landscape-ek, kategóriák, végül a kinyerők; ezek csak a folyamatokon."""
    def extract(ki, *tobbi):
        return subprocess.run([sys.executable, str(GYOKER / "extract.py"), str(tmp / "obj"), "--db", str(tmp / "x.db"),
                               "--kimenet", str(ki), *tobbi], capture_output=True, text=True, encoding="utf-8", errors="replace")
    r = extract(tmp / "ki4")
    lepesek = [r.stdout.find(x) for x in ("1. Mappa", "2 SZ", "2. Dokumentumok", "BESOROLATLAN", "3. Kinyerők", "Adatbázis:")]
    chk("extract.py: a három lépés sorrendben", -1 not in lepesek and lepesek == sorted(lepesek), (lepesek, r.stdout[:900]))
    chk("extract.py: a tudásbázis és a kategóriák is elkészülnek",
        r.returncode == 0 and "2 SZ" in r.stdout and all((tmp / "ki4" / f).exists() for f in
                                                         ("tudasgraf.html", "kategoriak.html", "kategoriak.csv")), r.stdout[-600:] + r.stderr[-600:])
    gr = json.loads((tmp / "ki4" / "tudasgraf.html").read_text(encoding="utf-8").split("const DATA = ", 1)[1].split(";\n", 1)[0])
    chk("gráf: három fül: folyamatok, szabályzatok, security, ugyanolyan szerkezettel",
        [(t["cim"], len(t["objektumok"])) for t in gr["fulek"]] == [("Folyamatok", 1), ("Szabályzatok", 4), ("Security", 2)]
        and len({tuple(sorted(o)) for t in gr["fulek"] for o in t["objektumok"]}) == 1, gr.get("fulek"))
    with sqlite3.connect(tmp / "x.db") as con:
        folyamatok = [x[0] for x in con.execute("SELECT nev FROM folyamat")]
    con.close()
    chk("extract.py: az adatbázis folyamatlistájában csak a folyamatok", folyamatok == ["Próba"], folyamatok)
    r = extract(tmp / "ki5", "--json")
    chk("extract.py --json: a gépi kimenet tiszta JSON marad", json.loads(r.stdout)["adatbazis"], r.stdout[-200:])


def szabaly_teszt(tmp):
    """Az újabb kategóriaszabályok és a kihagyott mappák."""
    src = tmp / "szt"
    pl, sec = "01_X Process Landscape/1.1_Próba/1.1_Csatolmányok/", "03_EDTHU CSLC landscape/"
    fl, um = "Folyamatleírás", "Utasítás melléklet"
    mell, ug, url, jk = "Szabályzat melléklet", "User guide", "Kérvény / űrlap", "Jegyzőkönyv"
    vart = {
        pl + "Community call 12.docx": jk, pl + "Meeting minutes.docx": jk,
        "X/Beszerzési szabályzat 3. számú melléklet.docx": mell, "X/Utazási utasítás 1. számú melléklete.docx": um,
        "X/SZ-012 függelék.docx": mell, "X/SZ-012_csatolmány.docx": mell, "02_BIR/SZ/SZ-9_X/2. melléklet.docx": mell,
        "X/SZ-013 szabályzat mellékletekkel.docx": "SZ (szabályzat)", pl + "Folyamat melléklet.docx": fl,
        sec + "CIS/CIS_Windows_Benchmark v2 configuration guide.docx": "CIS (security benchmark)", sec + "Cisco leírás.docx": "BESOROLATLAN",
        pl + "CIS leírás.docx": "BESOROLATLAN", pl + "Kapcsolódó információk.docx": ug, pl + "Hasznos linkek.docx": ug,
        pl + "Lépéslista.docx": ug, pl + "Igénylés lépései.docx": ug, pl + "Próba folyamatleírás lépések.docx": f"{ug} + Folyamatleírás",
        "X/Információbiztonság.docx": "BESOROLATLAN",
        pl + "JOGKERO lap.docx": url, pl + "Szerver jogkérés.xlsx": url, pl + "AdminJogKérő.pdf": url,
        pl + "Process Manual.docx": f"{ug} + {fl}", pl + "Portal manual_v2.pdf": ug, pl + "Coding Guidelines.docx": ug, pl + "Manuális rögzítés.docx": "BESOROLATLAN",
        pl + "Számlázási folyamat.docx": fl, pl + "BESZERZES FOLYAMATA.pdf": fl, pl + "Munkafolyamat v3.docx": fl,
        pl + "Folyamatos mentés.docx": "BESOROLATLAN", pl + "Folyamatlista.docx": "BESOROLATLAN", pl + "Leltár folyamat.xlsx": "BESOROLATLAN",
        pl + "Leltár folyamat 2026-01-02.docx": jk, pl + "Leltár folyamat ábra.docx": f"{fl} + Önálló folyamatábra",
        "X/UT-034 2. számú melléklet.docx": um, "X/UT-PU-035 csatolmány.pdf": um, "02_BIR/SZ/SZ-9_X/UT-036 Y/7. melléklet.xlsx": um,
        "02_BIR/SZ/SZ-9_X/UT-036 Y/Mellékletek/jegyzék.docx": um, "X/UT-037 Rend.docx": "UT (szabályzat alatti)",
        "X/IE-5 8. melléklet.docx": mell, "X/UT-038 szabályzat melléklet.docx": f"{mell} + {um}",
        "02_BIR/SZ/SZ-9_X/Mellékletek/lista.docx": mell, "02_BIR/SZ/SZ-9_X/4. sz melléklet.xlsx": mell, "X/BIR 5. melléklet.docx": mell,
        "02_BIR/SZ/SZ-9_X/Nyilatkozás_alairt.pdf": mell, "X/Rend - ALÁÍRT (2).docx": mell, "X/Aláírt példány leírása.docx": "BESOROLATLAN",
        "X/SZ-014 Rend aláírt.pdf": f"{mell} + SZ (szabályzat)", "X/SZ-015 Rend 2026-01-02.docx": "SZ (szabályzat)",
        pl + "Számla folyamatleírás 2026-01-02.docx": jk, pl + "Egyeztetés 20260102.docx": jk,
        pl + "Számla folyamatleírás 2022.docx": "Folyamatleírás", pl + "A folyamat célja.docx": "Folyamatleírás",
        pl + "Célos.docx": "Folyamatleírás", pl + "Célcímkés.docx": "Folyamatleírás", pl + "Levélsablon.docx": url, pl + "One pager sablon.docx": f"One pager + {url}",
        pl + "Template - jegyzőkönyv 20260101.xlsx": f"{jk} + {url}", pl + "Sablonkezelés folyamatleírás.docx": "Folyamatleírás",
        pl + "Szabadságkérelem.xlsx": "BESOROLATLAN",
        pl + "Üzemeltetési kézikönyv.docx": ug, pl + "VPN access.docx": ug, pl + "Számlázás részletes leírás.docx": f"{ug} + Folyamatleírás",
        pl + "JOGOSULTSAG KERESE.pdf": url, pl + "Hozzáférés kérő.xlsx": url, pl + "Jogosultság-igénylő.docx": url,
        pl + "Igénylő útmutató.docx": url, pl + "Kitöltési kézikönyv.docx": f"{url} + {ug}", pl + "Kitöltési útmutató.docx": url, pl + "Hibajegy feladása.docx": url,
        pl + "Access_form_2.pdf": f"{url} + {ug}", pl + "RequestForm3.docx": url, pl + "Szerződés minta.docx": url,
        pl + "Platform.docx": "BESOROLATLAN", pl + "Formátumok.docx": "BESOROLATLAN", pl + "Feladatok.docx": "BESOROLATLAN",
        pl + "Jogosultság kérése folyamat leírás.docx": f"{url} + Folyamatleírás", pl + "Számla folyamat leírása segédlet.docx": f"{ug} + Folyamatleírás",
        "02_BIR/SZ/SZ-7_X/SZ-7 Jogosultság kérése.docx": f"{url} + SZ (szabályzat)", sec + "ISS/1_X/ISS-1 Access control.docx": f"{ug} + ISS (security irányelv)",
        "02_BIR/SZ/SZ123- Iratkezelés/SZ123- Iratkezelés.docx": "SZ (szabályzat)", "02_BIR/SZ/SZ123- Iratkezelés/SZ123- Iratkezelés 1. melléklet.docx": mell,
        "02_BIR/SZ/SZ123- Iratkezelés/SZ123- Iratkezelés melléklet2.xlsx": mell, "02_BIR/SZ/SZ123- Iratkezelés/Iratrend.docx": "SZ (szabályzat)",
        "02_BIR/SZ/SZ123- Iratkezelés/SZ123- Iratkezelés 3. mell.pdf": mell,
        "02_BIR/SZ/SZ123- Iratkezelés/UT45- Selejt/Selejtezési rend.docx": "UT (szabályzat alatti)", "02_BIR/SZ/SZ123- Iratkezelés/UT45- Selejt/UT45- Selejt 1. melléklet.docx": um,
        "02_BIR/SZ/SZ123- Iratkezelés/UT45- Selejt/IE6- Gép/Géprend.docx": "IE (UT alatti)", "02_BIR/SZ/SZ123- Iratkezelés/UT46- Külön.docx": "UT (szabályzat alatti)",
        "02_BIR/SZ/mappán kívül.docx": "BESOROLATLAN",
        pl + "Részletes leírás/Számla leírás.docx": "BESOROLATLAN"}
    for rel in vart:
        tobbi = {"Célos": ["# 1. A folyamat célja"], "Célcímkés": ["Folyamat célja: gyorsítás"]}.get(Path(rel).stem, [])
        docx(src / rel, "Valami", "Szöveg.", *tobbi, oldal=1 if "One" in rel else 5)
    kimarad = ["99_Archív/a.docx", "99_Archív/mély/01_Y Process Landscape/2_Z/2_Csatolmányok/b.docx", pl + "Régi/c.docx", "X/Titok/d.docx"]
    marad = [pl + "Archív/e.docx", "Titok/f.docx"]
    for rel in kimarad + marad:
        docx(src / rel, "Valami", "Szöveg.")
    (tmp / "v.json").write_text(json.dumps({"kihagyott_mappak": ["/archiv*", "Régi", "X/Titok"]}), encoding="utf-8")
    r, s = futtat(src, tmp / "ki9", "--vezerlo", str(tmp / "v.json"))
    kapott = {rel: s.get(rel.rsplit("/", 1)[-1], {}).get("kategória") for rel in vart}
    chk("szabályok: melléklet, CIS, community call, linkek, lépések, sablon", kapott == vart,
        ({k: v for k, v in kapott.items() if vart[k] != v}, r.stderr[-500:]))
    chk("kihagyott mappák: név bárhol, / = csak a főszinten, útvonal; az objektumok közt sincsenek",
        not {x.rsplit("/", 1)[-1] for x in kimarad} & set(s) and {x.rsplit("/", 1)[-1] for x in marad} <= set(s)
        and "1 FOLYAMAT" in r.stdout and "99_Archív (2 fájl)" in r.stdout, r.stdout[:900])
    r = subprocess.run([sys.executable, str(GYOKER / "extract.py"), str(src), "--db", str(tmp / "szt.db"), "--kimenet", "",
                        "--vezerlo", str(tmp / "v.json")], capture_output=True, text=True, encoding="utf-8", errors="replace")
    chk("kihagyott mappák: a kinyerésből is kimaradnak", r.returncode == 0 and "e.docx ..." in r.stderr
        and not any("/" + x.rsplit("/", 1)[-1] + " ..." in r.stderr for x in kimarad), r.stderr[-900:])


def hibrid_teszt(tmp):
    """Hibrid: mindegyik kategóriánál ott van, és mindegyik típusa szerint kinyerünk belőle, de jelöltenként egyszer."""
    src, db, ki = tmp / "hib", tmp / "hib.db", tmp / "hibki"
    cs = src / "01_X Process Landscape" / "1.1_Próba" / "1.1_Csatolmányok"
    for nev, mb in (("Kézikönyv, folyamatleírás, űrlap sablon.docx", 0), ("Nagy folyamatleírás kézikönyv.docx", 6)):
        docx(cs / nev, "Próba", "Folyamatgazda: Kiss Anna", "Helpdesk: helpdesk@pelda.hu", toltelek=mb)
    docx(cs / "Igénylő.docx", "Valami", "Szöveg.")
    (cs / "lista.html").write_text("<html><body><p>adat</p></body></html>", encoding="utf-8")
    r = subprocess.run([sys.executable, str(GYOKER / "extract.py"), str(src), "--db", str(db), "--kimenet", str(ki)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    con = sqlite3.connect(db)
    jel = sorted((f.rsplit("/", 1)[-1][:5], t) for f, t in con.execute(
        "SELECT d.fajl, j.tipus FROM tudaselem_jelolt j JOIN forrasdokumentum d ON d.id=j.dokumentum_id"))
    con.close()
    chk("hibrid: minden típusa szerint, fájlonként egy jelölt; a nagy folyamatleírást is végigolvassa",
        jel == [("Kézik", "folyamatfelelos"), ("Kézik", "folyamatkontakt"), ("Nagy ", "folyamatfelelos"), ("Nagy ", "folyamatkontakt")],
        (jel, r.stderr[-600:]))
    mx = json.loads((ki / "kategoriak.html").read_text(encoding="utf-8").split("var MATRIX=", 1)[1].split(";\n", 1)[0])
    f = next(f for f in mx[0]["sorok"][0]["f"] if f[0].startswith("Kézik"))
    gr = json.loads((ki / "tudasgraf.html").read_text(encoding="utf-8").split("const DATA = ", 1)[1].split(";\n", 1)[0])
    dk = {d["nev"]: (d["kat"], d["megnyitva"]) for d in gr["dokumentumok"].values()}
    chk("gráf: a folyamat minden dokumentuma a saját kategóriáival; a besorolatlan az, nem BIC-ábra; a nem megnyitott is látszik",
        dk == {"Kézikönyv, folyamatleírás, űrlap sablon.docx": (["Kérvény / űrlap", "User guide", "Folyamatleírás"], True),
               "Nagy folyamatleírás kézikönyv.docx": (["Nagy felhasználói segédlet", "Folyamatleírás"], True),
               "lista.html": ([], True), "Igénylő.docx": (["Kérvény / űrlap"], False)}
        and len(gr["fulek"][0]["objektumok"][0]["dokumentumok"]) == 4, dk)
    chk("hibrid: a mátrixban minden oszlopánál, az összesítőben minden kategóriánál",
        [mx[0]["oszlopok"][x] for x in f[2]] == ["Kérvény / űrlap", "User guide", "Folyamatleírás"]
        and "4 fájl, ebből 3 besorolva" in (ki / "kategoriak.html").read_text(encoding="utf-8"), (mx[0]["oszlopok"], f))


def sor_teszt(tmp):
    """A 3. lépés csak azt a fájlt nyitja meg, amelyikben van mit keresni, és a PDF-et is csak egyszer."""
    src, db = tmp / "sor", tmp / "sor.db"
    cs = src / "01_X Process Landscape" / "1.1_Próba" / "1.1_Csatolmányok"
    docx(cs / "Próba folyamatleírás.docx", "Próba folyamatleírás", "Folyamatgazda: Kiss Anna")
    docx(cs / "Meeting minutes 2026-01-02.docx", "Meeting", "info@pelda.hu")
    docx(cs / "Nagy jegyzőkönyv 2026-01-02.docx", "Nagy", "info@pelda.hu", toltelek=6)
    docx(src / "02_BIR" / "SZ" / "SZ-1_X" / "SZ-1 X.docx", "X szabályzat", "info@pelda.hu")

    def extract(**kapcsolok):
        (tmp / "v.json").write_text(json.dumps(kapcsolok), encoding="utf-8")
        r = subprocess.run([sys.executable, str(GYOKER / "extract.py"), str(src), "--db", str(db), "--kimenet", str(tmp / "sorki"),
                            "--vezerlo", str(tmp / "v.json")], capture_output=True, text=True, encoding="utf-8", errors="replace")
        con = sqlite3.connect(db)
        fajlok = {f.rsplit("/", 1)[-1] for (f,) in con.execute("SELECT fajl FROM forrasdokumentum")}
        con.close()
        return r, fajlok
    r, fajlok = extract()
    chk("sor: csak az a fájl nyílik meg a kinyeréshez, amelyikben van mit keresni", fajlok == {"Próba folyamatleírás.docx", "SZ-1 X.docx"}
        and "[2/2]" in r.stderr and "egyik kinyerő sem keres bennük: 2 fájl (Jegyzőkönyv: 2)" in r.stdout,
        (fajlok, r.stdout[-900:], r.stderr[-600:]))
    r, fajlok = extract(kategorizalas="N")
    chk("sor: kikapcsolt kategorizálásnál a korábbi típusok szerint", fajlok == {"Próba folyamatleírás.docx", "SZ-1 X.docx"}
        and r.stderr.count(".docx ...") == 2, r.stderr)
    r, fajlok = extract(kinyerok={k: "N" for k in ("folyamatfelelos", "folyamatlepesek", "folyamatszereplok", "folyamatkontakt",
                                                   "folyamathivatkozas", "folyamatraci", "folyamatabra",
                                                   "birgazda", "birhataly", "birmelleklet", "birkontakt",
                                                   "birhivatkozas", "birkapcsolat")})
    chk("sor: ha minden kinyerő ki van kapcsolva, semmit sem nyit meg", r.returncode == 0 and not fajlok
        and ".docx ..." not in r.stderr, (fajlok, r.stderr[-600:]))

    import pdfplumber
    from eszkoztar.dokumentum import Dokumentum
    from extract import candidates, load_kinyerok
    import tudas
    reg, eredeti, n = tudas.load_registry(kapcsolok={}), pdfplumber.open, []
    pdfplumber.open = lambda *a, **k: n.append(1) or eredeti(*a, **k)
    try:
        cfg = json.loads((GYOKER / "config.json").read_text(encoding="utf-8"))
        candidates(Dokumentum(tmp / "hosszu.pdf", cfg, tipus=("folyamatleiras", "")), reg, load_kinyerok(reg))
    finally:
        pdfplumber.open = eredeti
    chk("sor: egy PDF egyszer nyílik meg, akárhány kinyerő fut rajta", len(n) == 1, n)


def vezerlo_teszt(tmp):
    """vezerlo.json: lépések, adatbázistörlés, kinyerők ki- és bekapcsolása."""
    src, ki, db = tmp / "vz", tmp / "vzki", tmp / "vz.db"
    cs = src / "01_X Process Landscape" / "1.1_Próba" / "1.1_Csatolmányok"
    docx(cs / "Próba folyamatleírás.docx", "Próba folyamatleírás", "Folyamatgazda: Kiss Anna", "Helpdesk: helpdesk@pelda.hu")
    docx(cs / "Nagy user guide.docx", "Nagy", "Text. info@pelda.hu", toltelek=6)

    def extract(**kapcsolok):
        (tmp / "v.json").write_text(json.dumps(kapcsolok), encoding="utf-8")
        return subprocess.run([sys.executable, str(GYOKER / "extract.py"), str(src), "--db", str(db), "--kimenet", str(ki),
                               "--vezerlo", str(tmp / "v.json")], capture_output=True, text=True, encoding="utf-8", errors="replace")

    def tipusok():
        con = sqlite3.connect(db)
        t = {x[0] for x in con.execute("SELECT DISTINCT tipus FROM tudaselem")}
        con.close()
        return t
    r = extract(kinyeres="N")
    chk("vezérlő: csak kategorizálás, adatbázis nem készül", r.returncode == 0 and (ki / "kategoriak.html").exists() and not db.exists()
        and not (ki / "tudasbazis.html").exists(), r.stdout[-500:] + r.stderr[-500:])
    (ki / "kategoriak.html").unlink()
    r = extract(kategorizalas="n", kimenet="nem")
    chk("vezérlő: csak kinyerés, kimenet nélkül; a nagy fájlnak így is csak az eleje",
        r.returncode == 0 and tipusok() == {"folyamatfelelos", "folyamatkontakt"} and "(NAGY, csak az eleje" in r.stdout
        and not (ki / "kategoriak.html").exists() and not (ki / "tudasbazis.html").exists(), r.stdout[-900:] + r.stderr[-900:])
    r = extract(kinyerok={"folyamatkontakt": "N", "folyamatszereplok": "N"})
    chk("vezérlő: a kikapcsolt kinyerő elemei kikerülnek, a többi (és a kimenet) megvan",
        r.returncode == 0 and tipusok() == {"folyamatfelelos"} and (ki / "tudasbazis.html").exists(), r.stdout[-500:] + r.stderr[-900:])
    extract()
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE regi (x)")
    con.commit()
    con.close()
    r = extract(adatbazis_torlese="Y")
    con = sqlite3.connect(db)
    regi = con.execute("SELECT 1 FROM sqlite_master WHERE name='regi'").fetchone()
    con.close()
    chk("vezérlő: adatbázistörlés, majd üresről újraépül", regi is None and "ÚJ: 2" in r.stdout
        and tipusok() == {"folyamatfelelos", "folyamatkontakt"}, r.stdout[-700:] + r.stderr[-500:])
    r = extract(minden_ujra="Y")
    chk("vezérlő: minden_ujra a kategorizálásnál is", r.stderr.count("folyamatleírás.docx ...") == 2, r.stderr)
    r = extract(adatbazis_torlese="Y", kinyeres="N")
    chk("vezérlő: törlés kinyerés nélkül", r.returncode == 0 and not db.exists(), r.stderr[-500:])
    gr = json.loads((ki / "tudasgraf.html").read_text(encoding="utf-8").split("const DATA = ", 1)[1].split(";\n", 1)[0])
    chk("törölt adatbázis: a gráf és a tudasbazis.html is üres lesz, nem a régi marad; adatbázisfájl nem jön létre",
        not gr["fulek"][0]["objektumok"] and not gr["van_db"] and "Kiss Anna" not in (tb := (ki / "tudasbazis.html").read_text(encoding="utf-8")) and "Nincs adatbázis" in tb
        and "Készült: " in (ki / "kategoriak.html").read_text(encoding="utf-8")
        and "Kiss Anna" not in (ki / "dataverse" / "tudaselem.csv").read_text(encoding="utf-8-sig"), r.stdout[-600:])
    for rossz in ({"kinyeres": "talán"}, {"kinyers": "Y"}, {"kinyerok": {"nincs": "Y"}}, {"kihagyott_mappak": "Archív"}):
        r = extract(**rossz)
        chk(f"vezérlő: hibás beállítás {rossz}: nem indul el, érthető hiba", r.returncode == 2 and "vezerlo.json" in r.stderr, r.stderr)
    from eszkoztar.vezerlo import ALAP, betolt
    v = betolt()
    chk("vezérlő: a kiadott fájl alapértékei, minden kinyerővel", {k: v[k] for k in ALAP} == ALAP and all(v["kinyerok"].values())
        and list(v["kinyerok"]) == json.loads((GYOKER / "tudaselemek.json").read_text(encoding="utf-8"))["tipusok"], v)


def pdf_eleje_teszt(tmp):
    """A nagy PDF-nek tényleg csak az első 5 oldalát olvassa a kinyerés is."""
    sys.path.insert(0, str(GYOKER))
    from eszkoztar.dokumentum import Dokumentum
    from extract import _eleje_cfg
    cfg = json.loads((GYOKER / "config.json").read_text(encoding="utf-8"))
    p = tmp / "hosszu.pdf"
    obj = ["<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Count 8/Kids[{' '.join(f'{4 + 2 * n} 0 R' for n in range(8))}]>>",
           "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    for n in range(8):
        szoveg = f"BT /F1 12 Tf 72 500 Td (oldal{n + 1}@pelda.hu) Tj ET"
        obj += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents {5 + 2 * n} 0 R/Resources<</Font<</F1 3 0 R>>>>>>",
                f"<</Length {len(szoveg)}>>stream\n{szoveg}\nendstream"]
    ki, helyek = "%PDF-1.4\n", []
    for i, o in enumerate(obj, 1):
        helyek.append(len(ki))
        ki += f"{i} 0 obj\n{o}\nendobj\n"
    p.write_bytes((ki + f"xref\n0 {len(obj) + 1}\n0000000000 65535 f \n" + "".join(f"{h:010} 00000 n \n" for h in helyek)
                   + f"trailer<</Size {len(obj) + 1}/Root 1 0 R>>\nstartxref\n{len(ki)}\n%%EOF").encode("latin-1"))
    sz = " ".join(e.szoveg for e in Dokumentum(p, _eleje_cfg(cfg)).elemek())
    chk("nagy PDF: csak az első 5 oldal", "oldal5@" in sz and "oldal6@" not in sz, sz)


def nagy_teszt(tmp):
    """A nagy útmutatónak, besorolatlan fájlnak csak az elejét nézzük, és csak kontaktot, hivatkozást keresünk benne."""
    src = tmp / "nagy" / "01_X Process Landscape" / "1.1_Próba" / "1.1_Csatolmányok"
    src.mkdir(parents=True)
    ertelmetlen = os.urandom(6 * 1024 * 1024)
    (src / "Rendszer felhasználói kézikönyv.pdf").write_bytes(ertelmetlen)
    docx(src / "Valami nagy.docx", "Valami", "Felelős: Nagy Béla", "Helpdesk: helpdesk@pelda.hu", "https://pelda.hu/portal", toltelek=6)
    docx(src / "Próba folyamatleírás.docx", "Próba folyamatleírás", "Felelős: Kiss Anna", toltelek=6)
    docx(src / "Kis user guide.docx", "Kis", "Text.")

    cfg = json.loads((GYOKER / "config.json").read_text(encoding="utf-8"))  # a --file a forras_mappa szerint azonosít
    (tmp / "n.json").write_text(json.dumps({**cfg, "forras_mappa": str(tmp / "nagy")}), encoding="utf-8")

    def extract(*tobbi):
        r = subprocess.run([sys.executable, str(GYOKER / "extract.py"), *([] if "--file" in tobbi else [str(tmp / "nagy")]),
                            "--config", str(tmp / "n.json"), "--db", str(tmp / "n.db"), *tobbi],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        con = sqlite3.connect(tmp / "n.db")
        db = {f.rsplit("/", 1)[-1] for (f,) in con.execute("SELECT fajl FROM forrasdokumentum")}
        con.close()
        return r, db
    r, db = extract("--kimenet", str(tmp / "ki7"))
    jo = {"Próba folyamatleírás.docx", "Kis user guide.docx", "Valami nagy.docx"}
    chk("nagy fájl: az olvashatatlan kimarad, a besorolatlannak csak az eleje, a folyamatleírás teljes",
        db == jo and r.stdout.count("[KIHAGYVA (nagy)]") == 1 and r.stdout.count("(NAGY, csak az eleje") == 1, (db, r.stdout[-900:], r.stderr[-900:]))

    def jeloltek():
        con = sqlite3.connect(tmp / "n.db")
        j = {x[0] for x in con.execute("SELECT j.tipus FROM tudaselem_jelolt j JOIN forrasdokumentum d ON d.id=j.dokumentum_id "
                                       "WHERE d.fajl LIKE '%Valami nagy.docx'")}
        con.close()
        return j
    chk("nagy fájl: csak kontakt és hivatkozás jön belőle", jeloltek() == {"folyamatkontakt", "folyamathivatkozas"}, jeloltek())
    chk("nagy fájl: a kategorizálás ebbe is belenéz", "kézikönyv.pdf ..." in r.stderr
        and "csak az elejéből kontakt és hivatkozás: 1, olvashatatlan, kimarad: 1" in r.stdout, r.stderr)
    r, db2 = extract("--kimenet", "")
    chk("nagy fájl: kimenet nélküli futásnál is ugyanígy", db2 == db, (db2, r.stderr[-300:]))
    r, db3 = extract("--kimenet", "", "--file", str(src / "Valami nagy.docx"))
    chk("nagy fájl: kifejezett kérésre (--file) feldolgozza", "Valami nagy.docx" in db3 and "folyamatfelelos" in jeloltek(), (db3, jeloltek()))
    extract("--kimenet", "")
    chk("nagy fájl: a következő teljes futás újra csak az elejét nézi", "folyamatfelelos" not in jeloltek(), jeloltek())
    pdf_eleje_teszt(tmp)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    tmp = Path(tempfile.mkdtemp(prefix="kategoriak_"))
    try:
        src, ki = tmp / "forras", tmp / "ki"
        src.mkdir()
        forras(src)
        elotte = sorted((str(p), p.stat().st_mtime_ns) for p in src.rglob("*"))
        db = GYOKER / "szabalyzat.db"
        db_elotte = db.stat().st_mtime_ns if db.exists() else None
        r, s = futtat(src, ki)
        chk("a futás lemegy, hibás és régi fájl mellett is", r.returncode == 0, r.stderr[-600:])
        for nev, (kat, biztos) in VART.items():
            k = s.get(nev, {})
            chk(f"{nev} -> {kat}", (k.get("kategória"), k.get("biztos?")) == (kat, biztos), k)
        chk("minden fájl a listán, a zárolási fájl nem", len(s) == len(VART) + 5 and "~$zarolt.docx" not in s, sorted(s))
        chk("sérült fájl: a listán, a hibájával", s["serult.docx"]["olvasási hiba"], s["serult.docx"])
        chk("hibrid: a másik igaz kategória is látszik",
            s["SZ-IT-009 felhasználói segédlet.docx"]["hibrid"] == "igen")
        chk("majdnem: megmondja, melyik kategória", s["Emlékeztető a jelszócseréről.docx"]["majdnem"] == "Jegyzőkönyv"
            and s["Hosszú one pager.docx"]["majdnem"] == "One pager", s["Hosszú one pager.docx"])
        cs = {s[f"{t} kockázatértékelés.docx"]["csoport (besorolatlan)"] for t in ("Leltár", "Beszerzés", "Képzés", "Utazás")}
        chk("klaszter: az egyforma fajtájú fájlok egy csoportban, bár más folyamaté, és más nincs köztük",
            len(cs) == 1 and "kockázatértékelés" in next(iter(cs))
            and sum(x["csoport (besorolatlan)"] in cs for x in s.values()) == 4, cs)
        oldal = (ki / "kategoriak.html").read_text(encoding="utf-8")
        chk("HTML: minden fájl, hibridek, csoportok, kilógók",
            all(n in oldal for n in VART) and all(x in oldal for x in ("Hibridek", "csoport", "kilógó")))
        t = json.loads(oldal.split("var TERKEP=", 1)[1].split(";\n", 1)[0])
        nevek = [p["f"][0] for p in t["pontok"]]
        chk("térkép: minden fájl pontosan egyszer", sorted(nevek) == sorted(s), sorted(nevek))
        hz = t["halmazok"]
        chk("térkép: a halmazok nem fedik egymást",
            all(math.dist((a["x"], a["y"]), (b["x"], b["y"])) > a["r"] + b["r"] for n, a in enumerate(hz) for b in hz[:n]))

        def korben(p):
            return [h["nev"] for h in hz if math.dist((p["x"], p["y"]), (h["x"], h["y"])) <= h["r"]]
        chk("térkép: a besorolt a saját körében, a hibrid és a kilógó minden körön kívül",
            all((len(korben(p)) == 1) == (p["t"] in "kc") for p in t["pontok"])
            and {p["t"] for p in t["pontok"]} == set("kcho"), [(p["f"][0], p["t"], korben(p)) for p in t["pontok"]])
        chk("a forrásfájlokhoz és az adatbázishoz nem nyúl",
            elotte == sorted((str(p), p.stat().st_mtime_ns) for p in src.rglob("*"))
            and db_elotte == (db.stat().st_mtime_ns if db.exists() else None))

        docx(src / "A" / "uj.docx", "Új", "Szöveg.")
        r, s2 = futtat(src, ki)
        chk("gyorsítótár: másodszor csak az új fájlt olvassa, az eredmény ugyanaz",
            r.stderr.count("mp\n") == 1 and "uj.docx" in r.stderr and all(s2[n]["kategória"] == k for n, (k, _) in VART.items()),
            r.stderr)

        with zipfile.ZipFile(tmp / "l.zip", "w") as z:
            for p in src.rglob("*"):
                z.write(p, p.relative_to(src).as_posix())
        r, s3 = futtat(tmp / "l.zip", tmp / "ki2")
        chk("ZIP forrásból ugyanaz", {n: x["kategória"] for n, x in s3.items()} == {n: x["kategória"] for n, x in s2.items()},
            r.stderr[-400:])

        objektum_teszt(tmp)
        extract_teszt(tmp)
        nagy_teszt(tmp)
        vezerlo_teszt(tmp)
        sor_teszt(tmp)
        szabaly_teszt(tmp)
        hibrid_teszt(tmp)

        chk("teljes dátum: formák", all(teljes_datum(x) == "2026-01-02" for x in
            ("x 20260102", "2026-01-02", "2026.01.02.", "2026_01_02 x", "02.01.2026", "2026. 01. 02.")))
        chk("nem teljes dátum: érvénytelen, hosszabb szám, csak hónap",
            not any(teljes_datum(x) for x in ("20269941", "1202601021", "2026 január", "2026-01", "6.2.2.3.1")))
        chk("klaszter: üres lista, és küszöb alatt nincs csoport",
            csoportosit([], .3) == [] and csoportosit([{"a": 1.0}, {"b": 1.0}], .3) == [[0], [1]])

        sz = json.loads((GYOKER / "kategoriak.json").read_text(encoding="utf-8"))
        sz["kategoriak"][1]["kell"] = [{"nevv": ["x"]}]
        (tmp / "rossz.json").write_text(json.dumps(sz), encoding="utf-8")
        try:
            betolt(tmp / "rossz.json")
            uzenet = ""
        except ValueError as e:
            uzenet = str(e)
        chk("elgépelt feltétel: érthető hiba, a helyével", "jegyzokonyv, kell" in uzenet and "nevv" in uzenet, uzenet)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{sum(EREDMENY)}/{len(EREDMENY)} sikeres")
    sys.exit(0 if all(EREDMENY) else 1)


if __name__ == "__main__":
    main()
