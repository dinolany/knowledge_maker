"""Az eszköztár tesztje: minden formátum (DOCX, PDF, szkennelt PDF, PPTX, Visio, HTML, kép), minden elemi eszköz,
és a formátumok ki/bekapcsolása. Ha egy formátum ezen a gépen nem használható (pl. nincs OCR), a tesztjei kimaradnak.

  py fejlesztes/tesztek/teszt_eszkoztar.py      (a fejlesztes/mintak/formatumok fájljait szükség esetén elkészíti)

OCR-nél a szöveget kisbetű/ékezet nélkül hasonlítjuk (norm), mert a felismerés ékezetet téveszthet.
"""
import json
import sys
from pathlib import Path

from _kozos import GYOKER as HERE, formatum_mintak, minta_docs  # noqa: E402

import extract  # noqa: E402
import tudas  # noqa: E402
from common import norm  # noqa: E402
from eszkoztar import Dokumentum, cim_szoveg, datum_normal, doc_type, forras_fajlok  # noqa: E402
from eszkoztar.formatumok import hasznalhato  # noqa: E402

CFG = json.load(open(HERE / "config.json", encoding="utf-8"))
F = None  # main() állítja be
fails = total = 0


def chk(label, name, cond, info=""):
    global fails, total
    total += 1
    fails += not cond
    print(f"{'OK  ' if cond else 'HIBA'} [{label:>8}] {name}" + ("" if cond else f"\n      kapott: {info}"))


