"""Az inkrementális frissítés tesztje: új / újramentett / módosított / sérült / törölt fájl.

  py fejlesztes/tesztek/teszt_frissites.py

Ideiglenes mappában dolgozik, a valódi szabalyzat.db-hez nem nyúl.
"""
import copy
import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

from _kozos import GYOKER as HERE  # noqa: E402

import extract  # noqa: E402
import tudas  # noqa: E402
from make_samples import FOLYAMATLEIRASOK, POLICIES, write_docx  # noqa: E402

CFG = json.load(open(HERE / "config.json", encoding="utf-8"))
fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    fails += not cond
    print(f"{'OK  ' if cond else 'HIBA'} {name}" + ("" if cond else f"\n      {info}"))


def run(con, src, **kw):
    with con:
        ch = extract.sync_folder(con, src, CFG, **kw)
    return {k: v[0] for k, v in ch.items()}


def changed(ch):
    return {k: v for k, v in ch.items() if v != "valtozatlan"}


def policy(fname):
    """A minta-szabályzat a fájlneve alapján (a mintákban a 02_BIR/SZ mappában van, itt a forrásmappa gyökerében)."""
    return copy.deepcopy(next(p for p in POLICIES if Path(p[0]).name == fname))


def write_variant(folder, fname, replace):
    """Egy minta-szabályzat módosított változata: szövegcserék a teljes tartalomban."""
    _, title, meta, body = policy(fname)
    js = json.dumps([title, meta, body], ensure_ascii=False)
    for old, new in replace.items():
        assert old in js, old
        js = js.replace(old, new)
    title, meta, body = json.loads(js)
    write_docx(folder / fname, title, meta, body)


# A teszt folyamatlistája: a Process Landscape mappái („…_Csatolmányok” almappával); ehhez igazodnak a tudáselemek
PL = "01_EDTHU Process Landscape"
FOLYAMATOK = {"Számlabefogadás": "3.1.3", "Szerződéskötés": "3.1.4", "Szállítói törzsadat karbantartása": "3.1.5",
              "Keretszerződések felülvizsgálata": "3.1.6", "Jogosultságkezelés": "5.1.1.1"}


def mappa(nev):
    """A folyamat Csatolmányok mappája a forrásmappán belül."""
    az = FOLYAMATOK[nev]
    return f"{PL}/{az}_{nev}/{az}_Csatolmányok"


def process_landscape(src):
    for nev in FOLYAMATOK:
        (src / mappa(nev)).mkdir(parents=True, exist_ok=True)


def fl(fname):
    """A minta-folyamatleírás a fájlneve alapján: (cím, fejléc, törzs, dátum)."""
    return copy.deepcopy(next(x[1:] for x in FOLYAMATLEIRASOK if Path(x[0]).name == fname))


def write_fl(src, rel, fname, replace=None):
    """Egy minta-folyamatleírás (szövegcserékkel) a forrásmappa rel útvonalára."""
    title, meta, body, d = fl(fname)
    js = json.dumps([title, meta, body], ensure_ascii=False)
    for old, new in (replace or {}).items():
        assert old in js, old
        js = js.replace(old, new)
    title, meta, body = json.loads(js)
    write_docx(src / rel, title, meta, body, modified=d)


def elems_of(con, fajl):
    """Egy dokumentumból jövő tudáselemek: {kulcs: (érték, állapot)}."""
    return {r[0]: (r[1], r[2]) for r in con.execute(
        "SELECT kulcs, ertek_szoveg, allapot FROM tudaselem WHERE forras_fajl=? ORDER BY kulcs", (fajl,))}


