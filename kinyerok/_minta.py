r"""MINTA új tudáselem-típushoz: ezt másold le.

A kinyerő fájl felépítése (minden kinyerő ugyanígy, felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, birtokos, leírás, tárgy (kinyerok/_targyak.py), forma
  2. FORRÁSOK         FORRASOK      prioritási sorrendben, szorzóval: {"forras": név, "szorzo": 0.7}
                                    a név a tudaselemek.json "forrasok" részéből (melyik dokumentumtípuson fut)
  3. KINYERÉS         a forrásmetódusok, a FORRASOK neveivel és sorrendjében; ertelmez(); ellenoriz() (riport)
  4. ÖSSZEHASONLÍTÁS  elteresek(): MI nem egyezik két érték között, nagy() / kicsi() súlyossággal
                      (vagy OSSZEHASONLITAS = False) · ellenőrző szabályok más tudáselemmel (self.talalat(...))
  5. HIBALISTA        HIBAK: nem kötelező, csak az alapszövegtől eltérő szövegek; ELLENORZESEK

A hibakezelés menete (mikor melyik eset, milyen súlyossággal) a kinyerok/_sablon.py-ban van, minden kinyerőnél
ugyanaz; itt csak az elteresek() és a szövegek típusfüggők.

Lépések új típushoz:
  1. másold le ezt a fájlt <tipus_kod>.py néven, és töltsd ki az 1-5. részt
  2. vedd fel a típuskódot a tudaselemek.json "tipusok" listájába
  3. py extract.py --szerkezet <minta fájl>               mit lát a program: elemek oldallal, szinttel, hellyel,
                                                          és melyik eszközzel érhetők el
  4. py extract.py --proba <fájl|mappa> --tipus <tipus_kod>
                                                          próbafuttatás adatbázis nélkül: jelöltek, folyamatnév, hibák
  5. py extract.py <mappa>                                éles szinkron (az átírt kinyerő miatt mindent újraolvas)

Jelolt(targy={...}, ertek_szoveg="...", hely="...", ertek=None)
  targy: dict a DEFINICIO["targy"]["mezok"] mezőivel; folyamatnál {"folyamat": "a dokumentum szerinti név"}.
         Ha a dokumentum nem nevezi meg a folyamatot, maradhat üres ({}): akkor a dokumentum mappája dönt
         (a folyamat mappájában lévő, egy folyamatról szóló dokumentum ahhoz a folyamathoz tartozik).
  hely:  a Talalat.hely / Elem.hely / Kijeloles.hely, így a hibalistán látszik, honnan jön az érték.
  ertek: KÉSZ ADAT, ha a forrás eleve struktúra (pl. RACI-mátrix, kinyerok/_raci.py): ekkor nincs ertelmez(), az
         ertek_szoveg csak a megjelenítés. Szöveges forrásnál None (az ertelmez() csinál adatot a szövegből).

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
  A dokumentum adatai: doc.tipusok  doc.formatum  doc.cim  doc.azonosito  doc.datum  doc.fajl  doc.oldal_ismert

Példa: "a szabályzat hatálya az első oldalon van, 'Hatály: ...' formában, vagy a Hatály fejezet első bekezdése":
    t = doc.oldal(1).cimkes_ertek("Hatály", "Hatálya") or doc.szakasz("Hatály").bekezdesek().elso()
"""
from common import norm
from kinyerok._sablon import Jelolt, Kinyero, kicsi, nagy
from kinyerok._targyak import FOLYAMAT

# 1. MI EZ
DEFINICIO = {
    "megnevezes": "Minta",
    "birtokos": "célja",  # a hibaszövegben: „a(z) X folyamat célja”
    "leiras": "Példa: a folyamat célja.",
    "targy": FOLYAMAT,
    "forma": "szöveg",
}

# 2. FORRÁSOK — prioritási sorrendben, szorzóval
FORRASOK = [
    {"forras": "folyamatleiras", "szorzo": 1.0},  # ELSŐDLEGES
]


class Minta(Kinyero):
    tipus = "minta"  # = a fájl neve és a tudaselemek.json "tipusok" listájának eleme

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

    # 4. ÖSSZEHASONLÍTÁS — MI nem egyezik; a menet (melyik eset, súlyosság) a _sablon.py-ban van
    def elteresek(self, a, b):
        """Példa: kis/nagybetű és írásjel nem eltérés; ha az egyik a másik bővebb változata -> kicsi; különben nagy."""
        na, nb = norm(a), norm(b)
        if na == nb:
            return []
        if na in nb or nb in na:
            return [kicsi("az egyik forrás bővebben fogalmaz")]
        return [nagy("más a cél")]

    # ha a típusnál nincs értelme összevetni a jelölteket (több jelöltnél csak tobb_jelolt, info):
    # OSSZEHASONLITAS = False
    #
    # ellenőrzés más tudáselemmel (ELLENORZESEK[...]["szabaly"] = a metódus neve):
    # def valami_ellenorzes(self, vizsgalt, masik, kornyezet):
    #     vizsgalt: a tudáselem vagy egy jelölt (ertek, ertek_szoveg, fajl, hely, ...)
    #     masik: az "osszevetve" típusú tudáselem ugyanarra a tárgyra
    #     kornyezet["tudaselemek"]: az összes tudáselem
    #     return [self.talalat("kulcs", "kicsi", problema="...")]   # egy elem = egy sor a hibalistán


# 5. HIBALISTA — nem kötelező: a hibaesetek, a súlyosságuk és az alapszövegük a _sablon.py ALAP_HIBAK része.
#    Itt csak az írható felül, ami ennél a típusnál más: {"eset": {"leiras": ..., "szoveg": ...}};
#    kikapcsolás: {"kis_elteres": None}; választható eset: {"potolt": {}}.
HIBAK = {
    "elter": {"leiras": "Több jelölt, és más-más célt adnak meg."},
}
ELLENORZESEK = {}
