"""BIR GAZDA — a szabályzat, utasítás (SZ, UT, IE) gazdája, KONTAKTKÁRTYAKÉNT.

A dokumentum elején lévő táblázat „BIR gazda” sora. Az eredmény ugyanolyan kontakt, mint a folyamatkontakt, a szerepköre
mindig „BIR gazda”. A gazdának nincs e-mail-címe: a PONTOSAN egyező név ugyanaz a kontakt, egy kártya, akár több szabályzat
gazdája, akár (egyetlen ilyen nevű, e-mail-címes) folyamatkontakt is.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy (szabályzat), forma, kinek a kártyájába kerül
  2. FORRÁSOK         FORRASOK      SZ, UT, IE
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
    "leiras": "A szabályzat (SZ, UT, IE) gazdája a dokumentum elején lévő táblázatból, kontaktkártyaként.",
    "targy": SZABALYZAT,
    "kartya": "folyamatkontakt",  # ugyanabba a kontaktkártyába kerül, mint a folyamatok kontaktjai
    "forma": "{fajta, megnevezes, nev, szerepkor: „BIR gazda”, pozicio, email, telefon, link, dokumentumok, elofordulasok} "
             "(egy gazda = egy tudáselem); fajta: személy (van személynév) | csoport (csak pozíció vagy szervezeti egység)",
}

# ==================================================================================================
# 2. FORRÁSOK — mindhárom fajta elején ott a BIR gazda
# ==================================================================================================
FORRASOK = [
    {"forras": "sz", "szorzo": 1.0},
    {"forras": "ut", "szorzo": 1.0},
    {"forras": "ie", "szorzo": 1.0},
]

# --- a kinyeréshez használt nevek ---
SZEREPKOR = "BIR gazda"
# a cella eleje; utána állhat más is: „BIR gazda (név)”. Az UT-ban és az IE-ben a felirat más is lehet: „Utasítás gazdája”,
# „BIR utasítás gazda”, „UT gazda”. Magában a „Gazda” és más gazda (folyamatgazda, adatgazda) nem az.
GAZDA_CIMKE = re.compile(r"(?:(?:a|az) )?(?:(?:bir|sz|ut|ie|szabalyzat|(?:munka)?utasitas|dokumentum)(?: (?:szerinti|elem|szabalyzat|(?:munka)?utasitas|dokumentum|bir))*"
                         r" |szabalyzat|utasitas)(?:gazda|gazdaja|gazdak|gazdai)(?: |$)")
CIMKE_MAX = 60  # ennél hosszabb cella nem címke, hanem mondat
# ha a sorban a gazda után ilyen kezdetű cella jön, az már a következő címke („BIR gazda | Kiss Péter | Hatályos | …”)
KOVETKEZO_CIMKEK = ["hatály", "verzió", "változat", "azonosító", "jóváhagy", "kiad", "készít", "ellenőriz", "dátum", "érvényes",
                    "felülvizsgál", "szabályzat", "dokumentum", "bir ", "cím", "státusz", "oldal", "minősítés"]  # „bir ”: egész szó (Bíró nem az)
# a cellában lévő felirat, nem adat („Név, munkakör”, alatta a tényleges név és munkakör): ezeket a szavakat mindenhonnan kivesszük
FELIRAT_SZAVAK = ["név", "neve", "munkakör", "munkaköre", "beosztás", "beosztása", "pozíció", "pozíciója"]
_FELIRAT = re.compile(r"\b(?:" + "|".join(FELIRAT_SZAVAK) + r")\b\s*:?", re.I)


class Birgazda(Folyamatkontakt):
    tipus = "birgazda"
    GYUJTO = True          # két gazda = két tudáselem
    EGY_DOKUMENTUM = True  # de csak egy dokumentumból: a régi változat gazdája nem keveredik bele

    # ==============================================================================================
    # 3. KINYERÉS
    # ==============================================================================================
    def gazda(self, doc):
        """Az első „BIR gazda” sor; ha ilyen nincs, az első „Utasítás gazdája”, „UT gazda”-féle."""
        return self._keres(doc, lambda x: _gazda_cimke(x) and norm(x).startswith("bir gazda")) or self._keres(doc, _gazda_cimke)

    def _keres(self, doc, cimke_e):
        """Ebben a sorrendben: táblázat a törzsben, táblázat az élőfejben, sima szöveg („BIR gazda: …”, vagy alatta a név)."""
        for e in [*doc.elemek().tablazatok(), *doc.elofej().tablazatok()]:
            for ri, sor in enumerate(e.sorok):
                for ci, cella in enumerate(sor):
                    teljes = (e.cella_sorok or {}).get((ri, ci)) or cella
                    cimke, _, benne = teljes.partition(":" if ":" in teljes.split("\n")[0] else "\n")
                    if not cimke_e(cella) and not cimke_e(cimke):
                        continue
                    if cimke_e(cimke) and (benne := _felirat_nelkul(benne)):  # a címke és a gazda egy cellában
                        ertek, cellak = benne, [(ri, ci)]
                    else:
                        ertek, cellak = _ertek(e, ri, ci)
                    if ertek:
                        linkek = [l for l in e.linkek or [] if (l.get("sor"), l.get("oszlop")) in cellak]
                        return self._jeloltek(ertek, linkek, e.cella_hely(cellak[0][0]))
        for terulet in (doc.elemek(), doc.elofej()):
            bek = [e for e in terulet if e.tipus == "bekezdes" and e.szoveg.strip()]
            for i, e in enumerate(bek):
                cimke, kettospont, ertek = e.szoveg.partition(":")
                if kettospont and cimke_e(cimke) and (ertek := _felirat_nelkul(ertek)):
                    return self._jeloltek(ertek, e.linkek or [], e.hely)
                if not (m := GAZDA_CIMKE.match(norm(cimke))):
                    continue
                szavak = e.szoveg.replace(":", " ").split()
                ertek = " ".join(szavak[len(m.group(0).split()):])  # „BIR gazda    Kiss Péter, vezető”: csak ha névvel folytatódik
                if cimke_e(" ".join(szavak[:len(m.group(0).split())])) and _nevvel_kezdodik(ertek):
                    return self._jeloltek(ertek, e.linkek or [], e.hely)
                if cimke_e(cimke) and not _felirat_nelkul(ertek) and i + 1 < len(bek) and _nevvel_kezdodik(bek[i + 1].szoveg):
                    return self._jeloltek(bek[i + 1].szoveg, bek[i + 1].linkek or [], bek[i + 1].hely)
        return []

    sz = ut = ie = gazda

    def _jeloltek(self, ertek, linkek, hely):
        """A cella szövege (feliratok nélkül) -> gazdánként egy jelölt, kész kontaktként. Ha nincs benne felismerhető személynév
        (és e-mail-cím sem), a cella teljes szövege egy gazda: semmi nem vész el belőle."""
        mail = [c for l in linkek if (c := hg.mailto(l["cim"]))]
        for m in mail:  # a cím csak a link mögött van
            if m not in ertek.lower():
                nev = next((l.get("szoveg") or "" for l in linkek if hg.mailto(l["cim"]) == m), "")
                ertek = ertek.replace(nev, f"{nev} – {m}", 1) if nev and nev in ertek else f"{ertek}\n{m}"
        out = []
        sorok = _sorok(ertek)
        kontaktok = self.ertelmez("\n".join(sorok))
        if kontaktok and not any(k["nev"] or k["email"] for k in kontaktok):
            kontaktok = [{**kontaktok[0], "fajta": "csoport", "megnevezes": ", ".join(sorok), "telefon": None}]
        for k in kontaktok:
            _teljes_szoveg(k, sorok)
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
    return len(szoveg) <= CIMKE_MAX and bool(GAZDA_CIMKE.match(norm(szoveg)))


def _felirat_nelkul(szoveg):
    """„Név, munkakör⏎Kiss Péter, vezető” -> „Kiss Péter, vezető”; „Név: Kiss Péter⏎Munkakör: vezető” -> „Kiss Péter⏎vezető”;
    csak felirat -> üres."""
    if not _FELIRAT.search(szoveg):
        return szoveg.strip()
    out = []
    for x in _FELIRAT.sub("\n", szoveg).split("\n"):
        x = re.sub(r"^(?:és|and)\b", "", x.strip(" \t,;/:.+&–—-")).strip(" \t,;/:+&–—-")
        if x.count("(") != x.count(")"):  # a kivett felirat zárójelének a másik fele
            x = x.strip("() ")
        if re.search(r"\w", x):
            out.append(x)
    return "\n".join(out)


def _ertek(e, ri, ci):
    """(a gazda cellájának szövege feliratok nélkül, a cellái: [(sor, oszlop)]). Ebben a sorrendben:
      1. a címkétől jobbra, a következő címkéig
      2. ha ott csak felirat van („Név, munkakör”): az alatta lévő cellákban, amíg a címke oszlopa üres (egyesített cella)
      3. ha jobbra semmi sincs: a címke alatt (fejléc-sor); ha ott is csak felirat van, az alatt"""
    sorok = e.sorok

    def cellak(r, oszlopok):  # a sor cellái a következő címkéig; az egyesített cella szövege több oszlopban is ott lehet
        out, latott = [], set()
        for c in oszlopok:
            n = norm(sorok[r][c]) if c < len(sorok[r]) else ""
            if not n:
                continue
            if _felirat_nelkul(sorok[r][c]) and (sorok[r][c].rstrip().endswith(":") or _kovetkezo_cimke(n)):
                break
            if n not in latott:
                latott.add(n)
                out.append((r, c))
        return out

    def szoveg(cs):  # a cella soronként, ha az olvasó tudja (DOCX)
        reszek = [(x, _felirat_nelkul((e.cella_sorok or {}).get(x) or sorok[x[0]][x[1]])) for x in cs]
        return "\n".join(t for _, t in reszek if t), [x for x, t in reszek if t]

    def alatta(r, oszlopok, cimke_ures):  # a felirat alatti sorok
        cs = []
        while (r := r + 1) < len(sorok) and not (cimke_ures and norm(sorok[r][ci])):
            uj = cellak(r, oszlopok)
            if not uj:
                break
            cs += uj
            if not cimke_ures and szoveg(uj)[0]:  # fejléc-sornál a címke oszlopában a következő sor már más adat lehet
                break
        return cs

    jobbra = cellak(ri, range(ci + 1, len(sorok[ri])))
    if jobbra:
        oszlopok = range(ci + 1, len(sorok[ri]))
        ertek = szoveg(jobbra)
        if not ertek[0]:
            return szoveg(alatta(ri, oszlopok, True))
        if any(_FELIRAT.match(sorok[r][c].strip()) for r, c in jobbra):  # „Név | Kiss Péter”, alatta „Munkakör | vezető”
            r = ri + 1
            while r < len(sorok) and not norm(sorok[r][ci]) and (uj := cellak(r, oszlopok)) and _FELIRAT.match(sorok[uj[0][0]][uj[0][1]].strip()):
                jobbra += uj
                r += 1
            return szoveg(jobbra)
        return ertek
    veg = next((c for c in range(ci + 1, len(sorok[ri])) if norm(sorok[ri][c])), len(sorok[ri]))
    cs = alatta(ri, range(ci, veg), False)
    # az első oszlopban a címke alatt a következő címke áll, kivéve, ha felirat („Név, munkakör”) van alatta
    return szoveg(cs) if cs and (ci or not _felirat_nelkul(sorok[cs[0][0]][cs[0][1]])) else ("", [])


def _kovetkezo_cimke(n):
    return any((n + " ").startswith(norm(x) + (" " if x.endswith(" ") else "")) for x in KOVETKEZO_CIMKEK)


def _nevvel_kezdodik(x):
    return _looks_like_name(x.split(",")[0].strip())


def _sorok(szoveg):
    """Soronként egy adat; az egy sorba írt több személy külön sorba („Kiss Péter / Nagy Anna”, „… és …”, „… , …”,
    „Kiss Péter, vezető / Nagy Anna, jogász”)."""
    out = []
    for sor in re.split(r"\n|;", szoveg):
        for minta, jo in ((r"\s*(?:/|,|\bés\b)\s*", _looks_like_name), (r"\s*(?:/|\bés\b)\s*", _nevvel_kezdodik)):
            reszek = [x.strip() for x in re.split(minta, sor) if x.strip()]
            if len(reszek) > 1 and all(map(jo, reszek)):
                break
        else:
            reszek = [sor.strip()]
        out += reszek
    return [x for x in out if x]


def _teljes_szoveg(k, sorok):
    """Az értelmezés egy sorból csak az első megnevezést tartja meg; itt a sor többi része is megmarad
    („Kiss Péter, IT, biztonsági vezető” -> pozíció: „IT, biztonsági vezető”)."""
    mezo = "szerepkor" if k["nev"] else "megnevezes"
    if k["email"] or k["telefon"] or not k[mezo]:
        return
    for sor in sorok:
        marad = sor.replace(k["nev"], "", 1).strip(" ,;|–—-") if k["nev"] else sor
        if (not k["nev"] or k["nev"] in sor) and marad.startswith(k[mezo]):
            k[mezo] = marad
            return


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
        "szoveg": "A(z) {fajl} dokumentumban van BIR gazda, de a nevében lévő kódhoz nincs mappa a BIR-ben.",
    },
}
