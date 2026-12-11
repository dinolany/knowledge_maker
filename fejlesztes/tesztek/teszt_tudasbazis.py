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

# (típus, folyamat, a tudáselem értékében kötelezően szereplő szöveg; None = nincs tudáselem)
CASES = [
    ("folyamatfelelos", "Szerződéskötés", "Szabó Eszter"),
    ("folyamatfelelos", "Számlabefogadás", "Fekete Lili"),
    ("folyamatfelelos", "Jogosultságkezelés", None),
    ("folyamatfelelos", "Keretszerződések felülvizsgálata", None),
    ("folyamatlepesek", "Számlabefogadás", "egyezteti a megrendeléssel"),
    ("folyamatlepesek", "Szállítói törzsadat karbantartása", "négy szem elve"),
    ("folyamatlepesek", "Jogosultságkezelés", "Service desk felületén"),
    ("folyamatlepesek", "Biztonsági incidenskezelés", "Incidens kivizsgálása (A - Információbiztonsági vezető"),
    ("folyamatlepesek", "Change Management", "Change jegy nyitása (R - Igénylő)"),
    ("folyamatszereplok", "Szerződéskötés", "Résztvevő: Vezérigazgató"),
    ("folyamatszereplok", "Számlabefogadás", "Jóváhagyó: Költséghely-gazda"),
    ("folyamatszereplok", "Havaria Handling", None),
    ("folyamatszereplok", "Biztonsági incidenskezelés", "Jóváhagyó: Információbiztonsági vezető"),
]
SZAB = "02_BIR/SZ/SZ-PU-001_Beszerzesi_szabalyzat.docx"
FL_SZAMLA = ("01_EDTHU Process Landscape/3_Beszerzés/3.1_Beszerzés/3.1.3_Számlabefogadás/3.1.3_Csatolmányok/"
             "FL-PU-02_Szamlabefogadas_folyamatleiras.docx")


def hibak_folyamat(con, tipus, folyamat):
    """Egy folyamat hibái egy típusnál (akkor is, ha nincs tudáselem)."""
    return sorted(r[0] for r in con.execute("SELECT eset FROM tudaselem_hiba WHERE tipus=? AND "
                                            "json_extract(targy, '$.folyamat')=?", (tipus, folyamat)))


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


def elemek(con, tipus, folyamat):
    """Gyűjtő típus: a folyamat tudáselemei (elemenként egy), a kinyerés sorrendjében, értelmezett értékkel."""
    con.row_factory = sqlite3.Row
    out = []
    for r in con.execute("SELECT * FROM tudaselem WHERE tipus=? AND json_extract(targy, '$.folyamat')=? ORDER BY rowid",
                         (tipus, folyamat)):
        e = dict(r)
        e["ertek"] = json.loads(e["ertek"]) if e["ertek"] else None
        e["hibak"] = tudas.hibak_of(con, e["kulcs"])
        out.append(e)
    return out


def _dok_sor(con, folyamat):
    r = con.execute("SELECT hianyzo FROM dokumentaltsag WHERE folyamat=?", (folyamat,)).fetchone()
    return json.loads(r[0]) if r else []


def nem_kereshetok(con, folyamat):
    """{tudáselem-típus: [hiányzó dokumentumtípusok]}: a folyamatnál nem kereshető tudáselemek."""
    out = {}
    for h in _dok_sor(con, folyamat):
        for tk in h["nem_kereshetok"]:
            out.setdefault(tk, []).append(h["dokumentum_tipus"])
    return {k: sorted(v) for k, v in out.items()}


