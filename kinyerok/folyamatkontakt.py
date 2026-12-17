"""FOLYAMATKONTAKT — akihez (vagy amely csoporthoz) a folyamattal kapcsolatban fordulni lehet.

GYŰJTŐ típus (kinyerok/_sablon.py GYUJTO): a folyamat MINDEN dokumentumából (one pager, folyamatleírás, BIC export,
útmutatók, RACI, ábra) összegyűjti a kontaktokat; a tudáselem az összes egyben, mindegyik a dokumentumaival.
A kontakt nem feltétlenül személy: lehet csoport / funkcionális postafiók is (pl. „IT Service Desk”).
A horgony az E-MAIL-CÍM (a szövegben, vagy a mailto: hivatkozás mögött), a megnevezése a mellette / fölötte lévő
szöveg ugyanabban az egységben (kinyerok/_horgonyok.py).

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy, forma
  2. FORRÁSOK         FORRASOK      a folyamat dokumentumtípusai (gyűjtő típusnál a sorrend csak a "forras" mezőt adja)
  3. KINYERÉS         a forrásmetódusok (itt mind ugyanaz), ertelmez()
  4. ÖSSZEHASONLÍTÁS  GYUJTO = True, elem_kulcs(): mikor ugyanaz két kontakt (e-mail-cím); elteresek()
  5. HIBALISTA        HIBAK: minden eset kikapcsolva (egy kontakt = egy tudáselem, nincs hibakeresés)
  6. KÁRTYA           kartyak(): a folyamatonkénti kontaktok kártyába fésülve, folyamatokon át (azonosság: e-mail-cím;
                      egységes megnevezés; folyamatonként a szerepkör); KARTYA_HIBAK
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
import re

from common import norm
from kinyerok import _horgonyok as hg
from kinyerok._sablon import Jelolt, Kinyero, kicsi, nagy
from kinyerok._szemelyek import CSOPORT_SZAVAK, _looks_like_name
from kinyerok._targyak import FOLYAMAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Folyamatkontakt",
    "birtokos": "kontaktja",  # a hibaszövegben: „a(z) X folyamat kontaktja”
    "leiras": "Akihez vagy amely csoporthoz a folyamattal kapcsolatban fordulni lehet: megnevezés, e-mail, telefon; "
              "a folyamat összes dokumentumából, mindegyik a dokumentumaival.",
    "targy": FOLYAMAT,
    "forma": "{fajta, megnevezes, nev, szerepkor, email, telefon, link, cimke, tooltip, dokumentumok, elofordulasok} (egy kontakt = egy tudáselem); "
             "fajta: személy (van személynév) | csoport (csak megnevezés, pl. „IT Service Desk”) | None (csak "
             "e-mail-cím); link: az e-mail-cím mailto: hivatkozás mögött volt (megbízhatóság: MEGBIZHATOSAG). "
             " A jelölt szövege soronként egy kontakt: „megnevezés – e-mail, telefon "
             "[link]”.",
}

# ==================================================================================================
# 2. FORRÁSOK — a folyamat összes dokumentumtípusa. Gyűjtő típus: mindegyikből gyűjt, nincs választás; a sorrend
#    csak azt adja meg, melyik dokumentum a tudáselem "forras"-a (az első, amelyikben van kontakt).
# ==================================================================================================
FORRASOK = [
    {"forras": "one_pager", "szorzo": 0.9},
    {"forras": "folyamatleiras", "szorzo": 0.8},
    {"forras": "bic_word", "szorzo": 0.8},
    {"forras": "felhasznaloi_kezikonyv", "szorzo": 0.7},
    {"forras": "beallitasi_utmutato", "szorzo": 0.7},
    {"forras": "raci", "szorzo": 0.7},
    {"forras": "bic_abra", "szorzo": 0.7},
]

# --- megbízhatóság: NEM a forrástól függ, hanem attól, hogyan találtuk a kontaktot ---
MEGBIZHATOSAG = {
    "link": 1.0,      # az e-mail-cím mailto: hivatkozás mögött van (bármelyik dokumentumban)
    "szoveg": 0.8,    # e-mail-cím, de csak szövegként (link nélkül)
    "cimke": 0.5,     # nincs e-mail-cím, csak felsorolva, pl. „Kontakt: team leader”
}

# --- a kinyeréshez használt nevek ---
# a kontakt rész címkéje (a megnevezésből levágjuk; fölötte keresve itt megállunk; tartalék: a címke alatti sorok)
KONTAKT_CIMKEK = ["kontakt", "kontaktok", "kontakt személy", "kontaktszemély", "kontakt adatok", "kapcsolattartó",
                  "kapcsolattartók", "elérhetőség", "elérhetőségek", "contact", "contacts", "contact person"]
# a kontakt blokkon belüli címkék: ezeknél nem ér véget a blokk
BELSO_CIMKEK = {
    "nev": ["név", "name"],
    "szerepkor": ["beosztás", "pozíció", "szerepkör", "munkakör", "position", "role", "title"],
    "email": ["e-mail", "email", "e-mail cím", "mail"],
    "telefon": ["tel", "tel.", "telefon", "telefonszám", "mobil", "mobile", "phone"],
}
# ha a megnevezésben ilyen szó van, az csoport, nem személynév: CSOPORT_SZAVAK (kinyerok/_szemelyek.py)
LEGFELJEBB_SOR = 12

EMAIL, TELEFON = hg.EMAIL, hg.TELEFON
HORGONY = hg.Horgony(EMAIL, hg.mailto, KONTAKT_CIMKEK + ["e-mail", "email", "mail"])
_ELVALASZTO = re.compile(r"\s+[–—-]\s+|\s*[,;|/]\s*")
_ZAROJEL = re.compile(r"^(.*?)\s*\(([^()]*)\)\s*$")
_BELSO = {norm(c): mezo for mezo, cs in BELSO_CIMKEK.items() for c in cs}


class Folyamatkontakt(Kinyero):
    tipus = "folyamatkontakt"
    GYUJTO = True  # egy elem = egy tudáselem, a folyamat összes dokumentumából
    ELOFORDULAS_MEZOK = ("cimke", "tooltip", "link")  # előfordulásonként: címke, a link tooltipje, link vagy szöveg

    # ==============================================================================================
    # 3. KINYERÉS — minden forrásnál ugyanaz: e-mail-cím mint horgony
    # ==============================================================================================
    def kontaktok(self, doc):
        """A dokumentum kontaktjai: minden e-mail-cím (szövegben vagy mailto: hivatkozás mögött) a megnevezésével és
        telefonszámával (kinyerok/_horgonyok.py). Ha a dokumentumban nincs e-mail-cím, és PPTX / PDF (pl. one pager):
        a „Kontakt” címke alatti sorok. Egy jelölt a dokumentumra, soronként egy kontakt („megnevezés – e-mail, tel”)."""
        tetelek = hg.dokumentum_tetelek(doc, HORGONY, tel=True)
        out, latott = [], set()
        for m, c, t, hely, link, tooltip in tetelek:  # előfordulásonként egy jelölt, a saját helyével
            sor = " – ".join(x for x in (m, c) if x) + (f", {t}" if t else "") + hg.jelek(link, tooltip)
            if (sor, hely) not in latott:
                latott.add((sor, hely))
                out.append(Jelolt(targy={}, ertek_szoveg=sor, hely=hely))
        if not out and doc.formatum in ("pptx", "pdf"):
            for t in doc.elemek().cimkes_blokkok(KONTAKT_CIMKEK, belso=list(_BELSO), legfeljebb=LEGFELJEBB_SOR):
                out.append(Jelolt(targy={}, ertek_szoveg=t.ertek, hely=t.hely))
        return out

    one_pager = folyamatleiras = bic_word = felhasznaloi_kezikonyv = beallitasi_utmutato = raci = bic_abra = kontaktok

    def ertelmez(self, szoveg):
        """A kontakt sorai -> [{fajta, megnevezes, nev, szerepkor, email, telefon}]. Egy kontakt több sorban is lehet
        (név, alatta e-mail, telefon); új kontakt kezdődik, ha egy már kitöltött adat (pl. e-mail) újra jön.
        fajta: személy, ha van személynév; csoport, ha csak megnevezés; None, ha csak e-mail-cím."""
        out, akt = [], None
        for sor in (szoveg or "").split("\n"):
            sor, link, tooltip = hg.link_jel(sor)
            adat = _sor_adatai(sor)
            m = EMAIL.search(sor)
            if m:  # az eredeti címke: ami az e-mail-cím előtt állt (pl. „Kontakt_”, „Számlázási csoport”)
                adat["cimke"] = sor[:m.start()].strip(" –—-,;:") or None
            if not adat:
                continue
            if akt is None or any(akt.get(k) for k in adat if k not in ("cimke", "tooltip")):
                akt = {"fajta": None, "megnevezes": None, "nev": None, "szerepkor": None, "email": None, "telefon": None,
                       "link": False, "cimke": None, "tooltip": None}
                out.append(akt)
            akt.update(adat)
            if link and adat.get("email"):
                akt["link"] = True
            if tooltip and adat.get("email"):
                akt["tooltip"] = tooltip
        for k in out:  # név nélkül a megnevezés nem szerepkör, hanem a kontakt (csoport) neve
            if not k["nev"] and k["szerepkor"]:
                k["megnevezes"], k["szerepkor"] = k["szerepkor"], None
            k["fajta"] = "személy" if k["nev"] else ("csoport" if k["megnevezes"] else None)
        return out

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS — gyűjtő típus: nincs választás; az elem_kulcs() mondja meg, mikor ugyanaz két kontakt
    # ==============================================================================================
    def elem_kulcs(self, k):
        """Ugyanaz a kontakt: ugyanaz az e-mail-cím (ha nincs: a név / megnevezés)."""
        return _kulcs(k)

    def elem_megbizhatosag(self, k, szorzo):
        """Nem a forrástól függ (a szorzó nem számít), hanem a találat módjától: MEGBIZHATOSAG."""
        return MEGBIZHATOSAG["link" if k.get("link") else "szoveg" if k.get("email") else "cimke"]

    def elem_szoveg(self, k):
        return _cimke(k) + (f", {k['telefon']}" if k.get("telefon") else "")

    # ==============================================================================================
    # 6. KÁRTYA — a folyamatokon átívelő kontaktkártya (a folyamatonkénti kontakt-tudáselemekből)
    # ==============================================================================================
    def kartyak(self, elemek):
        """A folyamatonkénti kontaktok kártyákba fésülve: lásd _kartyak()."""
        return _kartyak(elemek)

    def elteresek(self, a, b):
        """(Ha egyszer nem gyűjtő lenne.) Az e-mail-cím párosít: ugyanaz a cím, más megnevezés / név / telefon ->
        kicsi; egy kontakt csak az egyik forrásban van -> nagy."""
        out, b_maradek = [], list(b or [])
        for ka in a or []:
            kb = next((x for x in b_maradek if _kulcs(x) == _kulcs(ka)), None)
            if kb is None:
                out.append(nagy(f"„{_cimke(ka)}” csak a tudáselem szerint szerepel"))
                continue
            b_maradek.remove(kb)
            for mezo, nev in (("megnevezes", "megnevezés"), ("nev", "név"), ("szerepkor", "szerepkör"), ("telefon", "telefon")):
                if ka.get(mezo) and kb.get(mezo) and norm(ka[mezo]) != norm(kb[mezo]):
                    out.append(kicsi(f"„{_cimke(ka)}”: más a {nev} ({ka[mezo]} ↔ {kb[mezo]})"))
        out += [nagy(f"„{_cimke(kb)}” csak a másik forrás szerint szerepel") for kb in b_maradek]
        return out


def _kulcs(k):
    return norm(k.get("email") or k.get("nev") or k.get("megnevezes") or "")


def _cimke(k):
    nev = k.get("nev") or k.get("megnevezes")
    return f"{nev} ({k['email']})" if nev and k.get("email") else (nev or k.get("email") or "?")


def _sor_adatai(sor):
    """Egy sor -> {szerepkor?, nev?, email?, telefon?} (csak ami benne van)."""
    adat = {}
    sor = sor.strip()
    cimke, _, ertek = sor.partition(":")
    mezo = _BELSO.get(norm(cimke)) if ertek.strip() else None
    if mezo:
        sor = ertek.strip()
    m = EMAIL.search(sor)
    if m:
        adat["email"] = m.group(0)
        sor = sor.replace(m.group(0), " ")
    m = TELEFON.search(sor)
    if m and sum(ch.isdigit() for ch in m.group(0)) >= 7:
        adat["telefon"] = re.sub(r"\s+", " ", m.group(0)).strip()
        sor = sor.replace(m.group(0), " ")
    maradek = re.sub(r"(?i)\b(e-?mail|mobil|mobile|tel\.?|telefon|phone)\s*:?", " ", sor).strip(" ,;|–—-:")
    if not maradek:
        return adat
    if mezo in ("nev", "szerepkor"):
        adat[mezo] = maradek
        return adat
    reszek = [x.strip() for x in _ELVALASZTO.split(maradek) if x and x.strip()]
    m = _ZAROJEL.match(maradek)
    if m:  # "Kiss Péter (Change manager)" vagy "Change manager (Kiss Péter)"
        reszek = [m.group(1).strip(), m.group(2).strip()]
    for r in reszek:
        kulcs = "nev" if _looks_like_name(r) and not _csoportos(r) else "szerepkor"
        if not adat.get(kulcs):
            adat[kulcs] = r
    return adat


def _csoportos(szoveg):
    szavak = set(norm(szoveg).split())
    return any(norm(c) in szavak for c in CSOPORT_SZAVAK)


# ==================================================================================================
# 5. HIBALISTA — a hibaesetek, a súlyosságuk és az alapszövegük a sablon kinyerőben vannak (kinyerok/_sablon.py
#    ALAP_HIBAK), minden kinyerőnél ugyanazok. Itt csak az, ami ennél a típusnál más.
# ==================================================================================================
HIBAK = {  # egy kontakt = egy tudáselem; a kontaktoknál nincs hibakeresés
    "hianyzik": None,
    "elter": None,
    "kis_elteres": None,
    "tobb_jelolt": None,
    "nem_parositott": None,
}


# ==================================================================================================
# 6. KÁRTYA — egy kontakt = egy kártya, folyamatokon át
#   AZONOSSÁG   ugyanaz az e-mail-cím -> ugyanaz a kontakt (más nem von össze: a telefonszám önmagában nem, mert
#               egy központi szám több kontaktnál is lehet; e-mail nélkül a kontakt a saját folyamatánál marad)
#               BIR gazda (NEV_AZONOSIT): nincs e-mail-címe, ezért a PONTOSAN egyező név = ugyanaz a kontakt; a nevével
#               az e-mail-címes kontakt kártyájába is bekerül, ha pontosan egy ilyen nevű van
#   FŐ SOR      a megnevezés, egységesen: személynél a név, különben az egységes pozíció
#   POZÍCIÓ     az előfordulások szerepkör-megnevezéseiből: a megnevezések csoportjai a BIZTOS egyezési szabályok
#               szerint (kinyerok/_egyezes.py: kötőjel, szórend, rövidítés, szótár); az a csoport, amelyik a legtöbb
#               folyamatban szerepel (egyenlőnél a megbízhatóbb), annak legteljesebb alakja. Ami csak egy folyamatban
#               fordul elő (pl. „szabályzat elfogadó”), az ott betöltött szerepe.
#   FOLYAMATONKÉNT  a szerepkör, ahogy az adott folyamat dokumentumai írják
#   HIBALISTA   KARTYA_HIBAK: ugyanazon az e-mailen más név; valószínűleg ugyanaz a megnevezés (betűszó, hasonló
#               írásmód: ha igen, az egyezesek.json-ba); e-mail nélküli kontakt, amely lehet egy kártyáé
# ==================================================================================================
KARTYA_HIBAK = {
    "kontakt_nev_elter": {
        "sulyossag": "kicsi",
        "leiras": "Ugyanahhoz az e-mail-címhez különböző nevek tartoznak a dokumentumokban (közös postafiók? "
                  "cserélődött a személy? elírás?). A kártyán a több folyamatban szereplő név áll.",
        "szoveg": "A(z) {email} kontaktnál különböző nevek: {nevek}. A kártyán: {nev}.",
    },
    "kontakt_megnevezes_javaslat": {
        "sulyossag": "info",
        "leiras": "Egy kontakt két megnevezése valószínűleg ugyanaz, de egyik biztos szabály sem köti össze "
                  "(betűszó, hasonló írásmód). Ha ugyanaz: vedd fel az egyezesek.json-ba, és onnantól egynek számít.",
        "szoveg": "A(z) {kontakt} kontakt megnevezései valószínűleg ugyanazt jelentik ({szabaly}): „{a}” ({a_hol}) "
                  "és „{b}” ({b_hol}). Ha igen, vedd fel az egyezesek.json-ba.",
    },
    "kontakt_lehet_ugyanaz": {
        "sulyossag": "info",
        "leiras": "Egy e-mail-cím nélküli kontakt (pl. „Kontakt: team leader”) lehet ugyanaz, mint egy e-mail-címes "
                  "kontakt (egyezik a megnevezése vagy a telefonszáma). Nem vonjuk össze automatikusan: ugyanaz a "
                  "szerepkör több személyt is jelenthet, és egy telefonszám lehet központi szám.",
        "szoveg": "A(z) {folyamat} e-mail-cím nélküli kontaktja („{kontakt}”) lehet ugyanaz, mint {masik} ({ok}).",
    },
}


NEV_AZONOSIT = {"birgazda"}  # típusok, ahol e-mail-cím nélkül a PONTOSAN egyező név azonosít


def _pontos_nev(nev):
    """Csak a szóköz és a kis/nagybetű nem számít; az ékezet, a „Dr.” és a középső név igen."""
    return " ".join(nev.split()).casefold()


def _kartyak(elemek):
    """elemek: [{"tudaselem": kulcs, "folyamat": folyamat kulcs, "folyamat_nev": megnevezés, "ertek": kontakt,
    "megbizhatosag": m}] -> (kártyák, talált hibák). Egy kártya: {"kulcs", "megnevezes", "adatok": {fajta, nev,
    pozicio, pozicio_valtozatok, email, telefonok, megbizhatosag, folyamatok: [{folyamat, folyamat_nev, tudaselem,
    szerepkor, pozicio, megbizhatosag}]}}. Más típus elemei is jöhetnek (kinyerok/birgazda.py): náluk a "folyamat" a szabályzat."""
    from kinyerok import _egyezes as eg
    cimek = {}  # pontos név -> az e-mail-címei
    for e in elemek:
        if e["ertek"].get("nev") and e["ertek"].get("email"):
            cimek.setdefault(_pontos_nev(e["ertek"]["nev"]), set()).add(e["ertek"]["email"].lower())
    csop = {}
    for e in elemek:
        k = e["ertek"]
        kulcs = f"email:{k['email'].lower()}" if k.get("email") else f"folyamat:{e['folyamat']}|{_kulcs(k)}"
        if not k.get("email") and k.get("nev") and e["tudaselem"].split("|")[0] in NEV_AZONOSIT:
            nev = _pontos_nev(k["nev"])
            kulcs = f"email:{min(cimek[nev])}" if len(cimek.get(nev, ())) == 1 else f"nev:{nev}"
        csop.setdefault(kulcs, []).append(e)
    kartyak, hibak = [], []
    for kulcs, es in csop.items():
        folyamatok = [{"folyamat": e["folyamat"], "folyamat_nev": e["folyamat_nev"], "tudaselem": e["tudaselem"],
                       "szerepkor": e["ertek"].get("szerepkor") or (e["ertek"].get("megnevezes")
                                                                    if not e["ertek"].get("nev") else None),
                       "megbizhatosag": e["megbizhatosag"]} for e in es]
        for f, e in zip(folyamatok, es):  # a BIR gazdánál a pozíció külön mező (a szerepkör ott mindig „BIR gazda”)
            f["pozicio"] = e["ertek"]["pozicio"] if "pozicio" in e["ertek"] else f["szerepkor"]
        # név: a legtöbb folyamatban szereplő (egyenlőnél a megbízhatóbb)
        nevek = {}
        for e in es:
            if e["ertek"].get("nev"):
                n = nevek.setdefault(norm(e["ertek"]["nev"]), {"alak": e["ertek"]["nev"], "f": set(), "m": 0})
                n["f"].add(e["folyamat"])
                n["m"] = max(n["m"], e["megbizhatosag"] or 0)
        nev = max(nevek.values(), key=lambda n: (len(n["f"]), n["m"]))["alak"] if nevek else None
        # pozíció: a megnevezések csoportjai; a legtöbb folyamatban szereplő csoport legteljesebb alakja
        pozicio, valtozatok, csoportok = eg.egyseges([(f["pozicio"], f["folyamat"], f["megbizhatosag"])
                                                      for f in folyamatok])
        email = next((e["ertek"]["email"] for e in es if e["ertek"].get("email")), None)
        telefonok = list(dict.fromkeys(e["ertek"]["telefon"] for e in es if e["ertek"].get("telefon")))
        fajta = "személy" if nev else ("csoport" if pozicio else None)
        megnevezes = nev or pozicio or email or "?"
        kartyak.append({"kulcs": kulcs, "megnevezes": megnevezes, "adatok": {
            "fajta": fajta, "nev": nev, "pozicio": pozicio, "pozicio_valtozatok": valtozatok, "email": email,
            "telefonok": telefonok, "megbizhatosag": max(e["megbizhatosag"] or 0 for e in es),
            "folyamatok": folyamatok}})
        elso = folyamatok[0]

        def hol(m):
            return ", ".join(dict.fromkeys(f["folyamat_nev"] for f in folyamatok if f["pozicio"] == m))
        if len(nevek) > 1:
            hibak.append({"eset": "kontakt_nev_elter", "kulcs": f"{kulcs}|nev", "tudaselem": elso["tudaselem"],
                          "targy_megnevezes": megnevezes, "email": email, "nev": nev,
                          "nevek": ", ".join(n["alak"] for n in nevek.values())})
        for x, y, sz in eg.javaslatok(csoportok):
            hibak.append({"eset": "kontakt_megnevezes_javaslat", "kulcs": f"{kulcs}|{norm(x)}|{norm(y)}",
                          "tudaselem": elso["tudaselem"], "targy_megnevezes": megnevezes, "kontakt": megnevezes,
                          "szabaly": sz, "a": x, "b": y, "a_hol": hol(x), "b_hol": hol(y)})
    # e-mail nélküli kontakt, amely lehet egy e-mail-címes kártyáé: egyező megnevezés vagy telefonszám
    emailes = [k for k in kartyak if k["kulcs"].startswith("email:")]
    for k in kartyak:
        if k["kulcs"].startswith("email:"):
            continue
        a = k["adatok"]
        for m in emailes:
            b = m["adatok"]
            ok = None
            if a["nev"] and b["nev"] and eg.egyezik(a["nev"], b["nev"]):
                ok = "ugyanaz a név"
            elif a["pozicio"] and any(eg.egyezik(a["pozicio"], f["pozicio"]) for f in b["folyamatok"] if f["pozicio"]):
                ok = "egyező megnevezés"
            elif set(_tel(t) for t in a["telefonok"]) & set(_tel(t) for t in b["telefonok"]):
                ok = "ugyanaz a telefonszám"
            if ok:
                f = a["folyamatok"][0]
                hibak.append({"eset": "kontakt_lehet_ugyanaz", "kulcs": f"{k['kulcs']}|{m['kulcs']}",
                              "tudaselem": f["tudaselem"], "targy_megnevezes": k["megnevezes"],
                              "folyamat": f["folyamat_nev"], "kontakt": k["megnevezes"],
                              "masik": f"{m['megnevezes']} ({b['email']})", "ok": ok})
    return kartyak, hibak


def _tel(t):
    """A telefonszám összevethető alakja: a számjegyek az országkód / előhívó nélkül (+36, 36, 06, 0)."""
    d = re.sub(r"\D", "", t or "")
    for elo in ("0036", "36", "06", "0"):
        if d.startswith(elo) and len(d) - len(elo) >= 7:
            return d[len(elo):]
    return d