def _tartalom_szerinti_tipusok():
    """config.json tartalom_szerinti_tipusok: a felhasználói kézikönyvet és a beállítási útmutatót a tartalma
    ismeri fel (cím, eleje, címsorok), formátumtól függetlenül; a szabályzat a „Beállítások” fejezettől szabályzat marad."""
    import shutil
    import tempfile
    from make_samples import write_docx
    tmp = Path(tempfile.mkdtemp(prefix="tartalom_tipus_"))
    try:
        minta = {
            "vpn_1.docx": ("VPN kliens beállítása", [("h1", "Előfeltételek"), ("h1", "Telepítés")]),
            "vpn_2.docx": ("Felhasználói útmutató a VPN beállításához", [("h1", "Bejelentkezés")]),
            "outlook.docx": ("Beállítási útmutató – Outlook", [("h1", "Bevezetés"),
                                                               ("p", "A felhasználói kézikönyv kiegészítése.")]),
            "jira.docx": ("Jira", [("h1", "Getting started"), ("p", "."), ("h1", "Login"), ("p", "."), ("h1", "FAQ")]),
            "szab.docx": ("Jelszókezelési szabályzat", [("h1", "1. Beállítások"), ("p", "."), ("h1", "2. Telepítés"),
                                                        ("p", "."), ("h1", "3. Konfiguráció")]),
        }
        for nev, (cim, body) in minta.items():
            write_docx(tmp / nev, cim, [], body)
        (tmp / "snow.html").write_text("<html><head><title>ServiceNow portál</title></head><body><p>User Guide – "
                                       "2. kiadás</p><h2>Jegy nyitása</h2></body></html>", encoding="utf-8")
        kapott = {f.name: Dokumentum(f, CFG).tipus for f in sorted(tmp.iterdir())}
        var = {"vpn_1.docx": "beallitasi_utmutato", "vpn_2.docx": "felhasznaloi_kezikonyv",
               "outlook.docx": "beallitasi_utmutato", "jira.docx": "felhasznaloi_kezikonyv",
               "szab.docx": "szabalyzat", "snow.html": "felhasznaloi_kezikonyv"}
        chk("elemi", "tartalom szerinti típus: a cím (minden típusnál) megelőzi a borítót és a címsorokat; "
            "a kizáró szó ('szabályzat') a címben véd", kapott == var, kapott)
        d = Dokumentum(tmp / "jira.docx", CFG)
        chk("elemi", "a típus oka olvasható (tipus_indok)", d.tipus_indok.startswith("tartalom: címsorok:"), d.tipus_indok)
        # rögzített típus: a címéből útmutatónak látszik, de SZ-szám / BIR mappa -> szabályzat marad
        bir = tmp / "02_BIR" / "SZ" / "SZ-099"
        write_docx(bir / "SZ-099-v03 Kliens beállítása.docx", "Kliens beállítása", [], [("h1", "Telepítés")])
        write_docx(tmp / "EDTHU_IE_013 Felhasználói kézikönyv.docx", "Felhasználói kézikönyv", [], [("h1", "Bejelentkezés")])
        write_docx(tmp / "Kliens beállítása.docx", "Kliens beállítása", [], [("h1", "Telepítés")])
        kapott = {f.name: (Dokumentum(f, CFG, relativ=f.relative_to(tmp).as_posix()).tipus)
                  for f in [bir / "SZ-099-v03 Kliens beállítása.docx", tmp / "EDTHU_IE_013 Felhasználói kézikönyv.docx",
                            tmp / "Kliens beállítása.docx"]}
        chk("elemi", "rögzített típus (config.json rogzitett_tipusok): a BIR mappa és az SZ-/IE-/UT- szám mindig "
            "szabályzat, a tartalom nem írja felül; szám nélkül a tartalom dönt",
            kapott == {"SZ-099-v03 Kliens beállítása.docx": "szabalyzat",
                       "EDTHU_IE_013 Felhasználói kézikönyv.docx": "szabalyzat",
                       "Kliens beállítása.docx": "beallitasi_utmutato"}, kapott)
        d = Dokumentum(bir / "SZ-099-v03 Kliens beállítása.docx", CFG, relativ="02_BIR/SZ/SZ-099/SZ-099-v03 Kliens beállítása.docx")
        chk("elemi", "   ... és az oka olvasható", d.tipus_indok.startswith("rögzített típus"), d.tipus_indok)
        # segédletek, útmutatók a Process Landscape folyamatmappáiban: nem folyamatleírások
        pl = "01_EDTHU Process Landscape/3_Beszerzés/3.1.3_Számlabefogadás/3.1.3_Csatolmányok/"
        esetek = {  # relatív út -> (cím a dokumentumban, várt típus)
            pl + "Részletes leírás/Számlabefogadás folyamatleírás.docx": ("Számlabefogadás", "folyamatleiras"),
            pl + "SAP számlarögzítés segédlet.docx": ("Számlarögzítés SAP-ban", "felhasznaloi_kezikonyv"),
            pl + "Segédletek/Számla jóváhagyása.docx": ("Számla jóváhagyása", "felhasznaloi_kezikonyv"),
            pl + "Oktató és segéd anyagok/Képernyők.docx": ("Képernyők", "felhasznaloi_kezikonyv"),
            pl + "Számla.docx": ("Útmutató a számlák rögzítéséhez", "felhasznaloi_kezikonyv"),
            pl + "Kliens.docx": ("Útmutató a kliens beállításához", "beallitasi_utmutato"),
            pl + "Beállítási útmutató – szkenner.docx": ("Szkenner", "beallitasi_utmutato"),
        }
        kapott = {}
        for rel, (cim, _) in esetek.items():
            f = tmp / "pl" / rel
            write_docx(f, cim, [], [("h1", "Lépések"), ("p", "Első.")])
            kapott[rel.rsplit("/", 2)[-2] + "/" + rel.rsplit("/", 1)[-1]] = Dokumentum(f, CFG, relativ=rel).tipus
        var = {rel.rsplit("/", 2)[-2] + "/" + rel.rsplit("/", 1)[-1]: t for rel, (_, t) in esetek.items()}
        chk("elemi", "segédlet / útmutató / kézikönyv (a nevében, a mappájában vagy a címében) a folyamatmappában sem "
            "folyamatleírás; a beállítási útmutató külön típus", kapott == var,
            {k: v for k, v in kapott.items() if var[k] != v})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def ertekek(talalatok):
    return [t.ertek for t in talalatok]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    global F
    F = formatum_mintak()

    # ---------- elemi segédek ----------
    chk("elemi", "datum_normal: 2025.03.01. · 2025-3-1 · 2025. március 1. · 2025/03/01 -> 2025.03.01.",
        {datum_normal(x) for x in ("2025.03.01.", "2025-3-1", "2025. március 1.", "2025/03/01", "kelt 2025. marcius 1-én")}
        == {"2025.03.01."}, [datum_normal(x) for x in ("2025-3-1", "2025. március 1.")])
    chk("elemi", "datum_normal: nem dátum -> None", datum_normal("5 munkanap, 2025 db") is None)
    chk("elemi", "cim_szoveg: a sorszámozás nélkül", [cim_szoveg(x) for x in ("2.1. Hatály", "IV. Fejezet", "a) pont")]
        == ["Hatály", "Fejezet", "pont"])
    tip = {"dokumentum_tipusok": {"folyamatleiras": ["Folyamatleírások/*", "*/BIC/*", "FL-*"]}}
    chk("elemi", "doc_type: mappa szerint (Folyamatleírások/*), bármilyen mélységű mappa (*/BIC/*), fájlnév (FL-*)",
        [doc_type(x, tip) for x in ("Folyamatleirasok/Penzugy/a.docx", "BIC/m.xlsx", "Szabályzatok/bic/m.xlsx",
                                    "Szabályzatok/FL-B.docx", "Szabályzatok/SZ-1.pdf", "Egyéb/Folyamatleírások/x.docx")]
        == ["folyamatleiras"] * 4 + ["szabalyzat"] * 2)
    _tartalom_szerinti_tipusok()
    chk("elemi", "csak támogatott formátum; régi .doc -> érthető hiba", _hiba(F / "x.doc") and ".docx" in _hiba(F / "x.doc"))
    chk("elemi", "a sync minden támogatott formátumot lát",
        {f.suffix for f in forras_fajlok(F)} == {".docx", ".pdf", ".pptx", ".png", ".vsdx", ".html", ".xlsx"}, forras_fajlok(F))

    # ---------- DOCX: oldaltörés, élőfej/élőláb, lista, borítólap, saját címsorstílus ----------
    d = Dokumentum(F / "SZ-TESZT-02_Adatkezelesi_tajekoztato.docx", CFG)
    chk("docx", "borítólap (tartalomvezérlő) tartalma is látszik: cím, azonosító",
        d.cim == "Adatkezelési tájékoztató" and d.azonosito == "SZ-TESZT-02", (d.cim, d.azonosito))
    chk("docx", "oldaltörés -> oldalszám; saját stílus a Címsor 1-ből örökölve is címsor",
        d.oldal_ismert and [e.cim for e in d.oldal(2).cimsorok(szint=1)] == ["Kezelt adatok"], d.oldal(2))
    t = d.elemek().cimkes_ertek("Hatályba lépés")
    chk("docx", "cimkes_ertek: a címke a táblázat egyik cellájában, az érték mellette",
        t and t.ertek == "2025.01.15." and t.hely == "1. oldal, 1. táblázat, 1. sor", t)
    sz = d.szakasz("Kezelt adatok")
    chk("docx", "listaelemek(szint=...): felsorolás szintenként",
        [e.szoveg for e in sz.listaelemek(szint=0)] == ["Név", "E-mail cím"]
        and [e.szoveg for e in sz.listaelemek(szint=1)] == ["Céges e-mail cím"], sz)
    chk("docx", "felkoverek() + cimkes_ertek a bekezdésben",
        d.elemek().felkoverek().cimkes_ertek("Megőrzési idő").ertek == "5 év", d.elemek().felkoverek())
    chk("docx", "élőfej / élőláb külön területen", d.elofej().szoveg() == "Bizalmas – belső használatra"
        and d.elolab().szoveg() == "Teszt Kft." and "Bizalmas" not in d.elemek().szoveg(), d.mind())
    regi = Dokumentum(minta_docs() / "02_BIR/SZ/SZ-PU-001_Beszerzesi_szabalyzat.docx", CFG)
    chk("docx", "oldaltörés nélküli DOCX: az oldal nem ismert, doc.oldal(1) üres (nem tévesen a teljes dokumentum)",
        not regi.oldal_ismert and not regi.oldal(1) and regi.oldalszam is None, regi.oldalszam)

    # ---------- PDF (szöveges) ----------
    if not (hasznalhato(CFG, "pdf")):
        print("KIHAGYVA [pdf]: a formátum ezen a gépen nem használható / ki van kapcsolva")
    else:
        p = Dokumentum(F / "SZ-TESZT-01_Iratkezelesi_szabalyzat.pdf", CFG)
        t = p.oldal(1).cimkes_ertek("Hatályba lépés")
        chk("pdf", "oldal(1).cimkes_ertek(...) + hely", t and t.ertek == "2025. március 1." and t.hely == "1. oldal, fejléc", t)
        chk("pdf", "datum(): egységes alakban; a dokumentum dátuma is", p.oldal(1).datum().ertek == "2025.03.01."
            and p.datum == "2025.03.01.", p.datum)
        chk("pdf", "címsor a betűméretből: dokumentumcím (0) és fejezetcímek (1)",
            p.cimsorok(szint=0).elso().szoveg == "Iratkezelési szabályzat"
            and [e.cim for e in p.cimsorok(szint=1)] == ["Hatály", "Iktatás", "Szerepkörök"], p.cimsorok())
        chk("pdf", "szakasz(): a több soros bekezdés egyben",
            p.szakasz("Hatály").szoveg() == "A szabályzat hatálya kiterjed a társaság valamennyi munkavállalójára "
                                            "és a megbízottakra.", p.szakasz("Hatály").szoveg())
        chk("pdf", "listaelemek(): a felsorolásjel nélkül", [e.szoveg for e in p.szakasz("Iktatás").listaelemek()]
            == ["Papír alapú irat: 5 munkanap", "Elektronikus irat: 2 munkanap"], p.szakasz("Iktatás"))
        chk("pdf", "minta(regex): minden találat a csoporttal", ertekek(p.szakasz("Iktatás").minta(r"(\d+) munkanap"))
            == ["5", "5", "2"], p.szakasz("Iktatás").minta(r"(\d+) munkanap"))
        tb = p.oldal(2).tablazatok().elso()
        chk("pdf", "vonalas táblázat: oszlop(...) a fejléc neve szerint, hellyel",
            tb and ertekek(tb.oszlop("Végrehajtó")) == ["Titkárság (Kovács Anna)", "Irattáros"]
            and tb.oszlop("Végrehajtó")[0].hely == "2. oldal, 1. táblázat, 2. sor", tb)
        chk("pdf", "sorok_szotar(): a táblázat sorai szótárként",
            tb.sorok_szotar({"folyamat": ["Folyamat"], "kie": ["Végrehajtó", "Felelős"]})[1]
            == {"folyamat": "Archiválás", "kie": "Irattáros", "_hely": "2. oldal, 1. táblázat, 3. sor"}, tb.sorok)
        chk("pdf", "élőfej / élőláb oldalanként, a törzsből kivéve",
            [e.szoveg for e in p.elolab()] == ["1/2. oldal", "2/2. oldal"] and "Minta" not in p.elemek().szoveg(), p.elolab())
        sor = Dokumentum(F / "SZ-TESZT-01_Iratkezelesi_szabalyzat.pdf", CFG).tablazat_sorok(["folyamat", "felelos"])[0]
        chk("pdf", "a config.json-ra épülő eszköz (doc.tablazat_sorok) PDF-en is ugyanúgy működik",
            (sor["folyamat"], sor["felelos"]) == ("Iratkezelés", "Titkárság (Kovács Anna)"), sor)

    # ---------- PPTX ----------
    x = Dokumentum(F / "kepzes.pptx", CFG)
    chk("pptx", "nyitódia címe = dokumentumcím; dia címe = címsor; oldal = dia",
        x.cim == "Adatvédelmi képzés" and x.oldal_nev == "dia" and x.szakasz("Hatály").hely == "„Hatály” fejezet"
        and x.cimsorok(szint=1).elso().hely == "2. dia, „Hatály” cím", x.cimsorok())
    chk("pptx", "felsorolásszint", x.szakasz("Hatály").listaelemek(szint=1).elso().szoveg == "Kivétel: külső alvállalkozók")
    t = x.oldal(2).tablazatok().elso().cella("Adatvédelmi tisztviselő", "Személy")
    chk("pptx", "cella(sor, oszlop): kereszttábla", t and t.ertek == "Dr. Balogh Réka", t)
    t = x.jegyzetek().cimkes_ertek("Előadói jegyzet")
    chk("pptx", "diajegyzet külön területen, dia sorszámmal", t and t.hely == "3. dia, jegyzet" and "naptári" in t.ertek, t)

    # ---------- kép (OCR) ----------
    if not (hasznalhato(CFG, "kep")):
        print("KIHAGYVA [kép]: a formátum ezen a gépen nem használható / ki van kapcsolva")
    else:
        k = Dokumentum(F / "feljegyzes.png", CFG)
        t = k.elemek().cimkes_ertek("Tárgy")
        chk("kép", "OCR: dokumentumcím a betűméretből, cimkes_ertek", norm(k.cim) == "feljegyzes"
            and t and norm(t.ertek) == "selejtezesi hatarido", (k.cim, t))
        chk("kép", "OCR: datum() a 'Kelt' sorból", k.elemek().cimkes_ertekek("Kelt") and
            datum_normal(k.elemek().cimkes_ertek("Kelt").ertek) == "2025.10.07.", k.elemek())
        chk("kép", "OCR: bizonyosság elemenként", all(e.bizonyossag and e.bizonyossag > 0.7 for e in k.elemek()),
            [e.bizonyossag for e in k.elemek()])

    # ---------- szkennelt PDF (OCR oldalanként) ----------
    if not (hasznalhato(CFG, "pdf") and hasznalhato(CFG, "kep")):
        print("KIHAGYVA [szkennelt]: a formátum ezen a gépen nem használható / ki van kapcsolva")
    else:
        s = Dokumentum(F / "SZ-TESZT-03_szkennelt.pdf", CFG)
        chk("szkennelt", "szöveg nélküli PDF-oldal -> OCR; fejléc, dátum, fejezet",
            s.azonosito == "SZ-TESZT-03" and s.datum == "2025.06.01."
            and "munkavallalora vonatkozik" in norm(s.szakasz("Hatály").szoveg()), (s.azonosito, s.datum, s.mind()))

    # ---------- navigáció ----------
    if not (hasznalhato(CFG, "pdf")):
        print("KIHAGYVA [navig]: a formátum ezen a gépen nem használható / ki van kapcsolva")
    else:
        h = p.cimsorok(szint=1).egyezik("Iktatás").elso()
        chk("navig", "egyezik(): a sorszám nélküli cím; kovetkezo(), utana(), elotte()",
            h and h.kovetkezo().szoveg.startswith("Az iratot") and h.utana().cimsorok().elso().cim == "Szerepkörök"
            and h.elotte().cimsorok(szint=1).utolso().cim == "Hatály", h)
        chk("navig", "tartalma(): a következő azonos szintű címig", [e.szoveg for e in h.tartalma()][-1]
            == "Elektronikus irat: 2 munkanap", h.tartalma())
        chk("navig", "tartalmaz / illeszkedik / szur / n / elso_n",
            p.elemek().tartalmaz("MUNKANAPON").elso().szoveg.startswith("Az iratot")
            and len(p.elemek().illeszkedik(r"\d+ munkanap")) == 3
            and p.elemek().szur(lambda e: (e.betumeret or 0) >= 14).n(2).cim == "Hatály"
            and len(p.elemek().elso_n(3)) == 3, "")

    # ---------- Visio (VSDX): folyamatábra ----------
    v = Dokumentum(F / "folyamatabra.vsdx", CFG)
    chk("vsdx", "a lap neve címsor (a háttérlap kimarad); doc.szakasz(lapnév) = a lap tartalma",
        [e.szoveg for e in v.cimsorok()] == ["Számlabefogadás"] and len(v.szakasz("Számlabefogadás").alakzatok()) == 5
        and not v.mind().tartalmaz("Háttér logó"), v.mind())
    chk("vsdx", "alakzatok(sablon): angol vagy magyar sablonnév szerint",
        [e.szoveg for e in v.elemek().alakzatok("Process")] == [e.szoveg for e in v.elemek().alakzatok("folyamat")]
        == ["Számla iktatása", "Utalás jóváhagyása", "Visszaküldés a szállítónak"], v.elemek().alakzatok())
    chk("vsdx", "folyamat_sorrend(): a kapcsolatok mentén, a kezdő alakzattól",
        [e.szoveg for e in v.elemek().alakzatok().folyamat_sorrend()]
        == ["Számla beérkezik", "Számla iktatása", "Egyezik a megrendeléssel?", "Utalás jóváhagyása",
            "Visszaküldés a szállítónak"], v.elemek().alakzatok().folyamat_sorrend())
    d = v.elemek().alakzatok("Decision").elso()
    chk("vsdx", "döntés: kovetkezok() és a kapcsolat felirata (igen / nem)",
        [(k.szoveg, k.cel.szoveg) for k in d.kimeno()] == [("igen", "Utalás jóváhagyása"),
                                                            ("nem", "Visszaküldés a szállítónak")]
        and [e.szoveg for e in d.elozok()] == ["Számla iktatása"], d.kimeno())
    chk("vsdx", "sáv (swimlane): melyik szerepkörnél van a lépés",
        [e.szoveg for e in v.elemek().alakzatok("Process").savban("Gazdasági igazgató")] == ["Utalás jóváhagyása"]
        and [t.ertek for t in v.elemek().cimkes_ertekek("Sáv")] == ["Pénzügyi csoport", "Gazdasági igazgató"],
        [(e.szoveg, e.sav) for e in v.elemek().alakzatok()])

    # ---------- HTML (pl. folyamatmodellező-export) ----------
    h = Dokumentum(F / "FL-HTML_Szamlabefogadas_export.html", CFG)
    chk("html", "<title> = dokumentumcím; Windows-1250 kódolás; menü és szkript kimarad",
        h.cim == "Számlabefogadás – folyamatleírás" and not h.mind().tartalmaz("Kezdőlap", "font-family"), h.mind())
    t = h.elemek().cimkes_ertek("Folyamatgazda")
    chk("html", "attribútumtábla (th | td): cimkes_ertek", t and t.ertek == "Pénzügyi csoportvezető (Tóth Gábor)", t)
    sz = h.szakasz("Lépések")
    chk("html", "számozott lista beágyazott listával: szintek",
        [e.szoveg for e in sz.listaelemek(szint=0)] == ["A számlát a pénzügyi csoport iktatja.", "Egyeztetés", "Utalás."]
        and [e.szoveg for e in sz.listaelemek(szint=1)] == ["a megrendeléssel", "az átvételi jegyzőkönyvvel"], sz)
    chk("html", "képtérkép-területek (az exportált ábra elemei) alakzatként",
        [e.szoveg for e in h.szakasz("Folyamatábra").alakzatok("kepterkep")] == ["Számla iktatása", "Utalás jóváhagyása"])
    chk("html", "<header> / <footer> külön terület; táblázat oszlop szerint",
        h.elofej().szoveg() == "Folyamatmodell-export" and h.elolab().datum().ertek == "2025.04.02."
        and [x.ertek for x in h.szakasz("Szereplők").tablazatok().elso().oszlop("Szerep")] == ["Végrehajtó"], h.mind())

    # ---------- XLSX (pl. BIC mátrix-export) ----------
    x = Dokumentum(F / "BIC_matrix_export.xlsx", CFG)
    chk("xlsx", "munkalap = címsor (a rejtett munkalap kimarad); doc.szakasz(munkalapnév)",
        [e.szoveg for e in x.cimsorok()] == ["Mátrix", "Objektumok"] and not x.mind().tartalmaz("belső segédadat")
        and x.oldalszam == 2, x.mind())
    m = x.szakasz("Mátrix").tablazatok().utolso().matrix(fejlec_sorok=2, cimke_oszlopok=2)
    chk("xlsx", "matrix(): kitöltött cellák = kapcsolatok; egyesített fejléc (objektumtípus) oszloponként",
        [(c.sor[1], c.oszlop[0], c.oszlop[1], c.ertek) for c in m]
        == [("Számla iktatása", "Szervezeti egység", "Pénzügyi csoport", "végrehajtja"),
            ("Számla iktatása", "Dokumentum", "Számla", "létrehozza"),
            ("Utalás jóváhagyása", "Szervezeti egység", "Gazdasági igazgató", "jóváhagyja"),
            ("Utalás jóváhagyása", "Dokumentum", "Számla", "felhasználja")]
        and all(c.sor[0] == "Tevékenység" for c in m), m)
    chk("xlsx", "hely: munkalap + cellacím", m[2].hely == "„Mátrix” munkalap, D8 cella", m[2].hely)
    t = x.elemek().cimkes_ertek("Exportálva")
    chk("xlsx", "dátumformátumú cella -> ÉÉÉÉ.HH.NN.; címke melletti cella cimkes_ertek-kel, cellacímmel",
        t and t.ertek == "2025.04.01." and t.hely == "„Mátrix” munkalap, B3 cella", t)
    chk("xlsx", "egyszerű lista-munkalap: oszlop szerint",
        [v.ertek for v in x.szakasz("Objektumok").tablazatok().elso().oszlop("Objektumtípus")]
        == ["Szervezeti egység", "Dokumentum"])

    b = Dokumentum(F / "BIC_Process_Matrix_minta.xlsx", CFG)
    chk("xlsx", "kimutatás (pivot) munkalap: figyelmeztetés a forrás-munkalap nevével",
        len(b.figyelmeztetesek) == 6 and all("„Data” munkalap" in f for f in b.figyelmeztetesek)
        and any(f.startswith("„Matrix” munkalap") for f in b.figyelmeztetesek), b.figyelmeztetesek)
    sorok = b.szakasz("Data").tablazatok().elso().sorok_szotar(
        {"tevekenyseg": ["Activity", "Tevékenység"], "tipus": ["Object type", "Objektumtípus"], "objektum": ["Object", "Objektum"]})
    chk("xlsx", "BIC 'Data' munkalap: soronként tevékenység + kapcsolt objektum (angol vagy magyar oszlopnév)",
        [(r["tevekenyseg"], r["tipus"], r["objektum"]) for r in sorok]
        == [("Számla iktatása", "Role", "Pénzügyi csoport"), ("Számla iktatása", "Application", "SAP FI"),
            ("Utalás jóváhagyása", "Role", "Gazdasági igazgató")] and sorok[1]["_hely"] == "„Data” munkalap, 3. sor", sorok)

    # ---------- formátumok ki/bekapcsolása ----------
    import copy
    import eszkoztar.formatumok as fm
    ki = copy.deepcopy(CFG)
    ki["formatumok"].update({"pdf": False, "kep": False})
    chk("kapcsoló", "kikapcsolt formátum: a szinkron nem látja a fájljait",
        {f.suffix for f in forras_fajlok(F, ki)} == {".docx", ".pptx", ".vsdx", ".html", ".xlsx"}, forras_fajlok(F, ki))
    chk("kapcsoló", "kikapcsolt formátum közvetlen megnyitása: érthető hiba",
        "ki van kapcsolva" in (_hiba(F / "SZ-TESZT-01_Iratkezelesi_szabalyzat.pdf", ki) or ""))
    ocr_nelkul = copy.deepcopy(CFG)
    ocr_nelkul["formatumok"]["kep"] = False
    if hasznalhato(CFG, "pdf"):
        s = Dokumentum(F / "SZ-TESZT-03_szkennelt.pdf", ocr_nelkul)
        p2 = Dokumentum(F / "SZ-TESZT-01_Iratkezelesi_szabalyzat.pdf", ocr_nelkul)
        chk("kapcsoló", "OCR kikapcsolva: a szöveges PDF olvasható, a szkennelt oldal kimarad figyelmeztetéssel",
            p2.azonosito == "SZ-TESZT-01" and not s.elemek() and "kimaradt" in " ".join(s.figyelmeztetesek),
            s.figyelmeztetesek)
    eredeti = fm.importlib.util.find_spec
    fm.importlib.util.find_spec = lambda nev, *a: None if nev == "pdfplumber" else eredeti(nev, *a)
    try:
        uz = _hiba(F / "SZ-TESZT-01_Iratkezelesi_szabalyzat.pdf")
        chk("kapcsoló", "bekapcsolt, de hiányzó csomag: érthető hiba, mit kell telepíteni; a többi formátum működik",
            uz and "pip install pdfplumber" in uz and Dokumentum(F / "kepzes.pptx", CFG).cim == "Adatvédelmi képzés"
            and not fm.hasznalhato(CFG, "pdf"), uz)
    finally:
        fm.importlib.util.find_spec = eredeti
    rossz = copy.deepcopy(CFG)
    rossz["ocr"]["program"] = "C:/nincs/ilyen/tesseract.exe"
    if not fm.shutil.which("tesseract"):
        chk("kapcsoló", "nincs Tesseract a gépen: a 'kep' formátum nem használható, és megmondja, mi hiányzik",
            not fm.hasznalhato(rossz, "kep") and any("tesseract" in x for x in fm.hianyzik(rossz, "kep")),
            fm.hianyzik(rossz, "kep"))

    _forgatott_pdf()
    _pdf_abra()
    _beagyazott_visio()

    print(f"\n{total - fails}/{total} sikeres")
    sys.exit(1 if fails else 0)


