"""FOLYAMAT ÁBRA — a folyamat menete a folyamatábrából: mi után mi jön, hol ágazik el (döntés és ágai), hol tér
vissza (hurok).

A RACI megmondja a történéseket és hozzájuk a felelősségeket (ki mit csinál); az ábra a menetet: sorrend,
elágazás, hurok. Az ábra nem szöveg, hanem gráf (alakzatok + nyilak), ezért a kinyerő a kész struktúrát adja
(Jelolt.ertek), a szöveg csak megjelenítés.

Honnan jön az ábra (az eszköztár mindegyikből ugyanazt adja: alakzat + kapcsolat elemek):
  Visio (.vsdx)           a fájlban tárolt szerkezet: alakzatok, összekötők, sávok (eszkoztar/olvaso_vsdx.py)
  beágyazott Visio-rajz   Wordbe / PowerPointba / Excelbe objektumként beillesztett ábra: a fájlon belül ott van a
                          teljes .vsdx, ugyanúgy olvassuk (eszkoztar/beagyazott.py)
  PDF-be rajzolt ábra     a vektoros rajzból KÖVETKEZTETVE: dobozok, nyilak a nyílhegy szerint, sávok
                          (eszkoztar/olvaso_pdf_abra.py), ezért kisebb megbízhatósággal (PDF_SZORZO)
Képként beillesztett ábrából (PNG, JPG, EMF, SVG, szkennelt) nincs szerkezet: a futási riport jelzi, ha egy BIC
exportban az ábra csak képként van meg (py extract.py --szerkezet <fájl>: a beágyazások és képek listája).

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO
  2. FORRÁSOK         FORRASOK: BIC Word export > BIC-ábra (Visio, „Folyamatábra” nevű fájl) > folyamatleírás >
                      egyéb dokumentum
  3. KINYERÉS         abra(): az alakzatokból és a nyilakból a gráf: lépések a menet sorrendjében, kapcsolatok,
                      elágazások, hurkok
  4. ÖSSZEHASONLÍTÁS  elteresek(): ha egy folyamatnak több ábrája van
  5. HIBALISTA        HIBAK
"""
from common import norm
from kinyerok._sablon import Jelolt, Kinyero, kicsi, nagy
from kinyerok._targyak import FOLYAMAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Folyamat ábra",
    "birtokos": "folyamatábrája",  # a hibaszövegben: „a(z) X folyamat folyamatábrája”
    "leiras": "A folyamat menete a folyamatábrából: a lépések a menet sorrendjében (szerepkörrel, ha az ábrán sávok "
              "vannak), a nyilak, az elágazások (döntés és ágai, pl. igen / nem) és a hurkok (visszatérés egy "
              "korábbi lépéshez).",
    "targy": FOLYAMAT,
    "opcionalis": True,  # nem minden folyamatnak van ábrája: a hiánya nem dokumentációs hiány
    "forma": '{"lepesek": [{"sorszam", "szoveg", "fajta": start | lepes | dontes | vege, "sav"}], '
             '"kapcsolatok": [{"honnan", "hova", "felirat"}], "elagazasok": [{"lepes", "agak": [{"felirat", "hova"}]}], '
             '"hurkok": [{"honnan", "hova"}]}; a számok a lépések sorszámai (a menet sorrendjében).',
}

# ==================================================================================================
# 2. FORRÁSOK — a sorrend az elsőbbség; egyik sem kötelező (nem minden dokumentumban van ábra)
# ==================================================================================================
FORRASOK = [
    {"forras": "bic_word", "szorzo": 1.0, "kotelezo": False},                 # BIC Word export (a 100%-os forrás)
    {"forras": "bic_abra", "szorzo": 1.0, "kotelezo": False},                 # BIC-ábra: Visio, „Folyamatábra” fájl
    {"forras": "folyamatleiras", "szorzo": 0.9, "kotelezo": False},           # folyamatleírásba rajzolt ábra
    {"forras": "one_pager", "szorzo": 0.8, "kotelezo": False},                # egyéb dokumentum ábrája
    {"forras": "felhasznaloi_kezikonyv", "szorzo": 0.8, "kotelezo": False},
    {"forras": "beallitasi_utmutato", "szorzo": 0.8, "kotelezo": False},
]
PDF_SZORZO = 0.8  # a PDF-ábra a rajzból következtetett szerkezet (a Visióé a fájlban tárolt): a megbízhatóság szorzója

