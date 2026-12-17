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
import graf  # noqa: E402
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
    ("folyamatlepesek", "Biztonsági incidenskezelés", "2. Incidens kivizsgálása"),
    ("folyamatlepesek", "Change Management", "1. Change jegy nyitása"),
    ("folyamatszereplok", "Szerződéskötés", "Végrehajtó: Vezérigazgató"),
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


def _atomtagolt_word_raci(chk, reg):
    """Atomtagolt (sokszorosan felosztott / egyesített cellás), nagy Word RACI-táblázat: a cellák a táblázat rácsára
    kerülnek (w:gridSpan, w:vMerge, w:gridBefore), így minden sorban ugyanaz az oszlop ugyanaz a szerepkör."""
    import time
    sys.path.insert(0, str(HERE / "fejlesztes" / "mintak"))
    from make_samples import p as wp, write_docx
    from eszkoztar.dokumentum import Dokumentum

    def tc(szoveg="", span=1, vmerge=None):
        pr = (f'<w:gridSpan w:val="{span}"/>' if span > 1 else "") + (
            f'<w:vMerge w:val="{vmerge}"/>' if vmerge == "restart" else "<w:vMerge/>" if vmerge else "")
        return f"<w:tc><w:tcPr>{pr}</w:tcPr>{wp(szoveg)}</w:tc>"
    def tr(*cellak, kihagy=0):
        return "<w:tr>" + (f'<w:trPr><w:gridBefore w:val="{kihagy}"/></w:trPr>' if kihagy else "") + "".join(cellak) + "</w:tr>"
    N = 400
    sorok = [tr(tc("#", vmerge="restart"), tc("Tevékenység", vmerge="restart"), tc("Szerepkörök", span=6)),
             tr(tc(vmerge="cont"), tc(vmerge="cont"), tc("Change manager", 2), tc("Change jóváhagyó", 2), tc("Igénylő", 2))]
    for i in range(1, N + 1):  # szerepkörönként két alcella; a betű hol az elsőben, hol a másodikban; az Igénylő egyben
        sorok.append(tr(tc(f"{i}."), tc(f"Lépés {i}"), tc(), tc("R"), tc("A" if i % 2 else ""), tc(), tc("I", 2)))
    sorok.append(tr(tc("Lezárás"), tc(), tc("A/R"), tc(), tc(), tc("C", 2), kihagy=1))  # a „#” oszlop kihagyva
    tabla = "<w:tbl><w:tblPr/><w:tblGrid>" + '<w:gridCol w:w="900"/>' * 8 + "</w:tblGrid>" + "".join(sorok) + "</w:tbl>"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "01_EDTHU Process Landscape" / "x RACI.docx"
        write_docx(path, "RACI", [], [("xml", tabla)])
        t0 = time.time()
        doc = Dokumentum(path, reg["_cfg"] if "_cfg" in reg else json.load(open(HERE / "config.json", encoding="utf-8")),
                         relativ="01_EDTHU Process Landscape/x RACI.docx")
        k = extract.load_kinyerok(reg)
        sz, lp = k["folyamatszereplok"].raci(doc), k["folyamatlepesek"].raci(doc)
        ido = time.time() - t0
    lepesek = lp[0].ertek_szoveg.split("\n") if lp else []
    chk("szereplők", f"atomtagolt, nagy ({N} soros) Word RACI: egyesített fejléc („Szerepkörök”), kettéosztott "
        "szerepkör-cellák (a betű bármelyik alcellában), függőlegesen egyesített fejléc, sor eleji kihagyás; gyorsan",
        sz and sz[0].ertek_szoveg.split("\n") == ["Jóváhagyó: Change manager", "Jóváhagyó: Change jóváhagyó",
                                                   "Közreműködő: Igénylő"]  # a „Lezárás” sor A/R-je és C-je is számít
        and len(lepesek) == N + 1 and lepesek[:2] == ["1. Lépés 1", "2. Lépés 2"] and lepesek[-1] == f"{N + 1}. Lezárás"
        and ido < 10, (sz and sz[0].ertek_szoveg, lepesek[:3], lepesek[-1:], round(ido, 1)))


def _folyamatabra(chk, con, reg):
    """Folyamat ábra: a menet (sorrend, elágazás, hurok) a Visióból vagy a PDF-be rajzolt ábrából."""
    e = elem(con, "folyamatabra", "Számlabefogadás")
    chk("ábra", "Folyamat ábra a Visióból (a fájlban tárolt szerkezet, 1.0): a lépések a menet sorrendjében, "
        "sávval (szerepkör), fajtával; elágazás az ágak feliratával; a Visio-ábrán nincs hurok",
        e and e["forras"] == "bic_abra" and e["forras_fajl"].endswith(".vsdx") and e["megbizhatosag"] == 1.0
        and [(l["szoveg"], l["fajta"], l["sav"]) for l in e["ertek"]["lepesek"]] == [
            ("Számla beérkezik", "start", "Pénzügyi csoport"), ("Számla iktatása", "lepes", "Pénzügyi csoport"),
            ("Egyezik a megrendeléssel?", "dontes", "Pénzügyi csoport"),
            ("Utalás jóváhagyása", "vege", "Gazdasági igazgató"), ("Visszaküldés a szállítónak", "vege", "Pénzügyi csoport")]
        and e["ertek"]["elagazasok"] == [{"lepes": 3, "agak": [{"felirat": "igen", "hova": 4}, {"felirat": "nem", "hova": 5}]}]
        and e["ertek"]["hurkok"] == [], e and e["ertek"])
    j = [r for r in con.execute("SELECT j.megbizhatosag, j.ertek, d.fajl FROM tudaselem_jelolt j JOIN forrasdokumentum d "
                                "ON d.id = j.dokumentum_id WHERE j.tipus='folyamatabra'") if r[2].endswith(".pdf")]
    pdf = json.loads(j[0][1]) if j else {}
    chk("ábra", "a PDF-be rajzolt ábra is jelölt, a rajzból következtetve kisebb megbízhatósággal (0.8); a hurok "
        "(visszatérés egy korábbi lépéshez) megvan",
        j and j[0][0] == 0.8 and [(h["honnan"], h["hova"]) for h in pdf.get("hurkok", [])] == [(4, 2)]
        and pdf["lepesek"][3]["szoveg"] == "Visszaküldés a szállítónak" and pdf["lepesek"][1]["szoveg"] == "Számla iktatása",
        j and (j[0][0], pdf.get("hurkok")))
    h = [r for r in con.execute("SELECT eset, szoveg FROM tudaselem_hiba WHERE tipus='folyamatabra'")]
    chk("ábra", "két ábra (Visio és PDF), eltérnek: a tudáselem a Visióé (azonos forrásnál a megbízhatóbb), 'elter': a "
        "PDF-ben plusz lépés („Lezárva”) és egy hurok",
        e and e["jeloltek"] == 2 and [x[0] for x in h] == ["elter"] and "„Lezárva” lépés csak a másik ábrán van" in h[0][1]
        and "(hurok) csak a másik ábrán van" in h[0][1], h)
    k = extract.load_kinyerok(reg)["folyamatabra"]
    a = {"lepesek": [{"sorszam": 1, "szoveg": "A", "sav": "X"}, {"sorszam": 2, "szoveg": "B", "sav": "X"}],
         "kapcsolatok": [{"honnan": 1, "hova": 2, "felirat": "igen"}], "hurkok": []}
    b = {"lepesek": [{"sorszam": 1, "szoveg": "a", "sav": "Y"}, {"sorszam": 2, "szoveg": "B", "sav": "X"}],
         "kapcsolatok": [{"honnan": 1, "hova": 2, "felirat": "nem"}, {"honnan": 2, "hova": 1, "felirat": ""}],
         "hurkok": [{"honnan": 2, "hova": 1}]}
    chk("ábra", "elteresek(): más sáv / más nyílfelirat -> kicsi; a hurok csak az egyikben -> nagy; a sorszám, kis/nagybetű nem számít",
        sorted(x["sulyossag"] for x in k.elteresek(a, b)) == ["kicsi", "kicsi", "nagy"], k.elteresek(a, b))
    chk("ábra", "elsőbbség: BIC Word export (100%) > BIC-ábra > folyamatleírás > egyéb; mind nem kötelező",
        reg["tipusok"]["folyamatabra"]["forrasok"][:3] == ["bic_word", "bic_abra", "folyamatleiras"]
        and not any(b["kotelezo"] for b in reg["tipusok"]["folyamatabra"]["forras_beallitas"].values()),
        reg["tipusok"]["folyamatabra"]["forrasok"])

    class _Kepes:  # BIC export, amelyben az ábra csak kép
        formatum, beagyazasok = "docx", [{"nev": "word/media/image1.png", "tipus": "PNG kép"}]
    chk("ábra", "BIC Word export, amelyben az ábra csak kép: figyelmeztetés a futási riportban (szerkezet nem olvasható)",
        "csak képként" in " ".join(k.ellenoriz(_Kepes(), "bic_word", [])), k.ellenoriz(_Kepes(), "bic_word", []))
    chk("ábra", "opcionális: ahol nincs ábra, nincs Folyamat ábra, és ez nem hiba, nem dokumentációs hiány",
        elem(con, "folyamatabra", "Change Management") is None
        and "folyamatabra" not in nem_kereshetok(con, "Change Management"), nem_kereshetok(con, "Change Management"))