def felelos(con, folyamat):
    """A folyamatfelelős tudáselem: (érték, megbízhatóság, kulcs) vagy None."""
    return con.execute("SELECT ertek_szoveg, megbizhatosag, kulcs FROM tudaselem WHERE tipus='folyamatfelelos' "
                       "AND json_extract(targy, '$.folyamat')=?", (folyamat,)).fetchone()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    BESZ = "SZ-PU-001_Beszerzesi_szabalyzat.docx"
    KIK = "SZ-HR-003_Kikuldetesi_szabalyzat.docx"
    IT = "SZ-IT-002_Informatikai_biztonsagi_szabalyzat.docx"
    SZAMLA = mappa("Számlabefogadás") + "/FL-PU-02.docx"
    SZERZ = mappa("Szerződéskötés") + "/FL-PU-03.docx"
    REG = tudas.load_registry()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        src, db = tmp / "docs", tmp / "teszt.db"
        src.mkdir()
        process_landscape(src)
        for fname, title, meta, body in POLICIES:  # a szabályzatok egyelőre nem adnak tudáselemet, de feldolgozódnak
            write_docx(src / Path(fname).name, title, meta, body)
        write_fl(src, SZAMLA, "FL-PU-02_Szamlabefogadas_folyamatleiras.docx")
        write_fl(src, SZERZ, "FL-PU-03_Szerzodeskotes_folyamatleiras.docx")

        con = extract.open_db(db)
        ch = run(con, src)
        check("1. első szinkron: 6 új", list(ch.values()).count("uj") == 6, ch)
        before = {f: elems_of(con, f) for f in (SZAMLA, SZERZ)}
        check("   ... a folyamatleírásokból tudáselem lesz", all(before.values()), before)

        ch = run(con, src)
        check("2. újrafuttatás: semmi sem változik", not changed(ch), ch)

        with zipfile.ZipFile(src / SZERZ, "a") as z:  # bájtok változnak, tartalom nem (mint egy Word-újramentés)
            z.comment = b"ujramentve"
        n_log = con.execute("SELECT count(*) FROM valtozas").fetchone()[0]
        ch = run(con, src)
        check("3. újramentés tartalmi változás nélkül: változatlan", not changed(ch), ch)
        check("   ... és nem kerül a naplóba", con.execute("SELECT count(*) FROM valtozas").fetchone()[0] == n_log)
        write_variant(src, BESZ, {"legalább három írásos": "legalább négy írásos"})
        ch = run(con, src)
        check("   ... olyan szöveg változása, amire nincs tudáselem: a tudásbázis nem változik", not changed(ch), ch)

        write_fl(src, SZAMLA, "FL-PU-02_Szamlabefogadas_folyamatleiras.docx", {"Fekete Lili": "Tóth Gábor"})
        ch = run(con, src)
        check("4. módosítás: csak a módosított folyamatleírás", changed(ch) == {SZAMLA: "modositott"}, ch)
        log = con.execute("SELECT reszletek FROM valtozas WHERE fajl=? ORDER BY id DESC", (SZAMLA,)).fetchone()[0]
        check("   ... a napló megnevezi a változást", "Számlabefogadás" in log and "Tóth Gábor" in log, log)
        r = felelos(con, "Számlabefogadás")
        check("   ... az új felelős a tudáselemben", "Tóth Gábor" in r[0], r)
        check("   ... a többi dokumentum tudáselemei nem változtak", before[SZERZ] == elems_of(con, SZERZ))

        UJ = mappa("Jogosultságkezelés") + "/Jogosultságkezelés folyamatleírás.docx"
        write_docx(src / UJ, "Folyamatleírás – Jogosultságkezelés",
                   [("Folyamatgazda", "IT ügyfélszolgálat (Varga Kata)"), ("Utolsó módosítás", "2026.01.01.")],
                   [("h1", "1. Lépések"), ("p", "1. A munkavállaló igényli a jogosultságot.")])
        ch = run(con, src)
        check("5. új fájl: csak az új folyamatleírás kerül be", changed(ch) == {UJ: "uj"}, ch)
        r = felelos(con, "Jogosultságkezelés")
        check("   ... és a tudáselem létrejön (a folyamatot a mappája adja)", r and "Varga Kata" in r[0], r)

        (src / SZERZ).write_bytes(b"ez nem docx")
        ch = run(con, src)
        check("6. sérült fájl: hiba, de a korábbi tudáselemek megmaradnak",
              changed(ch) == {SZERZ: "hiba"} and elems_of(con, SZERZ) == before[SZERZ], ch)
        check("   ... a riport jelzi", "HIBA" in extract.build_report(con)[SZERZ][0])
        r = felelos(con, "Szerződéskötés")
        check("   ... és a tudáselem továbbra is megvan", r and "Szabó Eszter" in r[0], r)
        ch = run(con, src)
        check("   ... a következő szinkron nem próbálja újra", not changed(ch), ch)
        write_fl(src, SZERZ, "FL-PU-03_Szerzodeskotes_folyamatleiras.docx")
        ch = run(con, src)
        check("   ... a javított fájl után a hiba eltűnik a riportból",
              not changed(ch) and extract.build_report(con)[SZERZ] == ["OK"], (ch, extract.build_report(con)[SZERZ]))

        (src / SZAMLA).unlink()
        ch = run(con, src)
        check("7. törölt fájl: kikerül", changed(ch) == {SZAMLA: "torolt"}, ch)
        check("   ... a tudáselemei is", not elems_of(con, SZAMLA))
        n_orphan = con.execute("SELECT count(*) FROM tudaselem_jelolt WHERE dokumentum_id NOT IN "
                               "(SELECT id FROM forrasdokumentum)").fetchone()[0]
        check("   ... nem marad árva jelölt", n_orphan == 0, n_orphan)
        check("   ... és nincs rá tudáselem", felelos(con, "Számlabefogadás") is None)

        # egyfájlos mód (Power Automate eseményenként hívná)
        shutil.copy(src / BESZ, tmp / "masolat.docx")
        with con:
            a1 = extract.upsert_file(con, tmp / "masolat.docx", CFG, REG)[0]
        with con:
            a2 = extract.remove_file(con, "masolat.docx")[0]
        check("8. egyfájlos mód: --file és --remove", (a1, a2) == ("uj", "torolt"), (a1, a2))
        rep = extract.build_report(con)
        check("   ... a másolat törlése után nem marad duplikált azonosító a riportban",
              not any("duplikált" in w for ws in rep.values() for w in ws), rep)

        # hibalista életútja: hiány -> listán; pótlás -> lekerül; újra hiányzik -> újra listán
        KERET_KULCS = "folyamatfelelos|3.1.6"
        KERET = mappa("Keretszerződések felülvizsgálata") + "/Keretszerződések.docx"

        def hiba_row():
            r = con.execute("SELECT id, eszlelve FROM tudaselem_hiba WHERE eset='hianyzik' AND tudaselem_kulcs=?",
                            (KERET_KULCS,)).fetchone()
            return tuple(r) if r else None
        check("9. nincs forrásdokumentum -> nincs tudáselem, és nem is hiba (a dokumentáltsági mátrixban látszik)",
              hiba_row() is None and tudas.hibak_of(con, KERET_KULCS) == []
              and con.execute("SELECT count(*) FROM tudaselem WHERE kulcs=?", (KERET_KULCS,)).fetchone()[0] == 0,
              tudas.hibak_of(con, KERET_KULCS))
        write_docx(src / KERET, "Keretszerződések felülvizsgálata", [("Utolsó módosítás", "2026.01.10.")], [])
        run(con, src)
        h1 = hiba_row()
        check("   ... van folyamatleírás, de nincs benne a felelős -> a hibalistán 'hianyzik'",
              h1 is not None and con.execute("SELECT count(*) FROM tudaselem WHERE kulcs=?", (KERET_KULCS,)).fetchone()[0]
              == 0, h1)
        hk = tudas.hibak_of(con, KERET_KULCS)
        check("   ... a folyamat hibalistáján ugyanez a hiba", [h["id"] for h in hk] == [h1[0]], hk)
        run(con, src, full=True)
        check("   ... újrafeldolgozás után ugyanaz az id és 'eszlelve' (a PA felismeri, hogy nem új)",
              hiba_row() == h1, hiba_row())
        write_docx(src / KERET, "Keretszerződések felülvizsgálata",
                   [("Folyamatgazda", "Jogi osztályvezető (Szabó Eszter)"), ("Utolsó módosítás", "2026.02.01.")], [])
        run(con, src)
        check("   ... a folyamatleírás pótolja -> lekerül a hibalistáról", hiba_row() is None, hiba_row())
        r = felelos(con, "Keretszerződések felülvizsgálata")
        check("   ... és a tudáselem létrejön, hiba nélkül",
              "Szabó Eszter" in r[0] and r[1] == 0.7 and tudas.hibak_of(con, KERET_KULCS) == [], r)
        write_docx(src / KERET, "Keretszerződések felülvizsgálata", [("Utolsó módosítás", "2026.03.01.")], [])
        run(con, src)
        check("   ... újra hiányzik belőle -> újra a listán", hiba_row() is not None, hiba_row())
        (src / KERET).unlink()
        run(con, src)
        check("   ... a dokumentum is eltűnik -> lekerül a hibalistáról (nincs miben keresni)",
              hiba_row() is None, hiba_row())

        # egy jelölt -> több jelölt -> nincs
        TORZS = "folyamatfelelos|3.1.5"
        T1 = mappa("Szállítói törzsadat karbantartása") + "/FL-PU-01.docx"
        T2 = mappa("Szállítói törzsadat karbantartása") + "/Részletes leírás/régi.docx"
        write_fl(src, T1, "FL-PU-01_Szallitoi_torzsadat_folyamatleiras.docx")
        run(con, src)
        e = con.execute("SELECT ertek_szoveg, megbizhatosag, allapot FROM tudaselem WHERE kulcs=?", (TORZS,)).fetchone()
        check("10. egy folyamatleírás -> tudáselem (70%), hiba nélkül",
              tuple(e) == ("Beszerzési csoport (Molnár Réka)", 0.7, "megbizhato")
              and "elter" not in [h["eset"] for h in tudas.hibak_of(con, TORZS)], e)
        write_fl(src, T2, "FL-PU-01_Szallitoi_torzsadat_folyamatleiras.docx",
                 {"Molnár Réka": "Nagy Péter", "2025.11.20.": "2021.01.10."})
        run(con, src)
        e = con.execute("SELECT ertek_szoveg FROM tudaselem WHERE kulcs=?", (TORZS,)).fetchone()
        check("   ... egy második, régebbi leírás, ugyanaz a szerepkör más névvel -> a frissebb marad, "
              "'kis_elteres' (kicsi) a hibalistán",
              e[0] == "Beszerzési csoport (Molnár Réka)"
              and ("kis_elteres", "kicsi") in [(h["eset"], h["sulyossag"]) for h in tudas.hibak_of(con, TORZS)],
              [(h["eset"], h["sulyossag"]) for h in tudas.hibak_of(con, TORZS)])
        (src / T1).unlink()
        (src / T2).unlink()
        run(con, src)
        e = con.execute("SELECT ertek_szoveg FROM tudaselem WHERE kulcs=?", (TORZS,)).fetchone()
        check("   ... mindkettő távozik -> nincs tudáselem; nincs forrásdokumentum, így nem is hiba",
              e is None and tudas.hibak_of(con, TORZS) == [], e)

        cfg2 = copy.deepcopy(CFG)
        cfg2["metadata_labels"]["felelos"] = ["felelős vezető"]  # a „Folyamatgazda:” sort már nem ismeri fel
        with con:
            ch = {k: v[0] for k, v in extract.sync_folder(con, src, cfg2, REG).items()}
        check("11. config változás: mindent újraolvas (a felelős-címke eltűnik -> nincs folyamatfelelős)",
              con.execute("SELECT count(*) FROM tudaselem WHERE tipus='folyamatfelelos'").fetchone()[0] == 0
              and ch.get(SZERZ) == "modositott", ch)

        con.close()

    mappaszerkezet(BESZ, KIK, IT, REG)
    print(f"\n{total - fails}/{total} sikeres")