# az alakzat fajtája a sablon (master) neve szerint (angol vagy magyar, a név része; kis/nagybetű, ékezet nem számít)
DONTES_SABLON = ["decision", "dontes", "gateway", "elagazas"]
HATAR_SABLON = ["start", "end", "terminator", "kezd", "veg", "event", "esemeny"]


class Folyamatabra(Kinyero):
    tipus = "folyamatabra"

    # ==============================================================================================
    # 3. KINYERÉS
    # ==============================================================================================
    def abra(self, doc):
        """A dokumentum ábrája (minden lapja / oldala együtt) gráfként, a menet sorrendjében számozva."""
        m = doc.mind()
        alakzatok = list(m.folyamat_sorrend())
        kapcsolatok = [k for k in m.kapcsolatok() if k.forras is not None and k.cel is not None]
        if len(alakzatok) < 2 or not kapcsolatok:
            return []
        sz = {id(e): i for i, e in enumerate(alakzatok, start=1)}
        kapcsolatok = [k for k in kapcsolatok if id(k.forras) in sz and id(k.cel) in sz]
        ki = {}
        for k in kapcsolatok:
            ki.setdefault(sz[id(k.forras)], []).append(k)
        be = {sz[id(k.cel)] for k in kapcsolatok}

        def fajta(e, n):
            t = norm(f"{e.alakzat_tipus} {e.stilus or ''}")
            if any(x in t for x in DONTES_SABLON) or len(ki.get(n, [])) >= 2:
                return "dontes"
            if any(x in t for x in HATAR_SABLON) or n not in be or n not in ki:
                return "start" if n not in be else "vege" if n not in ki else "lepes"
            return "lepes"
        lepesek = [{"sorszam": n, "szoveg": e.szoveg, "fajta": fajta(e, n), "sav": e.sav or None}
                   for n, e in enumerate(alakzatok, start=1)]
        elek = [{"honnan": sz[id(k.forras)], "hova": sz[id(k.cel)], "felirat": (k.szoveg or "").strip()}
                for k in kapcsolatok]
        elek.sort(key=lambda x: (x["honnan"], x["hova"]))
        adat = {"lepesek": lepesek, "kapcsolatok": elek,
                "elagazasok": [{"lepes": n, "agak": [{"felirat": x["felirat"], "hova": x["hova"]}
                                                    for x in elek if x["honnan"] == n]}
                               for n in sorted(ki) if len(ki[n]) >= 2],
                "hurkok": _hurkok(lepesek, elek)}
        pdf = doc.formatum == "pdf"
        return [Jelolt(targy={}, ertek=adat, ertek_szoveg=szoveg(adat), szorzo=PDF_SZORZO if pdf else 1.0,
                       hely=("a PDF-be rajzolt ábra (a rajzból következtetve)" if pdf else "az ábra"))]

    bic_word = bic_abra = folyamatleiras = one_pager = felhasznaloi_kezikonyv = beallitasi_utmutato = abra

    def ellenoriz(self, doc, forras, jeloltek):
        if forras == "bic_abra" and doc.formatum == "vsdx" and not jeloltek:
            return ["Visio-ábra, de nincs benne legalább két, nyíllal összekötött alakzat"]
        kepek = sorted({b["tipus"] for b in getattr(doc, "beagyazasok", []) if "kép" in b["tipus"]})
        if forras == "bic_word" and not jeloltek and kepek:
            return [f"BIC Word export: a folyamatábra csak képként van benne ({', '.join(kepek)}), a szerkezete "
                    f"(sorrend, elágazás, hurok) nem olvasható ki belőle"]
        return []

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS — ha egy folyamatnak több ábrája van (pl. Visio és egy PDF-ábra a folyamatleírásban)
    # ==============================================================================================
    def elteresek(self, a, b):
        """A lépéseket a szövegük azonosítja (a sorszám nem számít):
          lépés csak az egyikben · hurok csak az egyikben                          -> nagy
          nyíl csak az egyikben · más a nyíl felirata · más a lépés sávja (szerepköre) -> kicsi"""
        na, nb = _nevek(a), _nevek(b)
        out = [nagy(f"„{na[n]}” lépés csak a tudáselem ábráján van") for n in na if n not in nb]
        out += [nagy(f"„{nb[n]}” lépés csak a másik ábrán van") for n in nb if n not in na]
        sava = {norm(l["szoveg"]): l.get("sav") for l in a["lepesek"]}
        for l in b["lepesek"]:
            k = norm(l["szoveg"])
            if k in sava and sava[k] and l.get("sav") and norm(sava[k]) != norm(l["sav"]):
                out.append(kicsi(f"„{l['szoveg']}”: más a sávja ({sava[k]} ↔ {l['sav']})"))
        ea, eb = _elek(a), _elek(b)
        ha, hb = _hurok_kulcsok(a), _hurok_kulcsok(b)
        for (x, y), f in ea.items():
            if x in nb and y in nb:
                if (x, y) not in eb:
                    out.append((nagy if (x, y) in ha else kicsi)(
                        f"„{na[x]}” → „{na[y]}”{' (hurok)' if (x, y) in ha else ''} csak a tudáselem ábráján van"))
                elif norm(f) != norm(eb[(x, y)]):
                    out.append(kicsi(f"„{na[x]}” → „{na[y]}”: más a felirata („{f}” ↔ „{eb[(x, y)]}”)"))
        for (x, y) in eb:
            if x in na and y in na and (x, y) not in ea:
                out.append((nagy if (x, y) in hb else kicsi)(
                    f"„{nb[x]}” → „{nb[y]}”{' (hurok)' if (x, y) in hb else ''} csak a másik ábrán van"))
        return out


