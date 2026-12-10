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
    return copy.deepcopy(next(p for p in POLICIES if p[0] == fname))


def write_variant(folder, fname, replace):
    """Egy minta-szabályzat módosított változata: szövegcserék a teljes tartalomban."""
    _, title, meta, body = policy(fname)
    js = json.dumps([title, meta, body], ensure_ascii=False)
    for old, new in replace.items():
        assert old in js, old
        js = js.replace(old, new)
    title, meta, body = json.loads(js)
    write_docx(folder / fname, title, meta, body)


def elems_of(con, azonosito):
    """Egy szabályzat tudáselemei: {kulcs: (érték, állapot)}."""
    return {r[0]: (r[1], r[2]) for r in con.execute(
        "SELECT kulcs, ertek_szoveg, allapot FROM tudaselem WHERE json_extract(targy, '$.szabalyzat')=? ORDER BY kulcs", (azonosito,))}


def felelos(con, folyamat):
    """A folyamatfelelős tudáselem: (érték, megbízhatóság, kulcs) vagy None."""
    return con.execute("SELECT ertek_szoveg, megbizhatosag, kulcs FROM tudaselem WHERE tipus='folyamatfelelos' "
                       "AND json_extract(targy, '$.folyamat')=?", (folyamat,)).fetchone()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    BESZ = "SZ-PU-001_Beszerzesi_szabalyzat.docx"
    KIK = "SZ-HR-003_Kikuldetesi_szabalyzat.docx"
    IT = "SZ-IT-002_Informatikai_biztonsagi_szabalyzat.docx"
    REG = tudas.load_registry()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        src, db = tmp / "docs", tmp / "teszt.db"
        src.mkdir()
        for fname, title, meta, body in POLICIES:
            write_docx(src / fname, title, meta, body)

        con = extract.open_db(db)
        ch = run(con, src)
        check("1. első szinkron: 4 új", list(ch.values()).count("uj") == 4, ch)
        before = {az: elems_of(con, az) for az in ("SZ-HR-003", "SZ-IT-002")}

        ch = run(con, src)
        check("2. újrafuttatás: semmi sem változik", not changed(ch), ch)

        with zipfile.ZipFile(src / BESZ, "a") as z:  # bájtok változnak, tartalom nem (mint egy Word-újramentés)
            z.comment = b"ujramentve"
        n_log = con.execute("SELECT count(*) FROM valtozas").fetchone()[0]
        ch = run(con, src)
        check("3. újramentés tartalmi változás nélkül: változatlan", not changed(ch), ch)
        check("   ... és nem kerül a naplóba", con.execute("SELECT count(*) FROM valtozas").fetchone()[0] == n_log)
        write_variant(src, BESZ, {"legalább három írásos": "legalább négy írásos"})
        ch = run(con, src)
        check("   ... olyan szöveg változása, amire nincs tudáselem: a tudásbázis nem változik", not changed(ch), ch)

        write_variant(src, BESZ, {"Tóth Gábor": "Fekete Lili", '"3.1"': '"3.2"'})
        ch = run(con, src)
        check("4. módosítás: csak a beszerzési szabályzat módosult", changed(ch) == {BESZ: "modositott"}, ch)
        log = con.execute("SELECT reszletek FROM valtozas WHERE fajl=? ORDER BY id DESC", (BESZ,)).fetchone()[0]
        check("   ... a napló megnevezi a változást", "Számlabefogadás" in log and "Fekete Lili" in log, log)
        r = felelos(con, "Számlabefogadás")
        check("   ... az új felelős a tudáselemben", "Fekete Lili" in r[0], r)
        check("   ... a többi szabályzat tudáselemei nem változtak",
              before == {az: elems_of(con, az) for az in ("SZ-HR-003", "SZ-IT-002")})

        write_docx(src / "SZ-IT-005_Mobil_eszkoz_szabalyzat.docx", "Mobileszköz-szabályzat",
                   [("Azonosító", "SZ-IT-005"), ("Verzió", "1.0"), ("Hatályba lépés", "2026.01.01."),
                    ("Szabályzat gazdája", "IT igazgató")],
                   [("h1", "1. Felelősségi mátrix"),
                    ("table", [["Folyamat", "Felelős", "Jóváhagyó", "Közreműködő"],
                               ["Mobiltelefon igénylése", "IT ügyfélszolgálat (Varga Kata)", "Közvetlen vezető", "Beszerzési csoport"]])])
        ch = run(con, src)
        check("5. új fájl: csak az új szabályzat kerül be", changed(ch) == {"SZ-IT-005_Mobil_eszkoz_szabalyzat.docx": "uj"}, ch)
        r = felelos(con, "Mobiltelefon igénylése")
        check("   ... és a tudáselem létrejön", r and "Varga Kata" in r[0], r)

        (src / IT).write_bytes(b"ez nem docx")
        ch = run(con, src)
        check("6. sérült fájl: hiba, de a korábbi tudáselemek megmaradnak",
              changed(ch) == {IT: "hiba"} and elems_of(con, "SZ-IT-002") == before["SZ-IT-002"], ch)
        check("   ... a riport jelzi", "HIBA" in extract.build_report(con)[IT][0])
        r = felelos(con, "Jogosultságkezelés")
        check("   ... és a tudáselem továbbra is megvan", r and "Kiss Dániel" in r[0], r)
        ch = run(con, src)
        check("   ... a következő szinkron nem próbálja újra", not changed(ch), ch)
        _, title, meta, body = policy(IT)
        write_docx(src / IT, title, meta, body)
        ch = run(con, src)
        check("   ... a javított fájl után a hiba eltűnik a riportból",
              not changed(ch) and extract.build_report(con)[IT] == ["OK"], (ch, extract.build_report(con)[IT]))

        (src / KIK).unlink()
        ch = run(con, src)
        check("7. törölt fájl: kikerül", changed(ch) == {KIK: "torolt"}, ch)
        check("   ... a tudáselemei is", not elems_of(con, "SZ-HR-003"))
        n_orphan = con.execute("SELECT count(*) FROM tudaselem_jelolt WHERE dokumentum_id NOT IN "
                               "(SELECT id FROM forrasdokumentum)").fetchone()[0]
        check("   ... nem marad árva jelölt", n_orphan == 0, n_orphan)
        check("   ... és nincs rá tudáselem", felelos(con, "Szállásfoglalás") is None)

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

        # hibalista életútja: hiány -> listán; pótlás a szabályzatban -> lekerül; újra hiányzik -> újra listán
        KERET_KULCS = "folyamatfelelos|SZ-PU-001|keretszerzodesek felulvizsgalata"

        def hiba_row():
            r = con.execute("SELECT id, eszlelve FROM tudaselem_hiba WHERE eset='hianyzik' AND tudaselem_kulcs=?",
                            (KERET_KULCS,)).fetchone()
            return tuple(r) if r else None
        h1 = hiba_row()
        check("9. hiányzó felelős -> NaN tudáselem + a hibalistán 'hianyzik'",
              h1 is not None and con.execute("SELECT allapot FROM tudaselem WHERE kulcs=?", (KERET_KULCS,)).fetchone()[0]
              == "hianyzik", h1)
        hk = tudas.hibak_of(con, KERET_KULCS)
        check("   ... a tudáselem hibalistáján ugyanez a hiba", [h["id"] for h in hk] == [h1[0]], hk)
        run(con, src, full=True)
        check("   ... újrafeldolgozás után ugyanaz az id és 'eszlelve' (a PA felismeri, hogy nem új)",
              hiba_row() == h1, hiba_row())
        base = {"Tóth Gábor": "Fekete Lili"}
        write_variant(src, BESZ, {**base, '"Keretszerződések felülvizsgálata", "", ""':
                                  '"Keretszerződések felülvizsgálata", "Jogi osztályvezető (Szabó Eszter)", "Vezérigazgató"'})
        run(con, src)
        check("   ... a szabályzat pótolja -> lekerül a hibalistáról", hiba_row() is None, hiba_row())
        r = felelos(con, "Keretszerződések felülvizsgálata")
        check("   ... és a tudáselem már 100%, hiba nélkül",
              "Szabó Eszter" in r[0] and r[1] == 1.0 and tudas.hibak_of(con, KERET_KULCS) == [], r)
        write_variant(src, BESZ, base)
        run(con, src)
        check("   ... újra hiányzik -> újra a listán", hiba_row() is not None, hiba_row())

        # forrásprioritás frissítéskor: folyamatleírás érkezik / távozik
        TORZS = "folyamatfelelos|SZ-PU-001|szallitoi torzsadat karbantartasa"
        fl = next(x for x in FOLYAMATLEIRASOK if x[0].startswith("FL-PU-01"))
        write_docx(src / fl[0], fl[1], fl[2], fl[3], modified=fl[4])
        run(con, src)
        e = con.execute("SELECT ertek_szoveg, megbizhatosag, allapot FROM tudaselem WHERE kulcs=?", (TORZS,)).fetchone()
        check("10. folyamatleírás érkezik -> a NaN tudáselem pótlódik (70%)",
              tuple(e) == ("Beszerzési csoport (Molnár Réka)", 0.7, "potolt"), e)
        (src / fl[0]).unlink()
        run(con, src)
        e = con.execute("SELECT ertek_szoveg, allapot FROM tudaselem WHERE kulcs=?", (TORZS,)).fetchone()
        check("   ... és távozik -> újra NaN", tuple(e) == (None, "hianyzik"), e)

        cfg2 = copy.deepcopy(CFG)
        cfg2["matrix_columns"]["felelos"] = ["folyamatgazda"]  # a "Felelős" oszlopot már nem ismeri fel
        with con:
            ch = {k: v[0] for k, v in extract.sync_folder(con, src, cfg2, REG).items()}
        check("11. config változás: mindent újraolvas (a mátrix eltűnik -> nincs tudáselem)",
              con.execute("SELECT count(*) FROM tudaselem").fetchone()[0] == 0 and set(ch.values()) == {"modositott"}, ch)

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
    fajl = src / "Szabályzatok/B/szabalyzat.docx"
    jeloltek = "SELECT count(*) FROM tudaselem_jelolt j JOIN forrasdokumentum d ON d.id = j.dokumentum_id WHERE d.fajl = ?"
    elotte = con.execute(jeloltek, ("Szabályzatok/B/szabalyzat.docx",)).fetchone()[0]
    write_docx(src / "Szabályzatok/uj.docx", *next((t, m, b) for f, t, m, b in POLICIES if f == "SZ-HR-003_Kikuldetesi_szabalyzat.docx"))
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
          ch.get("Szabályzatok/B/szabalyzat.docx") == "hiba" and ch.get("Szabályzatok/uj.docx") == "uj"
          and con.execute(jeloltek, ("Szabályzatok/B/szabalyzat.docx",)).fetchone()[0] == elotte > 0, ch)
    with con:
        ch = {k: v[0] for k, v in extract.sync_folder(con, src, cfg, REG).items()}
    check("   ... feloldás után a következő futás rendben látja (változatlan)",
          ch.get("Szabályzatok/B/szabalyzat.docx") == "valtozatlan", ch)


def mappaszerkezet(BESZ, KIK, IT, REG):
    """A forrásmappa almappákkal: a dokumentumot az útvonala azonosítja, a típusát a helye adja."""
    pol = {f: (t, m, b) for f, t, m, b in POLICIES}
    fl = {f: (t, m, b, d) for f, t, m, b, d in FOLYAMATLEIRASOK}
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