def _megbizhatosag(chk, con, reg):
    """Megbízhatóság: a sorrend választ, a szám azt mondja meg, mennyire hihető (egyezés erősít, ellentmondás gyengít)."""
    from tudas import megbizhatosag_szamitas as m, megbizhatosagi_szint as sz
    chk("megbízhatóság", "egyedül: a választott jelölt értéke; két 0.5-ös egyező forrás 0.75; 0.9 + egyező 0.5 = 0.95",
        m(0.8, []) == 0.8 and m(0.5, [(0.5, "egyezik")]) == 0.75 and m(0.9, [(0.5, "egyezik")]) == 0.95,
        (m(0.8, []), m(0.5, [(0.5, "egyezik")]), m(0.9, [(0.5, "egyezik")])))
    chk("megbízhatóság", "ellentmondás: a 100%-os forrás nem gyengül; két ellentmondó 0.6-os forrásból bizonytalan "
        "(< 0.5); kis eltérés és összevetés nélküli jelölt nem változtat",
        m(1.0, [(0.8, "elter")]) == 1.0 and m(0.6, [(0.6, "elter")]) == 0.36 and m(0.9, [(0.8, "elter")]) == 0.82
        and m(0.7, [(0.9, "kis_elteres"), (0.9, "nincs_osszevetes")]) == 0.7,
        (m(1.0, [(0.8, "elter")]), m(0.6, [(0.6, "elter")]), m(0.9, [(0.8, "elter")])))
    chk("megbízhatóság", "előbb a megerősítés, aztán az ellentmondás; az érték 0 és 1 között marad",
        m(0.5, [(0.9, "elter"), (0.5, "egyezik")]) == round(0.75 - 0.9 * 0.25, 3)
        and m(0.1, [(1.0, "elter"), (1.0, "elter")]) == 0.0, m(0.5, [(0.9, "elter"), (0.5, "egyezik")]))
    chk("megbízhatóság", "szintek a tudaselemek.json küszöbei szerint: ≥ 0.8 biztos, ≥ 0.5 valószínű, alatta bizonytalan",
        [sz(reg, x) for x in (1.0, 0.8, 0.79, 0.5, 0.49, None)]
        == ["biztos", "biztos", "valoszinu", "valoszinu", "bizonytalan", None], None)
    rossz = [r for r in con.execute("SELECT kulcs, megbizhatosag, szint FROM tudaselem")
             if r[2] != sz(reg, r[1])]
    chk("megbízhatóság", "minden tudáselemnek van szintje, és illik a számához", not rossz
        and con.execute("SELECT count(*) FROM tudaselem WHERE szint IS NULL").fetchone()[0] == 0, rossz[:3])
    tobb = con.execute("SELECT t.kulcs, sum(j.egyezes='valasztott'), count(j.id), sum(j.egyezes IS NULL) FROM tudaselem t "
                       "JOIN tudaselem_jelolt j ON j.tudaselem_kulcs = t.kulcs AND j.ertek IS NOT NULL "
                       "WHERE t.tipus NOT IN ('folyamatkontakt', 'folyamathivatkozas') GROUP BY t.kulcs").fetchall()
    chk("megbízhatóság", "a jelöltek egyezése: tudáselemenként pontosan egy 'választott', a többi a választotthoz mérve "
        "(egyezik / kis_elteres / elter / nincs_osszevetes)",
        tobb and all(v == 1 and n == 0 for _, v, _, n in tobb), [x for x in tobb if x[1] != 1 or x[3]][:3])
    pdf = con.execute("SELECT j.egyezes FROM tudaselem_jelolt j JOIN forrasdokumentum d ON d.id = j.dokumentum_id "
                      "WHERE j.tipus='folyamatabra' AND d.fajl LIKE '%.pdf'").fetchone()
    chk("megbízhatóság", "az eltérő PDF-ábra jelölt 'elter', a Visio (1.0) mégis 100% marad", pdf and pdf[0] == "elter"
        and elem(con, "folyamatabra", "Számlabefogadás")["megbizhatosag"] == 1.0, pdf)
    erosit = con.execute("SELECT t.megbizhatosag, v.megbizhatosag FROM tudaselem t "
                         "JOIN tudaselem_jelolt v ON v.tudaselem_kulcs = t.kulcs AND v.egyezes = 'valasztott' "
                         "WHERE EXISTS (SELECT 1 FROM tudaselem_jelolt e WHERE e.tudaselem_kulcs = t.kulcs "
                         "AND e.egyezes = 'egyezik' AND e.megbizhatosag > 0) AND v.megbizhatosag < 1").fetchall()
    chk("megbízhatóság", "ahol egy nem 100%-os választottat egyező forrás is alátámaszt, a tudáselem megbízhatóbb, "
        "mint a választott jelölt egymagában (vagy nincs ilyen a mintákban)",
        all(t > v for t, v in erosit), erosit[:3])


