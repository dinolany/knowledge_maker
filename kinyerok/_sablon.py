r"""SABLON új tudáselem-típushoz.

A kinyerő fájl felépítése (minden kinyerő ugyanígy, felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, birtokos, leírás, tárgy (kinyerok/_targyak.py), forma
  2. FORRÁSOK         FORRASOK      prioritási sorrendben, szorzóval: {"forras": név, "szorzo": 0.7}
                                    a név a tudaselemek.json "forrasok" részéből (melyik dokumentumtípuson fut)
                                    Folyamatonként: egy jelölt -> tudáselem; több -> tudáselem az előrébb álló
                                    forrásból + hibalista; nincs -> nincs tudáselem, csak hibalista
  3. KINYERÉS         a forrásmetódusok, a FORRASOK neveivel és sorrendjében; ertelmez(); ellenoriz() (riport)
  4. ÖSSZEHASONLÍTÁS  azonos(): mikor egyezik két forrás értéke (ha nem -> „elter”) · ellenőrző szabályok
  5. HIBALISTA        HIBAK (hianyzik / elter / tobb_jelolt / nem_parositott, és ha kell: potolt),
                                    ELLENORZESEK (más tudáselemmel)

Lépések új típushoz:
  1. másold le ezt a fájlt <tipus_kod>.py néven, és töltsd ki az 1-5. részt
  2. vedd fel a típuskódot a tudaselemek.json "tipusok" listájába
  3. py extract.py --szerkezet <minta fájl>               mit lát a program: elemek oldallal, szinttel, hellyel,
                                                          és melyik eszközzel érhetők el
  4. py extract.py --proba <fájl|mappa> --tipus <tipus_kod>
                                                          próbafuttatás adatbázis nélkül: jelöltek, folyamatnév, hibák
  5. py extract.py <mappa>                                éles szinkron (az átírt kinyerő miatt mindent újraolvas)

Jelolt(targy={...}, ertek_szoveg="...", hely="...")
  targy: dict a DEFINICIO["targy"]["mezok"] mezőivel; folyamatnál {"folyamat": "a dokumentum szerinti név"}.
         Ha a dokumentum nem nevezi meg a folyamatot, maradhat üres ({}): akkor a dokumentum mappája dönt
         (a folyamat mappájában lévő, egy folyamatról szóló dokumentum ahhoz a folyamathoz tartozik).
  hely:  a Talalat.hely / Elem.hely / Kijeloles.hely, így a hibalistán látszik, honnan jön az érték.

ELEMI ESZKÖZÖK (eszkoztar/, minden formátumra ugyanúgy: DOCX, PDF, szkennelt PDF, PPTX, Visio, HTML, kép):

  Honnan indulsz (mind Kijeloles):
    doc.elemek()                     a törzs összes eleme sorrendben
    doc.oldal(1) / doc.oldal(1, 2)   oldal(ak), PPTX-nél dia(k)
    doc.szakasz("Hatály", "Hatálya") az első így című fejezet tartalma (sorszám, kis/nagybetű, ékezet nem számít)
    doc.cimsorok(szint=1)            címsorok (0 = dokumentumcím)
    doc.elofej() / doc.elolab() / doc.jegyzetek()

  Szűrés (láncolható, új Kijeloles):
    .cimsorok(szint=, legfeljebb=)  .bekezdesek()  .tablazatok()  .listaelemek(szint=)  .felkoverek()
    .tartalmaz("szöveg", ...)       benne van (kisbetű/ékezet nem számít)
    .egyezik("Hatály", ...)         pontosan ez (címnél sorszám nélkül)
    .illeszkedik(r"regex")          .stilus("Saját stílus")  .oldalon(1)  .teruleten("elolab")
    .szur(lambda e: e.betumeret and e.betumeret >= 14)
    .elso_n(5)

  Egy elem:  .elso()  .utolso()  .n(2)      (Elem vagy None)
  Elemtől:   e.kovetkezo()  e.utana()  e.elotte()  e.tartalma() (címsornál a fejezete)  e.fejezet  e.hely
             e.tipus  e.szoveg  e.szint  e.oldal  e.lista  e.betumeret  e.felkover  e.bizonyossag (OCR)

  Kinyerés (Talalat: .ertek, .hely, .elem):
    .cimkes_ertek("Hatályba lépés", ...)  'Címke: érték' bekezdésben, címke + érték két sorban, vagy táblázatban
                                          (az érték a címke melletti / alatti cellában); .cimkes_ertekek(...) = mind
    .minta(r"(\d+) munkanap")             regex minden találata (az első csoport, vagy csoport=...)
    .datum() / .datumok()                 dátum(ok) egységes 'ÉÉÉÉ.HH.NN.' alakban
    .szoveg()  .sorok()                   a kijelölés szövege egyben / soronként (táblázat soronként)
  Táblázat (Elem):
    t.fejlec  t.sorok  t.oszlop("Felelős", "Végrehajtó")  t.cella("Sor címkéje", "Oszlop")
    t.sorok_szotar({"folyamat": ["Folyamat"], "felelos": ["Felelős", "Végrehajtó"]})
    t.matrix(fejlec_sorok=2, cimke_oszlopok=2)   kereszttábla (pl. BIC-mátrix): minden kitöltött belső cella egy
                                          MatrixCella: .sor (sorcímkék), .oszlop (fejlécszintek), .ertek, .hely
                                          Excelnél a hely cellacím: '„Mátrix” munkalap, D8 cella'

  Ábra (Visio; HTML-nél a képtérkép területei):
    .alakzatok("Process", "folyamat")    alakzatok a sablon neve szerint (angol vagy magyar)
    .kapcsolatok()  .savban("Pénzügyi csoport")  .folyamat_sorrend()
    e.kovetkezok()  e.elozok()  e.kimeno()  e.bejovo()   (kapcsolatnál: k.forras, k.cel, k.szoveg = felirat)
    e.alakzat_tipus  e.sav  e.azonosito

  A config.json-ra épülő kényelmi eszközök:
    doc.fejlec("azonosito")              a fejléc 'Címke: érték' sora a metadata_labels címkéi szerint
    doc.tablazat_sorok(["folyamat", "felelos"])   táblázatsorok a matrix_columns oszlopnevei szerint
  A dokumentum adatai: doc.tipus  doc.formatum  doc.cim  doc.azonosito  doc.datum  doc.fajl  doc.oldal_ismert

Példa: "a szabályzat hatálya az első oldalon van, 'Hatály: ...' formában, vagy a Hatály fejezet első bekezdése":
    t = doc.oldal(1).cimkes_ertek("Hatály", "Hatálya") or doc.szakasz("Hatály").bekezdesek().elso()
"""
from extract import Jelolt, Kinyero
from kinyerok._targyak import FOLYAMAT