def zarolt_fajl(con, src, cfg, REG):
    """14. Nem olvasható fájl (nyitva van egy programban, a OneDrive még nem töltötte le): a szinkron nem áll le,
    a fájl 'hiba', a korábbi adatai megmaradnak, és a következő futás (feloldás után) rendben látja. Csak Windowson."""
    try:
        import msvcrt
    except ImportError:
        return
    fajl = src / "folyamatleirasok/Szamlabefogadas.docx"
    jeloltek = "SELECT count(*) FROM tudaselem_jelolt j JOIN forrasdokumentum d ON d.id = j.dokumentum_id WHERE d.fajl = ?"
    elotte = con.execute(jeloltek, ("folyamatleirasok/Szamlabefogadas.docx",)).fetchone()[0]
    write_docx(src / "Szabályzatok/uj.docx", *policy("SZ-HR-003_Kikuldetesi_szabalyzat.docx")[1:])
    meret = fajl.stat().st_size
    with open(fajl, "r+b") as f:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, meret)
        try:
            with con:
                ch = {k: v[0] for k, v in extract.sync_folder(con, src, cfg, REG).items()}
        finally:
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, meret)
    check("14. zárolt (nem olvasható) fájl: a szinkron nem áll le, a fájl 'hiba', a többi feldolgozódik, "
          "a korábbi adatai megmaradnak",
          ch.get("folyamatleirasok/Szamlabefogadas.docx") == "hiba" and ch.get("Szabályzatok/uj.docx") == "uj"
          and con.execute(jeloltek, ("folyamatleirasok/Szamlabefogadas.docx",)).fetchone()[0] == elotte > 0, ch)
    with con:
        ch = {k: v[0] for k, v in extract.sync_folder(con, src, cfg, REG).items()}
    check("   ... feloldás után a következő futás rendben látja (változatlan)",
          ch.get("folyamatleirasok/Szamlabefogadas.docx") == "valtozatlan", ch)