def gyengebbek(con, folyamat):
    return {h["dokumentum_tipus"]: sorted(h["gyengebb"]) for h in _dok_sor(con, folyamat) if h["gyengebb"]}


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
        if must is None:  # van forrásdokumentum, de nincs benne -> hianyzik; nincs dokumentum -> nem is kerestük
            van_dok = nem_kereshetok(con, folyamat).get(tipus) is None
            ok = e is None and (hibak_folyamat(con, tipus, folyamat)[:1] == ["hianyzik"] if van_dok
                                else hibak_folyamat(con, tipus, folyamat) == [])
            must_nev = "nincs tudáselem, " + ("hianyzik" if van_dok else "nincs forrásdokumentum (nem hiba)")
        else:
            ok, must_nev = e is not None and must in (e["ertek_szoveg"] or ""), must
        chk(tipus, f"{folyamat}: {must_nev}", ok, e and e["ertek_szoveg"])
    chk("alapelv", "a folyamatlista a horgony: csak a Process Landscape folyamataira van tudáselem "
        "(Pénztárkezelés: nincs ilyen folyamatmappa -> nem_parositott)",
        con.execute("SELECT count(*) FROM tudaselem WHERE json_extract(targy, '$.folyamat')='Pénztárkezelés'").fetchone()[0] == 0
        and "Egyéb/FL-PE-01_Penztarkezeles_folyamatleiras.docx" in
        {r[0] for r in con.execute("SELECT dokumentum FROM tudaselem_hiba WHERE eset='nem_parositott'")}, "")
    chk("alapelv", "a folyamatlista: 9 folyamat (sorszám, név, terület) a mappaszerkezetből",
        con.execute("SELECT count(*) FROM folyamat").fetchone()[0] == 9
        and tuple(con.execute("SELECT azonosito, terulet FROM folyamat WHERE nev='Change Management'").fetchone())
        == ("6.2.2.3", "6_Operate & Ensure / 6.2_Assure / 6.2.2_Business Continuity"), "")

    # egy jelölt / több jelölt / nincs jelölt
    chk("alapelv", "a szabályzatok (BIR) felelősségi mátrixa egyelőre nem forrás: a szabályzatból nincs jelölt",
        con.execute("SELECT count(*) FROM tudaselem_jelolt j JOIN forrasdokumentum d ON d.id = j.dokumentum_id "
                    "WHERE d.dokumentum_tipus='szabalyzat'").fetchone()[0] == 0, "")
    e = elem(con, "folyamatfelelos", "Szerződéskötés")
    chk("tudaselem", "egy jelölt (folyamatleírás) -> tudáselem a forrás szorzójával (70%) + dátum, üres hibalista",
        "Szabó Eszter" in e["ertek_szoveg"] and e["megbizhatosag"] == 0.7 and e["forras_datum"] == "2025.09.10."
        and e["allapot"] == "megbizhato" and e["hibak"] == [], e)
    chk("tudaselem", "van forrásdokumentum, de nincs benne -> nincs tudáselem, a hibalistán 'hianyzik' "
        "(a folyamat kulcsával, a dokumentum nevével)",
        elem(con, "folyamatfelelos", "Jogosultságkezelés") is None
        and [h["eset"] for h in tudas.hibak_of(con, "folyamatfelelos|5.1.1.1")] == ["hianyzik"]
        and "Jogosultság igénylés leírás.docx" in tudas.hibak_of(con, "folyamatfelelos|5.1.1.1")[0]["szoveg"], "")
    chk("dokumentaltsag", "nincs forrásdokumentum -> nincs tudáselem, NEM hiba; a dokumentáltsági mátrixban "
        "a hiányzó dokumentum miatt nem kereshető",
        elem(con, "folyamatfelelos", "Keretszerződések felülvizsgálata") is None
        and tudas.hibak_of(con, "folyamatfelelos|3.1.6") == []
        and nem_kereshetok(con, "Keretszerződések felülvizsgálata") ==
        {"folyamatfelelos": ["folyamatleiras"], "folyamatlepesek": ["bic_word", "folyamatleiras", "raci"],
         "folyamatszereplok": ["bic_word", "folyamatleiras", "raci"], "folyamatkontakt": ["bic_word", "folyamatleiras", "raci"],
         "folyamathivatkozas": ["bic_word", "folyamatleiras", "raci"]},
        nem_kereshetok(con, "Keretszerződések felülvizsgálata"))
    chk("dokumentaltsag", "a jobb forrás dokumentuma hiányzik -> 'csak gyengébb forrásból' (Számlabefogadás: "
        "nincs BIC export és RACI, a lépések és szereplők a folyamatleírásból)",
        gyengebbek(con, "Számlabefogadás") == {"bic_word": ["folyamatlepesek", "folyamatszereplok"],
                                               "raci": ["folyamatlepesek", "folyamatszereplok"]},
        gyengebbek(con, "Számlabefogadás"))
    chk("dokumentaltsag", "egy hiányzó dokumentum csak azt a tudáselemet teszi nem kereshetővé, amelynek nincs más "
        "forrása (Change Management: nincs folyamatleírás -> csak a felelős)",
        nem_kereshetok(con, "Change Management") == {"folyamatfelelos": ["folyamatleiras"]},
        nem_kereshetok(con, "Change Management"))
    with tempfile.TemporaryDirectory() as tmp:
        csv_ut = Path(tmp) / "dok.csv"
        reg0 = tudas.load_registry()
        tudas.matrix_csv(tudas.dokumentaltsag(con, reg0), reg0, csv_ut)
        sorok_csv = csv_ut.read_text(encoding="utf-8-sig").splitlines()
    chk("dokumentaltsag", "a mátrix CSV-ben: folyamatonként egy sor, oszloponként a forrásdokumentumok",
        sorok_csv[0].split(";")[3:5] == ["Folyamatleírás", "BIC Word export"] and len(sorok_csv) == 10
        and any(x.startswith("6.2.2.2;Havaria Handling;") and ";NINCS;NINCS;" in x for x in sorok_csv), sorok_csv[:3])
    e = elem(con, "folyamatfelelos", "Számlabefogadás")
    chk("tudaselem", "több, eltérő jelölt ugyanabból a forrásból -> a frissebb (2024 vs 2022)",
        "Fekete Lili" in e["ertek_szoveg"] and "Tóth Gábor" not in e["ertek_szoveg"] and e["forras_datum"] == "2024.06.03.", e)
    el = [h for h in e["hibak"] if h["eset"] == "kis_elteres"]
    chk("hibalista", "ugyanaz a szerepkör, más személy -> KIS eltérés (kis_elteres, súlyosság: kicsi), mindkét "
        "jelölttel; a szöveg megmondja, mi nem egyezik",
        len(el) == 1 and el[0]["sulyossag"] == "kicsi" and {j["ertek_szoveg"] for j in el[0]["jeloltek"]}
        == {"Pénzügyi csoportvezető (Tóth Gábor)", "Pénzügyi csoportvezető (Fekete Lili)"}
        and all(j["fajl"] and j["hely"] for j in el[0]["jeloltek"])
        and "„Pénzügyi csoportvezető”: más személy" in el[0]["szoveg"] and "Tóth Gábor" in el[0]["szoveg"], e["hibak"])
    chk("tudaselem", "a tudáselem kulcsa: típus | a folyamat sorszáma", e["kulcs"] == "folyamatfelelos|3.1.3", e["kulcs"])
    chk("tudaselem", "a jelölt helye a forrásban", e["forras_hely"] == "fejléc", e["forras_hely"])
    chk("tudaselem", "a tárgy a folyamatlistából: név, sorszám, terület",
        json.loads(e["targy"]) == {"folyamat": "Számlabefogadás", "folyamat_azonosito": "3.1.3",
                                   "terulet": "3_Beszerzés / 3.1_Beszerzés"}
        and e["targy_megnevezes"] == "„Számlabefogadás” folyamat (3.1.3)", e["targy"])
    e = elem(con, "folyamatlepesek", "Jogosultságkezelés")
    chk("párosítás", "a dokumentum a folyamat mappájában van, és nem nevezi meg a folyamatot -> a mappája dönt",
        e and e["forras_fajl"].endswith("Jogosultság igénylés leírás.docx"), e)
    e = elem(con, "folyamatszereplok", "Szerződéskötés")
    chk("párosítás", "a BIC export címe sorszámmal („3.1.4.1 Szerződéskötés”), a folyamat 3.1.4: a mappája dönt",
        e["forras"] == "bic_word" and e["forras_fajl"].endswith("3.1.4.1 Szerződéskötés.docx"), e)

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
        tables == {"meta", "folyamat", "forrasdokumentum", "tudaselem_jelolt", "tudaselem", "tudaselem_hiba", "valtozas",
                   "dokumentaltsag"},
        tables)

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
    doc = extract.Dokumentum(minta_docs() / SZAB, cfg)
    chk("keret", "doc.fejlec()", doc.fejlec("azonosito") == "SZ-PU-001" and doc.datum == "2025.03.01.", doc.azonositas())
    chk("keret", "doc.tablazat_sorok()", len(doc.tablazat_sorok(["folyamat", "felelos"])) == 6, doc.tablazat_sorok(["folyamat"]))
    hits = doc.keres(r"(\d[\d ]*\d) Ft")
    chk("keret", "doc.keres() (formátumkereső)", hits and hits[0][0].group(1) == "500 000" and "Értékhatárok" in hits[0][1],
        [(m.group(0), h) for m, h, _ in hits])

    # tárgy: a definíció "targy" része szerint
    t = reg["tipusok"]["folyamatfelelos"]
    chk("tárgy", "a jelölt tárgya lehet üres (a mappája dönt) vagy a folyamat neve",
        tudas.targy_ellenoriz("folyamatfelelos", t, {}) is None
        and tudas.targy_ellenoriz("folyamatfelelos", t, {"folyamat": "X"}) is None, "")
    chk("tárgy", "elgépelt tárgymező -> hiba",
        "folymat" in (tudas.targy_ellenoriz("folyamatfelelos", t, {"folymat": "X"}) or ""), "")
    from eszkoztar.folyamatlista import nev_kulcs, szetvalaszt
    chk("tárgy", "folyamatnév összevetése: sorszám, kis/nagybetű, ékezet nem számít",
        nev_kulcs("6.2.2.3.1 Change Management") == nev_kulcs("6.2.2.3_change management") == "change management"
        and szetvalaszt("6.2.2.3_Change Management") == ("6.2.2.3", "Change Management")
        and szetvalaszt("Oktató és segéd anyagok") == (None, "Oktató és segéd anyagok"), "")
    bad = json.loads(json.dumps(reg))
    import kinyerok.folyamatfelelos as ff
    regi_forrasok = ff.FORRASOK
    ff.FORRASOK = [{"forras": "folyamatleiras", "szorzo": 1.0, "targyat_letrehoz": True}]
    try:
        tudas.tipus_definicio("folyamatfelelos", reg)
        chk("keret", "FORRASOK: ismeretlen beállítás (pl. a régi targyat_letrehoz) -> érthető hiba", False, "nem dobott")
    except RuntimeError as ex:
        chk("keret", "FORRASOK: ismeretlen beállítás (pl. a régi targyat_letrehoz) -> érthető hiba",
            "targyat_letrehoz" in str(ex), ex)
    finally:
        ff.FORRASOK = regi_forrasok

    # eszközök: szerkezet és próbafuttatás (adatbázis nélkül)
    docs = minta_docs()
    sz = extract.szerkezet(docs / FL_SZAMLA, cfg)
    chk("eszköz", "--szerkezet: a fejlécsorhoz megmutatja a config kulcsát",
        {r["cimke"]: r["config_kulcs"] for r in sz["fejlec_sorok"]}.get("Folyamat") == "folyamat", sz["fejlec_sorok"])
    pr = extract.proba([docs / FL_SZAMLA], cfg, reg, "folyamatfelelos")[0]
    fr = {f["forras"]: f for f in pr["forrasok"]}
    chk("eszköz", "--proba: 1 jelölt folyamatnévvel",
        [j["parositas"] for j in fr["folyamatleiras"]["jeloltek"]] == ["szamlabefogadas"] and not pr["hibak"], pr)
    pr = extract.proba([docs / SZAB], cfg, reg, "folyamatfelelos")[0]
    chk("eszköz", "--proba: a folyamatleírás-forrás nem fut szabályzaton",
        not any(f["fut"] for f in pr["forrasok"]), pr)
    orig = ff.Folyamatfelelos.folyamatleiras
    ff.Folyamatfelelos.folyamatleiras = lambda self, doc: [extract.Jelolt({"folymat": "X"}, "Valaki", "próba")]
    try:
        pr = extract.proba([docs / FL_SZAMLA], cfg, reg)[0]
        chk("eszköz", "--proba: hibás kinyerő -> megmondja, melyik metódus, hol, mi a hiba",
            any("folyamatleiras()" in h and "ismeretlen tárgymező(k): folymat" in h for h in pr["hibak"]), pr["hibak"])
        try:
            extract.candidates(extract.Dokumentum(docs / FL_SZAMLA, cfg), reg,
                               extract.load_kinyerok(reg))
            chk("eszköz", "éles futásnál a hibás kinyerő leállít (semmi sem kerül a DB-be)", False, "nem dobott hibát")
        except RuntimeError as ex:
            chk("eszköz", "éles futásnál a hibás kinyerő leállít (semmi sem kerül a DB-be)", "tárgymező" in str(ex), ex)
    finally:
        ff.Folyamatfelelos.folyamatleiras = orig

    # második típus: folyamatlépések
    e = elem(con, "folyamatlepesek", "Számlabefogadás")
    chk("lépések", "egy tudáselem a teljes leírással; csak folyamatleírás van -> egy jelölt, 70%",
        e["kulcs"] == "folyamatlepesek|3.1.3" and len(e["ertek"]["lepesek"]) == 4
        and e["megbizhatosag"] == 0.7 and not {"hianyzik", "elter", "tobb_jelolt"} & {h["eset"] for h in e["hibak"]}, e)
    e = elem(con, "folyamatlepesek", "Change Management")
    chk("lépések", "BIC export „Responsibilities in the process” táblázata: lépés + végrehajtó, 100%",
        e["forras"] == "bic_word" and e["megbizhatosag"] == 1.0
        and e["ertek"]["lepesek"] == ["1. Change jegy nyitása (R - Igénylő)", "2. Change jóváhagyása (R - Change jóváhagyó)"],
        e["ertek"])
    e = elem(con, "folyamatlepesek", "Szerződéskötés")
    chk("lépések", "BIC export + eltérő folyamatleírás -> a BIC nyer, 'elter' a hibalistán",
        e["forras"] == "bic_word" and "elter" in [h["eset"] for h in e["hibak"]], e)
    chk("lépések", "ugyanaz a folyamat, mint a többi típusnál (kulcs a típus nélkül = a folyamat sorszáma)",
        {k.split("|")[1] for (k,) in con.execute("SELECT kulcs FROM tudaselem")}
        <= {r[0] for r in con.execute("SELECT azonosito FROM folyamat")}, "")
    kl = extract.load_kinyerok(reg)["folyamatlepesek"]
    chk("lépések", "azonos(): a sorszámozás és az ékezet nem számít, a tartalom igen",
        kl.azonos(kl.ertelmez("1. Iktatás\n2. Egyeztetés"), kl.ertelmez("Iktatas\nEgyeztetes"))
        and not kl.azonos(kl.ertelmez("1. Iktatás"), kl.ertelmez("1. Utalás")), "")
    fz = extract.Dokumentum(docs / FL_SZAMLA, cfg).szakasz("lépések")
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
    chk("szereplők", "nincs BIC export -> a folyamatleírás adja (egy jelölt, 70%, nem az elsődleges forrásból), hiba nélkül",
        "Fekete Lili" in e["ertek_szoveg"] and e["allapot"] == "potolt" and e["megbizhatosag"] == 0.7
        and e["hibak"] == [], e)
    e = elem(con, "folyamatszereplok", "Szerződéskötés")
    chk("hibalista", "BIC + folyamatleírás, ugyanazok a szerepkörök -> tobb_jelolt (nem elter: a BIC „résztvevő”-je "
        "nem mond ellent a konkrét szerepnek)",
        [h["eset"] for h in e["hibak"]] == ["tobb_jelolt"] and e["jeloltek"] == 2, e["hibak"])
    ks = extract.load_kinyerok(reg)["folyamatszereplok"]
    chk("szereplők", "azonos(): a szerep nevének írásmódja nem számít, a szereplő és a szerep igen",
        ks.azonos(ks.ertelmez("Felelős: Kiss Dániel"), ks.ertelmez("felelős: Kiss Dániel"))
        and not ks.azonos(ks.ertelmez("Felelős: Kiss Dániel"), ks.ertelmez("Jóváhagyó: Kiss Dániel")), "")
    chk("szereplők", "elteresek(): ugyanaz a szerepkör más névvel -> kicsi; más szerepkör -> nagy",
        [x["sulyossag"] for x in ks.elteresek(ks.ertelmez("Felelős: Jogi osztályvezető (Szabó Eszter)"),
                                               ks.ertelmez("Felelős: Jogi osztályvezető (Kiss Dániel)"))] == ["kicsi"]
        and {x["sulyossag"] for x in ks.elteresek(ks.ertelmez("Felelős: Jogi osztályvezető"),
                                                   ks.ertelmez("Felelős: Jogi osztály"))} == {"nagy"}, "")

    # a sablon kinyerő: egységes összehasonlítás és hibakezelés minden kinyerőnél (kinyerok/_sablon.py)
    from kinyerok import _sablon
    chk("sablon", "minden kinyerő a sablon menetét használja (osszevet / azonos / talalat nincs felülírva), és "
        "minden típusnál ugyanazok az alap hibaesetek, ugyanazzal a súlyossággal",
        all(getattr(type(x), m) is getattr(_sablon.Kinyero, m) for x in k.values() for m in _sablon.Kinyero.ROGZITETT)
        and all(d["sulyossag"] == _sablon.ALAP_HIBAK[e]["sulyossag"] for t in reg["tipusok"].values()
                for e, d in t["hibak"].items() if e in _sablon.ALAP_HIBAK)
        and all(set(_sablon.ALAP_HIBAK) - {"hianyzik"} <= set(t["hibak"]) for t in reg["tipusok"].values()
                if not t.get("gyujto"))
        and all(t["hibak"] == {} for t in reg["tipusok"].values() if t.get("gyujto")),
        {kod: {e: d["sulyossag"] for e, d in t["hibak"].items()} for kod, t in reg["tipusok"].items()})
    chk("sablon", "osszevet(): nincs eltérés -> tobb_jelolt (info); csak kicsi -> kis_elteres; van nagy -> elter",
        [(r["eset"], r["sulyossag"]) for r in (
            ks.osszevet(ks.ertelmez("Felelős: Vezérigazgató"), [ks.ertelmez("Résztvevő: Vezérigazgató")]),
            ks.osszevet(ks.ertelmez("Felelős: Vezérigazgató (Kiss Dániel)"),
                        [ks.ertelmez("Felelős: Vezérigazgató (Nagy Éva)")]),
            ks.osszevet(ks.ertelmez("Felelős: Vezérigazgató"),
                        [ks.ertelmez("Felelős: Vezérigazgató (Nagy Éva)"), ks.ertelmez("Felelős: Jogi osztály")]))]
        == [("tobb_jelolt", "info"), ("kis_elteres", "kicsi"), ("elter", "nagy")], "")

    class Kikapcsolt(_sablon.Kinyero):
        OSSZEHASONLITAS = False
    chk("sablon", "OSSZEHASONLITAS = False -> több jelöltnél nincs összevetés, csak tobb_jelolt (info)",
        Kikapcsolt({}, reg).osszevet("a", ["b"])["eset"] == "tobb_jelolt", "")
    import kinyerok.folyamatszereplok as fsz
    fsz.Folyamatszereplok.azonos = lambda self, a, b: True
    try:
        extract.load_kinyerok(reg)
        chk("sablon", "a kinyerő felülírja a sablon menetét (azonos) -> érthető hiba", False, "nem dobott")
    except RuntimeError as ex:
        chk("sablon", "a kinyerő felülírja a sablon menetét (azonos) -> érthető hiba", "azonos" in str(ex), ex)
    finally:
        del fsz.Folyamatszereplok.azonos
    for rossz, mit in (({"elter": {"sulyossag": "kicsi"}}, "sulyossag"), ({"elteres": {}}, "elteres")):
        try:
            _sablon.hiba_definiciok("x", rossz)
            chk("sablon", f"HIBAK: {mit} -> érthető hiba (a súlyosság és az esetek a sablonban rögzítettek)", False, "")
        except RuntimeError as ex:
            chk("sablon", f"HIBAK: {mit} -> érthető hiba (a súlyosság és az esetek a sablonban rögzítettek)",
                mit in str(ex), ex)
    hd = _sablon.hiba_definiciok("x", {"kis_elteres": None, "potolt": {}, "elter": {"szoveg": "saját"}})
    chk("sablon", "HIBAK: kikapcsolás (None), választható eset (potolt), saját szöveg a sablon súlyosságával",
        "kis_elteres" not in hd and "potolt" in hd and hd["elter"] == {**_sablon.ALAP_HIBAK["elter"], "szoveg": "saját"}
        and "potolt" not in _sablon.hiba_definiciok("x", {}), hd)
    lp = kl.ertelmez
    chk("lépések", "elteresek(): átfogalmazott lépés vagy más sorrend -> kicsi; hiányzó lépés -> nagy; a BIC "
        "végrehajtó-jelölése nem számít",
        kl.elteresek(lp("1. Change jegy nyitása (R - Igénylő)\n2. Jóváhagyás"), lp("Change jegy nyitása\nJóváhagyás")) == []
        and [x["sulyossag"] for x in kl.elteresek(lp("1. A számla iktatása\n2. Utalás"),
                                                   lp("1. A számlák iktatása\n2. Utalás"))] == ["kicsi"]
        and [x["sulyossag"] for x in kl.elteresek(lp("Iktatás\nUtalás"), lp("Utalás\nIktatás"))] == ["kicsi"]
        and [x["sulyossag"] for x in kl.elteresek(lp("Iktatás\nUtalás"), lp("Iktatás"))] == ["nagy"], "")
    chk("szereplők", "azonos(): a „résztvevő” nem eltérés a konkrét szerephez képest; két konkrét szerep igen",
        ks.azonos(ks.ertelmez("Résztvevő: Vezérigazgató\nRésztvevő: Jogi osztály"),
                  ks.ertelmez("Jóváhagyó: Vezérigazgató\nKözreműködő: Jogi osztály"))
        and not ks.azonos(ks.ertelmez("Felelős: Vezérigazgató"), ks.ertelmez("Jóváhagyó: Vezérigazgató")), "")
    kf = extract.load_kinyerok(reg)["folyamatfelelos"]
    resztvevok = {"ertek": ks.ertelmez("Résztvevő: Jogi osztályvezető\nRésztvevő: Vezérigazgató")}
    chk("felelős", "a szereplők között: szerepkör alapján; a „résztvevő” szereplő nem hiba, a hiányzó szerepkör igen",
        kf.felelos_a_szereplok_kozott({"ertek": kf.ertelmez("Jogi osztályvezető (Szabó Eszter)")}, resztvevok, {}) == []
        and [(h["kulcs"].split("|")[0], h["sulyossag"]) for h in kf.felelos_a_szereplok_kozott(
            {"ertek": kf.ertelmez("Gazdasági igazgató")}, resztvevok, {})] == [("nincs", "nagy")], "")
    nevvel = {"ertek": ks.ertelmez("Résztvevő: Jogi igazgató (Szabó Eszter)")}
    chk("felelős", "a felelős neve megvan a szereplők között, de más szerepkörrel -> KIS eltérés; se név, se "
        "szerepkör -> NAGY",
        [h["sulyossag"] for h in kf.felelos_a_szereplok_kozott(
            {"ertek": kf.ertelmez("Jogi osztályvezető (Szabó Eszter)")}, nevvel, {})] == ["kicsi"]
        and [h["sulyossag"] for h in kf.felelos_a_szereplok_kozott(
            {"ertek": kf.ertelmez("Jogi osztályvezető (Kiss Dániel)")}, nevvel, {})] == ["nagy"], "")
    from kinyerok._szemelyek import szemely_elteresek
    p = kf.ertelmez
    esetek = {
        "minden egyezik": ([], szemely_elteresek(p("Jogi osztályvezető (Szabó Eszter)"), p("Jogi osztályvezető (Szabó Eszter)"))),
        "az egyikben nincs név": ([], szemely_elteresek(p("Jogi osztályvezető (Szabó Eszter)"), p("Jogi osztályvezető"))),
        "szerepkör egyezik, más a név": (["kicsi"], szemely_elteresek(p("Jogi osztályvezető (Szabó Eszter)"),
                                                                    p("Jogi osztályvezető (Kiss Dániel)"))),
        "név egyezik, más a pozíció": (["kicsi"], szemely_elteresek(p("Jogi osztályvezető (Szabó Eszter)"),
                                                                  p("Jogi igazgató (Szabó Eszter)"))),
        "se név, se pozíció": (["nagy", "nagy"], szemely_elteresek(p("Jogi osztályvezető (Szabó Eszter)"),
                                                                   p("Gazdasági igazgató (Kiss Dániel)"))),
    }
    chk("felelős", "eltérés súlyossága: név VAGY szerepkör egyezik -> kicsi; egyik sem -> nagy (mindkét oldalon)",
        all([x["sulyossag"] for x in kapott] == vart for vart, kapott in esetek.values()),
        {k: [x["sulyossag"] for x in v[1]] for k, v in esetek.items()})
    np = {}
    for tipus, szoveg in con.execute("SELECT tipus, szoveg FROM tudaselem_hiba WHERE eset='nem_parositott'"):
        np.setdefault(tipus, []).append(szoveg)
    chk("hibalista", "nem_parositott minden kinyerőnél: ha a jelöltje egyik folyamathoz sem kapcsolható "
        "(Pénztárkezelés folyamatleírása: felelős + lépések)",
        any("Pénztárkezelés" in x for x in np.get("folyamatfelelos", []))
        and any("Pénztárkezelés" in x for x in np.get("folyamatlepesek", [])), np)
    e = elem(con, "folyamatszereplok", "Change Management")
    chk("szereplők", "Change Management: egyik szabályzat sem ismeri, de a Process Landscape-ben van -> a BIC "
        "exportból tudáselem, egy jelölt, megbízható, 100%, hiba nélkül",
        e and e["forras"] == "bic_word" and e["allapot"] == "megbizhato" and e["megbizhatosag"] == 1.0
        and "Change manager" in e["ertek_szoveg"] and e["kulcs"] == "folyamatszereplok|6.2.2.3" and e["hibak"] == []
        and not any("Change Management" in x for x in np.get("folyamatszereplok", [])), e)
    chk("keret", "a BIC Word exportot a tartalma alapján ismeri fel (Cím4: Process graphic + Description of used "
        "resources)",
        con.execute("SELECT dokumentum_tipus FROM forrasdokumentum WHERE fajl LIKE '%3.1.4.1 Szerz%'").fetchone()[0]
        == "bic_word", "")

    # negyedik típus: folyamatkontakt (one pager; PPTX és PPT-ből generált PDF). Horgony: az e-mail-cím.
    def kt(fajta, megnevezes=None, nev=None, szerepkor=None, email=None, telefon=None, link=False):
        return {"fajta": fajta, "megnevezes": megnevezes, "nev": nev, "szerepkor": szerepkor, "email": email, "telefon": telefon,
                "link": link}
    def tiszta(x):
        return {k: v for k, v in x.items() if k not in ("dokumentumok", "elofordulasok", "cimke", "tooltip")}
    def doksi_nelkul(es):
        return [tiszta(x["ertek"]) for x in es]
    es = elemek(con, "folyamatkontakt", "Change Management")
    chk("kontakt", "PPTX: e-mail-cím a szövegben és a link mögött; a megnevezés ugyanabban a sorban vagy fölötte, "
        "ugyanabban a szövegdobozban; a link címe az érvényes („Kontakt_cab@…” -> cab@…); csoport is lehet kontakt; "
        "EGY KONTAKT = EGY TUDÁSELEM",
        {x["forras"] for x in es} == {"one_pager"} and doksi_nelkul(es) == [
            kt("személy", nev="Kovács Béla", szerepkor="Change manager", email="kovacs.bela@pelda.hu", telefon="+36 1 234 5678"),
            kt("személy", nev="Nagy Éva", email="nagy.eva@pelda.hu"),
            kt("csoport", megnevezes="Change Advisory Board", email="cab@pelda.hu", link=True),
            kt("csoport", megnevezes="Service Desk", email="servicedesk@pelda.hu", link=True)]
        and [x["kulcs"] for x in es][0] == "folyamatkontakt|6.2.2.3|kovacs bela pelda hu"
        and not any("ServiceNow" in x["ertek_szoveg"] for x in es), doksi_nelkul(es))
    es = elemek(con, "folyamatkontakt", "Számlabefogadás")
    dokk = {x["ertek"]["email"]: sorted(d.rsplit("/", 1)[-1] for d in x["ertek"]["dokumentumok"]) for x in es}
    chk("kontakt", "GYŰJTŐ típus: a folyamat minden dokumentumából; ugyanaz a kontakt (e-mail-cím) egyszer, az összes "
        "dokumentumával; a Word-hivatkozás (mailto:) mögötti cím is; hibakeresés nincs",
        dokk == {"fekete.lili@pelda.hu": ["FL-PU-02_Szamlabefogadas_folyamatleiras.docx", "Szamlabefogadas_one_pager.pdf"],
                 "szamlazas@pelda.hu": ["FL-PU-02_Szamlabefogadas_folyamatleiras.docx", "Szamlabefogadas_one_pager.pdf"]}
        and {x["allapot"] for x in es} == {"megbizhato"} and not any(x["hibak"] for x in es)
        and not con.execute("SELECT 1 FROM tudaselem_hiba WHERE tipus IN ('folyamatkontakt', 'folyamathivatkozas')").fetchone(),
        dokk)
    chk("kontakt", "PPT-ből generált, kéthasábos PDF: a kontakt hasábja nem keveredik az összefoglalóval; a link-annotáció "
        "mögötti cím is (a látható szöveg a csoport neve)",
        doksi_nelkul(es) == [kt("személy", nev="Fekete Lili", szerepkor="Pénzügyi igazgató", email="fekete.lili@pelda.hu",
                                telefon="+36 30 123 4567"),
                             kt("csoport", megnevezes="Számlázási csoport", email="szamlazas@pelda.hu", link=True)]
        and not any("befogad" in x["ertek_szoveg"] or "SAP" in x["ertek_szoveg"] for x in es), doksi_nelkul(es))
    kk = extract.load_kinyerok(reg)["folyamatkontakt"]
    chk("kontakt", "ertelmez(): 'Név, e-mail, telefon' egy sorban · 'Név:' / 'Beosztás:' sorok · csak e-mail-cím",
        [tiszta(x) for x in kk.ertelmez("Kiss Péter, kiss.peter@pelda.hu, +36 20 111 2222")] == [
            kt("személy", nev="Kiss Péter", email="kiss.peter@pelda.hu", telefon="+36 20 111 2222")]
        and [tiszta(x) for x in kk.ertelmez("Név: Kiss Péter\nBeosztás: IT vezető\nNév: Tóth Anna")] == [
            kt("személy", nev="Kiss Péter", szerepkor="IT vezető"), kt("személy", nev="Tóth Anna")]
        and [tiszta(x) for x in kk.ertelmez("info@pelda.hu")] == [kt(None, email="info@pelda.hu")],
        kk.ertelmez("Név: Kiss Péter"))
    lili = next(x["ertek"] for x in elemek(con, "folyamatkontakt", "Számlabefogadás")
                if x["ertek"]["email"] == "fekete.lili@pelda.hu")
    chk("kontakt", "előfordulások: dokumentumonként hol (hely) és milyen címkével, linkként vagy szövegként",
        [(o["dokumentum"].rsplit("/", 1)[-1], o["hely"], o["cimke"], o["link"]) for o in lili["elofordulasok"]] == [
            ("Szamlabefogadas_one_pager.pdf", "1. oldal, fejléc", "Fekete Lili – Pénzügyi igazgató", False),
            ("FL-PU-02_Szamlabefogadas_folyamatleiras.docx", "„3. Kapcsolódó információk” fejezet", "Fekete Lili", False)],
        lili["elofordulasok"])
    es = elemek(con, "folyamathivatkozas", "Számlabefogadás")
    chk("hivatkozás", "GYŰJTŐ típus, ugyanaz a módszer: URL a szövegben, Word-hivatkozás mögött és HYPERLINK mezőkódban; "
        "a megnevezés a link szövege, vagy ('itt', 'megnyitás' linkszövegnél) a sor többi része",
        doksi_nelkul(es) == [
            {"megnevezes": "A rögzítés lépései itt érhetők el",
             "url": "https://pelda.sharepoint.com/sites/penzugy/szamlarogzites.docx", "fajta": "SharePoint", "link": False},
            {"megnevezes": "Szállítói portál", "url": "https://portal.pelda.hu/szallitok", "fajta": "weboldal", "link": True},
            {"megnevezes": "Jóváhagyási útmutató", "url": "https://wiki.pelda.hu/jovahagyas", "fajta": "weboldal",
             "link": True},
            {"megnevezes": "Számlázási kézikönyv", "url": "https://pelda.sharepoint.com/sites/penzugy/kezikonyv",
             "fajta": "SharePoint", "link": True}],
        doksi_nelkul(es))
    kk_ = next(x["ertek"] for x in es if x["ertek"]["url"].endswith("/kezikonyv"))
    sd = next(x["ertek"] for x in elemek(con, "folyamatkontakt", "Change Management")
              if x["ertek"]["email"] == "servicedesk@pelda.hu")
    xl = {x["ertek"]["url"]: x["ertek"] for x in elemek(con, "folyamathivatkozas", "Biztonsági incidenskezelés")}
    bk = [x["ertek"] for x in elemek(con, "folyamatkontakt", "Biztonsági incidenskezelés")]
    chk("hivatkozás", "Excel (RACI): cellára tett hivatkozás (látható szöveg + tooltip) és HYPERLINK() képlet; a "
        "megnevezés a link saját cellája; a munkafüzeten belüli hivatkozás nem kell; a mailto: cellalink a kontakthoz",
        {u: (x["megnevezes"], x["elofordulasok"][0]["tooltip"], x["link"]) for u, x in xl.items()} == {
            "https://pelda.sharepoint.com/sites/it/incidens_eljarasrend.docx":
                ("Incidenskezelési eljárásrend", "Az incidenskezelés részletes eljárásrendje", True),
            "https://wiki.pelda.hu/incidens": ("Incidens wiki", None, True)}
        and [(x["megnevezes"], x["email"], x["link"]) for x in bk] == [("Biztonsági csoport", "biztonsag@pelda.hu", True)]
        and con.execute("SELECT dokumentum_tipus FROM forrasdokumentum WHERE fajl LIKE '%RACI.xlsx'").fetchone()[0] == "raci",
        (xl, bk))
    e = elem(con, "folyamatszereplok", "Biztonsági incidenskezelés")
    chk("szereplők", "RACI-mátrix (nincs BIC-ábra): a szerepkör-oszlopok a szereplők; a szerep a betűkből (A > R > C > I); "
        "0.9-es súllyal, gyengébb forrásként",
        e and e["forras"] == "raci" and e["megbizhatosag"] == 0.9
        and e["ertek"] == [{"szerep": "felelős", "szerepkor": "IT üzemeltetés", "nev": None},
                           {"szerep": "felelős", "szerepkor": "Service Desk", "nev": None},
                           {"szerep": "jóváhagyó", "szerepkor": "Információbiztonsági vezető", "nev": None}], e and e["ertek"])
    e = elem(con, "folyamatlepesek", "Biztonsági incidenskezelés")
    chk("lépések", "RACI-mátrix: a sorok a lépések, a BIC-hez hasonló jelöléssel („(R, A - szerepkör; …)”), 0.9-es súllyal",
        e and e["forras"] == "raci" and e["megbizhatosag"] == 0.9 and e["ertek"]["lepesek"] == [
            "1. Incidens bejelentése (I - IT üzemeltetés; R - Service Desk)",
            "2. Incidens kivizsgálása (A - Információbiztonsági vezető; R - IT üzemeltetés; I - Service Desk)",
            "3. Incidens lezárása (R, A - Információbiztonsági vezető; C - IT üzemeltetés; I - Service Desk)"]
        and __import__("kinyerok.folyamatlepesek", fromlist=["_lepes_kulcs"])._lepes_kulcs(e["ertek"]["lepesek"][2])
        == "incidens lezarasa", e and e["ertek"])
    chk("hivatkozás", "tooltip: a link elemleírása megmarad (DOCX w:tooltip, PPTX hlinkClick tooltip); ha a link szövege "
        "maga az URL, a tooltip lesz a megnevezés; a kontaktnál is ugyanígy",
        kk_["megnevezes"] == "Számlázási kézikönyv" and kk_["elofordulasok"][0]["tooltip"] == "Számlázási kézikönyv"
        and sd["megnevezes"] == "Service Desk" and sd["elofordulasok"][0]["tooltip"] == "IT Service Desk – hibabejelentés",
        (kk_, sd))
    chk("hivatkozás", "megbízhatóság a találat módjától (nem a forrástól): hiperhivatkozás mögött 100%, URL-szöveg 80%",
        [x["megbizhatosag"] for x in es] == [0.8, 1.0, 1.0, 1.0], [x["megbizhatosag"] for x in es])
    mk = {x["ertek"]["email"]: x["megbizhatosag"]
          for f in ("Change Management", "Számlabefogadás") for x in elemek(con, "folyamatkontakt", f)}
    chk("kontakt", "megbízhatóság a találat módjától (nem a forrástól): mailto: link mögött 100% (bármelyik "
        "dokumentumban); e-mail-cím csak szövegként 80%; e-mail-cím nélkül (pl. „Kontakt: team leader”) 50%",
        mk == {"kovacs.bela@pelda.hu": 0.8, "nagy.eva@pelda.hu": 0.8, "cab@pelda.hu": 1.0, "servicedesk@pelda.hu": 1.0,
               "fekete.lili@pelda.hu": 0.8, "szamlazas@pelda.hu": 1.0}
        and [kk.elem_megbizhatosag(x, 0.9) for x in kk.ertelmez("Team leader")] == [0.5], mk)
    chk("hivatkozás", "a hiányzó hivatkozás nem hiba (HIBAK: hianyzik = None)",
        not con.execute("SELECT 1 FROM tudaselem_hiba WHERE tipus='folyamathivatkozas' AND eset='hianyzik'").fetchone(), "")
    kh = extract.load_kinyerok(reg)["folyamathivatkozas"]
    chk("hivatkozás", "elem_kulcs(): ugyanaz a hivatkozás kis/nagybetű, lekérdezés, záró / és www nélkül",
        kh.elem_kulcs({"url": "https://www.Pelda.hu/A/?x=1"}) == kh.elem_kulcs({"url": "http://pelda.hu/a/"}), "")
    egy = kk.ertelmez("Service Desk – servicedesk@pelda.hu")
    chk("kontakt", "elteresek(): az e-mail-cím párosít; ugyanaz a cím más megnevezéssel -> kicsi; hiányzó kontakt -> nagy",
        [x["sulyossag"] for x in kk.elteresek(egy, kk.ertelmez("IT Service Desk – servicedesk@pelda.hu"))] == ["kicsi"]
        and [x["sulyossag"] for x in kk.elteresek(egy, kk.ertelmez("Service Desk – sd@pelda.hu"))] == ["nagy", "nagy"], "")

    # ellenőrzések: tudáselem / jelölt összevetése egy másik tudáselemmel (tudaselemek.json -> ellenorzesek)
    e = elem(con, "folyamatlepesek", "Számlabefogadás")
    talalt = sorted((h["eset"], h["szoveg"]) for h in e["hibak"])
    chk("ellenőrzés", "lépések vs szereplők: a lépésben említett, de nem szereplő szereplő a hibalistán "
        "(szereplőnek az számít, aki valamelyik folyamat szereplői között van)",
        [x for x, _ in talalt] == ["lepes_szereplo_nem_szereplo"]
        and any("„Jogi osztályvezető”" in sz and "3. lépés" in sz for _, sz in talalt), talalt)
    h = e["hibak"][0]
    chk("ellenőrzés", "a hiba mellett a vizsgált jelölt és az összevetett tudáselem is ott van",
        h["jeloltek"][0]["fajl"] == FL_SZAMLA
        and h["jeloltek"][1]["osszevetve"] == "folyamatszereplok|3.1.3", h["jeloltek"])
    import kinyerok.folyamatlepesek as fl
    ismert = {("jogi", "osztaly"): "Jogi osztály", ("jogi", "osztalyvezeto"): "Jogi osztályvezető"}
    chk("ellenőrzés", "szereplő felismerése: ragozott alak igen, összetett szó nem ('osztályvezető' ≠ 'osztály')",
        fl._emlitett("a jogi osztalynak kuldi".split(), ismert) == [("jogi", "osztaly")]
        and fl._emlitett("a jogi osztalyvezeto alairja".split(), ismert) == [("jogi", "osztalyvezeto")], "")
    e = elem(con, "folyamatfelelos", "Szállítói törzsadat karbantartása")
    chk("ellenőrzés", "felelős vs szereplők: a folyamatleírás szerinti felelős nincs a szereplők között -> "
        "felelos_nem_szereplo",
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
        dsorok = json.loads((tmp / "dataverse/dokumentaltsag.json").read_text(encoding="utf-8"))
        dok_csv = (tmp / "dokumentaltsag.csv").exists()
    chk("kimenet", "Dataverse: tudáselemenként egy sor, egyedi kulccsal; a hibalista teljes",
        len(sorok) == n_elem == len({s["kulcs"] for s in sorok}) and len(hsorok) == n_hiba, (len(sorok), len(hsorok)))
    chk("kimenet", "a CSV oszlopai = a JSON mezői (ugyanaz a tábla)", fej == kimenet.TUDASELEM_OSZLOPOK, fej)
    s = next(x for x in sorok if x["kulcs"] == "folyamatfelelos|3.1.3")
    chk("kimenet", "leírás: önmagában érthető (típus, tárgy, érték, forrás, állapot, problémák)",
        all(x in s["leiras"] for x in ("Folyamatfelelős", "Számlabefogadás", "Fekete Lili", "FL-PU-02",
                                         "megbízható", "Ismert problémák", "Tóth Gábor")), s["leiras"])
    chk("kimenet", "nincs tudáselem -> nincs sora a Copilot-forrásban (csak a hibalistán)",
        not any(x["kulcs"] == "folyamatfelelos|5.1.1.1" for x in sorok)
        and any(h["tudaselem_kulcs"] == "folyamatfelelos|5.1.1.1" and h["eset"] == "hianyzik" for h in hsorok), "")
    chk("kimenet", "emberi HTML: a tudáselem nélküli folyamat is megjelenik („Nincs tudáselem”), a dokumentum "
        "nélküli is („nincs forrásdokumentum hozzá”)",
        "Keretszerződések felülvizsgálata" in emberi and "Nincs tudáselem" in emberi
        and "nincs forrásdokumentum hozzá" in emberi, "")
    hav = next((x for x in dsorok if x["folyamat"] == "Havaria Handling"), {})
    chk("kimenet", "dokumentáltság: Dataverse-tábla folyamatonként (a Copilot megmondja, MIÉRT nincs adat), "
        "Excel-mátrix és HTML-fejezet",
        len(dsorok) == 9 and dok_csv and "<h2>Dokumentáltság</h2>" in emberi
        and "egy sincs" in hav.get("leiras", "") and "nincsenek a tudásbázisban" in hav.get("leiras", "")
        and "folyamatszereplők" in hav.get("nem_kereshetok", ""), hav)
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