def _forgatott_pdf():
    """PDF: elforgatott szöveg (pl. a RACI 90°-os oszlopfejlécei) a betűk saját irányában olvasva."""
    if not hasznalhato(CFG, "pdf"):
        print("KIHAGYVA [pdf forgatott]: a formátum ezen a gépen nem használható / ki van kapcsolva")
        return
    import math
    import tempfile
    from eszkoztar.olvaso_pdf import forgatott_sorok
    from kinyerok import _raci
    import make_formatumok as mf

    def betuk(szoveg, szog, x, y, meret=10, sortav=12):
        """Mesterséges betűk: a sorok egymás alatt (a szöveg saját keretében), szog fokban elforgatva."""
        c, s = math.cos(math.radians(szog)), math.sin(math.radians(szog))
        out = []
        for k, sor in enumerate(szoveg.split("\n")):
            for i, ch in enumerate(sor):
                u, v = i * 6, -k * sortav  # a szöveg keretében: u a sor mentén, v felfelé
                ex, ey = x + u * c - v * s, y + u * s + v * c
                xs, ys = [ex, ex + 6 * c, ex - meret * s, ex + 6 * c - meret * s], [ey, ey + 6 * s, ey + meret * c, ey + 6 * s + meret * c]
                out.append({"text": ch, "matrix": (c, s, -s, c, ex, ey), "size": meret, "upright": abs(s) < 1e-6 and c > 0,
                            "x0": min(xs), "x1": max(xs), "top": 842 - max(ys), "bottom": 842 - min(ys)})
        return out
    eset = {szog: [x for x, _ in forgatott_sorok(betuk("Compliance csapat\nIT üzemeltetés", szog, 300, 400))]
            for szog in (0, 90, 270, 180, 45)}
    chk("pdf", "elforgatott szöveg BÁRMILYEN szögben (0°, 90°, 270°, 180°, 45°), több sorban is: a betűk a saját "
        "irányukban, a sorok olvasási sorrendben",
        all(v == ["Compliance csapat", "IT üzemeltetés"] for v in eset.values()), eset)
    with tempfile.TemporaryDirectory() as tmp:
        for nev, racs, szogek, tordelt in (("rácsos, 90° és 270°", True, (90, 90, 270, 90), False),
                                           ("rácsvonal nélkül, 90° és 270°, két sorba tördelve", False, (90, 270, 90, 90), True),
                                           ("rácsos, mind 270°, két sorba tördelve", True, (270,) * 4, True)):
            p = Path(tmp) / "raci.pdf"
            mf.pdf_raci_forgatott(p, racs=racs, szogek=szogek, tordelt=tordelt)
            r = _raci.raci(Dokumentum(p, CFG))
            chk("pdf", f"RACI elforgatott oszlopfejlécekkel ({nev}): a szerepkörök olvashatók, a betűk a helyükön",
                r and r[1]["szerepkorok"] == ["Jogi osztály", "Ügyfélszolgálat", "Compliance csapat", "IT üzemeltetés"]
                and r[1]["lepesek"][1] == {"lepes": "Kérelem kivizsgálása", "kiosztas": {
                    "Jogi osztály": "R", "Compliance csapat": "A", "IT üzemeltetés": "C"}}, r)
        p = Path(tmp) / "raci.pdf"
        mf.pdf_raci_forgatott(p, racs=False)
        sz = [e.szoveg for e in Dokumentum(p, CFG).elemek() if e.tipus == "bekezdes"]
        chk("pdf", "a táblázaton kívüli elforgatott szöveg is olvasható (nem „ylátzso igoJ”)",
            "Jogi osztály" in sz and not any("igoJ" in x for x in sz), sz)


