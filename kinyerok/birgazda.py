"""BIR GAZDA — a szabályzat (SZ) gazdája, KONTAKTKÁRTYAKÉNT.

A dokumentum elején lévő táblázat „BIR gazda” sora. Az eredmény ugyanolyan kontakt, mint a folyamatkontakt, a szerepköre
mindig „BIR gazda”. A gazdának nincs e-mail-címe: a PONTOSAN egyező név ugyanaz a kontakt, egy kártya, akár több szabályzat
gazdája, akár (egyetlen ilyen nevű, e-mail-címes) folyamatkontakt is.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy (szabályzat), forma, kinek a kártyájába kerül
  2. FORRÁSOK         FORRASOK      csak az SZ (a UT és az IE elején nincs BIR gazda)
  3. KINYERÉS         gazda()
  4. ÖSSZEHASONLÍTÁS  EGY_DOKUMENTUM: ha több változat van a mappában, a legfrissebb számít; a többi eltérése a hibalistára
  5. HIBALISTA        HIBAK: csak az eltérő szövegek
  6. KÁRTYA           a folyamatkontakté (kinyerok/folyamatkontakt.py kartyak())
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
import re

from common import norm
from kinyerok import _horgonyok as hg
from kinyerok._sablon import Jelolt
from kinyerok._szemelyek import _looks_like_name
from kinyerok._targyak import SZABALYZAT
from kinyerok.folyamatkontakt import KARTYA_HIBAK, Folyamatkontakt, _cimke  # noqa: F401  (KARTYA_HIBAK: a betöltő olvassa)

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "BIR gazda",
    "birtokos": "BIR gazdája",  # a hibaszövegben: „a(z) X szabályzat BIR gazdája”
    "leiras": "A szabályzat (SZ) gazdája a dokumentum elején lévő táblázatból, kontaktkártyaként.",
    "targy": SZABALYZAT,
    "kartya": "folyamatkontakt",  # ugyanabba a kontaktkártyába kerül, mint a folyamatok kontaktjai
    "forma": "{fajta, megnevezes, nev, szerepkor: „BIR gazda”, pozicio, email, telefon, link, dokumentumok, elofordulasok} "
             "(egy gazda = egy tudáselem); fajta: személy (van személynév) | csoport (csak pozíció vagy szervezeti egység)",
}

# ==================================================================================================
# 2. FORRÁSOK — BIR gazda csak az SZ elején van
# ==================================================================================================
FORRASOK = [
    {"forras": "sz", "szorzo": 1.0},
]

# --- a kinyeréshez használt nevek ---
SZEREPKOR = "BIR gazda"
GAZDA_CIMKEK = ["bir gazda", "bir gazdája", "bir gazdák", "bir gazdái"]  # a cella eleje; utána állhat más is: „BIR gazda (név)”
CIMKE_MAX = 60  # ennél hosszabb cella nem címke, hanem mondat
# ha a sorban a gazda után ilyen kezdetű cella jön, az már a következő címke („BIR gazda | Kiss Péter | Hatályos | …”)
KOVETKEZO_CIMKEK = ["hatály", "verzió", "változat", "azonosító", "jóváhagy", "kiad", "készít", "ellenőriz", "dátum", "érvényes",
                    "felülvizsgál", "szabályzat", "dokumentum", "bir", "cím", "státusz", "oldal", "minősítés"]


class Birgazda(Folyamatkontakt):
    tipus = "birgazda"
    GYUJTO = True          # két gazda = két tudáselem
    EGY_DOKUMENTUM = True  # de csak egy dokumentumból: a régi változat gazdája nem keveredik bele

    # ==============================================================================================
    # 3. KINYERÉS
    # ==============================================================================================
    def gazda(self, doc):
        """Az első „BIR gazda” sor, ebben a sorrendben: táblázat a törzsben, táblázat az élőfejben, „BIR gazda: …” sor."""
        for e in [*doc.elemek().tablazatok(), *doc.elofej().tablazatok()]:
            for ri, sor in enumerate(e.sorok):
                for ci, cella in enumerate(sor):
                    if not _gazda_cimke(cella):
                        continue
                    ertek, r, oszlopok = _ertek(e, ri, ci)
                    if ertek:
                        linkek = [l for l in e.linkek or [] if l.get("sor") == r and l.get("oszlop") in oszlopok]
                        return self._jeloltek(ertek, linkek, e.cella_hely(r))
        for e in [*doc.elemek(), *doc.elofej()]:
            cimke, _, ertek = e.szoveg.partition(":")
            if e.tipus == "bekezdes" and _gazda_cimke(cimke) and ertek.strip():
                return self._jeloltek(ertek, e.linkek or [], e.hely)
        return []

    sz = gazda

    def _jeloltek(self, ertek, linkek, hely):
        """A cella szövege -> gazdánként egy jelölt, kész kontaktként."""
        mail = [c for l in linkek if (c := hg.mailto(l["cim"]))]
        for m in mail:  # a cím csak a link mögött van
            if m not in ertek.lower():
                nev = next((l.get("szoveg") or "" for l in linkek if hg.mailto(l["cim"]) == m), "")
                ertek = ertek.replace(nev, f"{nev} – {m}", 1) if nev and nev in ertek else f"{ertek}\n{m}"
        out = []
        for k in self.ertelmez("\n".join(_sorok(ertek))):
            pozicio = k["szerepkor"] or (k["megnevezes"] if not k["nev"] else None)
            k.update(szerepkor=SZEREPKOR, pozicio=pozicio, cimke=SZEREPKOR, link=bool(k["email"] and k["email"].lower() in mail))
            out.append(Jelolt(targy={}, ertek_szoveg=self.elem_szoveg(k), hely=hely, ertek=[k]))
        return out

    def elem_megbizhatosag(self, k, szorzo):
        """A szabályzat saját táblázata mondja ki: a forrás szorzója számít, e-mail-cím nélkül is."""
        return szorzo

    def elem_szoveg(self, k):
        return ", ".join(x for x in (_cimke(k), k.get("pozicio") if k.get("nev") else None, k.get("telefon")) if x)


def _gazda_cimke(szoveg):
    n = norm(szoveg)
    return len(szoveg) <= CIMKE_MAX and any(n == c or n.startswith(c + " ") for c in map(norm, GAZDA_CIMKEK))


def _ertek(e, ri, ci):
    """(a gazda cellájának szövege, melyik sorban, mely oszlopokban): a címkétől jobbra, a következő címkéig; ha ott üres:
    a címke alatt."""
    def szoveg(r, c):  # a cella soronként, ha az olvasó tudja (DOCX)
        return (e.cella_sorok or {}).get((r, c)) or e.sorok[r][c].strip()
    reszek, oszlopok = [], []
    for c in range(ci + 1, len(e.sorok[ri])):
        n = norm(e.sorok[ri][c])
        if not n:
            continue
        if e.sorok[ri][c].rstrip().endswith(":") or any(n.startswith(norm(x)) for x in KOVETKEZO_CIMKEK):
            break
        if szoveg(ri, c) not in reszek:  # az egyesített cella szövege több oszlopban is ott lehet
            reszek.append(szoveg(ri, c))
            oszlopok.append(c)
    if reszek:
        return "\n".join(reszek), ri, oszlopok
    if ri + 1 < len(e.sorok) and ci and ci < len(e.sorok[ri + 1]):  # fejléc-sor: az érték alatta (az első oszlopban alatta a következő címke áll)
        return szoveg(ri + 1, ci), ri + 1, [ci]
    return "", ri, []


def _sorok(szoveg):
    """Soronként egy adat; az egy sorba írt több személy külön sorba („Kiss Péter / Nagy Anna”, „… és …”, „… , …”)."""
    out = []
    for sor in re.split(r"\n|;", szoveg):
        reszek = [x.strip() for x in re.split(r"\s*(?:/|,|\bés\b)\s*", sor) if x.strip()]
        out += reszek if len(reszek) > 1 and all(_looks_like_name(x) for x in reszek) else [sor.strip()]
    return [x for x in out if x]


# ==================================================================================================
# 5. HIBALISTA — a hibaesetek és a súlyosságuk a sablon kinyerőben vannak. Itt csak az, ami ennél a típusnál más.
# ==================================================================================================
HIBAK = {
    "hianyzik": {
        "leiras": "A szabályzat dokumentuma megvan, de nincs benne kitöltött „BIR gazda” sor (vagy a kinyerő nem találja).",
        "szoveg": "A(z) {targy} {tipus_birtokos}: a dokumentum megvan ({dokumentumok}), de nincs benne kitöltött „BIR gazda” sor.",
    },
    "nem_parositott": {
        "leiras": "A dokumentumban van BIR gazda, de nem tudni, melyik szabályzaté: a nevében lévő kódhoz nincs mappa.",
        "szoveg": "A(z) {fajl} dokumentumban van BIR gazda, de a nevében lévő SZ-kódhoz nincs mappa a BIR-ben.",
    },
}
