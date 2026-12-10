"""Regressziós teszt a minta-tudásbázison: tudáselemek, hibalista, kinyerő-eszközök, kimenetek.

  py fejlesztes/tesztek/teszt_tudasbazis.py

A minta-dokumentumokból (fejlesztes/mintak/make_samples.py) saját, ideiglenes adatbázist épít; a valódi szabalyzat.db-hez nem nyúl.

Alapelv: a tudásbázisban csak tudáselem van. Alfában három típus van (folyamatfelelős, -lépések, -szereplők).
A kód nem válaszol kérdésekre: a tudásbázist forrásként kapja a Copilot (kimenet.py).
"""
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

from _kozos import GYOKER as HERE, minta_docs  # noqa: E402

import extract  # noqa: E402
import kimenet  # noqa: E402
import tudas  # noqa: E402
from kinyerok._szemelyek import parse_persons  # noqa: E402

DB = None  # main() állítja be: ideiglenes adatbázis a minta-dokumentumokból

# (típus, folyamat, a tudáselem értékében kötelezően szereplő szöveg; None = NaN)
CASES = [
    ("folyamatfelelos", "Jogosultságkezelés", "Kiss Dániel"),
    ("folyamatfelelos", "Biztonsági incidenskezelés", "Horváth Bence"),
    ("folyamatfelelos", "Szerződéskötés", "Szabó Eszter"),
    ("folyamatfelelos", "Érintetti kérelmek kezelése", "Adatvédelmi tisztviselő"),
    ("folyamatfelelos", "Keretszerződések felülvizsgálata", None),
    ("folyamatlepesek", "Számlabefogadás", "egyezteti a megrendeléssel"),
    ("folyamatlepesek", "Szállítói törzsadat karbantartása", "négy szem elve"),
    ("folyamatlepesek", "Jogosultságkezelés", None),
    ("folyamatszereplok", "Szerződéskötés", "Résztvevő: Vezérigazgató"),
    ("folyamatszereplok", "Számlabefogadás", "Jóváhagyó: Gazdasági igazgató"),
]


def elem(con, tipus, folyamat):
    """Egy tudáselem a DB-ből (értelmezett értékkel) és a hibalistája."""
    con.row_factory = sqlite3.Row
    r = con.execute("SELECT * FROM tudaselem WHERE tipus=? AND json_extract(targy, '$.folyamat')=?",
                    (tipus, folyamat)).fetchone()
    if not r:
        return None
    e = dict(r)
    e["ertek"] = json.loads(e["ertek"]) if e["ertek"] else None
    e["hibak"] = tudas.hibak_of(con, e["kulcs"])
    return e


def main():
    global DB
    sys.stdout.reconfigure(encoding="utf-8")
    tmp_db = Path(tempfile.mkdtemp(prefix="teszt_tudasbazis_"))
    DB = tmp_db / "teszt.db"
    cfg0 = json.load(open(HERE / "config.json", encoding="utf-8"))
    epit = extract.open_db(DB)
    with epit:
        extract.sync_folder(epit, minta_docs(), cfg0)
    epit.close()
    try:
        return _tesztek()
    finally:
        shutil.rmtree(tmp_db, ignore_errors=True)