def _kontaktkartya(chk, con, reg):
    """Kontaktkártya: folyamatokon át egy kontakt (azonosság: e-mail), egységes megnevezés, folyamatonként a szerepkör."""
    from kinyerok import _egyezes as eg
    biztos = [("gov. leader", "Governance Leader", "rövidítés"), ("Ig. helyettes", "igazgató helyettes", "rövidítés"),
              ("change-manager", "Change manager", "azonos"), ("changemanager", "change manager", "kötőjel"),
              ("Leader governance", "governance leader", "szórend"), ("Governance Leader", "governance leader", "azonos")]
    chk("kártya", "biztos egyezés: kis- és nagybetű, kötőjel / egybeírás, szórend, ponttal rövidítés",
        all(eg.egyezik(a, b) == s for a, b, s in biztos), [(a, b, eg.egyezik(a, b)) for a, b, _ in biztos])
    nem = [("Folyamatgazda", "Szabályzat elfogadó"), ("g. leader", "governance leader"), ("team leader", "team lead"),
           ("GL", "governance leader")]
    chk("kártya", "nem biztos: más szó; egybetűs rövidítés; csonka szó pont nélkül; betűszó",
        not any(eg.egyezik(a, b) for a, b in nem), [(a, b, eg.egyezik(a, b)) for a, b in nem])
    chk("kártya", "javaslat (soha nem von össze): betűszó („GL” ~ „governance leader”), hasonló írásmód (elírás)",
        eg.javaslat("GL", "governance leader") == "betűszó" and eg.javaslat("governance leadr", "Governance leader")
        == "hasonló írásmód" and eg.javaslat("Folyamatgazda", "Szabályzat elfogadó") is None
        and eg.javaslat("gov. leader", "governance leader") is None, eg.javaslat("GL", "governance leader"))
    regi = eg._szotar
    try:
        eg._szotar = lambda: ({"mgr": "manager"}, {"folyamatgazda": "folyamatgazda", "process owner": "folyamatgazda"})
        chk("kártya", "szótár (egyezesek.json): rövidítés („mgr” = „manager”) és szinonima („folyamatgazda” = "
            "„Process Owner”)", eg.egyezik("Change mgr", "change manager") == "szótár"
            and eg.egyezik("Process Owner", "Folyamatgazda") == "szótár", eg.egyezik("Process Owner", "Folyamatgazda"))
    finally:
        eg._szotar = regi
    chk("kártya", "csoportok (ha A = B és B = C, egy csoport) és a legteljesebb alak",
        [[m for m, _ in c] for c in eg.csoportosit(["Governance leader", "szabályzat elfogadó", "gov. leader",
                                                     "governance-leader"])]
        == [["Governance leader", "gov. leader", "governance-leader"], ["szabályzat elfogadó"]]
        and eg.teljes_alak(["gov. leader", "Governance leader"]) == "Governance leader", None)

    kk = extract.load_kinyerok(reg)["folyamatkontakt"]

    def el(f, **k):
        ertek = {"fajta": None, "megnevezes": None, "nev": None, "szerepkor": None, "email": None, "telefon": None, **k}
        return {"tudaselem": f"folyamatkontakt|{f}|{k.get('email') or k.get('nev') or k.get('megnevezes')}",
                "folyamat": f, "folyamat_nev": f"„{f}” folyamat", "ertek": ertek, "megbizhatosag": 1.0}
    elemek = [el("Change", nev="Nagy Éva", szerepkor="Szabályzat elfogadó", email="nagy.eva@pelda.hu"),
              el("Audit", nev="Nagy Éva", szerepkor="Folyamatgazda", email="Nagy.Eva@pelda.hu", telefon="+36 1 555 1234"),
              el("Incidens", nev="Nagy Éva", szerepkor="Governance leader", email="nagy.eva@pelda.hu"),
              el("Kockázat", nev="Nagy Éva", szerepkor="gov. leader", email="nagy.eva@pelda.hu"),
              el("Szállító", nev="Nagy Évi", szerepkor="GL", email="nagy.eva@pelda.hu"),
              el("Change", megnevezes="IT Service Desk", email="sd@pelda.hu", telefon="+36 1 555 9999"),
              el("Audit", megnevezes="IT service-desk", email="sd@pelda.hu"),
              el("Beszerzés", megnevezes="Kiss Anna", email="kiss.anna@pelda.hu", telefon="06 1 555 9999"),
              el("Beszerzés", megnevezes="Governance leader"),
              el("Bérszámfejtés", megnevezes="Bérszámfejtés", telefon="(1) 555-1234")]
    kartyak, hibak = kk.kartyak(elemek)
    by = {k["kulcs"]: k for k in kartyak}
    eva = by.get("email:nagy.eva@pelda.hu")
    chk("kártya", "ugyanaz az e-mail (kis- és nagybetű nem számít) -> egy kártya 5 folyamattal; fő sor: a név; "
        "pozíció: a legtöbb folyamatban szereplő megnevezés legteljesebb alakja („Governance leader”, 2 folyamat)",
        eva and eva["megnevezes"] == "Nagy Éva" and eva["adatok"]["pozicio"] == "Governance leader"
        and eva["adatok"]["fajta"] == "személy" and len(eva["adatok"]["folyamatok"]) == 5
        and eva["adatok"]["pozicio_valtozatok"] == [{"szoveg": "gov. leader", "szabaly": "rövidítés"}]
        and eva["adatok"]["telefonok"] == ["+36 1 555 1234"], eva)
    chk("kártya", "folyamatonként az ott betöltött szerepkör, ahogy a dokumentum írja",
        eva and [(f["folyamat"], f["szerepkor"]) for f in eva["adatok"]["folyamatok"]] == [
            ("Change", "Szabályzat elfogadó"), ("Audit", "Folyamatgazda"), ("Incidens", "Governance leader"),
            ("Kockázat", "gov. leader"), ("Szállító", "GL")], eva and eva["adatok"]["folyamatok"])
    sd = by.get("email:sd@pelda.hu")
    chk("kártya", "csoport: a fő sor az egységes megnevezés („IT Service Desk” = „IT service-desk”)",
        sd and sd["megnevezes"] == "IT Service Desk" and sd["adatok"]["fajta"] == "csoport", sd)
    chk("kártya", "a telefonszám önmagában nem azonosít: ugyanaz a szám két e-mail-címnél két kártya; e-mail nélkül "
        "a kontakt a saját folyamatánál marad (nem vonjuk össze)",
        "email:kiss.anna@pelda.hu" in by and len(kartyak) == 5
        and "folyamat:Beszerzés|governance leader" in by and "folyamat:Bérszámfejtés|berszamfejtes" in by, sorted(by))
    esetek = sorted((h["eset"], h.get("ok") or h.get("szabaly") or h.get("nevek")) for h in hibak)
    chk("kártya", "hibalista: ugyanazon az e-mailen más név; „GL” ~ „Governance leader” javaslat (betűszó); az e-mail "
        "nélküli kontakt lehet ugyanaz (egyező megnevezés; ugyanaz a telefonszám)",
        esetek == [("kontakt_lehet_ugyanaz", "egyező megnevezés"), ("kontakt_lehet_ugyanaz", "ugyanaz a telefonszám"),
                   ("kontakt_megnevezes_javaslat", "betűszó"), ("kontakt_nev_elter", "Nagy Éva, Nagy Évi")], esetek)

    # bekötés: a mintákból az entitas_kartya; minden kontakt-tudáselem pontosan egy kártyán
    tk = {r[0] for r in con.execute("SELECT kulcs FROM tudaselem WHERE tipus='folyamatkontakt'")}
    kart = [json.loads(r[0]) for r in con.execute("SELECT adatok FROM entitas_kartya WHERE tipus='folyamatkontakt'")]
    rajta = [f["tudaselem"] for k in kart for f in k["folyamatok"]]
    chk("kártya", "a mintákban: minden kontakt-tudáselem pontosan egy kártyán", tk and sorted(rajta) == sorted(tk),
        (len(tk), len(rajta)))
    g = graf.build_graph(con, reg)
    kontakt_ent = [e for e in g["elemek"] if e.get("kartya") == "Folyamatkontakt"]
    chk("kártya", "a gráf kontaktkártyái az entitas_kartya kártyái (azonosító, fő sor)",
        kontakt_ent and {e["id"] for e in kontakt_ent} == {"e:" + r[0] for r in con.execute(
            "SELECT kulcs FROM entitas_kartya WHERE tipus='folyamatkontakt'")}
        and all(e["label"] == next(r[0] for r in con.execute("SELECT megnevezes FROM entitas_kartya WHERE 'e:' || kulcs = ?",
                                                               (e["id"],))) for e in kontakt_ent), len(kontakt_ent))


