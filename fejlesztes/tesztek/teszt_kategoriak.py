"""A kategorizáló futás tesztje (kategorizalas.py): szintetikus fájlok egy ideiglenes mappában, igazi futással.

  py fejlesztes/tesztek/teszt_kategoriak.py
"""
import csv
import json
import math
import os
import shutil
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
    "Meeting minutes sablon 20260101.docx": ("BESOROLATLAN", ""),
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
    "SZ-IT-009 felhasználói segédlet.docx": ("User guide", "igen"),         # hibrid: szabályzatszám is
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
            s["SZ-IT-009 felhasználói segédlet.docx"]["más kategória is igaz"] == "Szabályzat")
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
