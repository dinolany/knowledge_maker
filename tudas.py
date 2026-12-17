"""Tudáselemek feloldása: jelöltek -> választott érték + megbízhatóság + hibalista.

A szabályokat típusonként a kinyerő fájl írja le (kinyerok/<típus>.py: források prioritási sorrendben, szorzóval,
és az összehasonlítás: elteresek()); a hibakezelés menete és a hibaesetek a sablon kinyerőben
(kinyerok/_sablon.py) vannak, minden típusra ugyanúgy; lásd load_registry.
Ez a modul csak végrehajtja őket. Senkinek nem küld semmit: a hibalistát az LLM és a Power Automate dolgozza fel.

Minden frissítés (extract.py) után lefut, ugyanabban a tranzakcióban:
  bemenet:  folyamat           a folyamatlista (a Process Landscape mappaszerkezetéből): a tudáselemek horgonya
            tudaselem_jelolt   (az extract.py tölti: minden forrás minden talált értéke)
  kimenet:  tudaselem          folyamatonként és típusonként a választott érték (ha nincs jelölt: nincs tudáselem,
                               csak 'hianyzik' a hibalistán)
            tudaselem_hiba     a tudáselemek hibalistája (a pillanatnyi állapot: ami megszűnt, törlődik;
                               ami megmaradt, megtartja az azonosítóját és az 'eszlelve' dátumát)
            dokumentaltsag     folyamatonként: a kinyerők forrásdokumentumai közül melyik van meg, és melyik
                               hiánya miatt hány tudáselem nem kereshető (ezek nem kerülnek a hibalistára)

Áttekintés (a szabályzatok és folyamatleírások minőségéről):
  py tudas.py                       lefedettség típusonként + hibalista
  py tudas.py --json                ugyanez gépi formában (Power Automate)
  py tudas.py --matrix dok.csv      a dokumentáltsági mátrix Excelben megnyitható CSV-be
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from common import norm  # noqa: F401
from eszkoztar.folyamatlista import folyamat_kulcs, mappa_folyamata, nev_kulcs
from eszkoztar.objektumlista import fajl_szabalyzata

HERE = Path(__file__).parent
REGISTRY_PATH = HERE / "tudaselemek.json"

def load_registry(path=REGISTRY_PATH, kapcsolok=None):
    """A tudáselem-definíció összerakva.
      tudaselemek.json        a bekapcsolt típusok listája + a dokumentumforrások (melyik dokumentumtípus, melyik dátum)
      kinyerok/<típus>.py     a típus teljes leírása: DEFINICIO (megnevezés, tárgy, forma), FORRASOK (sorrend,
                              szorzó), HIBAK (csak az eltérő szövegek; az esetek és súlyosságuk:
                              kinyerok/_sablon.py), ELLENORZESEK
    Eredmény: reg["forrasok"] a JSON-ból, reg["tipusok"][kód] = a típus leírása (lásd tipus_definicio).
    kapcsolok: {típuskód: bool}, a vezerlo.json "kinyerok" része (alapból onnan); a kikapcsolt típus kimarad, és
    az a más típusnál lévő ellenőrzés is, amely vele vetne össze."""
    reg = json.load(open(path, encoding="utf-8"))
    from eszkoztar.kategoria import alap_szabalyok
    nevek = {k["kod"]: k["nev"] for k in alap_szabalyok()["kategoriak"]}  # a dokumentumtípus neve mindenhol a kategóriáé
    for kod, f in reg["forrasok"].items():
        if kod == f["dokumentum_tipus"] and kod in nevek:
            f["megnevezes"] = nevek[kod]
    if kapcsolok is None:
        from eszkoztar.vezerlo import betolt
        kapcsolok = betolt()["kinyerok"]
    ismeretlen = set(kapcsolok) - set(reg["tipusok"])
    if ismeretlen:
        raise ValueError(f"vezerlo.json, kinyerok: nincs ilyen kinyerő: {', '.join(sorted(ismeretlen))} "
                         f"(lehet: {', '.join(reg['tipusok'])})")
    ki = {k for k in reg["tipusok"] if not kapcsolok.get(k, True)}
    tipusok = {kod: tipus_definicio(kod, reg) for kod in reg["tipusok"] if kod not in ki}
    for t in tipusok.values() if ki else ():
        t["ellenorzesek"] = {e: x for e, x in t["ellenorzesek"].items() if x.get("osszevetve") not in ki}
    return {**reg, "tipusok": tipusok}


def tipus_definicio(kod, reg):
    """Egy típus leírása a kinyerőjéből (kinyerok/<kód>.py). A FORRASOK listából lesz a 'forrasok' (nevek,
    prioritási sorrendben) és a 'forras_beallitas' (forrásonként: megbizhatosag = szorzo)."""
    import importlib
    try:
        mod = importlib.import_module(f"kinyerok.{kod}")
    except ModuleNotFoundError as e:
        raise RuntimeError(f"A(z) '{kod}' tudáselem-típushoz nincs kinyerő: kinyerok/{kod}.py ({e})") from e
    hiany = [n for n in ("DEFINICIO", "FORRASOK") if not hasattr(mod, n)]
    if hiany:
        raise RuntimeError(f"kinyerok/{kod}.py: hiányzik: {', '.join(hiany)}")
    forrasok, beallitas = [], {}
    for f in mod.FORRASOK:
        nev = f["forras"]
        if nev not in reg["forrasok"]:
            raise RuntimeError(f"kinyerok/{kod}.py, FORRASOK: ismeretlen forrás: '{nev}' "
                               f"(a tudaselemek.json 'forrasok' része sorolja fel: {', '.join(reg['forrasok'])})")
        if f.get("szorzo") is None:
            raise RuntimeError(f"kinyerok/{kod}.py, FORRASOK: a(z) '{nev}' forrásnak nincs szorzója")
        ismeretlen = set(f) - {"forras", "szorzo", "kotelezo"}
        if ismeretlen:
            raise RuntimeError(f"kinyerok/{kod}.py, FORRASOK: a(z) '{nev}' forrásnál ismeretlen beállítás: "
                               f"{', '.join(sorted(ismeretlen))} (csak 'forras', 'szorzo' és 'kotelezo' lehet)")
        forrasok.append(nev)
        # kotelezo=False: a forrásdokumentumban nem kötelező az adat (pl. RACI a folyamatleírásban): ha nincs benne,
        # az nem 'hianyzik', a dokumentum hiánya nem dokumentációs hiány, és nem oszlop a dokumentáltsági mátrixban
        beallitas[nev] = {"megbizhatosag": f["szorzo"], "kotelezo": f.get("kotelezo", True)}
    from kinyerok._sablon import Kinyero, hiba_definiciok  # a hibaesetek a sablon kinyerőből, egységesen
    gyujto = any(isinstance(c, type) and issubclass(c, Kinyero) and c.tipus == kod and c.GYUJTO for c in vars(mod).values())
    return {**mod.DEFINICIO, "forrasok": forrasok, "forras_beallitas": beallitas, "gyujto": gyujto,
            "hibak": hiba_definiciok(kod, getattr(mod, "HIBAK", {})), "ellenorzesek": getattr(mod, "ELLENORZESEK", {}),
            "kartya_hibak": getattr(mod, "KARTYA_HIBAK", {})}


# ---------- feloldás ----------

def _kis(s):
    """Kisbetűs kezdés a mondat közepére; a rövidítés (pl. „BIC”) marad."""
    return s if s[:2].isupper() else s[:1].lower() + s[1:]


def _fmt(template, **kw):
    return template.format_map(defaultdict(lambda: "?", {k: (v if v not in (None, "") else "?") for k, v in kw.items()}))


# ---------- források: a közös leírás + a típus saját beállításai ----------

def forras_def(reg, tdef, forras):
    """Egy forrás leírása ennél a típusnál: a közös 'forrasok' leírás + a típus beállítása (megbízhatóság = szorzó)."""
    return {**reg["forrasok"][forras], **tdef.get("forras_beallitas", {}).get(forras, {})}


# ---------- tárgy: a definíció "targy" része alapján ----------

def targy_megnevezes(tdef, targy):
    """A tárgy emberi olvasásra. A hiányzó mezők kimaradnak (a kiürült zárójellel együtt)."""
    sablon = tdef["targy"]["megnevezes"]
    txt = sablon.format_map(defaultdict(str, {k: v or "" for k, v in targy.items()}))
    txt = re.sub(r"\(\s*(?:,\s*)*\)", "", txt)
    return re.sub(r"\s+", " ", re.sub(r"\(\s*,\s*|,\s*\)", lambda m: "(" if "(" in m.group(0) else ")", txt)).strip()


def targy_ellenoriz(tipus_kod, tdef, targy):
    """Hibaüzenet, ha a kinyerő által adott tárgy nem felel meg a definíciónak (különben None)."""
    t = tdef["targy"]
    if not isinstance(targy, dict):
        return f"a tárgy legyen dict a {list(t['mezok'])} mezőkkel, nem {type(targy).__name__}"
    ismeretlen = [m for m in targy if m not in t["mezok"]]
    if ismeretlen:
        return f"ismeretlen tárgymező(k): {', '.join(ismeretlen)} (a definícióban: {', '.join(t['mezok'])})"
    return None


def _jelolt_info(c):
    """Egy jelölt a hibalistában: honnan, hol, mit mond."""
    return {"forras": c["forras"], "fajl": c["fajl"], "hely": c["hely"], "datum": c["datum"],
            "targy": c["targy"], "ertek_szoveg": c["ertek_szoveg"], "ertek": c["ertek"],
            "megbizhatosag": c["megbizhatosag"]}


# ---------- megbízhatóság: mennyire hihető a tudáselem értéke ----------
# A SORREND (FORRASOK) dönti el, melyik jelölt lesz a tudáselem; a MEGBÍZHATÓSÁG (0–1) azt, mennyire hihető.
# A kettő külön: egy gyengébb forrás nem nyer, de ha egyezik a választottal, megerősíti.

def megbizhatosag_szamitas(alap, tobbi):
    """A tudáselem megbízhatósága.
    alap: a választott jelölt megbízhatósága (forrás-szorzó × kinyerési szorzó)
    tobbi: [(a többi jelölt megbízhatósága, egyezés), ...], egyezés: egyezik | kis_elteres | elter | nincs_osszevetes
      egyezik  -> független megerősítés: 1 − (1 − m)(1 − b)  (két 0.5-ös egyező forrásból 0.75)
      elter    -> gyengítés: m − b·(1 − m)  (a 100%-os forrás nem gyengül; minél bizonytalanabb a választott,
                  és minél erősebb az ellentmondó forrás, annál inkább)
      kis_elteres, nincs_osszevetes -> nem változtat
    Előbb a megerősítések, aztán az ellentmondások számítanak."""
    m = alap or 0.0
    for b, e in tobbi:
        if e == "egyezik":
            m = 1 - (1 - m) * (1 - (b or 0))
    for b, e in tobbi:
        if e == "elter":
            m = m - (b or 0) * (1 - m)
    return round(min(1.0, max(0.0, m)), 3)


def megbizhatosagi_szint(reg, m):
    """biztos | valoszinu | bizonytalan, a tudaselemek.json megbizhatosagi_szintek küszöbei szerint."""
    k = reg.get("megbizhatosagi_szintek", {})
    if m is None:
        return None
    if m >= k.get("biztos", 0.8):
        return "biztos"
    return "valoszinu" if m >= k.get("valoszinu", 0.5) else "bizonytalan"


def jelolt_folyamata(r, folyamatlista, by_nev, egy_folyamatrol):
    """Melyik folyamathoz tartozik a jelölt (vagy None):
      1. a dokumentuma egy folyamat mappájában van, és a dokumentum egy folyamatról szól -> ahhoz
      2. különben a folyamat neve alapján (a sorszám, kisbetű, ékezet nem számít)"""
    mf = mappa_folyamata(r["fajl"], folyamatlista)
    if mf and egy_folyamatrol:
        return mf
    talalt = by_nev.get(r["parositas"] or "", [])
    if mf in talalt:
        return mf
    return talalt[0] if talalt else None


def horgony(t):
    """Mihez tartoznak a típus tudáselemei: "folyamat" (Process Landscape) | "szabalyzat" (BIR); kinyerok/_targyak.py."""
    return t["targy"].get("horgony", "folyamat")


def legfrissebb_valtozat(fajlok, fejlec_datum):
    """A szabályzat dokumentumai közül a legkésőbb hatályba lépő (ugyanaz Wordben és PDF-ben: mindkettő). Üres, ha egyikben
    sincs hatályba lépési dátum: akkor a jelöltek sorrendje (a fájl dátuma) dönt."""
    d = {f: _date_key(fejlec_datum.get(f)) for f in fajlok}
    return {f for f, k in d.items() if k and k == max(d.values())}


def szabalyzatlista(con):
    """A szabályzatok (SZ, UT, IE): a BIR-es tudáselemek horgonyai."""
    return [dict(zip(("kulcs", "tipus", "azonosito", "nev", "mappa", "gyoker"), r)) for r in
            con.execute("SELECT kulcs, tipus, azonosito, nev, mappa, gyoker FROM szabalyzat ORDER BY mappa")]


def resolve(con, reg=None):
    """A jelöltekből újraszámolja a tudaselem táblát és a hibalistát. A hívó tranzakcióján belül fut.

    A horgony a FOLYAMATLISTA (a 'folyamat' tábla, a Process Landscape mappaszerkezetéből; eszkoztar/folyamatlista.py).
    A szabályzatos típusoknál (kinyerok/_targyak.py SZABALYZAT) ugyanígy a 'szabalyzat' tábla (SZ, UT, IE mappák).
    Típusonként, minden folyamatra (szabályzatra):
      1. a jelöltek a folyamatukhoz kerülnek (jelolt_folyamata); ami sehova sem kerül: nem_parositott
      2. a folyamat jelöltjei (amelyeknek van értékük):
           nincs egy sem   -> nincs tudáselem; hibalista: hianyzik
           egy van         -> az a tudáselem
           több van        -> a tudáselem a FORRASOK sorrendjében első forrásé (azonos forrásnál a frissebbé);
                              a többit a sablon kinyerő osszevet()-je hasonlítja hozzá (a kinyerő elteresek()
                              szerint): elter (nagy) · kis_elteres (kicsi) · tobb_jelolt (info)
      3. csak a típus bekapcsolt hibaesete kerül a hibalistára (kinyerok/_sablon.py ALAP_HIBAK + a kinyerő HIBAK)
    Végül, amikor már minden tudáselem megvan:
      4. ellenőrzések: a típus ELLENORZESEK része szerint a tudáselemet vagy a jelöltjeit összeveti
         egy másik típusú tudáselemmel ugyanannál a folyamatnál (pl. a lépéseket a szereplőkkel)"""
    reg = reg or load_registry()
    from extract import load_kinyerok  # körkörös import elkerülése
    kinyerok = load_kinyerok(reg)
    folyamatlista = [dict(zip(("azonosito", "nev", "terulet", "mappa"), r))
                     for r in con.execute("SELECT azonosito, nev, terulet, mappa FROM folyamat ORDER BY mappa")]
    szabalyzatok = szabalyzatlista(con)
    kornyezet = {"fajlok": [r[0] for r in con.execute("SELECT fajl FROM forrasfajl ORDER BY fajl")], "szabalyzatok": szabalyzatok}
    by_nev = defaultdict(list)
    for f in folyamatlista:
        f["kulcs"] = folyamat_kulcs(f)
        by_nev[nev_kulcs(f["nev"])].append(f)
    cur = con.execute("SELECT j.*, d.fajl FROM tudaselem_jelolt j "
                      "JOIN forrasdokumentum d ON d.id = j.dokumentum_id ORDER BY j.id")
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur]
    # duplikátumok: ugyanaz a tartalom több fájlban -> csak a legkönnyebben olvashatót dolgozzuk fel
    # (eszkoztar/duplikatum.py); a többi jelöltjei nem számítanak
    from eszkoztar.duplikatum import duplikatumok
    dup = duplikatumok([{"fajl": f, "ujj": json.loads(u) if u else None, "rang": r or 5, "datum": d,
                         "mappaban": mappa_folyamata(f, folyamatlista + szabalyzatok) is not None,
                         "datum_fejlecbol": df == "fejléc", "verzio": v}
                        for f, u, r, d, df, v in con.execute("SELECT fajl, ujjlenyomat, olvashatosag, datum, datum_forras, "
                                                             "verzio FROM forrasdokumentum")])
    con.execute("UPDATE forrasdokumentum SET duplikatum = NULL")
    con.executemany("UPDATE forrasdokumentum SET duplikatum=? WHERE fajl=?", [(k, f) for f, k in dup.items()])
    rows = [r for r in rows if r["fajl"] not in dup]
    for r in rows:
        r["ertek"] = json.loads(r["ertek"]) if r["ertek"] else None
        r["targy"] = json.loads(r["targy"])
    con.execute("DELETE FROM tudaselem")
    con.execute("UPDATE tudaselem_jelolt SET tudaselem_kulcs = NULL, egyezes = NULL")
    # a forrásdokumentumok folyamatonként (a folyamat mappájában lévők; a név szerint kapcsolódók a jelöltjeikkel)
    dokumentumok = defaultdict(lambda: defaultdict(set))  # folyamat kulcs -> dokumentumtípus -> {fájl}
    # a nagy fájl, amelynek csak az elejét néztük: ad kontaktot, hivatkozást, de abból, hogy más nincs meg, nem következik hiány
    r = con.execute("SELECT ertek FROM meta WHERE kulcs='csak_eleje'").fetchone()
    csak_eleje = set(json.loads(r[0])) if r else set()
    for fajl, dtipus in con.execute("SELECT fajl, dokumentum_tipus FROM forrasdokumentum WHERE duplikatum IS NULL"):
        f = mappa_folyamata(fajl, folyamatlista)
        f = f or fajl_szabalyzata(fajl, szabalyzatok)
        if f and fajl not in csak_eleje:
            for t in (dtipus or "").split("+"):  # a hibrid mindegyik típusának dokumentuma
                dokumentumok[f["kulcs"]][t].add(fajl)
    hianyok = defaultdict(lambda: defaultdict(lambda: {"nem_kereshetok": [], "gyengebb": []}))
    elvart = set(forras_dokumentumtipusok(reg))  # a mátrix oszlopai (a nem gyűjtő típusok forrásai)
    fejlec_datum = dict(con.execute("SELECT fajl, datum FROM forrasdokumentum WHERE datum_forras = 'fejléc' AND datum IS NOT NULL"))
    hibak = {}
    tudaselemek = {}  # kulcs -> a feloldott tudáselem (az ellenőrzésekhez)

    for tipus_kod, t in reg["tipusok"].items():
        order, szabalyzatos = t["forrasok"], horgony(t) == "szabalyzat"
        birtokos = t.get("birtokos", t["megnevezes"].lower())
        esetek = t.get("hibak", {})
        kinyero = kinyerok[tipus_kod]
        fdef = {f: forras_def(reg, t, f) for f in order}
        trows = [r for r in rows if r["tipus"] == tipus_kod and r["forras"] in fdef]

        def hiba(eset, key, kulcs, targy, megnev, fajl, jeloltek, sulyossag=None, **kw):
            """Felvesz egy hibát a listára, ha az eset szerepel a típus HIBAK részében."""
            if eset not in esetek:
                return
            kw = {k: v.replace("\n", "; ") if isinstance(v, str) else v for k, v in kw.items()}  # egysoros szöveg
            hibak[key] = {
                "tudaselem_kulcs": kulcs, "tipus": tipus_kod, "eset": eset,
                "targy": json.dumps(targy, ensure_ascii=False), "targy_megnevezes": megnev, "dokumentum": fajl,
                "szoveg": _fmt(esetek[eset]["szoveg"], **{**targy, "targy": megnev, "fajl": fajl,
                                                          "tipus_birtokos": birtokos,
                                                          "tipus_megnevezes": _kis(t["megnevezes"]), **kw}),
                "jeloltek": json.dumps([_jelolt_info(c) for c in jeloltek], ensure_ascii=False),
                "sulyossag": sulyossag or esetek[eset].get("sulyossag", "nagy")}

        # 1. a jelöltek a folyamatukhoz
        nevek = defaultdict(set)  # dokumentum -> hány folyamatról ad jelöltet ennél a típusnál
        for r in trows:
            nevek[r["dokumentum_id"]].add(r["parositas"])
        helyek = defaultdict(list)
        for r in trows:
            if szabalyzatos:
                f = fajl_szabalyzata(r["fajl"], szabalyzatok)
                if f is None and not any(r["fajl"].startswith(sz["gyoker"] + "/") for sz in szabalyzatok):
                    continue  # szabályzat (másolat) a BIR mappán kívül, pl. egy folyamat csatolmányai közt: nem hiba
            else:
                f = jelolt_folyamata(r, folyamatlista, by_nev, len(nevek[r["dokumentum_id"]]) == 1)
            if f is None:
                hiba("nem_parositott", f"nem_parositott|{tipus_kod}|{r['fajl']}|{r['parositas']}", None, r["targy"],
                     r["targy_megnevezes"], r["fajl"], [r])
                continue
            kulcs = f"{tipus_kod}|{f['kulcs']}"
            helyek[kulcs].append(r)
            if r["fajl"] not in csak_eleje:
                dokumentumok[f["kulcs"]][fdef[r["forras"]]["dokumentum_tipus"]].add(r["fajl"])
            con.execute("UPDATE tudaselem_jelolt SET tudaselem_kulcs=? WHERE id=?", (kulcs, r["id"]))

        # 2. folyamatonként / szabályzatonként: nincs / egy / több jelölt
        for f in szabalyzatok if szabalyzatos else folyamatlista:
            kulcs = f"{tipus_kod}|{f['kulcs']}"
            targy = {"folyamat": f["nev"], "folyamat_azonosito": f["azonosito"], "terulet": f.get("terulet")}
            if szabalyzatos:  # az SZ-nél az "sz" forrás az elsődleges, az UT-nál az "ut", ...
                sajat = [x for x in t["forrasok"] if fdef[x].get("horgony") == f["tipus"]]
                if not sajat:  # ennél a fajtánál nem keressük (pl. melléklet csak az SZ-nél)
                    continue
                order = sajat + [x for x in t["forrasok"] if x not in sajat]
                targy = {"szabalyzat": f["nev"], "szabalyzat_azonosito": f["azonosito"] if f["azonosito"] != f["nev"] else None,
                         "szabalyzat_tipus": f["tipus"]}
            targy = {k: v for k, v in targy.items() if v}
            megnev = targy_megnevezes(t, targy)
            cs = sorted((c for c in helyek[kulcs] if c["ertek"]),
                        key=lambda c: (order.index(c["forras"]), -(c["megbizhatosag"] or 0), -_date_key(c["datum"])))
            dok = dokumentumok[f["kulcs"]]
            if szabalyzatos:  # csak a hatályos (a legkésőbb hatályba lépő) változat számít; ha abban nincs, a régié nem pótolja
                friss = legfrissebb_valtozat({d for x in sajat for d in dok.get(fdef[x]["dokumentum_tipus"], ())}, fejlec_datum)
                if friss:
                    cs = sorted(cs, key=lambda c: c["fajl"] not in friss) if any(c["fajl"] in friss for c in cs) else []
            megvan = [x for x in order if dok.get(fdef[x]["dokumentum_tipus"])]
            kotelezo = [x for x in (sajat if szabalyzatos else order) if fdef[x].get("kotelezo", True)]
            hiany = hianyok[f["kulcs"]]
            if not cs and not set(megvan) & set(kotelezo):  # nincs miben keresni: dokumentációs hiány, nem a tudáselem hibája
                for x in ([] if t.get("opcionalis") else kotelezo):  # opcionális típus (pl. RACI): nem hiány
                    if fdef[x]["dokumentum_tipus"] in elvart:
                        hiany[fdef[x]["dokumentum_tipus"]]["nem_kereshetok"].append(tipus_kod)
                continue
            if not cs:  # van forrásdokumentum, de nincs benne az adat (vagy a kinyerő nem találja)
                hiba("hianyzik", f"hianyzik|{kulcs}", kulcs, targy, megnev, f["mappa"], [],
                     forrasok=", ".join(_kis(fdef[x]["megnevezes"]) for x in kotelezo),
                     dokumentumok=", ".join(sorted({d for x in megvan if x in kotelezo
                                                    for d in dok[fdef[x]["dokumentum_tipus"]]})))
                continue
            if t.get("gyujto"):  # gyűjtő típus: elemenként egy tudáselem, választás és összevetés nélkül
                if kinyero.EGY_DOKUMENTUM:
                    cs = egy_dokumentum(kinyero, cs, hiba, kulcs, targy, megnev, fdef)
                _gyujto_tudaselem(con, reg, tudaselemek, kinyero, kulcs, tipus_kod, targy, megnev, cs, {**kornyezet, "horgony": f})
                continue
            for x in order[:order.index(cs[0]["forras"])]:  # jobb forrás lenne, de a dokumentuma hiányzik
                if x in kotelezo and not dok.get(fdef[x]["dokumentum_tipus"]):
                    hiany[fdef[x]["dokumentum_tipus"]]["gyengebb"].append(tipus_kod)
            best = cs[0]
            allapot = "megbizhato" if best["forras"] == order[0] else "potolt"
            # a többi jelölt a választotthoz mérve (a sablon kinyerő egységes menete, kinyerok/_sablon.py):
            # mi nem egyezik pontosan, súlyossággal; ebből az egyezés és a megbízhatóság
            ossz = kinyero.osszevet(best["ertek"], [c["ertek"] for c in cs[1:]]) if len(cs) > 1 else None
            egyezes = [("nincs_osszevetes" if not kinyero.OSSZEHASONLITAS else
                        "elter" if any(x["sulyossag"] == "nagy" for x in d) else
                        "kis_elteres" if d else "egyezik") for d in (ossz["elteresek"] if ossz else [])]
            con.executemany("UPDATE tudaselem_jelolt SET egyezes=? WHERE id=?",
                            [("valasztott", best["id"])] + [(e, c["id"]) for c, e in zip(cs[1:], egyezes)])
            megb = megbizhatosag_szamitas(best["megbizhatosag"],
                                          [(c["megbizhatosag"], e) for c, e in zip(cs[1:], egyezes)])
            tudaselemek[kulcs] = {
                "kulcs": kulcs, "tipus": tipus_kod, "targy": targy, "megnevezes": megnev,
                "ertek": best["ertek"], "ertek_szoveg": best["ertek_szoveg"], "forras": best["forras"],
                "fajl": best["fajl"], "hely": best["hely"], "datum": best["datum"],
                "megbizhatosag": megb, "jeloltek": cs}
            con.execute("INSERT INTO tudaselem (kulcs, tipus, targy, targy_megnevezes, ertek, ertek_szoveg, forras, "
                        "forras_fajl, forras_hely, forras_datum, megbizhatosag, szint, allapot, jeloltek) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (kulcs, tipus_kod, json.dumps(targy, ensure_ascii=False), megnev,
                         json.dumps(best["ertek"], ensure_ascii=False), best["ertek_szoveg"], best["forras"],
                         best["fajl"], best["hely"], best["datum"], megb, megbizhatosagi_szint(reg, megb),
                         allapot, len(cs)))
            fb = fdef[best["forras"]]
            if allapot == "potolt":
                hiba("potolt", f"potolt|{kulcs}", kulcs, targy, megnev, best["fajl"], cs,
                     forras=_kis(fb["megnevezes"]), datum_megnevezes=fb["datum_megnevezes"],
                     datum=best["datum"], ertek=best["ertek_szoveg"])
            if ossz:
                osszevetes_hibaja(ossz, cs, hiba, kulcs, targy, megnev, fdef)

    _ellenorzesek(reg, kinyerok, tudaselemek, hibak)
    _kartyak(con, reg, kinyerok, tudaselemek, hibak, kornyezet)
    _sync_hibak(con, hibak)
    _dokumentaltsag(con, reg, folyamatlista, dokumentumok, hianyok)


def osszevetes_hibaja(ossz, cs, hiba, kulcs, targy, megnev, fdef):
    """A sablon kinyerő osszevet() eredménye a hibalistára. cs: a jelöltek, az első a választott."""
    best = cs[0]
    eltero = [(c, d) for c, d in zip(cs[1:], ossz["elteresek"]) if d]
    kozos = dict(ertek=best["ertek_szoveg"], forras=_kis(fdef[best["forras"]]["megnevezes"]), forras_fajl=best["fajl"],
                 darab=len(cs))
    if ossz["eset"] == "tobb_jelolt":
        hiba("tobb_jelolt", f"tobb_jelolt|{kulcs}", kulcs, targy, megnev, cs[1]["fajl"], cs, sulyossag=ossz["sulyossag"],
             tovabbi="; ".join(f"{_kis(fdef[c['forras']]['megnevezes'])} ({c['fajl']})" for c in cs[1:]), **kozos)
        return
    elteresek = " | ".join(f"{_kis(fdef[c['forras']]['megnevezes'])} ({c['fajl']}, {c['datum'] or '?'}): "
                           + "; ".join(f"[{x['sulyossag']}] {x['leiras']}" for x in d) for c, d in eltero)
    hiba(ossz["eset"], f"elter|{kulcs}", kulcs, targy, megnev, eltero[0][0]["fajl"], [best] + [c for c, _ in eltero],
         sulyossag=ossz["sulyossag"], elteresek=elteresek, **kozos)


def egy_dokumentum(kinyero, cs, hiba, kulcs, targy, megnev, fdef):
    """Gyűjtő típus, EGY_DOKUMENTUM: a jelöltek közül csak a legjobb dokumentuméi maradnak (cs rendezett: az első az); a
    többi dokumentumot (pl. régi változat a mappában) dokumentumonként összeveti vele, az eltérés a hibalistára kerül."""
    dok = {}
    for c in cs:
        dok.setdefault(c["fajl"], []).append(c)
    egyben = [{**x[0], "ertek": [e for c in x for e in c["ertek"]], "ertek_szoveg": "; ".join(c["ertek_szoveg"] for c in x)}
              for x in dok.values()]
    if len(egyben) > 1:
        osszevetes_hibaja(kinyero.osszevet(egyben[0]["ertek"], [x["ertek"] for x in egyben[1:]]), egyben, hiba, kulcs,
                          targy, megnev, fdef)
    return dok[cs[0]["fajl"]]


def _kartyak(con, reg, kinyerok, tudaselemek, hibak, kornyezet):
    """Folyamatokon átívelő entitáskártyák (pl. kontaktkártya): a gyűjtő típus kinyerőjének kartyak() metódusa a
    folyamatonkénti elemekből kártyákat fésül (melyik ugyanaz, egységes megnevezés, folyamatonként a szerep), és
    a KARTYA_HIBAK eseteit adja a hibalistára. Az eredmény az entitas_kartya táblába kerül.
    Ha egy típus más típus kártyájába gyűjt (DEFINICIO "kartya", pl. BIR gazda -> folyamatkontakt), az elemei annak a
    kártyáiba kerülnek: ugyanaz a személy egy kártya, akár folyamat kontaktja, akár szabályzat gazdája.
    A hivatkozott szabályzatok kártyái (kinyerok/_szabalyzatkartya.py) is itt készülnek."""
    con.execute("DELETE FROM entitas_kartya")
    gazdaja = {k: t["kartya"] if t.get("kartya") in reg["tipusok"] else k for k, t in reg["tipusok"].items()}
    for tipus_kod, t in reg["tipusok"].items():
        kinyero = kinyerok[tipus_kod]
        if not hasattr(kinyero, "kartyak") or gazdaja[tipus_kod] != tipus_kod:
            continue
        elemek = [{"tudaselem": e["kulcs"], "folyamat": e["kulcs"].split("|", 2)[1], "folyamat_nev": e["megnevezes"],
                   "ertek": e["ertek"], "megbizhatosag": e.get("megbizhatosag")}
                  for e in tudaselemek.values() if gazdaja[e["tipus"]] == tipus_kod]
        kartyak, talalt = kinyero.kartyak(elemek, *([kornyezet] if getattr(kinyero, "KARTYA_KORNYEZET", False) else []))
        for k in kartyak:
            con.execute("INSERT INTO entitas_kartya (kulcs, tipus, megnevezes, adatok) VALUES (?,?,?,?)",
                        (f"{tipus_kod}|{k['kulcs']}", tipus_kod, k["megnevezes"],
                         json.dumps(k["adatok"], ensure_ascii=False)))
            # a kártya egységes neve minden folyamatnál a tudáselemben is ("kartya_nev"): a szöveg (lista, kimenet)
            # ezt mutatja; a forrás saját elnevezése az elem előfordulásaiban marad
            for fo in k["adatok"].get("folyamatok", []):
                te = tudaselemek.get(fo["tudaselem"])
                if te:
                    te["ertek"] = {**te["ertek"], "kartya_nev": k["megnevezes"]}
                    te["ertek_szoveg"] = kinyerok[te["tipus"]].elem_szoveg(te["ertek"])
                    con.execute("UPDATE tudaselem SET ertek=?, ertek_szoveg=? WHERE kulcs=?",
                                (json.dumps(te["ertek"], ensure_ascii=False), te["ertek_szoveg"], te["kulcs"]))
        esetek = t.get("kartya_hibak", {})
        for h in talalt:
            d = esetek[h["eset"]]
            hibak[f"{h['eset']}|{tipus_kod}|{h['kulcs']}"] = {
                "tudaselem_kulcs": h["tudaselem"], "tipus": tipus_kod, "eset": h["eset"],
                "targy": json.dumps({}, ensure_ascii=False), "targy_megnevezes": h["targy_megnevezes"],
                "dokumentum": None, "szoveg": _fmt(d["szoveg"], **h), "jeloltek": "[]", "sulyossag": d["sulyossag"]}


def _gyujto_tudaselem(con, reg, tudaselemek, kinyero, kulcs, tipus_kod, targy, megnev, cs, kornyezet):
    """Gyűjtő típus (kinyerok/_sablon.py GYUJTO): EGY ELEM = EGY TUDÁSELEM (pl. egy kontakt, egy hivatkozás).
    Az elemek a folyamat összes jelöltjéből jönnek (egyesit(): ugyanaz az elem egyszer, a dokumentumaival);
    kulcs: "<típus>|<folyamat>|<elem_kulcs>". Forrás: az első dokumentum, amelyben az elem szerepel."""
    for elem in kinyero.egyesit([(c["ertek"], c["fajl"], c["hely"]) for c in cs]):
        ek = f"{kulcs}|{kinyero.elem_kulcs(elem)}"
        if ek in tudaselemek:
            continue
        sajat = [c for c in cs if c["fajl"] in elem["dokumentumok"]] or cs
        best = sajat[0]
        elem = kinyero.kiegeszit(elem, {**kornyezet, "dokumentum": best["fajl"]})
        szoveg = kinyero.elem_szoveg(elem)
        tudaselemek[ek] = {
            "kulcs": ek, "tipus": tipus_kod, "targy": targy, "megnevezes": megnev, "ertek": elem,
            "ertek_szoveg": szoveg, "forras": best["forras"], "fajl": best["fajl"], "hely": best["hely"],
            "datum": best["datum"], "jeloltek": sajat,
            "megbizhatosag": kinyero.elem_megbizhatosag(elem, max(c["megbizhatosag"] or 0 for c in sajat))}
        con.execute("INSERT INTO tudaselem (kulcs, tipus, targy, targy_megnevezes, ertek, ertek_szoveg, forras, "
                    "forras_fajl, forras_hely, forras_datum, megbizhatosag, szint, allapot, jeloltek) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (ek, tipus_kod, json.dumps(targy, ensure_ascii=False), megnev,
                     json.dumps(elem, ensure_ascii=False), szoveg, best["forras"], best["fajl"], best["hely"],
                     best["datum"], tudaselemek[ek]["megbizhatosag"],
                     megbizhatosagi_szint(reg, tudaselemek[ek]["megbizhatosag"]), "megbizhato",
                     len(elem["elofordulasok"])))


DOKUMENTUMTIPUS_SORREND = ["bic_word", "folyamatleiras", "one_pager", "bic_abra", "raci", "felhasznaloi_kezikonyv",
                           "beallitasi_utmutato"]  # a mátrix oszlopai


def dokumentumtipus_nev(reg, d):
    if "+" in (d or ""):  # hibrid dokumentum
        return " + ".join(dokumentumtipus_nev(reg, x) for x in d.split("+"))
    for fd in reg["forrasok"].values():
        if fd["dokumentum_tipus"] == d:
            return fd["megnevezes"]
    from eszkoztar.kategoria import tipus_nev
    return tipus_nev(d) if d else ""


def forras_dokumentumtipusok(reg):
    """A kinyerők forrásdokumentum-típusai (a mátrix oszlopai): {dokumentumtípus: megnevezés}, a FORRASOK sorrendjében.
    A gyűjtő típusok (pl. kontaktok: a folyamat minden dokumentumából) forrásai nem oszlopok: egyik dokumentum
    hiánya sem teszi őket nem kereshetővé."""
    out = {}
    for t in reg["tipusok"].values():
        if t.get("gyujto") or horgony(t) != "folyamat":
            continue
        for x in t["forrasok"]:
            if not t["forras_beallitas"][x].get("kotelezo", True):  # nem kötelező forrás: nem oszlop
                continue
            fd = reg["forrasok"][x]
            out.setdefault(fd["dokumentum_tipus"], fd["megnevezes"])
    return out


def _dokumentaltsag(con, reg, folyamatlista, dokumentumok, hianyok):
    """A dokumentáltsági mátrix: folyamatonként a forrásdokumentumok, és a hiányzók miatt nem kereshető tudáselemek."""
    con.execute("CREATE TABLE IF NOT EXISTS dokumentaltsag (id INTEGER PRIMARY KEY, folyamat_kulcs TEXT UNIQUE, "
                "folyamat TEXT, folyamat_azonosito TEXT, terulet TEXT, mappa TEXT, dokumentumok TEXT, hianyzo TEXT)")
    con.execute("DELETE FROM dokumentaltsag")
    oszlopok = forras_dokumentumtipusok(reg)
    for f in folyamatlista:
        fk = folyamat_kulcs(f)
        # minden dokumentuma (pl. a felhasználói kézikönyv is); hiány csak a kinyerők forrásdokumentumainál lehet
        dok = {d: sorted(fs) for d, fs in dokumentumok[fk].items() if fs}
        hianyzo = [{"dokumentum_tipus": d, "megnevezes": oszlopok[d], **hianyok[fk][d]}
                   for d in oszlopok if not dok.get(d)]
        con.execute("INSERT INTO dokumentaltsag (folyamat_kulcs, folyamat, folyamat_azonosito, terulet, mappa, "
                    "dokumentumok, hianyzo) VALUES (?,?,?,?,?,?,?)",
                    (fk, f["nev"], f["azonosito"], f["terulet"], f["mappa"], json.dumps(dok, ensure_ascii=False),
                     json.dumps(hianyzo, ensure_ascii=False)))


def _ellenorzesek(reg, kinyerok, tudaselemek, hibak):
    """A típusok "ellenorzesek" része: tudáselem / jelölt összevetése egy másik típusú tudáselemmel.

    Egy ellenőrzés (tudaselemek.json -> tipusok.<kod>.ellenorzesek.<eset>):
      vizsgalt     "tudaselem": a tudáselem értékét vizsgálja · "jeloltek": minden (nem üres) jelöltjét külön
      osszevetve   a másik tudáselem típusa; ugyanarra a tárgyra (a kulcs a típus után azonos)
      szabaly      a kinyerő metódusa: szabaly(vizsgalt, masik, kornyezet) -> [talált hiba, ...];
                   minden talált hiba egy dict: "kulcs" (megkülönbözteti a hibákat) + a szöveg helyőrzői
      szoveg       a hibalista szövege (helyőrzők: a tárgy mezői, {targy}, {tipus_birtokos}, {fajl}, {hely},
                   {ertek}, {masik_ertek}, és amit a szabály ad)
    Ha a másik tudáselem nincs meg vagy üres (NaN), az ellenőrzés kimarad: azt a másik típus saját
    'hianyzik' hibája már jelzi."""
    kornyezet = {"tudaselemek": list(tudaselemek.values()), "reg": reg}
    for tipus_kod, t in reg["tipusok"].items():
        birtokos = t.get("birtokos", t["megnevezes"].lower())
        for eset, ell in t.get("ellenorzesek", {}).items():
            szabaly = getattr(kinyerok[tipus_kod], ell["szabaly"])
            for e in (x for x in tudaselemek.values() if x["tipus"] == tipus_kod):
                masik = tudaselemek.get(f"{ell['osszevetve']}|{e['kulcs'].split('|', 1)[1]}")
                if not masik or masik["ertek"] is None:
                    continue
                if ell["vizsgalt"] == "tudaselem":
                    vizsgaltak = [e] if e["ertek"] is not None else []
                else:
                    vizsgaltak = [c for c in e["jeloltek"] if c["ertek"]]
                for v in vizsgaltak:
                    for talalat in szabaly(v, masik, kornyezet):
                        talalat = {k: val.replace("\n", "; ") if isinstance(val, str) else val for k, val in talalat.items()}
                        key = f"{eset}|{e['kulcs']}|{v['fajl']}|{talalat.get('kulcs', '')}"
                        hibak[key] = {
                            "tudaselem_kulcs": e["kulcs"], "tipus": tipus_kod, "eset": eset,
                            "targy": json.dumps(e["targy"], ensure_ascii=False), "targy_megnevezes": e["megnevezes"],
                            "dokumentum": v["fajl"],
                            "szoveg": _fmt(ell["szoveg"], **{**e["targy"], "targy": e["megnevezes"], "fajl": v["fajl"],
                                                             "hely": v["hely"], "tipus_birtokos": birtokos,
                                                             "tipus_megnevezes": _kis(t["megnevezes"]),
                                                             "ertek": (v["ertek_szoveg"] or "").replace("\n", "; "),
                                                             "masik_ertek": (masik["ertek_szoveg"] or "").replace("\n", "; "),
                                                             **talalat}),
                            "jeloltek": json.dumps([_jelolt_info(v),
                                                    {"osszevetve": masik["kulcs"], **_jelolt_info(masik)}],
                                                   ensure_ascii=False),
                            "sulyossag": talalat.get("sulyossag") or ell.get("sulyossag", "nagy")}


def _date_key(d):
    """'2025.11.20.' / '2025-11-20' -> 20251120 (rendezéshez; ismeretlen = 0)."""
    digits = re.sub(r"\D", "", d or "")
    return int(digits[:8]) if len(digits) >= 8 else 0


def _sync_hibak(con, hibak):
    """A hibalista a pillanatnyi állapotot mutatja. Ami megmaradt, megtartja az id-jét és az 'eszlelve'
    dátumát (így a Power Automate felismeri az újat); ami megszűnt, törlődik."""
    from extract import now_iso  # körkörös import elkerülése
    now = now_iso()
    if "sulyossag" not in {r[1] for r in con.execute("PRAGMA table_info(tudaselem_hiba)")}:  # régebbi adatbázis
        con.execute("ALTER TABLE tudaselem_hiba ADD COLUMN sulyossag TEXT")
    existing = {r[0] for r in con.execute("SELECT kulcs FROM tudaselem_hiba")}
    cols = ["tudaselem_kulcs", "tipus", "eset", "targy", "targy_megnevezes", "dokumentum", "szoveg", "jeloltek",
            "sulyossag"]
    for key, h in hibak.items():
        vals = [h[c] for c in cols]
        if key in existing:
            con.execute(f"UPDATE tudaselem_hiba SET {', '.join(c + '=?' for c in cols)} WHERE kulcs=?", vals + [key])
        else:
            con.execute(f"INSERT INTO tudaselem_hiba (kulcs, {', '.join(cols)}, eszlelve) "
                        f"VALUES (?, {', '.join('?' * len(cols))}, ?)", [key] + vals + [now])
    gone = existing - set(hibak)
    con.executemany("DELETE FROM tudaselem_hiba WHERE kulcs=?", [(k,) for k in gone])


def hibak_of(con, tudaselem_kulcs):
    """Egy tudáselem hibalistája."""
    cur = con.execute("SELECT id, eset, szoveg, jeloltek, eszlelve, sulyossag FROM tudaselem_hiba "
                      "WHERE tudaselem_kulcs=? ORDER BY id", (tudaselem_kulcs,))
    return [{"id": r[0], "eset": r[1], "szoveg": r[2], "jeloltek": json.loads(r[3] or "[]"), "eszlelve": r[4],
             "sulyossag": r[5]} for r in cur]


# ---------- áttekintés ----------

def overview(con, reg=None):
    reg = reg or load_registry()
    out = {"tipusok": {}, "hibak": []}
    n_folyamat = con.execute("SELECT count(*) FROM folyamat").fetchone()[0]
    szabalyzatok = szabalyzatlista(con)
    for tipus_kod, t in reg["tipusok"].items():
        rows = con.execute("SELECT allapot, count(*) FROM tudaselem WHERE tipus=? GROUP BY allapot",
                           (tipus_kod,)).fetchall()
        by = defaultdict(int, dict(rows))
        esetek = dict(con.execute("SELECT eset, count(*) FROM tudaselem_hiba WHERE tipus=? GROUP BY eset", (tipus_kod,)))
        out["tipusok"][tipus_kod] = {"megnevezes": t["megnevezes"], "horgony": horgony(t),
                                     "folyamatok": n_folyamat if horgony(t) == "folyamat" else sum(
                                         sz["tipus"] in {reg["forrasok"][x].get("horgony") for x in t["forrasok"]} for sz in szabalyzatok),
                                     "osszes": sum(by.values()), "megbizhato": by["megbizhato"], "potolt": by["potolt"],
                                     "hianyzik": esetek.get("hianyzik", 0),
                                     "nincs_dokumentum": 0, "hibak": esetek}
    out["dokumentaltsag"] = dokumentaltsag(con, reg)
    for sor in out["dokumentaltsag"]["folyamatok"]:
        for tk in {tk for h in sor["hianyzo"] for tk in h["nem_kereshetok"]}:
            out["tipusok"][tk]["nincs_dokumentum"] += 1
    cols = ["id", "tudaselem_kulcs", "tipus", "eset", "targy", "targy_megnevezes", "dokumentum", "szoveg",
            "jeloltek", "eszlelve", "sulyossag"]
    if "sulyossag" not in {r[1] for r in con.execute("PRAGMA table_info(tudaselem_hiba)")}:
        cols[-1] = "'nagy' AS sulyossag"
    for r in con.execute(f"SELECT {', '.join(cols)} FROM tudaselem_hiba ORDER BY CASE sulyossag WHEN 'nagy' THEN 0 "
                         f"WHEN 'kicsi' THEN 1 ELSE 2 END, tipus, eset, id"):
        d = dict(zip([c.split(" AS ")[-1] for c in cols], r))
        d["jeloltek"] = json.loads(d["jeloltek"] or "[]")
        d["targy"] = json.loads(d["targy"] or "{}")
        out["hibak"].append(d)
    return out


def dokumentaltsag(con, reg=None):
    """A dokumentáltsági mátrix: {"oszlopok": {dokumentumtípus: megnevezés}, "forras_oszlopok": [...],
    "folyamatok": [...]}. Oszlopok: előbb a kinyerők forrásdokumentumai (ezek hiánya számít), utána minden más
    dokumentumtípus, amely valamelyik folyamatnál előfordul (pl. felhasználói kézikönyv: csak tájékoztató)."""
    reg = reg or load_registry()
    oszlopok = forras_dokumentumtipusok(reg)
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='dokumentaltsag'").fetchone():
        return {"oszlopok": oszlopok, "forras_oszlopok": list(oszlopok), "folyamatok": []}
    cols = ["folyamat_kulcs", "folyamat", "folyamat_azonosito", "terulet", "mappa", "dokumentumok", "hianyzo"]
    sorok = []
    for r in con.execute(f"SELECT {', '.join(cols)} FROM dokumentaltsag ORDER BY mappa"):
        d = dict(zip(cols, r))
        d["dokumentumok"], d["hianyzo"] = json.loads(d["dokumentumok"]), json.loads(d["hianyzo"])
        sorok.append(d)
    forras = list(oszlopok)
    egyeb = sorted({t for s in sorok for t in s["dokumentumok"]} - set(forras),
                   key=lambda t: (DOKUMENTUMTIPUS_SORREND.index(t) if t in DOKUMENTUMTIPUS_SORREND else 99, t))
    oszlopok = {**oszlopok, **{t: dokumentumtipus_nev(reg, t) for t in egyeb}}
    for s in sorok:
        s["dokumentumok"] = {t: s["dokumentumok"].get(t, []) for t in oszlopok}
    return {"oszlopok": oszlopok, "forras_oszlopok": forras, "folyamatok": sorok}


def _tipusnevek(reg, kodok):
    return ", ".join(_kis(reg["tipusok"][k]["megnevezes"]) for k in kodok if k in reg["tipusok"])


def matrix_csv(dok, reg, path):
    """A dokumentáltsági mátrix CSV-be (pontosvessző, UTF-8 BOM: az Excel így ékezethelyesen nyitja meg)."""
    import csv
    oszl = dok["oszlopok"]
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["Azonosító", "Folyamat", "Terület", *oszl.values(), "Nem kereshető tudáselemek",
                    "Csak gyengébb forrásból"])
        for s in dok["folyamatok"]:
            nk = [k for h in s["hianyzo"] for k in h["nem_kereshetok"]]
            gy = [k for h in s["hianyzo"] for k in h["gyengebb"]]
            w.writerow([s["folyamat_azonosito"] or "", s["folyamat"], s["terulet"] or "",
                        *(", ".join(p.rsplit("/", 1)[-1] for p in s["dokumentumok"][d])
                          or ("NINCS" if d in dok["forras_oszlopok"] else "") for d in oszl),
                        _tipusnevek(reg, dict.fromkeys(nk)), _tipusnevek(reg, dict.fromkeys(gy))])


SULY_JEL = {"nagy": "!!! NAGY", "kicsi": "!   kicsi", "info": "    info"}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tudáselemek áttekintése és hibalistája.")
    ap.add_argument("--db", default=str(HERE / "szabalyzat.db"))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--matrix", metavar="CSV", help="a dokumentáltsági mátrix CSV-be (Excelben megnyitható)")
    a = ap.parse_args()
    con = sqlite3.connect(a.db)
    reg = load_registry()
    ov = overview(con, reg)
    if a.matrix:
        matrix_csv(ov["dokumentaltsag"], reg, a.matrix)
        print(f"Dokumentáltsági mátrix: {a.matrix} ({len(ov['dokumentaltsag']['folyamatok'])} folyamat)")
        return
    if a.json:
        print(json.dumps(ov, ensure_ascii=False, indent=2))
        return
    n = con.execute("SELECT count(*) FROM folyamat").fetchone()[0]
    print(f"Lefedettség ({n} folyamat a Process Landscape-ben):")
    for t in ov["tipusok"].values():
        if t["horgony"] == "szabalyzat":
            print(f"  {t['megnevezes']:<18} {t['osszes']:>3} tudáselem, {t['folyamatok']} szabályzatnál kerestük | a "
                  f"dokumentumban nincs meg: {t['hianyzik']}")
            continue
        print(f"  {t['megnevezes']:<18} {t['osszes']:>3} tudáselem ({t['osszes'] / (n or 1):.0%}) | elsődleges "
              f"forrásból: {t['megbizhato']} | más forrásból: {t['potolt']} | nincs dokumentum hozzá: "
              f"{t['nincs_dokumentum']} | a dokumentumban nincs meg: {t['hianyzik']}")
    if not n:
        print("  Nincs folyamatlista: a forrásmappában nincs Process Landscape mappa, vagy abban nincs "
              "„…_Csatolmányok” almappás folyamatmappa (config.json folyamatlista).")
    dok = ov["dokumentaltsag"]
    if dok["folyamatok"]:
        print("\nDokumentáltság (a kinyerők forrásdokumentumai; ahol nincs, ott a tudáselemet nem is keressük):")
        for d, megn in dok["oszlopok"].items():
            van = sum(1 for s in dok["folyamatok"] if s["dokumentumok"][d])
            if d not in dok["forras_oszlopok"]:  # nem forrás: csak tájékoztató
                print(f"  {megn:<18} {van}/{len(dok['folyamatok'])} folyamatnál van (nem forrása kinyerőnek)")
                continue
            nk = sum(len(h["nem_kereshetok"]) for s in dok["folyamatok"] for h in s["hianyzo"]
                     if h["dokumentum_tipus"] == d)
            gy = sum(len(h["gyengebb"]) for s in dok["folyamatok"] for h in s["hianyzo"] if h["dokumentum_tipus"] == d)
            print(f"  {megn:<18} {van}/{len(dok['folyamatok'])} folyamatnál van · a hiánya miatt {nk} tudáselem "
                  f"nem kereshető" + (f", {gy} csak gyengébb forrásból" if gy else ""))
        hianyos = [s for s in dok["folyamatok"] if s["hianyzo"]]
        if hianyos:
            print(f"  Hiányos folyamatok: {len(hianyos)} (részletesen: py tudas.py --matrix dokumentaltsag.csv)")
            for s in hianyos:
                ures = all(not v for v in s["dokumentumok"].values())
                nk = list(dict.fromkeys(k for h in s["hianyzo"] for k in h["nem_kereshetok"]))
                print(f"    {s['folyamat_azonosito'] or ''} {s['folyamat']}: "
                      + ("egyik forrásdokumentum sincs meg" if ures else
                         "nincs " + ", ".join(_kis(h["megnevezes"]) for h in s["hianyzo"]))
                      + (f" -> {len(nk)} tudáselem nem kereshető ({_tipusnevek(reg, nk)})" if nk else "")
                      + (f" · gyengébb forrásból: {_tipusnevek(reg, dict.fromkeys(k for h in s['hianyzo'] for k in h['gyengebb']))}"
                         if any(h["gyengebb"] for h in s["hianyzo"]) else ""))
    db = defaultdict(int)
    for h in ov["hibak"]:
        db[h["sulyossag"] or "nagy"] += 1
    print(f"\nHibalista: {len(ov['hibak'])} (nagy: {db['nagy']}, kicsi: {db['kicsi']}, info: {db['info']})")
    for h in ov["hibak"]:
        print(f"  #{h['id']} {SULY_JEL.get(h['sulyossag'] or 'nagy', '')} [{h['eset']}] {h['szoveg']}")
        print(f"       tudáselem: {h['tudaselem_kulcs'] or '— (nincs)'}  · észlelve: {h['eszlelve']}")


if __name__ == "__main__":
    main()