def _hivatkozaskartya(chk, con, reg):
    """Hivatkozáskártya: folyamatokon át egy hivatkozás (pontosan ugyanaz az URL), egységes név a feliratokból, ha
    nincs: a linkből rövidítve; folyamatonként a felirat."""
    from kinyerok.folyamathivatkozas import url_kulcs as uk, url_rovid as ur
    sp = "https://pelda.sharepoint.com/sites/penzugy/Shared%20Documents/Forms/AllItems.aspx?id=%2Fsites%2Fpenzugy%2F"
    chk("hivatkozás-kártya", "url_kulcs(): a lekérdezés számít (SharePoint ?id=), de a sorrendje, az utm_* és a "
        "SharePoint megosztási kiegészítők (web=1, e=…) nem; %20 = szóköz",
        uk(sp + "Shared%20Documents%2FA.docx&web=1&e=x1Y") == uk(sp + "Shared Documents/A.docx")
        and uk(sp + "Shared%20Documents%2FA.docx") != uk(sp + "Shared%20Documents%2FB.docx")
        and uk("https://pelda.hu/x?b=2&a=1&utm_source=mail") == uk("https://pelda.hu/x?a=1&b=2")
        and uk("https://pelda.hu/x?web=1") != uk("https://pelda.hu/x"), uk(sp + "Shared%20Documents%2FA.docx&web=1"))
    rov = [ur("https://pelda.sharepoint.com/sites/penzugy/szamlarogzites.docx"), ur(sp + "Shared%20Documents%2FSz%C3%A1mla.docx"),
           ur("https://portal.pelda.hu/szallitok"), ur("\\\\szerver\\megosztas\\mappa\\Utmutato.pdf"), ur("https://www.pelda.hu/")]
    chk("hivatkozás-kártya", "név a linkből, ha nincs felirat: hely (SharePoint / domain / szerver) › az útvonal utolsó két "
        "beszédes része (a sites, Shared Documents, Forms, AllItems.aspx kimarad; SharePointon az ?id= útvonala)",
        rov == ["SharePoint › penzugy › szamlarogzites.docx", "SharePoint › penzugy › Számla.docx",
                "portal.pelda.hu › szallitok", "szerver › mappa › Utmutato.pdf", "pelda.hu"], rov)

    fajl = "https://pelda.sharepoint.com/sites/penzugy/Shared%20Documents/A.docx"
    ugyanaz = [fajl, fajl + "?d=w12ab&csf=1&web=1&e=Xy", fajl.replace(".com/", ".com/:w:/r/") + "?d=w12ab&e=Zz", sp + "Shared%20Documents%2FA%2Edocx&parent=%2Fx&viewid=1",
               fajl.replace("%20", " "), "https://eur01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fpelda.sharepoint.com%2Fsites%2Fpenzugy%2FShared%2520Documents%2FA.docx&data=05"]
    mas = [fajl.replace("A.docx", "B.docx"), fajl.replace("penzugy", "hr"), "https://pelda.sharepoint.com/:w:/s/penzugy/EaBc?e=1", "https://pelda.sharepoint.com/:w:/s/penzugy/EaBd?e=1",
           "https://pelda.sharepoint.com/sites/penzugy/_layouts/15/Doc.aspx?sourcedoc=%7BAB-1%7D&file=A.docx", "https://pelda.sharepoint.com/sites/penzugy/_layouts/15/Doc.aspx?sourcedoc=%7BAB-2%7D&file=A.docx",
           "https://pelda.sharepoint.com/sites/penzugy/SitePages/Home.aspx", "https://pelda.sharepoint.com/sites/penzugy"]
    chk("hivatkozás-kártya", "url_kulcs(): ugyanarra a SharePoint-fájlra mutató, más formájú linkek egyeznek; más fájl, más oldal nem",
        len({uk(x) for x in ugyanaz}) == 1 and len({uk(x) for x in [fajl, *mas]}) == len(mas) + 1, [uk(x) for x in ugyanaz + mas])
    kh = extract.load_kinyerok(reg)["folyamathivatkozas"]

    def el(f, url, megnevezes=None, tooltip=None):
        h = {"megnevezes": megnevezes, "url": url, "fajta": "weboldal", "link": True, "tooltip": tooltip,
             "elofordulasok": [{"dokumentum": "x.docx", "hely": None, "megnevezes": megnevezes, "tooltip": tooltip,
                                "link": True}]}
        return {"tudaselem": f"folyamathivatkozas|{f}|{uk(url)}", "folyamat": f, "folyamat_nev": f"„{f}” folyamat",
                "ertek": h, "megbizhatosag": 1.0}
    kartyak, hibak = kh.kartyak([
        el("Számla", "https://portal.pelda.hu/szallitok", "Szállítói portál"),
        el("Szerződés", "https://Portal.pelda.hu/szallitok/", "szállítói-portál"),
        el("Beszerzés", "http://portal.pelda.hu/szallitok#kezdo", "itt", tooltip="Szállítói portál"),
        el("Törzsadat", "https://portal.pelda.hu/szallitok", "SP"),
        el("Számla", "https://pelda.sharepoint.com/sites/penzugy/szamlarogzites.docx", "megnyitás"),
        el("Számla", sp + "Shared%20Documents%2FA.docx", "A útmutató"),
        el("Szerződés", sp + "Shared%20Documents%2FA.docx&web=1", "A útmutató"),
        el("Szerződés", sp + "Shared%20Documents%2FB.docx", "B útmutató")])
    by = {k["kulcs"]: k for k in kartyak}
    portal = by.get("url:portal.pelda.hu/szallitok")
    chk("hivatkozás-kártya", "ugyanaz az URL (formai különbséggel) -> egy kártya 4 folyamattal; a név MINDIG a linkből "
        "(akkor is, ha van felirat); folyamatonként minek nevezte a forrás (az „itt” helyett a tooltip)",
        portal and portal["megnevezes"] == "portal.pelda.hu › szallitok"
        and [(f["folyamat"], f["felirat"]) for f in portal["adatok"]["folyamatok"]] == [
            ("Számla", "Szállítói portál"), ("Szerződés", "szállítói-portál"), ("Beszerzés", "Szállítói portál"),
            ("Törzsadat", "SP")], portal)
    nf = by.get("url:pelda.sharepoint.com/sites/penzugy/szamlarogzites.docx")
    chk("hivatkozás-kártya", "csak semmitmondó felirat („megnyitás”): a név a linkből, a forrás felirata üres",
        nf and nf["megnevezes"] == "SharePoint › penzugy › szamlarogzites.docx"
        and nf["adatok"]["folyamatok"][0]["felirat"] is None, nf)
    chk("hivatkozás-kártya", "SharePoint: ?web=1 nem számít (egy kártya), más ?id= más dokumentum (két kártya, "
        "összevonás és hibalista nélkül)",
        len(kartyak) == 4 and len(by["url:" + uk(sp + "Shared%20Documents%2FA.docx")]["adatok"]["folyamatok"]) == 2,
        sorted(by))
    chk("hivatkozás-kártya", "nincs hibalista: az egyező link biztosan ugyanaz, a más link más hivatkozás (a csak "
        "lekérdezésben eltérő sem kerül hibalistára; a felirat csak megjelenítés)", hibak == [], hibak)
    nevek = {r[0]: r[1] for r in con.execute("SELECT kulcs, megnevezes FROM entitas_kartya")}
    rossz = []
    for kulcs, ertek, szoveg in con.execute("SELECT kulcs, ertek, ertek_szoveg FROM tudaselem "
                                            "WHERE tipus='folyamathivatkozas'"):
        h = json.loads(ertek)
        kn = nevek.get("folyamathivatkozas|url:" + uk(h["url"]))
        if not (kn and h.get("kartya_nev") == kn and szoveg == f"{kn} – {h['url']}" and h.get("elofordulasok")):
            rossz.append((kulcs, szoveg, kn))
    chk("hivatkozás-kártya", "minden folyamatnál a kártya egységes neve a hivatkozás neve (a tudáselem szövegében és a "
        "kimenetben is); amit a forrás írt, az előfordulásokban dokumentumonként megmarad", not rossz, rossz[:3])
    regi_nev = kh.elem_szoveg({"megnevezes": "itt", "url": "https://x.hu", "kartya_nev": "x.hu"})
    chk("hivatkozás-kártya", "elem_szoveg(): a kártya neve, nem a forrás felirata", regi_nev == "x.hu – https://x.hu",
        regi_nev)
    tk = {r[0] for r in con.execute("SELECT kulcs FROM tudaselem WHERE tipus='folyamathivatkozas'")}
    kart = [json.loads(r[0]) for r in con.execute("SELECT adatok FROM entitas_kartya WHERE tipus='folyamathivatkozas'")]
    chk("hivatkozás-kártya", "a mintákban: minden hivatkozás-tudáselem pontosan egy kártyán, és a gráf ezeket rajzolja",
        tk and sorted(f["tudaselem"] for k in kart for f in k["folyamatok"]) == sorted(tk)
        and {e["id"] for e in graf.build_graph(con, reg)["elemek"] if e.get("kartya") == "Folyamathivatkozások"}
        == {"e:" + r[0] for r in con.execute("SELECT kulcs FROM entitas_kartya WHERE tipus='folyamathivatkozas'")},
        len(tk))