def _hurkok(lepesek, elek):
    """A visszatérő nyilak (mélységi bejárás a kezdő lépésektől: a nyíl egy még „nyitott” lépésre mutat vissza)."""
    ki = {}
    for e in elek:
        ki.setdefault(e["honnan"], []).append(e["hova"])
    allapot, out = {}, []

    def bejar(n):
        allapot[n] = "nyitott"
        for m in ki.get(n, []):
            if allapot.get(m) == "nyitott":
                out.append({"honnan": n, "hova": m})
            elif m not in allapot:
                bejar(m)
        allapot[n] = "kesz"
    for l in lepesek:  # a menet sorrendjében: a kezdő lépések vannak elöl
        if l["sorszam"] not in allapot:
            bejar(l["sorszam"])
    return out


FAJTA_JEL = {"start": "(kezdet) ", "vege": "(vég) ", "dontes": "◇ ", "lepes": ""}


def szoveg(adat):
    """Megjelenítés: soronként egy lépés; alatta a nyilai, ha nem egyszerűen a következő lépésre mutat
    (elágazás, felirat, ugrás), a hurok jelölve."""
    nev = {l["sorszam"]: l["szoveg"] for l in adat["lepesek"]}
    hurok = {(h["honnan"], h["hova"]) for h in adat["hurkok"]}
    sorok = []
    for l in adat["lepesek"]:
        sorok.append(f"{l['sorszam']}. {FAJTA_JEL.get(l['fajta'], '')}{l['szoveg']}" + (f" — {l['sav']}" if l.get("sav") else ""))
        ki = [e for e in adat["kapcsolatok"] if e["honnan"] == l["sorszam"]]
        if len(ki) == 1 and ki[0]["hova"] == l["sorszam"] + 1 and not ki[0]["felirat"]:
            continue
        for e in ki:
            jel = "↺ vissza" if (e["honnan"], e["hova"]) in hurok else "→"
            sorok.append(f"    {e['felirat'] + ': ' if e['felirat'] else ''}{jel} {e['hova']}. {nev[e['hova']]}")
    return "\n".join(sorok)


def _nevek(adat):
    return {norm(l["szoveg"]): l["szoveg"] for l in adat["lepesek"]}


def _elek(adat):
    nev = {l["sorszam"]: norm(l["szoveg"]) for l in adat["lepesek"]}
    return {(nev[e["honnan"]], nev[e["hova"]]): e["felirat"] for e in adat["kapcsolatok"]}


def _hurok_kulcsok(adat):
    nev = {l["sorszam"]: norm(l["szoveg"]) for l in adat["lepesek"]}
    return {(nev[h["honnan"]], nev[h["hova"]]) for h in adat["hurkok"]}


# ==================================================================================================
# 5. HIBALISTA
# ==================================================================================================
HIBAK = {
    "elter": {"leiras": "A folyamatnak több ábrája van (pl. Visio és a folyamatleírásba rajzolt), és lényegesen "
                        "eltérnek: egy lépés vagy egy hurok csak az egyiken van. A tudáselem az elsőbbségi sorrendben "
                        "első forrásé: BIC Word export > BIC-ábra > folyamatleírás > egyéb."},
    "kis_elteres": {"leiras": "A folyamatnak több ábrája van, ugyanazokkal a lépésekkel, de egy nyíl, egy nyílfelirat "
                              "vagy egy lépés sávja (szerepköre) eltér."},
}
