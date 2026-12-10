r"""SABLON új tudáselem-típushoz.

A kinyerő fájl felépítése (minden kinyerő ugyanígy, felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, birtokos, leírás, tárgy (kinyerok/_targyak.py), forma
  2. FORRÁSOK         FORRASOK      prioritási sorrendben; az érték az ELSŐ forrásé, amelyik megadja
                                    {"forras": név, "szorzo": 0.7, "targyat_letrehoz": True, "csak_targy": True}
                                    a név a tudaselemek.json "forrasok" részéből (melyik dokumentumtípuson fut)
  3. KINYERÉS         a forrásmetódusok, a FORRASOK neveivel és sorrendjében; ertelmez(); ellenoriz() (riport)
  4. ÖSSZEHASONLÍTÁS  azonos(): mikor egyezik két forrás értéke (ha nem -> „elter”) · ellenőrző szabályok
  5. HIBALISTA        HIBAK (hianyzik / potolt / elter / nem_parositott), ELLENORZESEK (más tudáselemmel)

Lépések új típushoz:
  1. másold le ezt a fájlt <tipus_kod>.py néven, és töltsd ki az 1-5. részt
  2. vedd fel a típuskódot a tudaselemek.json "tipusok" listájába
  3. py extract.py --szerkezet <minta fájl>               mit lát a program: elemek oldallal, szinttel, hellyel,
                                                          és melyik eszközzel érhetők el
  4. py extract.py --proba <fájl|mappa> --tipus <tipus_kod>
                                                          próbafuttatás adatbázis nélkül: jelöltek, kulcsok, hibák
  5. py extract.py <mappa>                                éles szinkron (az átírt kinyerő miatt mindent újraolvas)

Jelolt(targy={...}, ertek_szoveg="...", hely="...")
  targy: dict a DEFINICIO["targy"]["mezok"] mezőivel. A tárgyat létrehozó forrás a kulcs minden mezőjét
         adja meg; a többi forrás legalább a "parositas" mezőket.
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

# 1. MI EZ
DEFINICIO = {
    "megnevezes": "Sablon",
    "birtokos": "hatálya",  # a hibaszövegben: „a(z) X szabályzat hatálya”
    "leiras": "Példa: a szabályzat hatálya.",
    "targy": {"leiras": "A szabályzat.", "mezok": {"szabalyzat": {"egyeztetes": "pontos"}},
              "kulcs": ["szabalyzat"], "parositas": ["szabalyzat"], "megnevezes": "{szabalyzat}"},
    "forma": "szöveg",
}

# 2. FORRÁSOK — prioritási sorrendben, szorzóval
FORRASOK = [
    {"forras": "szabalyzat_szoveg", "szorzo": 1.0, "targyat_letrehoz": True},  # ELSŐDLEGES
]


class Sablon(Kinyero):
    tipus = "sablon"  # = a fájl neve és a tudaselemek.json "tipusok" listájának eleme

    # 3. KINYERÉS
    def szabalyzat_szoveg(self, doc):
        """Példa: a szabályzat hatálya. Először az első oldal 'Hatály: ...' sora; ha nincs, a „Hatály” fejezet
        első bekezdése. A tárgy maga a szabályzat."""
        targy = {"szabalyzat": doc.azonosito or doc.fajl}
        t = doc.oldal(1).cimkes_ertek("Hatály", "Hatálya", "Személyi hatály")
        if t:
            return [Jelolt(targy=targy, ertek_szoveg=t.ertek, hely=t.hely)]
        e = doc.szakasz("Hatály").bekezdesek().elso()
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


# 5. HIBALISTA — csak az itt felsorolt eset kerül a listára. Helyőrzők: a tárgy mezői, {targy}, {tipus_birtokos},
#    {fajl}; hianyzik: {forrasok} · potolt: {forras}, {datum_megnevezes}, {datum}, {ertek}
#    · elter: {forras}, {forras_fajl}, {ertek}, {elteresek}
HIBAK = {
    "hianyzik": {"leiras": "Nincs megadva.", "szoveg": "A(z) {szabalyzat} {tipus_birtokos} nincs megadva."},
}
ELLENORZESEK = {}