def _hosszu_utvonal(chk, con, cfg0):
    r"""260 karakternél hosszabb útvonalak (Windows MAX_PATH): a program a \\?\ előtagú útvonalon nyit meg mindent,
    így a LongPathsEnabled beállítás nélkül is működik; az azonosító (a forrásmappán belüli útvonal) előtag nélküli."""
    import os
    from common import hosszu_ut, sima_ut
    from eszkoztar.dokumentum import Dokumentum, forras_fajlok
    if os.name != "nt":
        return
    tmp = Path(tempfile.mkdtemp(prefix="hosszu_"))
    try:
        mely = hosszu_ut(tmp) / ("Közös dokumentumtár – nagyon hosszú, beszédesnek szánt mappanév " * 3).strip() / (
            "Folyamatok és szabályzatok gyűjteménye a teljes szervezet számára, minden verzióval " * 2).strip()
        shutil.copytree(hosszu_ut(minta_docs()), mely)
        fajlok = forras_fajlok(mely, cfg0)
        leghosszabb = max(len(sima_ut(f)) for f in fajlok)
        chk("hosszú útvonal", "a mappa bejárása 260 karakternél hosszabb útvonalakon is (kiterjesztett, előtagos formában)",
            leghosszabb > 400 and all(str(f).startswith("\\\\?\\") for f in fajlok), leghosszabb)
        d = Dokumentum(sima_ut(fajlok[0]), cfg0)
        chk("hosszú útvonal", "a dokumentum az előtag nélküli útvonalon megadva is a hosszú formában nyílik",
            str(d.path).startswith("\\\\?\\") and d._elemek, str(d.path)[:12])
        hcon = extract.open_db(Path(tmp) / "h.db")
        with hcon:
            extract.sync_folder(hcon, sima_ut(mely), cfg0)
        q = "SELECT kulcs, ertek_szoveg, forras_fajl FROM tudaselem ORDER BY kulcs"
        q2 = "SELECT fajl, dokumentum_tipus, duplikatum FROM forrasdokumentum ORDER BY fajl"
        def sorok(c, sql):
            return [tuple(r) for r in c.execute(sql)]
        qm = "SELECT mappa FROM folyamat ORDER BY mappa"
        elter = [(sql, [x for x in sorok(hcon, sql) if x not in sorok(con, sql)][:2]) for sql in (q, q2, qm)
                 if sorok(hcon, sql) != sorok(con, sql)]
        chk("hosszú útvonal", "ugyanaz a tudásbázis, mint rövid útvonalon: ugyanazok a dokumentumok (az azonosító a "
            "forrásmappán belüli útvonal, előtag nélkül), a folyamatlista és a tudáselemek",
            not elter and sorok(con, q), elter)
        hcon.close()
    finally:
        shutil.rmtree(hosszu_ut(tmp), ignore_errors=True)