def _pdf_abra():
    """PDF-be rajzolt (vektoros) folyamatábra: dobozok, sávok, nyilak a rajzelemekből; más PDF-en nincs ábra."""
    if not hasznalhato(CFG, "pdf"):
        print("KIHAGYVA [pdf ábra]: a formátum ezen a gépen nem használható / ki van kapcsolva")
        return
    import tempfile
    import make_formatumok as mf
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "Folyamatábra.pdf"
        mf.pdf_folyamatabra(p)
        d = Dokumentum(p, CFG)
        al = {e.szoveg: e for e in d.mind().alakzatok()}
        kap = {(k.forras.szoveg, k.cel.szoveg): k.szoveg for k in d.mind().kapcsolatok()}
    chk("pdf ábra", "alakzatok a dobozokból, a szövegük (több soros is egyben), a fajtájuk az alakjukból (téglalap: "
        "Process, rombusz: Decision, lekerekített: Start/End), a sávjuk a 90°-os sávfeliratból",
        {k: (v.alakzat_tipus, v.sav) for k, v in al.items()} == {
            "Számla beérkezik": ("Start/End", "Pénzügyi csoport"), "Számla iktatása": ("Process", "Pénzügyi csoport"),
            "Egyezik a megrendeléssel?": ("Decision", "Pénzügyi csoport"),
            "Visszaküldés a szállítónak": ("Process", "Pénzügyi csoport"),
            "Utalás jóváhagyása": ("Process", "Gazdasági igazgató"), "Lezárva": ("Start/End", "Gazdasági igazgató")}
        and all(e.terulet == "abra" for e in al.values()), {k: (v.alakzat_tipus, v.sav) for k, v in al.items()})
    chk("pdf ábra", "nyilak: az irány a nyílhegyből (a megtört, visszafelé futó nyíl is: hurok), a felirat a vonal "
        "melletti szöveg egészben („igen”, „nem”)",
        kap == {("Számla beérkezik", "Számla iktatása"): "", ("Számla iktatása", "Egyezik a megrendeléssel?"): "",
                ("Egyezik a megrendeléssel?", "Visszaküldés a szállítónak"): "nem",
                ("Egyezik a megrendeléssel?", "Utalás jóváhagyása"): "igen",
                ("Visszaküldés a szállítónak", "Számla iktatása"): "", ("Utalás jóváhagyása", "Lezárva"): ""}, kap)
    tobbi = {}
    with tempfile.TemporaryDirectory() as tmp:
        mf.pdf_szabalyzat(Path(tmp) / "szabalyzat.pdf")
        mf.pdf_one_pager(Path(tmp) / "one_pager.pdf")
        for nev in ("szabalyzat.pdf", "one_pager.pdf"):
            tobbi[nev] = len(Dokumentum(Path(tmp) / nev, CFG).mind().alakzatok())
        for nev, racs in (("raci_racs.pdf", True), ("raci.pdf", False)):
            mf.pdf_raci_forgatott(Path(tmp) / nev, racs=racs)
            tobbi[nev] = len(Dokumentum(Path(tmp) / nev, CFG).mind().alakzatok())
    chk("pdf ábra", "más PDF-ben (szabályzat vonalas táblázattal, one pager, RACI rácsvonallal és anélkül) nincs ábra",
        set(tobbi.values()) == {0}, tobbi)