def mappaszerkezet(BESZ, KIK, IT, REG):
    """A forrásmappa almappákkal: a dokumentumot az útvonala azonosítja, a típusát a helye adja."""
    pol = {Path(f).name: (t, m, b) for f, t, m, b in POLICIES}
    fl = {Path(f).name: (t, m, b, d) for f, t, m, b, d in FOLYAMATLEIRASOK}
    cfg = copy.deepcopy(CFG)
    cfg["dokumentum_tipusok"] = {"folyamatleiras": ["Folyamatleírások/*"]}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        src = tmp / "forras"
        for d in ("Szabályzatok/Pénzügy", "Szabályzatok/A", "Szabályzatok/B", "folyamatleirasok", ".rejtett"):
            (src / d).mkdir(parents=True)
        write_docx(src / "Szabályzatok/Pénzügy" / BESZ, *pol[BESZ])
        write_docx(src / "Szabályzatok/A/szabalyzat.docx", *pol[KIK])  # ugyanaz a név, két mappában
        write_docx(src / "Szabályzatok/B/szabalyzat.docx", *pol[IT])
        t, m, b, d = fl["FL-PU-02_Szamlabefogadas_folyamatleiras.docx"]
        write_docx(src / "folyamatleirasok/Szamlabefogadas.docx", t, m, b, modified=d)  # a neve nem FL-*
        write_docx(src / ".rejtett/x.docx", *pol[KIK])
        write_docx(src / "Szabályzatok/~$zarolas.docx", *pol[KIK])
        con = extract.open_db(tmp / "t.db")
        with con:
            ch = {k: v[0] for k, v in extract.sync_folder(con, src, cfg, REG).items()}
        vart = {f"Szabályzatok/Pénzügy/{BESZ}", "Szabályzatok/A/szabalyzat.docx", "Szabályzatok/B/szabalyzat.docx",
                "folyamatleirasok/Szamlabefogadas.docx"}
        check("12. almappák is; azonosító = útvonal a forrásmappán belül (azonos név két mappában = két dokumentum); "
              "a rejtett mappa és a ~$ zárolási fájl kimarad", set(ch) == vart and set(ch.values()) == {"uj"}, ch)
        tipus = dict(con.execute("SELECT fajl, dokumentum_tipus FROM forrasdokumentum"))
        check("   ... a típust a mappa adja (Folyamatleírások/* minta; kis-nagybetű és ékezet nem számít)",
              tipus["folyamatleirasok/Szamlabefogadas.docx"] == "folyamatleiras"
              and {v for k, v in tipus.items() if not k.startswith("folyamat")} == {"szabalyzat"}, tipus)
        e = felelos(con, "Számlabefogadás")
        check("   ... a mappa alapján felismert folyamatleírás jelöltje is bekerül",
              con.execute("SELECT count(*) FROM tudaselem_jelolt j JOIN forrasdokumentum d ON d.id = j.dokumentum_id "
                          "WHERE d.fajl = 'folyamatleirasok/Szamlabefogadas.docx'").fetchone()[0] > 0, e)
        (src / "Szabályzatok/A").rename(src / "Szabályzatok/C")
        with con:
            ch = {k: v[0] for k, v in extract.sync_folder(con, src, cfg, REG).items()}
        check("13. áthelyezés másik mappába: a régi helyén törlődik, az új helyén új",
              ch.get("Szabályzatok/A/szabalyzat.docx") == "torolt" and ch.get("Szabályzatok/C/szabalyzat.docx") == "uj", ch)
        zarolt_fajl(con, src, cfg, REG)
        con.close()
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