def _forraszip(chk, con, cfg0):
    r"""A SharePointról letöltött ZIP mint forrás (eszkoztar/forraszip.py): a Windows ZIP-kezelője a hosszú
    útvonalaknál elakad, a program a \\?\ útvonallal bontja ki; az azonosító a ZIP-en belüli útvonal."""
    import os
    import zipfile
    from types import SimpleNamespace
    from common import hosszu_ut, sima_ut
    from eszkoztar import forraszip
    tmp = Path(tempfile.mkdtemp(prefix="zip_"))
    try:
        mely = "/".join([("Közös dokumentumtár – nagyon hosszú, beszédesnek szánt mappanév " * 3).strip(),
                         ("Folyamatok és szabályzatok gyűjteménye a teljes szervezet számára " * 2).strip()])
        zip_ut = tmp / "Letoltes.zip"
        minta = minta_docs()
        with zipfile.ZipFile(zip_ut, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(minta.rglob("*")):  # a mappák is (az üres „_Csatolmányok” is: dokumentum nélküli folyamat)
                zf.write(f, f"{mely}/{f.relative_to(minta).as_posix()}")
            zf.writestr("../kivul.txt", "nem kerülhet a munkamappán kívülre")
        leghosszabb = max(len(i.filename) for i in zipfile.ZipFile(zip_ut).infolist())
        mappa = forraszip.forras(str(zip_ut))
        chk("ZIP forrás", "a .zip forrás a ZIP melletti munkamappába bomlik ki (a ZIP-beli útvonal hossza: "
            f"{leghosszabb} karakter)", Path(mappa) == tmp / "Letoltes.kibontva" and leghosszabb > 200, mappa)
        chk("ZIP forrás", "a ZIP-ből a munkamappán kívülre mutató bejegyzés ('..') kimarad",
            not (tmp / "kivul.txt").exists(), None)
        hcon = extract.open_db(tmp / "z.db")
        with hcon:
            extract.sync_folder(hcon, mappa, cfg0)
        def sorok(c, sql):
            return [tuple(r) for r in c.execute(sql)]
        q = "SELECT kulcs, ertek_szoveg FROM tudaselem ORDER BY kulcs"
        chk("ZIP forrás", "ugyanazok a tudáselemek, mint a mappából; a dokumentum azonosítója a ZIP-en belüli útvonal",
            sorok(hcon, q) == sorok(con, q) and sorok(con, q)
            and all(f.startswith(mely + "/") for (f,) in hcon.execute("SELECT fajl FROM forrasdokumentum")),
            [x for x in sorok(hcon, q) if x not in sorok(con, q)][:2])
        chk("ZIP forrás", "a folyamatlista a ZIP mappaszerkezetéből (Process Landscape)",
            [m[len(mely) + 1:] for (m,) in hcon.execute("SELECT mappa FROM folyamat ORDER BY mappa")]
            == [m for (m,) in con.execute("SELECT mappa FROM folyamat ORDER BY mappa")], None)
        jelolo = hosszu_ut(mappa) / "jelolo.txt"
        jelolo.write_text("x", encoding="utf-8")
        forraszip.forras(str(zip_ut))
        chk("ZIP forrás", "változatlan ZIP: nem bontja ki újra", jelolo.exists(), None)
        with zipfile.ZipFile(zip_ut, "a") as zf:
            zf.writestr(f"{mely}/uj.txt", "új")
        forraszip.forras(str(zip_ut))
        chk("ZIP forrás", "megváltozott ZIP: újra kibontja, a ZIP-ben már nem szereplő fájl eltűnik",
            not jelolo.exists() and (hosszu_ut(mappa) / mely / "uj.txt").exists(), None)
        nev = "Szabályzatok/Pénzügy/Számla.docx".encode("utf-8").decode("cp437")
        chk("ZIP forrás", "UTF-8 jelző nélküli ZIP-név (cp437-ként olvasva) helyesen: ékezetekkel",
            forraszip._nev(SimpleNamespace(filename=nev, flag_bits=0)) == "Szabályzatok/Pénzügy/Számla.docx", None)
        hcon.close()
    finally:
        shutil.rmtree(hosszu_ut(tmp), ignore_errors=True)


def _duplikatumok(chk, con):
    """Ugyanaz a tartalom több fájlban (Word + PDF-export, másolat máshol): csak a legkönnyebben olvashatót."""
    from eszkoztar.duplikatum import duplikatumok
    chk("duplikátum", "a mintákban nincs duplikátum (a Számlabefogadás régi és új folyamatleírása két különböző "
        "változat, nem ugyanaz)",
        not con.execute("SELECT fajl FROM forrasdokumentum WHERE duplikatum IS NOT NULL").fetchall(),
        con.execute("SELECT fajl, duplikatum FROM forrasdokumentum WHERE duplikatum IS NOT NULL").fetchall())
    u = {"minhash": [1] * 64, "szavak": 100}
    d = duplikatumok([{"fajl": "a.pdf", "ujj": u, "rang": 5, "datum": "2025.01.01."},
                      {"fajl": "a.xlsx", "ujj": u, "rang": 1, "datum": "2024.01.01."},
                      {"fajl": "Egyeb/b.docx", "ujj": u, "rang": 2, "datum": "2025.01.01."},
                      {"fajl": "PL/folyamat/hosszu/b.docx", "ujj": u, "rang": 2, "datum": "2025.01.01.", "mappaban": True},
                      {"fajl": "c.docx", "ujj": {"minhash": [2] * 64, "szavak": 100}, "rang": 2, "datum": ""},
                      {"fajl": "rovid.docx", "ujj": {"minhash": [1] * 64, "szavak": 50}, "rang": 2, "datum": ""}])
    chk("duplikátum", "sorrend: a legkönnyebben olvasható (Excel > Word > HTML > PPTX > PDF > szkennelt); azonos "
        "formátumnál a frissebb, utána a folyamat mappájában lévő; a más tartalmú és a csak kivonat (rövidebb) nem "
        "duplikátum", d == {"a.pdf": "a.xlsx", "Egyeb/b.docx": "a.xlsx", "PL/folyamat/hosszu/b.docx": "a.xlsx"}, d)
    v = [{"fajl": "uj.docx", "ujj": u, "rang": 2, "datum": "2025.11.20.", "datum_fejlecbol": True},
         {"fajl": "regi.docx", "ujj": u, "rang": 2, "datum": "2021.01.10.", "datum_fejlecbol": True},
         {"fajl": "v1.docx", "ujj": u, "rang": 2, "datum": "", "verzio": "1.0"},
         {"fajl": "v2.docx", "ujj": u, "rang": 2, "datum": "", "verzio": "1.1"}]
    chk("duplikátum", "KÜLÖN VÁLTOZAT, nem duplikátum: a fejlécben más a dátum vagy más a verziószám (a régi változat "
        "eltérését jelezni kell); fájl-metaadat dátum vagy hiányzó verzió nem választ szét",
        duplikatumok(v[:2]) == {} and duplikatumok(v[2:]) == {}
        and duplikatumok([{**v[0], "datum_fejlecbol": False}, {**v[1], "datum_fejlecbol": True}]) != {},
        (duplikatumok(v[:2]), duplikatumok(v[2:])))
    sys.path.insert(0, str(HERE / "fejlesztes" / "mintak"))
    import make_formatumok as mf
    from make_samples import csatolmanyok
    tmp = Path(tempfile.mkdtemp(prefix="teszt_dup_"))
    try:
        docs = tmp / "docs"
        shutil.copytree(minta_docs(), docs)
        cfg = json.load(open(HERE / "config.json", encoding="utf-8"))
        eredeti = csatolmanyok("torzsadat") + "/FL-PU-01_Szallitoi_torzsadat_folyamatleiras.docx"
        doc = extract.Dokumentum(docs / eredeti, cfg)
        sorok = []  # a Word szövege PDF-be (mint egy PDF-export): soronként, tördelve
        for e in doc.elemek():
            for sor in e.szoveg.split("\n"):
                while sor:
                    sorok.append(sor[:85].translate(str.maketrans("őűŐŰ", "öüÖÜ")))  # cp1252-es minta-PDF
                    sor = sor[85:]
        pdf = eredeti[:-5] + ".pdf"
        mf.pdf_irasa(docs / pdf, [[mf._t(60, 800 - 14 * i, s, 9) for i, s in enumerate(sorok)]])
        masolat = "Egyéb/FL-PU-01_Szallitoi_torzsadat_folyamatleiras - másolat.docx"
        shutil.copy(docs / eredeti, docs / masolat)
        dcon = extract.open_db(tmp / "dup.db")
        with dcon:
            extract.sync_folder(dcon, docs, cfg)
        dup = dict(dcon.execute("SELECT fajl, duplikatum FROM forrasdokumentum WHERE duplikatum IS NOT NULL"))
        chk("duplikátum", "Word + ugyanannak a PDF-exportja + egy másolat a folyamat mappáján kívül: csak a folyamat "
            "mappájában lévő Word marad, a másik kettő duplikátum", dup == {pdf: eredeti, masolat: eredeti}, dup)
        jel = dcon.execute("SELECT jeloltek FROM tudaselem WHERE tipus='folyamatlepesek' AND targy LIKE '%törzsadat%'").fetchone()
        tj = dcon.execute("SELECT count(*) FROM tudaselem_hiba WHERE eset='tobb_jelolt' AND targy LIKE '%törzsadat%'").fetchone()
        chk("duplikátum", "a duplikátum jelöltjei nem számítanak: egy jelölt marad, nincs „több jelölt” a hibalistán",
            jel == (1,) and tj == (0,), (jel, tj))
        dcon.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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
    chk("alapelv", "a szabályzatok (BIR) felelősségi mátrixa egyelőre nem forrás: a szabályzatból nincs folyamatos jelölt",
        con.execute("SELECT count(*) FROM tudaselem_jelolt j JOIN forrasdokumentum d ON d.id = j.dokumentum_id "
                    "WHERE d.dokumentum_tipus='sz' AND j.tipus NOT LIKE 'bir%'").fetchone()[0] == 0, "")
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

    # alapelv: a tudásbázisban csak tudáselem (és bizonyítéka) van; az entitas_kartya csak tudáselemekből fésül
    # (pl. kontaktkártya: a folyamatonkénti kontakt-tudáselemek egy kártyán)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    chk("alapelv", "nincs tudáselemen kívüli tartalom-tábla (a kártya a tudáselemekből áll össze)",
        tables == {"meta", "folyamat", "forrasdokumentum", "tudaselem_jelolt", "tudaselem", "tudaselem_hiba", "valtozas",
                   "dokumentaltsag", "entitas_kartya",
                   "szabalyzat", "forrasfajl"},  # a másik horgony, és a fájlok listája (csak útvonal)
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
    chk("lépések", "egy tudáselem a teljes leírással; nincs RACI, csak a folyamatleírás „Lépések” fejezete -> egy "
        "jelölt, 50% (a RACI-n kívüli forrás megbízhatósága kisebb)",
        e["kulcs"] == "folyamatlepesek|3.1.3" and len(e["ertek"]["lepesek"]) == 4
        and e["megbizhatosag"] == 0.5 and not {"hianyzik", "elter", "tobb_jelolt"} & {h["eset"] for h in e["hibak"]}, e)
    e = elem(con, "folyamatlepesek", "Change Management")
    chk("lépések", "BIC export „Responsibilities in the process” = RACI lista alakban, STRUKTÚRAKÉNT: a lépések "
        "egyszerű szövegként, folytonos sorszámmal (a „R - …” a RACI és a szereplők része), 100%",
        e["forras"] == "bic_word" and e["megbizhatosag"] == 1.0
        and e["ertek"]["lepesek"] == ["1. Change jegy nyitása", "2. Change jóváhagyása"], e["ertek"])
    e = elem(con, "folyamatraci", "Change Management")
    chk("RACI", "a BIC export RACI-ja is Folyamat RACI tudáselem (lépés | „R - szerepkör”), adatként",
        e and e["forras"] == "bic_word" and e["ertek"] == {
            "szerepkorok": ["Igénylő", "Change jóváhagyó"],
            "lepesek": [{"lepes": "Change jegy nyitása", "kiosztas": {"Igénylő": "R"}},
                        {"lepes": "Change jóváhagyása", "kiosztas": {"Change jóváhagyó": "R"}}]}, e and e["ertek"])
    e = elem(con, "folyamatszereplok", "Change Management")
    chk("szereplők", "BIC: ha van RACI, CSAK abból (az erőforrás-tábla nem kell, abban rendszer, dokumentum is lehet); "
        "a szerep a RACI betűiből (R: végrehajtó); \"forras\": \"raci\" jelzi a RACI-ból jött szereplőt",
        e and e["ertek"] == [{"szerep": "végrehajtó", "szerepkor": "Igénylő", "nev": None, "forras": "raci"},
                             {"szerep": "végrehajtó", "szerepkor": "Change jóváhagyó", "nev": None, "forras": "raci"}],
        e and e["ertek"])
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
    chk("szereplők", "van BIC export -> az adja (elsődleges, 100%): a szerepkörök a BIC RACI-jából, a betű szerinti "
        "szereppel (R: végrehajtó)",
        e["ertek"] == [
            {"szerep": "végrehajtó", "szerepkor": "Jogi osztályvezető", "nev": None, "forras": "raci"},
            {"szerep": "végrehajtó", "szerepkor": "Vezérigazgató", "nev": None, "forras": "raci"},
            {"szerep": "végrehajtó", "szerepkor": "Beszerzési csoport", "nev": None, "forras": "raci"}]
        and e["forras"] == "bic_word" and e["megbizhatosag"] == 1.0 and e["allapot"] == "megbizhato", e)
    e = elem(con, "folyamatszereplok", "Számlabefogadás")
    chk("szereplők", "nincs RACI -> a folyamatleírás „Szereplők” fejezete adja (egy jelölt, 50%, nem az elsődleges "
        "forrásból), hiba nélkül",
        "Fekete Lili" in e["ertek_szoveg"] and e["allapot"] == "potolt" and e["megbizhatosag"] == 0.5
        and e["hibak"] == [], e)
    e = elem(con, "folyamatszereplok", "Szerződéskötés")
    chk("hibalista", "BIC + folyamatleírás, ugyanazok a szerepkörök, de más szereppel (BIC RACI: végrehajtó; "
        "folyamatleírás: felelős / jóváhagyó / közreműködő) -> kis_elteres (nem elter)",
        [h["eset"] for h in e["hibak"]] == ["kis_elteres"] and e["jeloltek"] == 3 and "más a szerepe" in e["hibak"][0]["szoveg"]
        and "RACI-mátrix" not in e["hibak"][0]["szoveg"],  # a két RACI (BIC, folyamatleírás) eltérése nem itt van
        e["hibak"])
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
        and all(set(_sablon.ALAP_HIBAK) - {"hianyzik"} <= set(t["hibak"]) for k2, t in reg["tipusok"].items()
                if not t.get("gyujto") and k2 != "birhataly")
        and all(t["hibak"] == {} for k2, t in reg["tipusok"].items() if t.get("gyujto") and not k2.startswith("bir")),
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
        and "Change jóváhagyó" in e["ertek_szoveg"] and e["kulcs"] == "folyamatszereplok|6.2.2.3" and e["hibak"] == []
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
        return {k: v for k, v in x.items() if k not in ("dokumentumok", "elofordulasok", "cimke", "tooltip", "kartya_nev")}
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
    chk("szereplők", "RACI-mátrix (nincs BIC-ábra), STRUKTÚRAKÉNT: a szerepkör-oszlopok a szereplők, a fejléc "
        "sorrendjében; a szerep a betűkből (A > R > C > I); 1.0-s súllyal",
        e and e["forras"] == "raci" and e["megbizhatosag"] == 1.0
        and e["ertek"] == [{"szerep": "jóváhagyó", "szerepkor": "Információbiztonsági vezető", "nev": None, "forras": "raci"},
                           {"szerep": "végrehajtó", "szerepkor": "IT üzemeltetés", "nev": None, "forras": "raci"},
                           {"szerep": "végrehajtó", "szerepkor": "Service Desk", "nev": None, "forras": "raci"}], e and e["ertek"])
    e = elem(con, "folyamatraci", "Biztonsági incidenskezelés")
    chk("RACI", "Folyamat RACI tudáselem: a mátrix ADATKÉNT (nem szövegből értelmezve): szerepkörök a fejléc "
        "sorrendjében, lépésenként a kiosztás; 1.0",
        e and e["megbizhatosag"] == 1.0 and e["ertek"] == {
            "szerepkorok": ["Információbiztonsági vezető", "IT üzemeltetés", "Service Desk"],
            "lepesek": [{"lepes": "Incidens bejelentése", "kiosztas": {"IT üzemeltetés": "I", "Service Desk": "R"}},
                        {"lepes": "Incidens kivizsgálása", "kiosztas": {"Információbiztonsági vezető": "A",
                                                                        "IT üzemeltetés": "R", "Service Desk": "I"}},
                        {"lepes": "Incidens lezárása", "kiosztas": {"Információbiztonsági vezető": "RA",
                                                                    "IT üzemeltetés": "C", "Service Desk": "I"}}]},
        e and e["ertek"])
    chk("RACI", "opcionális: ahol nincs RACI (a folyamatleírásban, one pagerben sincs), nincs Folyamat RACI, és ez "
        "nem hiba („hianyzik” sem), nem dokumentációs hiány",
        elem(con, "folyamatraci", "Számlabefogadás") is None
        and [r[0] for r in con.execute("SELECT eset FROM tudaselem_hiba WHERE tipus='folyamatraci'")] == ["kis_elteres"]
        and "folyamatraci" not in nem_kereshetok(con, "Keretszerződések felülvizsgálata"),
        nem_kereshetok(con, "Keretszerződések felülvizsgálata"))
    chk("RACI", "elsőbbség: BIC > folyamatleírás > RACI dokumentum > egyéb (one pager, kézikönyv, útmutató); a "
        "folyamatleírás és az egyéb dokumentum nem kötelező forrás (nem oszlop a dokumentáltsági mátrixban)",
        reg["tipusok"]["folyamatraci"]["forrasok"] == ["bic_word", "folyamatleiras_raci", "raci", "one_pager",
                                                       "felhasznaloi_kezikonyv", "beallitasi_utmutato"]
        and [x for x, b in reg["tipusok"]["folyamatraci"]["forras_beallitas"].items() if b["kotelezo"]]
        == ["bic_word", "raci"] and "one_pager" not in tudas.forras_dokumentumtipusok(reg),
        reg["tipusok"]["folyamatraci"]["forras_beallitas"])
    e = elem(con, "folyamatraci", "Szerződéskötés")
    h = [{"eset": r[0], "szoveg": r[1]} for r in con.execute(
        "SELECT eset, szoveg FROM tudaselem_hiba WHERE tipus='folyamatraci' AND targy LIKE '%Szerződéskötés%'")]
    chk("RACI", "több RACI (BIC export + a folyamatleírásba beszúrt mátrix), eltérő kiosztással -> a tudáselem a BIC-é, "
        "hibalista: kis_elteres, pontosan a különbségekkel (más betű; a betű csak az egyikben van)",
        e and e["forras"] == "bic_word" and e["jeloltek"] == 2 and [x["eset"] for x in h] == ["kis_elteres"]
        and "Vezérigazgató R ↔ A" in h[0]["szoveg"] and "Jogi osztályvezető – ↔ I" in h[0]["szoveg"],
        h)
    lp = elem(con, "folyamatlepesek", "Szerződéskötés")
    hl = [{"eset": r[0], "szoveg": r[1]} for r in con.execute(
        "SELECT eset, szoveg FROM tudaselem_hiba WHERE tipus='folyamatlepesek' AND targy LIKE '%Szerződéskötés%'")]
    chk("lépések", "ELSŐDLEGESEN a folyamat RACI-jából: minden folyamatnál ugyanabból a forrásból, mint a Folyamat RACI; "
        "a többi forrás (folyamatleírás „Lépések” fejezete) a RACI-val összevetve; két RACI eltérése nem duplán "
        "(az a Folyamat RACI hibalistáján van)",
        all(elem(con, "folyamatlepesek", f)["forras"] == elem(con, "folyamatraci", f)["forras"]
            for f in ("Szerződéskötés", "Change Management", "Biztonsági incidenskezelés", "Érintetti kérelmek kezelése"))
        and lp["jeloltek"] == 3 and lp["ertek"]["lepesek"] == ["1. Szerződéstervezet elkészítése", "2. Szerződés aláírása",
                                                              "3. Szerződés iktatása"]
        and [x["eset"] for x in hl] == ["elter"] and "folyamatleírás (RACI-mátrix)" not in hl[0]["szoveg"]
        and "folyamatleírás (" in hl[0]["szoveg"].lower(), hl)
    kl = extract.load_kinyerok(reg)["folyamatlepesek"]
    chk("szereplők", "ELSŐDLEGESEN a folyamat RACI-jából: minden folyamatnál ugyanabból a forrásból, mint a Folyamat RACI",
        all(elem(con, "folyamatszereplok", f)["forras"] == elem(con, "folyamatraci", f)["forras"]
            for f in ("Szerződéskötés", "Change Management", "Biztonsági incidenskezelés", "Érintetti kérelmek kezelése")),
        "")
    ks = extract.load_kinyerok(reg)["folyamatszereplok"]
    pa, pb = [{"szerep": "végrehajtó", "szerepkor": "X", "nev": None, "forras": "raci"}], \
             [{"szerep": "jóváhagyó", "szerepkor": "X", "nev": None, "forras": "raci"}]
    chk("szereplők", "elteresek(): RACI ↔ RACI nem eltérés itt (a Folyamat RACI-é); RACI ↔ szöveges forrás igen",
        ks.elteresek(pa, pb) == [] and [x["sulyossag"] for x in ks.elteresek(pa, [{**pb[0], "forras": None}])] == ["kicsi"],
        ks.elteresek(pa, [{**pb[0], "forras": None}]))
    ra, rb = {"lepesek": ["1. X"], "forras": "raci"}, {"lepesek": ["1. Y"], "forras": "raci"}
    chk("lépések", "elteresek(): RACI ↔ RACI nem eltérés itt; RACI ↔ szöveges forrás igen",
        kl.elteresek(ra, rb) == [] and [x["sulyossag"] for x in kl.elteresek(ra, {"lepesek": ["1. Y"]})] == ["nagy", "nagy"],
        kl.elteresek(ra, {"lepesek": ["1. Y"]}))
    kr = extract.load_kinyerok(reg)["folyamatraci"]
    a = {"szerepkorok": ["X", "Y"], "lepesek": [{"lepes": "L1", "kiosztas": {"X": "R"}}, {"lepes": "L2", "kiosztas": {}}]}
    b = {"szerepkorok": ["X", "Y"], "lepesek": [{"lepes": "L1", "kiosztas": {"X": "A"}}, {"lepes": "L2", "kiosztas": {}}]}
    c = {"szerepkorok": ["X"], "lepesek": [{"lepes": "L1", "kiosztas": {"X": "R"}}]}
    chk("RACI", "elteresek(): más betű ugyanannál a lépésnél és szerepkörnél -> kicsi; hiányzó lépés / szerepkör -> nagy",
        [x["sulyossag"] for x in kr.elteresek(a, b)] == ["kicsi"]
        and sorted(x["sulyossag"] for x in kr.elteresek(a, c)) == ["nagy", "nagy"], kr.elteresek(a, c))
    d = {"szerepkorok": ["X", "Y"], "lepesek": [{"lepes": "L1", "kiosztas": {"X": "R", "Y": "I"}}, {"lepes": "L2", "kiosztas": {}}]}
    chk("RACI", "elteresek(): a betű csak az egyik RACI-ban van (a másikban üres a cella) -> kicsi",
        [x["leiras"] for x in kr.elteresek(a, d)] == ["„L1”: Y – ↔ I"], kr.elteresek(a, d))
    e = elem(con, "folyamatlepesek", "Biztonsági incidenskezelés")
    chk("lépések", "RACI (Excel): a sorok a lépések EGYSZERŰ SZÖVEGKÉNT, folytonos sorszámmal (az eredeti „1.1” és a "
        "betűk nélkül); a jelmagyarázat nem mátrix; két soros fejléc; üres sor utáni folytatás; 1.0-s súllyal",
        e and e["forras"] == "raci" and e["megbizhatosag"] == 1.0 and e["ertek"]["lepesek"] == [
            "1. Incidens bejelentése", "2. Incidens kivizsgálása", "3. Incidens lezárása"], e and e["ertek"])
    _atomtagolt_word_raci(chk, reg)
    _duplikatumok(chk, con)
    _folyamatabra(chk, con, reg)
    _megbizhatosag(chk, con, reg)
    _kontaktkartya(chk, con, reg)
    _hivatkozaskartya(chk, con, reg)
    _hosszu_utvonal(chk, con, json.load(open(HERE / "config.json", encoding="utf-8")))
    _forraszip(chk, con, json.load(open(HERE / "config.json", encoding="utf-8")))
    sz, lp = elem(con, "folyamatszereplok", "Érintetti kérelmek kezelése"), elem(con, "folyamatlepesek", "Érintetti kérelmek kezelése")
    chk("szereplők", "RACI PDF-ben, rácsvonalak nélkül: az oszlopok a betűk helyéből; a jobb szélső, két szavas fejléc "
        "(„Compliance csapat”) is egyben; a jelmagyarázat-sor nem mátrix",
        sz and [(p["szerep"], p["szerepkor"]) for p in sz["ertek"]] == [
            ("végrehajtó", "Jogi osztály"), ("végrehajtó", "Ügyfélszolgálat"), ("jóváhagyó", "Compliance csapat")]
        and lp and lp["ertek"]["lepesek"] == ["1. Kérelem befogadása", "2. Kérelem kivizsgálása", "3. Válasz megküldése"],
        (sz and sz["ertek"], lp and lp["ertek"]))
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
    chk("hivatkozás", "elem_kulcs(): pontos egyezés, csak a formai különbség nem számít (kis/nagybetű, záró /, www, "
        "http/https, #horgony); a lekérdezés számít",
        kh.elem_kulcs({"url": "https://www.Pelda.hu/A/?x=1#r"}) == kh.elem_kulcs({"url": "http://pelda.hu/a?x=1"})
        and kh.elem_kulcs({"url": "https://pelda.hu/a?x=1"}) != kh.elem_kulcs({"url": "https://pelda.hu/a"}), "")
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