def _tesztek():
    con = sqlite3.connect(DB)
    fails = total = 0

    def chk(label, name, cond, info):
        nonlocal fails, total
        total += 1
        fails += not cond
        print(f"{'OK  ' if cond else 'HIBA'} [{label:>12}] {name}" + ("" if cond else f"\n      kapott: {info}"))

    for tipus, folyamat, must in CASES:
        e = elem(con, tipus, folyamat)
        ok = e is not None and (e["ertek_szoveg"] is None if must is None else must in (e["ertek_szoveg"] or ""))
        chk(tipus, f"{folyamat}: {must or 'NaN'}", ok, e and e["ertek_szoveg"])
    chk("alapelv", "amiről nincs tudáselem-típus, az nincs a DB-ben (pl. pénztárkezelés: csak párosítatlan jelölt)",
        con.execute("SELECT count(*) FROM tudaselem WHERE json_extract(targy, '$.folyamat')='Pénztárkezelés'").fetchone()[0] == 0
        and con.execute("SELECT dokumentum FROM tudaselem_hiba WHERE eset='nem_parositott'").fetchone()[0]
        == "FL-PE-01_Penztarkezeles_folyamatleiras.docx", "")

    # forrásprioritás és megbízhatóság
    e = elem(con, "folyamatfelelos", "Jogosultságkezelés")
    chk("tudaselem", "szabályzatból -> 100%, üres hibalista", e["megbizhatosag"] == 1.0 and e["hibak"] == [], e)
    e = elem(con, "folyamatfelelos", "Szállítói törzsadat karbantartása")
    chk("tudaselem", "szabályzatban üres -> folyamatleírásból, 70% + dátum",
        "Molnár Réka" in e["ertek_szoveg"] and e["megbizhatosag"] == 0.7 and e["forras_datum"] == "2025.11.20."
        and e["allapot"] == "potolt" and "potolt" in [h["eset"] for h in e["hibak"]], e)
    e = elem(con, "folyamatfelelos", "Keretszerződések felülvizsgálata")
    chk("tudaselem", "sehol nincs -> NaN + hibalista: hianyzik",
        e["megbizhatosag"] is None and e["ertek"] is None and [h["eset"] for h in e["hibak"]] == ["hianyzik"], e)
    e = elem(con, "folyamatfelelos", "Számlabefogadás")
    chk("tudaselem", "eltérő folyamatleírás -> a szabályzat nyer (100%)",
        "Tóth Gábor" in e["ertek_szoveg"] and "Fekete Lili" not in e["ertek_szoveg"] and e["megbizhatosag"] == 1.0, e)
    el = [h for h in e["hibak"] if h["eset"] == "elter"]
    chk("hibalista", "eltérés -> hibalista: elter, mindkét jelölttel (érték, fájl, hely)",
        len(el) == 1 and {j["ertek_szoveg"] for j in el[0]["jeloltek"]}
        == {"Pénzügyi csoportvezető (Tóth Gábor)", "Pénzügyi csoportvezető (Fekete Lili)"}
        and all(j["fajl"] and j["hely"] for j in el[0]["jeloltek"]), e["hibak"])
    chk("tudaselem", "a tudáselem kulcsa", e["kulcs"] == "folyamatfelelos|SZ-PU-001|szamlabefogadas", e["kulcs"])
    chk("tudaselem", "a jelölt helye a forrásban", e["forras_hely"] == "1. táblázat, 5. sor", e["forras_hely"])

    # forma
    cases = [("Pénzügyi csoportvezető (Tóth Gábor)", [{"szerepkor": "Pénzügyi csoportvezető", "nev": "Tóth Gábor"}]),
             ("Kiss Dániel; Gazdasági igazgató", [{"szerepkor": None, "nev": "Kiss Dániel"},
                                                 {"szerepkor": "Gazdasági igazgató", "nev": None}]),
             ("IT ügyfélszolgálat", [{"szerepkor": "IT ügyfélszolgálat", "nev": None}])]
    for txt, want in cases:
        chk("forma", f"„{txt}”", parse_persons(txt) == want, parse_persons(txt))

    # alapelv: a tudásbázisban csak tudáselem (és bizonyítéka) van
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    chk("alapelv", "nincs tudáselemen kívüli tartalom-tábla",
        tables == {"meta", "forrasdokumentum", "tudaselem_jelolt", "tudaselem", "tudaselem_hiba", "valtozas"}, tables)

    # keretrendszer: kinyerők betöltése és a Dokumentum kereső metódusai
    reg = tudas.load_registry()
    k = extract.load_kinyerok(reg)
    chk("keret", "minden típusnak van kinyerője", set(k) == set(reg["tipusok"]), k)
    bad = json.loads(json.dumps(reg))
    bad["tipusok"]["nincs_ilyen"] = {**reg["tipusok"]["folyamatfelelos"]}
    try:
        extract.load_kinyerok(bad)
        chk("keret", "hiányzó kinyerő -> érthető hiba", False, "nem dobott hibát")
    except RuntimeError as ex:
        chk("keret", "hiányzó kinyerő -> érthető hiba", "kinyerok/nincs_ilyen.py" in str(ex), ex)
    cfg = json.load(open(HERE / "config.json", encoding="utf-8"))
    doc = extract.Dokumentum(minta_docs() / "SZ-PU-001_Beszerzesi_szabalyzat.docx", cfg)
    chk("keret", "doc.fejlec()", doc.fejlec("azonosito") == "SZ-PU-001" and doc.datum == "2025.03.01.", doc.azonositas())
    chk("keret", "doc.tablazat_sorok()", len(doc.tablazat_sorok(["folyamat", "felelos"])) == 6, doc.tablazat_sorok(["folyamat"]))
    hits = doc.keres(r"(\d[\d ]*\d) Ft")
    chk("keret", "doc.keres() (formátumkereső)", hits and hits[0][0].group(1) == "500 000" and "Értékhatárok" in hits[0][1],
        [(m.group(0), h) for m, h, _ in hits])

    # tárgy: a definíció "targy" része szerint
    t = reg["tipusok"]["folyamatfelelos"]
    chk("tárgy", "kulcs: a 'pontos' mező változatlan, a 'normalizalt' kisbetű/ékezet nélkül",
        tudas.targy_kulcs("folyamatfelelos", t, {"szabalyzat": "SZ-PU-001", "folyamat": "Számlabefogadás"})
        == "folyamatfelelos|SZ-PU-001|szamlabefogadas", "")
    chk("tárgy", "a tárgyat létrehozó forrásnak a teljes kulcs kell",
        "szabalyzat" in (tudas.targy_ellenoriz("folyamatfelelos", t, {"folyamat": "X"}, True) or ""), "")
    chk("tárgy", "a többi forrásnak elég a párosítás mezője",
        tudas.targy_ellenoriz("folyamatfelelos", t, {"folyamat": "X"}, False) is None, "")
    chk("tárgy", "elgépelt tárgymező -> hiba",
        "folymat" in (tudas.targy_ellenoriz("folyamatfelelos", t, {"folymat": "X"}, False) or ""), "")

    # eszközök: szerkezet és próbafuttatás (adatbázis nélkül)
    docs = minta_docs()
    sz = extract.szerkezet(docs / "FL-PU-02_Szamlabefogadas_folyamatleiras.docx", cfg)
    chk("eszköz", "--szerkezet: a fejlécsorhoz megmutatja a config kulcsát",
        {r["cimke"]: r["config_kulcs"] for r in sz["fejlec_sorok"]}.get("Folyamat") == "folyamat", sz["fejlec_sorok"])
    pr = extract.proba([docs / "SZ-PU-001_Beszerzesi_szabalyzat.docx"], cfg, reg)[0]
    fr = {f["forras"]: f for f in pr["forrasok"]}
    chk("eszköz", "--proba: 6 jelölt kulccsal, a folyamatleírás-forrás nem fut szabályzaton",
        len(fr["szabalyzat_matrix"]["jeloltek"]) == 6 and all(j["kulcs"] for j in fr["szabalyzat_matrix"]["jeloltek"])
        and not fr["folyamatleiras"]["fut"] and not pr["hibak"], pr)
    import kinyerok.folyamatfelelos as ff
    orig = ff.Folyamatfelelos.szabalyzat_matrix
    ff.Folyamatfelelos.szabalyzat_matrix = lambda self, doc: [extract.Jelolt({"folyamat": "X"}, "Valaki", "próba")]
    try:
        pr = extract.proba([docs / "SZ-PU-001_Beszerzesi_szabalyzat.docx"], cfg, reg)[0]
        chk("eszköz", "--proba: hibás kinyerő -> megmondja, melyik metódus, hol, mi hiányzik",
            any("szabalyzat_matrix()" in h and "hiányzó tárgymező(k): szabalyzat" in h for h in pr["hibak"]), pr["hibak"])
        try:
            extract.candidates(extract.Dokumentum(docs / "SZ-PU-001_Beszerzesi_szabalyzat.docx", cfg), reg,
                               extract.load_kinyerok(reg))
            chk("eszköz", "éles futásnál a hibás kinyerő leállít (semmi sem kerül a DB-be)", False, "nem dobott hibát")
        except RuntimeError as ex:
            chk("eszköz", "éles futásnál a hibás kinyerő leállít (semmi sem kerül a DB-be)", "tárgymező" in str(ex), ex)
    finally:
        ff.Folyamatfelelos.szabalyzat_matrix = orig

    # második típus: folyamatlépések
    e = elem(con, "folyamatlepesek", "Számlabefogadás")
    chk("lépések", "egy tudáselem a teljes leírással, a folyamatleírásból 100% (típusonkénti megbízhatóság)",
        e["kulcs"] == "folyamatlepesek|SZ-PU-001|szamlabefogadas" and len(e["ertek"]["lepesek"]) == 4
        and e["megbizhatosag"] == 1.0 and e["allapot"] == "megbizhato"
        and not {"hianyzik", "elter"} & {h["eset"] for h in e["hibak"]}, e)
    e = elem(con, "folyamatlepesek", "Jogosultságkezelés")
    chk("lépések", "nincs folyamatleírás -> NaN + hibalista: hianyzik",
        e["ertek"] is None and [h["eset"] for h in e["hibak"]] == ["hianyzik"], e)
    n = con.execute("SELECT count(*) FROM tudaselem_jelolt WHERE tipus='folyamatlepesek' AND forras='szabalyzat_matrix' "
                    "AND ertek IS NOT NULL").fetchone()[0]
    chk("lépések", "csak_targy forrás: a szabályzat mátrixa csak tárgyat ad, értéket nem", n == 0, n)
    chk("lépések", "ugyanaz a tárgy, mint a folyamatfelelősnél (kulcs a típus nélkül egyezik)",
        {k.split("|", 1)[1] for (k,) in con.execute("SELECT kulcs FROM tudaselem WHERE tipus='folyamatlepesek'")}
        == {k.split("|", 1)[1] for (k,) in con.execute("SELECT kulcs FROM tudaselem WHERE tipus='folyamatfelelos'")}, "")
    kl = extract.load_kinyerok(reg)["folyamatlepesek"]
    chk("lépések", "azonos(): a sorszámozás és az ékezet nem számít, a tartalom igen",
        kl.azonos(kl.ertelmez("1. Iktatás\n2. Egyeztetés"), kl.ertelmez("Iktatas\nEgyeztetes"))
        and not kl.azonos(kl.ertelmez("1. Iktatás"), kl.ertelmez("1. Utalás")), "")
    fz = extract.Dokumentum(docs / "FL-PU-02_Szamlabefogadas_folyamatleiras.docx", cfg).szakasz("lépések")
    chk("keret", "doc.szakasz(): cím szerint a fejezet bekezdései", len(fz.bekezdesek()) == 4
        and fz.hely == "„1. Lépések” fejezet", fz)

    # harmadik típus: folyamatszereplők
    e = elem(con, "folyamatszereplok", "Szerződéskötés")
    chk("szereplők", "van BIC export -> az adja (elsődleges, 100%): a szerepkörök, „résztvevő” szereppel",
        e["ertek"] == [
            {"szerep": "résztvevő", "szerepkor": "Jogi osztályvezető", "nev": None},
            {"szerep": "résztvevő", "szerepkor": "Vezérigazgató", "nev": None},
            {"szerep": "résztvevő", "szerepkor": "Beszerzési csoport", "nev": None}]
        and e["forras"] == "bic_word" and e["megbizhatosag"] == 1.0 and e["allapot"] == "megbizhato", e)
    e = elem(con, "folyamatszereplok", "Számlabefogadás")
    chk("szereplők", "nincs BIC export -> a szabályzat adja (pótolt); a folyamatleírás más szerepköröket ír: elter",
        "Tóth Gábor" in e["ertek_szoveg"] and e["allapot"] == "potolt"
        and sorted(h["eset"] for h in e["hibak"]) == ["elter", "potolt"], e)
    teljes = {t: elem(con, t, "Szerződéskötés") for t in ("folyamatfelelos", "folyamatlepesek", "folyamatszereplok")}
    chk("teljes példa", "Szerződéskötés: felelős, lépések és szereplők is megvan, megbízható, hiba nélkül",
        all(x and x["allapot"] == "megbizhato" and x["hibak"] == [] for x in teljes.values()),
        {t: (x["allapot"], x["hibak"]) if x else None for t, x in teljes.items()})
    ks = extract.load_kinyerok(reg)["folyamatszereplok"]
    chk("szereplők", "azonos(): a szerep nevének írásmódja nem számít, a szereplő és a szerep igen",
        ks.azonos(ks.ertelmez("Felelős: Kiss Dániel"), ks.ertelmez("felelős: Kiss Dániel"))
        and not ks.azonos(ks.ertelmez("Felelős: Kiss Dániel"), ks.ertelmez("Jóváhagyó: Kiss Dániel")), "")
    chk("szereplők", "azonos(): a szerepkör számít, a személy neve nem",
        ks.azonos(ks.ertelmez("Felelős: Jogi osztályvezető (Szabó Eszter)"),
                  ks.ertelmez("Felelős: Jogi osztályvezető (Kiss Dániel)"))
        and not ks.azonos(ks.ertelmez("Felelős: Jogi osztályvezető"), ks.ertelmez("Felelős: Jogi osztály")), "")
    chk("szereplők", "azonos(): a „résztvevő” nem eltérés a konkrét szerephez képest; két konkrét szerep igen",
        ks.azonos(ks.ertelmez("Résztvevő: Vezérigazgató\nRésztvevő: Jogi osztály"),
                  ks.ertelmez("Jóváhagyó: Vezérigazgató\nKözreműködő: Jogi osztály"))
        and not ks.azonos(ks.ertelmez("Felelős: Vezérigazgató"), ks.ertelmez("Jóváhagyó: Vezérigazgató")), "")
    kf = extract.load_kinyerok(reg)["folyamatfelelos"]
    resztvevok = {"ertek": ks.ertelmez("Résztvevő: Jogi osztályvezető\nRésztvevő: Vezérigazgató")}
    chk("felelős", "a szereplők között: szerepkör alapján; a „résztvevő” szereplő nem hiba, a hiányzó szerepkör igen",
        kf.felelos_a_szereplok_kozott({"ertek": kf.ertelmez("Jogi osztályvezető (Szabó Eszter)")}, resztvevok, {}) == []
        and [h["kulcs"] for h in kf.felelos_a_szereplok_kozott({"ertek": kf.ertelmez("Gazdasági igazgató")},
                                                              resztvevok, {})] == ["nincs"], "")
    np = {}
    for tipus, szoveg in con.execute("SELECT tipus, szoveg FROM tudaselem_hiba WHERE eset='nem_parositott'"):
        np.setdefault(tipus, []).append(szoveg)
    chk("hibalista", "nem_parositott minden kinyerőnél: ha a jelöltje egyik tudáselemhez sem kapcsolható "
        "(Pénztárkezelés: felelős + lépések; Change Management BIC export: szereplők)",
        any("Pénztárkezelés" in x for x in np.get("folyamatfelelos", []))
        and any("Pénztárkezelés" in x for x in np.get("folyamatlepesek", []))
        and any("Change Management" in x for x in np.get("folyamatszereplok", [])), np)
    chk("keret", "a BIC Word exportot a tartalma alapján ismeri fel (Cím4: Process graphic + Description of used "
        "resources), a folyamat neve a cím a Process Landscape sorszáma nélkül",
        con.execute("SELECT dokumentum_tipus FROM forrasdokumentum WHERE fajl LIKE '%3.1.4 Szerz%'").fetchone()[0]
        == "bic_word" and elem(con, "folyamatszereplok", "Szerződéskötés")["forras_fajl"].endswith("3.1.4 Szerződéskötés.docx"),
        "")

    # ellenőrzések: tudáselem / jelölt összevetése egy másik tudáselemmel (tudaselemek.json -> ellenorzesek)
    e = elem(con, "folyamatlepesek", "Számlabefogadás")
    talalt = sorted((h["eset"], h["szoveg"]) for h in e["hibak"])
    chk("ellenőrzés", "lépések vs szereplők: a lépésben említett, de nem szereplő szereplők a hibalistán",
        [x for x, _ in talalt] == ["lepes_szereplo_nem_szereplo"] * 2
        and any("„Pénzügyi csoport”" in sz and "1. lépés" in sz for _, sz in talalt)
        and any("„Költséghely-gazda”" in sz and "4. lépés" in sz for _, sz in talalt), talalt)
    h = e["hibak"][0]
    chk("ellenőrzés", "a hiba mellett a vizsgált jelölt és az összevetett tudáselem is ott van",
        h["jeloltek"][0]["fajl"] == "FL-PU-02_Szamlabefogadas_folyamatleiras.docx"
        and h["jeloltek"][1]["osszevetve"] == "folyamatszereplok|SZ-PU-001|szamlabefogadas", h["jeloltek"])
    import kinyerok.folyamatlepesek as fl
    ismert = {("jogi", "osztaly"): "Jogi osztály", ("jogi", "osztalyvezeto"): "Jogi osztályvezető"}
    chk("ellenőrzés", "szereplő felismerése: ragozott alak igen, összetett szó nem ('osztályvezető' ≠ 'osztály')",
        fl._emlitett("a jogi osztalynak kuldi".split(), ismert) == [("jogi", "osztaly")]
        and fl._emlitett("a jogi osztalyvezeto alairja".split(), ismert) == [("jogi", "osztalyvezeto")], "")
    e = elem(con, "folyamatfelelos", "Szállítói törzsadat karbantartása")
    chk("ellenőrzés", "felelős vs szereplők: a pótolt felelős nincs a szereplők között -> felelos_nem_szereplo",
        "felelos_nem_szereplo" in [h["eset"] for h in e["hibak"]], e["hibak"])
    bad = json.loads(json.dumps(reg))
    bad["tipusok"]["folyamatlepesek"]["ellenorzesek"]["lepes_szereplo_nem_szereplo"]["szabaly"] = "nincs_ilyen_metodus"
    try:
        extract.load_kinyerok(bad)
        chk("ellenőrzés", "hiányzó szabály-metódus -> érthető hiba", False, "nem dobott hibát")
    except RuntimeError as ex:
        chk("ellenőrzés", "hiányzó szabály-metódus -> érthető hiba", "nincs_ilyen_metodus" in str(ex), ex)

    esetek = {(r[0], r[1]) for r in con.execute("SELECT DISTINCT tipus, eset FROM tudaselem_hiba")}
    chk("hibalista", "csak a definícióban felsorolt esetek",
        all(x in reg["tipusok"][t]["hibak"] or x in reg["tipusok"][t].get("ellenorzesek", {}) for t, x in esetek), esetek)
    cols = {r[1] for r in con.execute("PRAGMA table_info(tudaselem_hiba)")}
    chk("hibalista", "nincs címzett / küldési állapot", not cols & {"cimzettek", "allapot", "uzenet"}, cols)

    # kimenetek: emberi HTML + Copilot-forrás (Dataverse tábla)
    n_elem = con.execute("SELECT count(*) FROM tudaselem").fetchone()[0]
    n_hiba = con.execute("SELECT count(*) FROM tudaselem_hiba").fetchone()[0]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        kimenet.write_kimenet(DB, tmp, reg)
        sorok = json.loads((tmp / "dataverse/tudaselem.json").read_text(encoding="utf-8"))
        hsorok = json.loads((tmp / "dataverse/tudaselem_hiba.json").read_text(encoding="utf-8"))
        fej = (tmp / "dataverse/tudaselem.csv").read_text(encoding="utf-8-sig").splitlines()[0].split(",")
        emberi = (tmp / "tudasbazis.html").read_text(encoding="utf-8")
    chk("kimenet", "Dataverse: tudáselemenként egy sor, egyedi kulccsal; a hibalista teljes",
        len(sorok) == n_elem == len({s["kulcs"] for s in sorok}) and len(hsorok) == n_hiba, (len(sorok), len(hsorok)))
    chk("kimenet", "a CSV oszlopai = a JSON mezői (ugyanaz a tábla)", fej == kimenet.TUDASELEM_OSZLOPOK, fej)
    s = next(x for x in sorok if x["kulcs"] == "folyamatfelelos|SZ-PU-001|szamlabefogadas")
    chk("kimenet", "leírás: önmagában érthető (típus, tárgy, érték, forrás, állapot, problémák)",
        all(x in s["leiras"] for x in ("Folyamatfelelős", "Számlabefogadás", "Tóth Gábor", "SZ-PU-001_Beszerzesi",
                                         "megbízható", "Ismert problémák", "Fekete Lili")), s["leiras"])
    s = next(x for x in sorok if x["kulcs"] == "folyamatfelelos|SZ-PU-001|keretszerzodesek felulvizsgalata")
    chk("kimenet", "NaN tudáselem: kimondja, hogy nincs adat", "Nincs adat" in s["leiras"] and s["megbizhatosag"] is None,
        s["leiras"])
    chk("kimenet", "hibaeset leírása a definícióból",
        all(h["eset_leiras"] for h in hsorok), [h["eset"] for h in hsorok if not h["eset_leiras"]])
    chk("kimenet", "emberi HTML: minden tárgy és a tárgy nélküli hiba is benne",
        all(kimenet._e(x["targy_megnevezes"]) in emberi for x in sorok)
        and "Tudáselemhez nem köthető hibák" in emberi and "FL-PE-01" in emberi, "")

    con.close()
    print(f"\n{total - fails}/{total} sikeres")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