# 1. MI EZ
DEFINICIO = {
    "megnevezes": "Sablon",
    "birtokos": "célja",  # a hibaszövegben: „a(z) X folyamat célja”
    "leiras": "Példa: a folyamat célja.",
    "targy": FOLYAMAT,
    "forma": "szöveg",
}

# 2. FORRÁSOK — prioritási sorrendben, szorzóval
FORRASOK = [
    {"forras": "folyamatleiras", "szorzo": 1.0},  # ELSŐDLEGES
]


class Sablon(Kinyero):
    tipus = "sablon"  # = a fájl neve és a tudaselemek.json "tipusok" listájának eleme

    # 3. KINYERÉS
    def folyamatleiras(self, doc):
        """Példa: a folyamat célja. Először az első oldal 'Cél: ...' sora; ha nincs, a „Cél” fejezet első
        bekezdése. A folyamat: a fejléc 'Folyamat:' sora, ha nincs, a dokumentum mappája."""
        nev = doc.fejlec("folyamat")
        targy = {"folyamat": nev} if nev else {}
        t = doc.oldal(1).cimkes_ertek("Cél", "A folyamat célja")
        if t:
            return [Jelolt(targy=targy, ertek_szoveg=t.ertek, hely=t.hely)]
        e = doc.szakasz("Cél").bekezdesek().elso()
        return [Jelolt(targy=targy, ertek_szoveg=e.szoveg, hely=e.hely)] if e else []

    # opcionális:
    # def ertelmez(self, szoveg):          a szövegből strukturált érték (alap: a szöveg maga)
    # def ellenoriz(self, doc, forras, jeloltek):  figyelmeztetések a futási riportba (alap: nincs)

    # 4. ÖSSZEHASONLÍTÁS
    # def azonos(self, a, b):              két értelmezett érték ugyanaz-e (alap: a == b); ha nem -> „elter”
    #
    # ellenőrzés más tudáselemmel (ELLENORZESEK[...]["szabaly"] = a metódus neve):
    # def valami_ellenorzes(self, vizsgalt, masik, kornyezet):
    #     vizsgalt: a tudáselem vagy egy jelölt (ertek, ertek_szoveg, fajl, hely, ...)
    #     masik: az "osszevetve" típusú tudáselem ugyanarra a tárgyra
    #     kornyezet["tudaselemek"]: az összes tudáselem
    #     return [{"kulcs": "...", "helyorzo": "..."}]   # egy elem = egy sor a hibalistán


# 5. HIBALISTA — csak az itt felsorolt eset kerül a listára. Helyőrzők: {targy}, {folyamat}, {tipus_birtokos},
#    {fajl}; hianyzik: {forrasok} · elter: {forras}, {forras_fajl}, {ertek}, {elteresek}
#    · tobb_jelolt: {darab}, {forras}, {forras_fajl}, {ertek}, {tovabbi}
#    · potolt (ha kell): {forras}, {datum_megnevezes}, {datum}, {ertek}
HIBAK = {
    "hianyzik": {"leiras": "Nincs megadva.", "szoveg": "A(z) {targy} {tipus_birtokos}: egyik forrás sem adja meg."},
    "elter": {"leiras": "Több, eltérő jelölt.", "szoveg": "A(z) {targy} {tipus_birtokos} eltér: {elteresek}."},
    "tobb_jelolt": {"leiras": "Több, egyező jelölt.", "szoveg": "A(z) {targy} {tipus_birtokos}: {darab} forrás."},
    "nem_parositott": {"leiras": "Nem köthető folyamathoz.", "szoveg": "{fajl}: „{folyamat}” nincs a folyamatlistában."},
}
ELLENORZESEK = {}