def _beagyazott_visio():
    """Wordbe / PowerPointba beillesztett Visio-objektum: a fájlon belüli .vsdx ábraként olvasható; a képek listája."""
    import tempfile
    import zipfile
    import make_formatumok as mf
    import make_samples as ms
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        mf.vsdx_folyamat(t / "a.vsdx")
        ms.write_bic_docx(t / "bic.docx", "3.1.3.1 Számlabefogadás", "X", [("Pénzügyi csoport", "")], [("Iktatás", "Pénzügyi csoport")])
        mf.pptx_kepzes(t / "dia.pptx")
        for f, mappa in (("bic.docx", "word"), ("dia.pptx", "ppt")):
            with zipfile.ZipFile(t / f, "a") as z:
                z.write(t / "a.vsdx", f"{mappa}/embeddings/Microsoft_Visio_Drawing1.vsdx")
                z.writestr(f"{mappa}/media/image1.png", b"x")
        eredmeny = {}
        for f in ("bic.docx", "dia.pptx"):
            d = Dokumentum(t / f, CFG)
            al = d.mind().alakzatok()
            kap = [(k.forras.szoveg, k.cel.szoveg) for k in d.mind().kapcsolatok() if k.forras and k.cel]
            eredmeny[f] = (len(al), len(kap), {e.terulet for e in al}, sorted(b["tipus"] for b in d.beagyazasok),
                           [e.szoveg for e in al.savban("Gazdasági igazgató")])
    chk("beágyazás", "Wordbe és PowerPointba beillesztett Visio-rajz: az alakzatai, a nyilai és a sávjai az 'abra' "
        "területen, mint egy önálló Visio-fájlé; a képek és beágyazások listája (doc.beagyazasok)",
        all(v == (5, 4, {"abra"}, ["PNG kép", "beágyazott Visio-rajz"], ["Utalás jóváhagyása"]) for v in eredmeny.values()),
        eredmeny)


def _hiba(path, cfg=None):
    try:
        Dokumentum(path, cfg or CFG)
    except ValueError as e:
        return str(e)
    return None


if __name__ == "__main__":
    main()
