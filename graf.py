"""Tudásgráf: a tudásbázis (szabalyzat.db) AUTOMATIKUS megjelenítése egyetlen, önálló HTML fájlban.

  py graf.py                      -> kimenet/tudasgraf.html (böngészőben megnyitható, internet nem kell)
  py graf.py --ki masik.html --db szabalyzat.db
  (a py extract.py minden frissítés után magától elkészíti)

Folyamatközpontú tudásgráf (tulajdonsággráf eredetkövetéssel):

  FOLYAMAT ──dokumentuma──► DOKUMENTUM          (a folyamat mappájában van; dokumentáltsági mátrix)
     │                          ▲
     └──tudáselem──► TUDÁSELEM ─┘ forrása       (melyik dokumentumból nyertük ki; a többi jelölt is)
                        │
                        └──eleme──► ENTITÁS     (listaérték eleme, pl. szerepkör; több folyamat közös eleme)

Három fül, EGYFORMA ábrázolással: Folyamatok (szín: Process Landscape terület), Szabályzatok (SZ, UT, IE) és Security (ISS,
CSD). Minden fülnek ugyanaz a két nézete:
  Áttekintés      nagy kör: egy folyamat / szabályzat / irányelv, a csoportja színével és a csoportja mellett; körülötte kis
                  sárga pontok: a hozzá tartozó elemek (szerepkör, kontakt, hivatkozás, melléklet). Ami több nagy körhöz is
                  tartozik, az köztük áll, és vonallal összeköti őket
  Részletes nézet egy folyamat / szabályzat / irányelv: Dokumentumok -> Tudáselemek -> Entitások oszlopokban; látszik, melyik
                  tudáselem pontosan melyik dokumentumból jött (a választott forrás teli, a többi jelölt szaggatott vonal)
A folyamatok és a tudáselemek az adatbázisból jönnek; a szabályzatok, az irányelvek és minden dokumentum kategóriája a
kategorizálás kimenetéből (kimenet/objektumok.json). A Securityhez még nincs tudáselem.

A gráf nem tud semmit az egyes tudáselem-típusokról: a tudáselemek szerkezetéből rajzol, ezért egy új típus
magától megjelenik rajta. Két általános megállapodás az értékek formájáról (nem típushoz kötött):
  ELEM_AZONOSITO  egy listaelemben az első ilyen kitöltött mező azonosítja az entitást (szerepkör, nem a személy!;
                  kontaktnál a csoport megnevezése, a név, végül az e-mail-cím)
  EL_MINOSITO     ha egy listaelemben van ilyen mező, az az élre kerül (pl. a szereplő szerepe)

Csak OLVAS a tudásbázisból; a gráf nem kerül vissza az adatbázisba.
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

from common import norm
from eszkoztar.folyamatlista import folyamat_kulcs
from eszkoztar.objektumlista import FOLYAMAT_TERULET
import tudas

HERE = Path(__file__).parent

ELEM_AZONOSITO = ("szerepkor", "url", "megnevezes", "nev", "email")
EL_MINOSITO = ("szerep",)

TIPUS_SZINEK = ["#7c3aed", "#db2777", "#0891b2", "#65a30d", "#ea580c", "#1d4ed8", "#a16207", "#0f766e", "#be123c", "#475569"]  # tudáselem-típusonként
TERULET_SZINEK = ["#2563eb", "#0d9488", "#9333ea", "#ea580c", "#db2777", "#65a30d", "#0891b2", "#b45309", "#4f46e5"]


FULEK = [  # (kód, cím, az objektumok.json terület neve, egy objektuma, ragozva)
    ("folyamatok", "Folyamatok", FOLYAMAT_TERULET, "folyamat", "folyamatban"),
    ("szabalyzatok", "Szabályzatok", "Szabályzat landscape", "szabályzat", "szabályzatban"),
    ("security", "Security", "Security landscape", "irányelv", "irányelvben")]
KAT_SZINEK = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]  # a leggyakoribb dokumentumkategóriák; a többi szürke


def objektumok_be(path):
    """A kategorizálás kimenete: ({terület: {"objektumok", "kivul"}}, mikor készült). Ha még nincs (vagy sérült): üres."""
    try:
        t = {x["nev"]: x for x in json.loads(Path(path).read_text(encoding="utf-8"))}
        return t, time.strftime("%Y.%m.%d %H:%M", time.localtime(Path(path).stat().st_mtime))
    except (OSError, ValueError):
        return {}, ""


def _elem_kulcs(item):
    for m in ELEM_AZONOSITO:
        if item.get(m):
            return "e:" + norm(item[m])
    return "e:" + norm(" ".join(str(v) for k, v in item.items() if v and k not in EL_MINOSITO))


def _elem_cimke(item):
    for m in ELEM_AZONOSITO:
        if item.get(m):
            return str(item[m])
    return " ".join(str(v) for k, v in item.items() if v and k not in EL_MINOSITO)


def _elem_tobbi(item):
    """Az azonosítón és a minősítőn kívüli mezők (pl. a személy neve): kiegészítő adat."""
    azon = next((m for m in ELEM_AZONOSITO if item.get(m)), None)
    return {k: v for k, v in item.items() if v and k != azon and k not in EL_MINOSITO and k not in ("dokumentumok", "link", "forras")}


def _elem_lista(ertek):
    return isinstance(ertek, list) and ertek and all(isinstance(x, dict) for x in ertek)


def _darab(ertek):
    if isinstance(ertek, list):
        return len(ertek)
    if isinstance(ertek, dict):
        return next((len(v) for v in ertek.values() if isinstance(v, list)), None)
    return None


def _objektum(id_, nev, csoport, **tobbi):
    """Egy nagy kör, bármelyik fülön ugyanilyen."""
    return {"id": id_, "nev": nev, "azonosito": None, "csoport": csoport, "terulet": csoport, "szulo": None, "dokumentumok": [],
            "tudaselemek": [], "hibak": 0, **tobbi}


def build_graph(con, reg=None, teruletek=None):
    """A gráf adatai. teruletek: a kategorizálás objektumai (objektumok_be)."""
    reg, teruletek = reg or tudas.load_registry(), teruletek or {}
    con.row_factory = sqlite3.Row
    tipus_szin = {k: TIPUS_SZINEK[i % len(TIPUS_SZINEK)] for i, k in enumerate(reg["tipusok"])}
    tipusok = {h: [k for k, t in reg["tipusok"].items() if tudas.horgony(t) == h] for h in ("folyamat", "szabalyzat")}

    # az objektumok fülenként; horgony: (típus-horgony, az objektum kulcsa a tudáselemek kulcsában, a keresett típusok)
    objektumok, horgonyok = {"folyamatok": {}, "szabalyzatok": {}, "security": {}}, {}
    for r in con.execute("SELECT azonosito, nev, terulet, mappa FROM folyamat ORDER BY mappa"):
        fk = folyamat_kulcs(dict(r))
        objektumok["folyamatok"][fk] = _objektum(fk, r["nev"], (r["terulet"] or "—").split(" / ")[0], azonosito=r["azonosito"],
                                                 terulet=r["terulet"] or "", mappa=r["mappa"])
        horgonyok[fk] = (fk, tipusok["folyamat"])
    for kod, _, terulet, _, _ in FULEK[1:]:
        for o in teruletek.get(terulet, {}).get("objektumok", []):
            objektumok[kod][o["id"]] = _objektum(o["id"], o["nev"], o["tipus"], szulo=o["szulo"], mappa=o["id"])
    for o in tudas.szabalyzatlista(con) if con.execute("SELECT 1 FROM sqlite_master WHERE name='szabalyzat'").fetchone() else []:
        if o["mappa"] not in objektumok["szabalyzatok"] and teruletek:
            continue  # a kategorizálás frissebb: ez a mappa már nincs meg
        objektumok["szabalyzatok"].setdefault(o["mappa"], _objektum(o["mappa"], " ".join(dict.fromkeys(
            x for x in (o["azonosito"], o["nev"]) if x)), o["tipus"], mappa=o["mappa"]))
        horgonyok[o["mappa"]] = (o["kulcs"], [k for k in tipusok["szabalyzat"] if o["tipus"] in {
            reg["forrasok"][x].get("horgony") for x in reg["tipusok"][k]["forrasok"]}])
    folyamatok = objektumok["folyamatok"]
    szabalyzat_mappa = {kulcs: i for i, (kulcs, _) in horgonyok.items() if i in objektumok["szabalyzatok"]}


    # dokumentumok
    dokumentumok = {}
    for d in con.execute("SELECT * FROM forrasdokumentum"):
        dokumentumok[d["fajl"]] = {
            "id": d["fajl"], "nev": d["fajl"].rsplit("/", 1)[-1], "tipus": d["dokumentum_tipus"],
            # kat: a kategóriái (kategoriak.json); a kategorizálás pontosítja
            "kat": [tudas.dokumentumtipus_nev(reg, t).split(" (")[0] for t in (d["dokumentum_tipus"] or "").split("+") if t],
            "megnyitva": True, "duplikatum": bool(d["duplikatum"]), "kereses": tudas.dokumentumtipus_nev(reg, d["dokumentum_tipus"]),
            "cim": d["cim"], "datum": d["datum"], "azonosito": d["azonosito"],
            "figyelmeztetes": ([f"DUPLIKÁTUM: ugyanaz a tartalom, mint {d['duplikatum']} (könnyebben olvasható "
                                f"formátum vagy frissebb), ezért ezt nem dolgozzuk fel"] if d["duplikatum"] else [])
                              + json.loads(d["figyelmeztetes"] or "[]")}

    # a folyamatok dokumentumai és a hiányzó forrásdokumentumok (dokumentáltsági mátrix)
    nincs_dok = defaultdict(list)
    for s in tudas.dokumentaltsag(con, reg)["folyamatok"]:
        f = folyamatok.get(s["folyamat_kulcs"])
        if not f:
            continue
        f["dokumentumok"] = list(dict.fromkeys(x for fs in s["dokumentumok"].values() for x in fs if x in dokumentumok))  # a hibrid egyszer
        for h in s["hianyzo"]:
            for tk in h["nem_kereshetok"]:
                nincs_dok[(f["id"], tk)].append(h["megnevezes"])

    # jelöltek és hibák tudáselemenként
    jeloltek = defaultdict(list)
    for j in con.execute("SELECT j.tudaselem_kulcs, j.tipus, j.forras, j.ertek, j.ertek_szoveg, j.hely, j.datum, j.megbizhatosag, j.egyezes, "
                         "d.fajl FROM tudaselem_jelolt j JOIN forrasdokumentum d ON d.id = j.dokumentum_id "
                         "WHERE j.tudaselem_kulcs IS NOT NULL ORDER BY j.id"):
        if j["ertek_szoveg"]:
            jeloltek[j["tudaselem_kulcs"]].append({
                "fajl": j["fajl"], "forras": reg["forrasok"].get(j["forras"], {}).get("megnevezes", j["forras"]),
                "forras_kod": j["forras"], "ertek_szoveg": j["ertek_szoveg"], "hely": j["hely"], "datum": j["datum"],
                "megbizhatosag": j["megbizhatosag"], "egyezes": j["egyezes"],
                # a RACI jelölt adatként is (a panel mátrixként rajzolja ki)
                **({"raci": json.loads(j["ertek"])} if j["tipus"] == "folyamatraci" and j["ertek"] else {})})
    hibak, egyeb_hibak, szabalyzat_hibak = defaultdict(list), [], []
    for h in con.execute("SELECT * FROM tudaselem_hiba ORDER BY id"):
        item = {"eset": h["eset"], "tipus": reg["tipusok"].get(h["tipus"], {}).get("megnevezes", h["tipus"]),
                "szoveg": h["szoveg"], "dokumentum": h["dokumentum"],
                "sulyossag": (h["sulyossag"] if "sulyossag" in h.keys() else None) or "nagy"}
        (hibak[h["tudaselem_kulcs"]] if h["tudaselem_kulcs"] else
         szabalyzat_hibak if h["tipus"] in tipusok["szabalyzat"] else egyeb_hibak).append(item)

    # entitáskártyák (pl. kontaktkártya, tudas.py _kartyak): tudáselem -> a kártyája
    kartya_of, szabalyzat_kartya = {}, {}  # szabalyzat_kartya: (tudáselem, a kód, ahogy ott áll) -> a hivatkozott szabályzat kártyája
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='entitas_kartya'").fetchone():
        for k in con.execute("SELECT kulcs, megnevezes, adatok FROM entitas_kartya"):
            kd = {"kulcs": k["kulcs"], "megnevezes": k["megnevezes"], **json.loads(k["adatok"])}
            for h in kd.get("hivatkozok", []):
                szabalyzat_kartya[(h["tudaselem"], h["kod"])] = (kd, h["hogyan"])
            for fo in kd.get("folyamatok", []):
                kartya_of[fo["tudaselem"]] = (kd, fo)

    # tudáselemek (minden objektumnál minden ott keresett típus: a hiányzó is, az okával) és az entitások
    elemek = {}
    sorok = {r["kulcs"]: r for r in con.execute("SELECT * FROM tudaselem")}
    mind = {i: o for x in objektumok.values() for i, o in x.items()}
    for oid, (okulcs, keresett) in horgonyok.items():
        f = mind[oid]
        for tk, kulcs, r in _objektum_tudaselemei(okulcs, keresett, reg, sorok):
            tdef = reg["tipusok"][tk]
            ertek = json.loads(r["ertek"]) if r and r["ertek"] else None
            js = jeloltek.get(kulcs, [])
            te = {"kulcs": kulcs, "tipus": tk, "megnevezes": tdef["megnevezes"], "szin": tipus_szin[tk],
                  "gyujto": bool(tdef.get("gyujto")),
                  "hibak": hibak.get(kulcs, []) + ([h for k, hs in hibak.items() if k.startswith(kulcs + "|") for h in hs]
                                                   if tdef.get("gyujto") else []),
                  "jeloltek": js, "elemek": []}
            if r:
                te.update(allapot=r["allapot"], ertek_szoveg=r["ertek_szoveg"], forras_fajl=r["forras_fajl"],
                          forras=reg["forrasok"].get(r["forras"], {}).get("megnevezes", r["forras"]),
                          forras_hely=r["forras_hely"], forras_datum=r["forras_datum"],
                          megbizhatosag=r["megbizhatosag"], szint=r["szint"], darab=_darab(ertek))
                if tk == "folyamatraci" and isinstance(ertek, dict):
                    te["raci"] = ertek  # a panel mátrixként rajzolja ki
                for item in ertek if _elem_lista(ertek) else []:
                    if "kapcsolodok" in item:  # a „Hivatkozások és kapcsolatok” fejezet egy pontja
                        _kapcsolodo(elemek, item, oid, tdef, tipus_szin[tk], te, szabalyzat_kartya, f"{kulcs}|{item['_kulcs']}", szabalyzat_mappa)
                        continue
                    if "fajl" in item:  # melléklet: a fájlja azonosítja
                        _melleklet(elemek, item, oid, tdef, tipus_szin[tk], te, szabalyzat_mappa.get(item.get("szabalyzat")),
                                   szabalyzat_kartya.get((f"{kulcs}|{item['_kulcs']}", item.get("hivatkozott"))), szabalyzat_mappa)
                        continue
                    if te["gyujto"]:  # kontakt / hivatkozás: saját kártya (az entitás maga az elem)
                        _kartya(elemek, item, oid, tdef, tipus_szin[tk], te, kartya_of.get(f"{kulcs}|{item.get('_kulcs')}"), hibak)
                        continue
                    ek = _elem_kulcs(item)
                    e = elemek.setdefault(ek, {"id": ek, "label": _elem_cimke(item), "kapcsolatok": []})
                    minosito = next((item[m] for m in EL_MINOSITO if item.get(m)), None)
                    tobbi = _elem_tobbi(item)
                    te["elemek"].append({"id": ek, "minosito": minosito, "tobbi": tobbi,
                                         "dokumentumok": item.get("dokumentumok") or []})  # gyűjtő típusnál
                    e["kapcsolatok"].append({"objektum": oid, "tipus": tdef["megnevezes"], "szin": tipus_szin[tk],
                                             "minosito": minosito, "tobbi": tobbi, "dokumentumok": item.get("dokumentumok") or []})
            elif (oid, tk) in nincs_dok:
                te.update(allapot="nincs_dokumentum", hianyzo_dok=nincs_dok[(oid, tk)])
            elif oid in folyamatok or any(h["eset"] == "hianyzik" for h in te["hibak"]):
                te["allapot"] = "hianyzik"
            else:  # szabályzatnál nem kötelező adat (pl. nincs melléklete)
                te["allapot"] = "nincs"
            for j in te["jeloltek"]:  # név szerint kapcsolódó (nem a mappájában lévő) dokumentum is az övé
                if j["fajl"] not in f["dokumentumok"] and j["fajl"] in dokumentumok:
                    f["dokumentumok"].append(j["fajl"])
            f["tudaselemek"].append(te)
            f["hibak"] += len(te["hibak"])

    # a dokumentumok kategóriái a kategorizálásból: az objektum mappájának MINDEN fájlja; az is, amelyiket a kinyerés nem
    # nyitotta meg (a kategóriájában egyik kinyerő sem keres). Az üres kategórialista: besorolatlan
    for kod, _, terulet, _, _ in FULEK:
        mappak = {o["mappa"]: o for o in objektumok[kod].values()}
        for o in teruletek.get(terulet, {}).get("objektumok", []):
            for fajl, kat in o["dok"] if o["id"] in mappak else []:
                dokumentumok.setdefault(fajl, {"id": fajl, "nev": fajl.rsplit("/", 1)[-1], "megnyitva": False, "figyelmeztetes": []})["kat"] = kat
                if fajl not in mappak[o["id"]]["dokumentumok"]:
                    mappak[o["id"]]["dokumentumok"].append(fajl)
    hasznalt = {d for o in mind.values() for d in o["dokumentumok"]}
    return {"elemek": list(elemek.values()), "dokumentumok": {k: v for k, v in dokumentumok.items() if k in hasznalt},
            "fulek": [{"kod": kod, "cim": cim, "mi": mi, "miben": miben, "objektumok": list(objektumok[kod].values()),
                       "csoportok": _csoportok(objektumok[kod].values(), teruletek.get(terulet, {}).get("objektumok", []) if kod != "folyamatok" else []),
                       "tipusok": [{"kod": k, "megnevezes": reg["tipusok"][k]["megnevezes"], "szin": tipus_szin[k]}
                                   for k in {"folyamatok": tipusok["folyamat"], "szabalyzatok": tipusok["szabalyzat"]}.get(kod, [])],
                       "hibak": {"folyamatok": egyeb_hibak, "szabalyzatok": szabalyzat_hibak}.get(kod, []),
                       "kivul": teruletek.get(terulet, {}).get("kivul", [])} for kod, cim, terulet, mi, miben in FULEK]}


def _csoportok(objektumok, sorrend):
    """A fül csoportjai a színükkel: területek (név szerint), vagy a típusok a config.json sorrendjében (SZ, UT, IE)."""
    nevek = {o["csoport"] for o in objektumok}
    nevek = [t for t in dict.fromkeys(o["tipus"] for o in sorrend) if t in nevek] or sorted(nevek)
    return [{"nev": n, "szin": TERULET_SZINEK[i % len(TERULET_SZINEK)]} for i, n in enumerate(nevek)]


def _melleklet(elemek, item, oid, tdef, szin, te, masik, kartya, szabalyzat_mappa):
    """Egy melléklet mint entitás. Ugyanaz a fájl több szabályzatnál: egy pont, amely összeköti őket. Ha a melléklet maga egy
    másik szabályzat (masik: a mappája), azzal is összeköt. kartya: a hivatkozott szabályzat kártyája az adatbázisból."""
    sajat = item.get("hogyan") == "a szabályzaton belül"
    ek = f"e:melleklet {item['fajl']}" if item.get("fajl") and not sajat else f"e:melleklet {masik}" if masik else f"e:melleklet {oid} {item['_kulcs']}"
    azon = item.get("azonosito") if not (item.get("azonosito") or "").rstrip(".").isdigit() else None
    nev = ": ".join(dict.fromkeys(x for x in (azon or (f"{item['sorszam']}. {'függelék' if item.get('fuggelek') else 'melléklet'}" if item.get("sorszam") else ""),
                                              item.get("megnevezes")) if x))
    adat = {**{k: item.get(k) for k in ("url", "fajl", "hogyan", "onallo", "fajta", "hivatkozott", "miert_nincs")}, "nev": nev, "szabalyzat": masik}
    if kartya:
        ek = _szabalyzatra(elemek, *kartya, oid, tdef, szin, szabalyzat_mappa)
        te["elemek"].append({"id": ek, "minosito": None, "tobbi": {}, "dokumentumok": item.get("dokumentumok") or [], "melleklet": adat})
        return
    e = elemek.setdefault(ek, {"id": ek, "label": item.get("megnevezes") or nev, "melleklet": adat, "kapcsolatok": []})
    kapcs = {"tipus": tdef["megnevezes"], "szin": szin, "minosito": None, "tobbi": {}, "dokumentumok": []}
    e["kapcsolatok"].append({**kapcs, "objektum": oid, "tobbi": {"nev": nev}})
    if masik and masik != oid and not any(k["objektum"] == masik for k in e["kapcsolatok"]):
        e["kapcsolatok"].append({**kapcs, "objektum": masik, "tipus": "ez maga a melléklet"})
    te["elemek"].append({"id": ek, "minosito": None, "tobbi": {}, "dokumentumok": item.get("dokumentumok") or [], "melleklet": adat})


def _kapcsolodo(elemek, item, oid, tdef, szin, te, szabalyzat_kartya, te_kulcs, szabalyzat_mappa):
    """A „Hivatkozások és kapcsolatok” fejezet egy pontja: a hivatkozott szabályzat(ok) kártyájával, a dokumentumával, vagy (pl.
    jogszabály) önálló pontként. A lista egy sora a pont; ha több szabályzatra mutat, a többi csak összekötés (rejtett)."""
    cel = [{"kod": k["kod"], "objektum": szabalyzat_mappa.get(k["szabalyzat"]), "fajl": k["fajl"], "hogyan": k["hogyan"]} for k in item["kapcsolodok"] or []]
    adat = {"nev": item["megnevezes"], "csoport": item.get("csoport"), "url": item.get("url"), "cel": cel}
    idk = [_szabalyzatra(elemek, *kartya, oid, tdef, szin, szabalyzat_mappa) for k in cel if (kartya := szabalyzat_kartya.get((te_kulcs, k["kod"])))]
    for d in item.get("kulso") or []:  # jogszabály, kollektív szerződés: egy pont, bárhány szabályzat hivatkozik rá
        if kartya := szabalyzat_kartya.get((te_kulcs, d["kulcs"])):
            ek = "e:" + kartya[0]["kulcs"]
            e = elemek.setdefault(ek, {"id": ek, "label": kartya[0]["megnevezes"], "kulso": True, "kapcsolatok": []})
            e["kapcsolatok"].append({"objektum": oid, "tipus": tdef["megnevezes"], "szin": szin, "minosito": item["megnevezes"], "tobbi": {}, "dokumentumok": []})
            idk.append(ek)
    if not idk:
        fajl = next((k["fajl"] for k in cel if k["fajl"]), None)
        ek = f"e:dokumentum {fajl}" if fajl else f"e:kapcsolodo {te_kulcs}"
        e = elemek.setdefault(ek, {"id": ek, "label": item["megnevezes"], "kapcsolodo": adat, "kapcsolatok": []})
        e["kapcsolatok"].append({"objektum": oid, "tipus": tdef["megnevezes"], "szin": szin, "minosito": item.get("csoport"), "tobbi": {}, "dokumentumok": []})
        idk = [ek]
    for i, ek in enumerate(dict.fromkeys(idk)):
        te["elemek"].append({"id": ek, "minosito": None, "tobbi": {}, "dokumentumok": item.get("dokumentumok") or [],
                             **({"rejtett": True} if i else {"kapcsolodo": adat})})


def _szabalyzatra(elemek, kartya, hogyan, oid, tdef, szin, szabalyzat_mappa):
    """Hivatkozás egy másik szabályzatra, a kártyájával (entitas_kartya; az összefésülés: kinyerok/_szabalyzatkartya.py). Ha a
    források között van, a pont az objektummal is össze van kötve. Visszatérés: az entitás azonosítója."""
    ek, masik = "e:" + kartya["kulcs"], szabalyzat_mappa.get(kartya["szabalyzat"])
    e = elemek.setdefault(ek, {"id": ek, "label": kartya["megnevezes"], "szabalyzat": {"megvan": bool(masik), "objektum": masik, "url": kartya["url"]}, "kapcsolatok": []})
    kapcs = {"szin": szin, "tobbi": {}, "dokumentumok": []}
    if masik and not e["kapcsolatok"]:
        e["kapcsolatok"].append({**kapcs, "objektum": masik, "tipus": "maga a hivatkozott szabályzat", "minosito": None})
    e["kapcsolatok"].append({**kapcs, "objektum": oid, "tipus": tdef["megnevezes"], "minosito": hogyan})
    return ek


def forras_link(con, html_mappa):
    """A forrásmappa a HTML-hez képest (relatív link a fájlokra), vagy None, ha nincs ott vagy másik meghajtón van."""
    r = con.execute("SELECT ertek FROM meta WHERE kulcs='forras_mappa'").fetchone()
    try:
        return Path(os.path.relpath(r[0], Path(html_mappa).resolve())).as_posix() if r and Path(r[0]).is_dir() else None
    except ValueError:
        return None


def _objektum_tudaselemei(okulcs, tipusok, reg, sorok):
    """Egy folyamat / szabályzat tudáselemei típusonként: [(típus, kulcs, DB-sor vagy None)]. Gyűjtő típusnál (kontakt,
    hivatkozás) a DB-ben elemenként egy tudáselem van ("<típus>|<folyamat>|<elem>"); a gráfban ezek EGY dobozba
    kerülnek típusonként (pl. „Kontaktok”), a dokumentumaikhoz menő élekkel, és mindegyik elem külön entitás."""
    out = []
    for tk in tipusok:
        kulcs = f"{tk}|{okulcs}"
        if reg["tipusok"][tk].get("gyujto"):
            rs = [r for k, r in sorok.items() if k.startswith(kulcs + "|")]
            out.append((tk, kulcs, _gyujto_doboz(rs) if rs else None))
        else:
            out.append((tk, kulcs, sorok.get(kulcs)))
    return out


KARTYA_CIMKE = ("nev", "megnevezes", "email", "url")  # a kártya címe: az első kitöltött
KARTYA_REJTETT = ("dokumentumok", "elofordulasok", "_kulcs", "_megb", "cimke", "tooltip", "link", "kartya_nev")
# a kártya fejében: ami a kontaktot / hivatkozást azonosítja, minden folyamatban ugyanaz. Minden más (megnevezés,
# szerepkör, címke, forrás, megbízhatóság) folyamatonként külön: más folyamatban más szerepben („sapkában”) lehet.
KARTYA_KOZOS = ("nev", "email", "telefon", "url", "fajta")


def _kartya(elemek, item, oid, tdef, szin, te, kartya=None, hibak=None):
    """Gyűjtő típus eleme (kontakt, hivatkozás) mint entitás-kártya: az adatai, a megbízhatósága, és folyamatonként
    hol fordul elő (dokumentum, hely, milyen címkével / felirattal, linkként vagy szövegként).
    kartya: (a folyamatokon átívelő kártya, ennek a folyamatnak a sora) az entitas_kartya táblából, ha van (pl.
    kontaktkártya): akkor az azonosítja az entitást, a fő sora az egységes megnevezés, és folyamatonként az ott
    betöltött szerepkör."""
    kd, fo = kartya or (None, None)
    ek = "e:" + (kd["kulcs"] if kd else norm(tdef["megnevezes"]) + " " + item["_kulcs"])
    e = elemek.setdefault(ek, {"id": ek, "label": kd["megnevezes"] if kd else
                               next((str(item[m]) for m in KARTYA_CIMKE if item.get(m)), "?"),
                               "kartya": tdef["megnevezes"], "kapcsolatok": [], "hibak": []})
    adatok = {k: v for k, v in item.items() if v and k not in KARTYA_REJTETT and k not in KARTYA_KOZOS}
    e.setdefault("kozos", {})
    if kd and not e["kozos"]:
        valt = kd.get("pozicio_valtozatok") or kd.get("valtozatok") or []
        e["kozos"] = {k: v for k, v in {
            "fajta": kd.get("fajta"), "nev": kd.get("nev"), "pozicio": kd.get("pozicio"),
            "valtozatok": ", ".join(f"{v['szoveg']} ({v['szabaly']})" for v in valt),
            "email": kd.get("email"), "telefon": ", ".join(kd.get("telefonok") or []), "url": kd.get("url"),
}.items() if v}
        esetek = set(tdef.get("kartya_hibak", {}))  # a kártya saját hibái (KARTYA_HIBAK)
        e["hibak"] = list({id(h): h for fo2 in kd["folyamatok"] for h in (hibak or {}).get(fo2["tudaselem"], [])
                           if h["eset"] in esetek}.values())
    if fo:  # folyamatonként: ami ott a kontakt szerepköre / a hivatkozás felirata
        mezo = "szerepkor" if "szerepkor" in fo else "felirat"
        adatok = {mezo: fo[mezo]} if fo.get(mezo) else {}
        adatok.update({k: v for k, v in item.items() if v and k == "megnevezes" and v != fo.get(mezo)
                       and k not in KARTYA_REJTETT})
        if item.get("pozicio"):
            adatok["pozicio"] = item["pozicio"]
    for k in KARTYA_KOZOS:
        if not kd and item.get(k) and not e["kozos"].get(k):
            e["kozos"][k] = item[k]
    te["elemek"].append({"id": ek, "minosito": None, "tobbi": {}, "dokumentumok": item.get("dokumentumok") or []})
    e["kapcsolatok"].append({"objektum": oid, "tipus": tdef["megnevezes"], "szin": szin, "minosito": None, "tobbi": {},
                             "adatok": adatok, "megbizhatosag": item.get("_megb"), "link": bool(item.get("link")),
                             "dokumentumok": item.get("dokumentumok") or [],
                             "elofordulasok": item.get("elofordulasok") or []})


def _gyujto_doboz(rs):
    """A gyűjtő típus elemenkénti tudáselemei egy dobozként: érték = az elemek listája (elemenként a megbízhatósággal),
    szöveg = soronként egy elem (megbízhatósággal), megbízhatóság = a legjobb elemé."""
    elso = rs[0]
    ertek = [{**json.loads(r["ertek"]), "_kulcs": r["kulcs"].split("|", 2)[2], "_megb": r["megbizhatosag"]}
             for r in rs if r["ertek"]]
    szoveg = "\n".join(f"{r['ertek_szoveg']} ({round((r['megbizhatosag'] or 0) * 100)}%)" for r in rs)
    return {**{k: elso[k] for k in elso.keys()}, "ertek": json.dumps(ertek, ensure_ascii=False),
            "ertek_szoveg": szoveg, "megbizhatosag": max(r["megbizhatosag"] or 0 for r in rs)}


HTML = r"""<!DOCTYPE html>
<html lang="hu"><head><meta charset="utf-8"><title>Tudásgráf</title>
<style>
  :root { --bg:#f6f7fb; --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --card:#fff; --hiba:#dc2626; --ok:#16a34a;
          --warn:#ca8a04; --entitas:#f59e0b; }
  * { box-sizing:border-box; }
  body { margin:0; font:14px/1.45 "Segoe UI",system-ui,sans-serif; color:var(--ink); background:var(--bg); }
  #app { display:grid; grid-template-columns:1fr 380px; grid-template-rows:auto 1fr; height:100vh; }
  #fulek { grid-column:1 / -1; display:flex; gap:4px; padding:8px 12px 0; background:#e2e8f0; }
  #fulek button { font-family:inherit; font-size:18px; font-weight:600; color:#334155; background:none; border:0; border-radius:10px 10px 0 0;
                  padding:11px 34px; cursor:pointer; }
  #fulek button:hover { background:#f1f5f9; } #fulek button[aria-selected=true] { background:var(--bg); color:#0f172a; }
  #fulek span { font-weight:400; font-size:13px; color:#64748b; margin-left:4px; } #fulek .keszult { margin-left:auto; align-self:center; }
  #stage { position:relative; overflow:hidden; }
  svg { width:100%; height:100%; display:block; cursor:grab; }
  #bar { position:absolute; top:12px; left:12px; right:12px; display:flex; gap:10px; flex-wrap:wrap; align-items:center;
         background:#ffffffee; backdrop-filter:blur(6px); border:1px solid var(--line); border-radius:12px;
         padding:8px 12px; box-shadow:0 2px 10px #0f172a0d; z-index:2; }
  #bar h1 { font-size:15px; margin:0 6px 0 0; }
  .btn { border:1px solid var(--line); background:#fff; border-radius:8px; padding:4px 10px; cursor:pointer; font:inherit; }
  .btn:hover { background:#f1f5f9; } .btn.primary { background:#2563eb; color:#fff; border-color:#2563eb; }
  #filters { display:flex; gap:8px; flex-wrap:wrap; flex:1 1 320px; max-height:100px; overflow-y:auto; }  /* sok terület: görgethető, ne takarja ki a gráfot */
  .chip { display:inline-flex; align-items:center; gap:5px; border:1px solid var(--line); border-radius:999px;
          padding:2px 9px; font-size:12.5px; cursor:pointer; user-select:none; background:#fff; white-space:nowrap; }
  .chip.off { opacity:.4; } .dot { width:10px; height:10px; border-radius:50%; display:inline-block; }
  #valaszto { width:170px; }
  #q { padding:5px 10px; border:1px solid var(--line); border-radius:8px; min-width:190px; font:inherit; }
  #panel { border-left:1px solid var(--line); background:#fff; overflow:auto; padding:18px 18px 40px; }
  #panel { overflow-wrap:anywhere; }
  #panel h2 { margin:0 0 4px; font-size:18px; } #panel h3 { margin:18px 0 6px; font-size:12px; text-transform:uppercase;
          color:var(--muted); letter-spacing:.05em; }
  .meta { color:var(--muted); font-size:12.5px; } .mono { font-family:Consolas,monospace; font-size:12px; word-break:break-all; }
  .hiba { border-left:3px solid var(--hiba); background:#fef2f2; padding:6px 9px; margin:6px 0; border-radius:6px; font-size:13px; }
  .hiba b { color:var(--hiba); }
  .te { border:1px solid var(--line); border-radius:10px; padding:9px 11px; margin:8px 0; }
  .allapot { font-size:11.5px; padding:1px 8px; border-radius:999px; background:#e2e8f0; white-space:nowrap; }
  .megbizhato { background:#dcfce7; color:#166534; } .potolt { background:#fef9c3; color:#854d0e; }
  .hianyzik { background:#fee2e2; color:#991b1b; } .nincs_dokumentum { background:#f1f5f9; color:#475569; }
  .stat { display:grid; grid-template-columns:repeat(3,1fr); gap:8px; margin:10px 0; }
  .stat div { background:#f8fafc; border:1px solid var(--line); border-radius:10px; padding:8px; }
  .stat b { font-size:17px; display:block; }
  .lista { list-style:none; padding:0; margin:0; } .lista li { padding:5px 0; border-bottom:1px solid #f1f5f9; }
  a.link { color:#2563eb; cursor:pointer; text-decoration:none; } a.link:hover { text-decoration:underline; }
  table.adat { border-collapse:collapse; font-size:13px; } table.adat td { padding:2px 8px 2px 0; vertical-align:top; }
  .ertek { white-space:pre-wrap; margin-top:5px; font-size:13px; }
  .raciwrap { overflow-x:auto; margin-top:6px; }
  table.raci { border-collapse:collapse; font-size:12px; }
  table.raci th, table.raci td { border:1px solid var(--line); padding:3px 6px; }
  table.raci th.sz { writing-mode:vertical-rl; transform:rotate(180deg); font-weight:600; max-height:150px;
    white-space:nowrap; text-align:left; padding:6px 3px; background:#f8fafc; }
  table.raci td.l { min-width:150px; } table.raci td.n { color:var(--muted); text-align:right; }
  table.raci td.b { text-align:center; font-weight:700; min-width:24px; }
  .rR { background:#dbeafe; color:#1e40af; } .rA { background:#fee2e2; color:#991b1b; }
  .rC { background:#fef9c3; color:#854d0e; } .rI { background:#f1f5f9; color:#475569; }
  table.raci td.elt { outline:2px solid #f97316; outline-offset:-2px; }
  .racijel { font-size:11px; color:var(--muted); margin-top:4px; }
  svg text { pointer-events:none; }
  .lbl { font-size:11.5px; fill:#1e293b; paint-order:stroke; stroke:#f6f7fbdd; stroke-width:3.5px; }
  .faded { opacity:.1; } .hidden { display:none; }
  .ov-o .lbl, .ov-e .lbl { font-size:calc(11.5px * var(--lk,1)); } .ov-e .lbl, .ov-o .lbl.takar { display:none; } .ov-o .lbl { font-weight:600; }
  .ov-e.show .lbl, .ov-o.show .lbl, .ov-o:hover .lbl, .ov-e:hover .lbl, .zoomed .kozos .lbl, .kozel .sajat .lbl { display:block; }
  .kivalasztva { stroke:#0f172a; stroke-width:4; }
  .card rect.box { filter:drop-shadow(0 1px 2px #0f172a1f); }
  .card:hover rect.box { stroke:#2563eb; }
  .card.sel rect.box { stroke:#2563eb; stroke-width:2.5; }
  .cimke { font-size:10.5px; fill:var(--muted); }
  .oszlopfej { font-size:12px; font-weight:600; fill:var(--muted); letter-spacing:.06em; }
</style></head><body>
<div id="app"><div id="fulek" role="tablist"></div><div id="stage">
  <div id="bar"></div>
  <svg id="svg"><defs>
    <marker id="nyil" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M0,0 L10,5 L0,10 z" fill="#94a3b8"/></marker></defs>
    <g id="vp"></g></svg>
</div><div id="panel"></div></div>
<script>
window.onerror = (msg, src, line) => { const p = document.getElementById("panel");
  if (p) p.innerHTML = `<h2>Hiba a rajzolásban</h2><p>${String(msg)}</p><div class=meta>sor: ${line}</div>`; };
const DATA = __DATA__;
const NS = "http://www.w3.org/2000/svg", svg = document.getElementById("svg"), vp = document.getElementById("vp");
const bar = document.getElementById("bar"), panel = document.getElementById("panel");
const W = () => svg.clientWidth || 1200, H = () => svg.clientHeight || 800;
const TAB = Object.fromEntries(DATA.fulek.map(t => [t.kod, t])), O = {};  // O: minden nagy kör (folyamat, szabályzat, irányelv)
DATA.fulek.forEach(t => t.objektumok.forEach(o => { o.ful = t.kod; O[o.id] = o; }));
const E = Object.fromEntries(DATA.elemek.map(e => [e.id, e]));
const ALLAPOT = {megbizhato: "elsődleges forrásból", potolt: "gyengébb forrásból", hianyzik: "a dokumentumban nincs meg",
                 nincs_dokumentum: "nincs forrásdokumentum", nincs: "nincs ilyen adata"};
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const rov = (s, n) => { s = String(s ?? ""); return s.length > n ? s.slice(0, n - 1) + "…" : s; };
// RACI-mátrix táblázatként: sorok a lépések, oszlopok a szerepkörök, a cellában a betűk (a legerősebb színe);
// ref: a választott RACI -> ahol ettől eltér (más betű, más lépés / szerepkör), a cella ki van emelve
const _rn = s => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/\s+/g, " ").trim();
function raciTabla(r, ref) {
  if (!r || !r.lepesek) return "";
  const rl = ref ? Object.fromEntries(ref.lepesek.map(l => [_rn(l.lepes), Object.fromEntries(Object.entries(l.kiosztas).map(([k, v]) => [_rn(k), v]))])) : null;
  const sor = (l, i) => { const ka = Object.fromEntries(Object.entries(l.kiosztas).map(([k, v]) => [_rn(k), v]));
    const masik = rl && rl[_rn(l.lepes)];
    return `<tr><td class=n>${i + 1}.</td><td class="l${rl && !masik ? " elt" : ""}">${esc(l.lepes)}</td>` + r.szerepkorok.map(sz => {
      const b = ka[_rn(sz)] || "", elt = masik && (masik[_rn(sz)] || "") !== b;
      const fo = ["A", "R", "C", "I"].find(x => b.includes(x)) || "";
      return `<td class="b${fo ? " r" + fo : ""}${elt ? " elt" : ""}" title="${esc(sz)}${elt ? " · a választott RACI-ban: " + esc(masik[_rn(sz)] || "–") : ""}">${esc(b)}</td>`; }).join("") + "</tr>"; };
  return `<div class=raciwrap><table class=raci><tr><th></th><th></th>${r.szerepkorok.map(sz => `<th class=sz title="${esc(sz)}">${esc(sz)}</th>`).join("")}</tr>
    ${r.lepesek.map(sor).join("")}</table></div>
    <div class=racijel>R végrehajtja · A jóváhagyja · C konzultál · I tájékoztatják${rl ? " · narancs keret: eltér a választott RACI-tól" : ""}</div>`;
}
const fold = s => String(s ?? "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const el = (tag, attrs, parent) => { const x = document.createElementNS(NS, tag);
  for (const k in attrs) x.setAttribute(k, attrs[k]); if (parent) parent.appendChild(x); return x; };
const fnev = f => (f.azonosito ? f.azonosito + " " : "") + f.nev;
const megvan = t => t.allapot === "megbizhato" || t.allapot === "potolt", meglevo = f => f.tudaselemek.filter(megvan).length;
const fajlnev = p => p.split("/").pop();
// link a forrásfájlra (a HTML-hez képest relatív); ha a forrásmappa nem érhető el, csak a neve
const fajlLink = p => DATA.forras_rel === null ? `<span title="${esc(p)}">${esc(fajlnev(p))}</span>`
  : `<a class=link target=_blank title="${esc(p)}" href="${esc([...DATA.forras_rel.split("/"), ...p.split("/")].map(encodeURIComponent).join("/"))}">${esc(fajlnev(p))}</a>`;

// ---------- nagyítás / mozgatás (mindkét nézet) ----------
let view = {x: 0, y: 0, k: 1}, pan = null, drag = null, kezd = null, mozgott = false;
const applyView = () => { vp.setAttribute("transform", `translate(${view.x},${view.y}) scale(${view.k})`);
  svg.style.setProperty("--lk", Math.min(2, Math.max(1, .85 / view.k)));  // távolról nézve a feliratok nagyobbak
  feliratok(); svg.classList.toggle("zoomed", view.k >= 1.3); svg.classList.toggle("kozel", view.k >= 2.2); };
// a nagy körök nevéből annyi látszik, amennyi nem takarja egymást és a köröket; nagyítva egyre több (a kódja mindig a körben van)
function feliratok() {
  if (nezet !== "attekintes" || !AKT) return;
  const m = Math.min(2, Math.max(1, .85 / view.k)), ns = AKT.nodes.filter(n => n.o && !n.hidden), kint = [];
  const utkozik = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];
  const korok = ns.map(n => [n.x - n.r, n.y - n.r, n.x + n.r, n.y + n.r]);
  [...ns].sort((a, b) => b.nb.size - a.nb.size).forEach(n => { const w = n.felirat.textContent.length * 3.1 * m, y = n.y + n.kor + 13, d = [n.x - w, y - 9 * m, n.x + w, y + 3 * m];
    const be = !kint.some(k => utkozik(k, d)) && !korok.some(k => utkozik(k, d)); if (be) kint.push(d); n.felirat.classList.toggle("takar", !be); });
}
addEventListener("resize", () => { if (nezet === "attekintes") illeszt(); });
svg.addEventListener("wheel", ev => { ev.preventDefault(); const k = Math.min(5, Math.max(0.05, view.k * (ev.deltaY < 0 ? 1.12 : 1/1.12)));
  const r = svg.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
  view.x = mx - (mx - view.x) * k / view.k; view.y = my - (my - view.y) * k / view.k; view.k = k; applyView(); }, {passive: false});
const toWorld = ev => { const r = svg.getBoundingClientRect(); return [(ev.clientX - r.left - view.x) / view.k, (ev.clientY - r.top - view.y) / view.k]; };
svg.addEventListener("pointerdown", ev => { kezd = [ev.clientX, ev.clientY]; mozgott = false;
  if (!drag) pan = [ev.clientX - view.x, ev.clientY - view.y]; });
svg.addEventListener("pointermove", ev => { if (!kezd) return;
  if (!mozgott && Math.hypot(ev.clientX - kezd[0], ev.clientY - kezd[1]) < 4) return;  // ennyi még kattintás
  if (!mozgott) { mozgott = true; svg.setPointerCapture(ev.pointerId); svg.style.cursor = "grabbing"; }
  if (drag) { const [x, y] = toWorld(ev); if (drag.gazda) { drag.dx = x - drag.gazda.x; drag.dy = y - drag.gazda.y; } else { drag.x = x; drag.y = y; } rajzHely(); }
  else if (pan) { view.x = ev.clientX - pan[0]; view.y = ev.clientY - pan[1]; applyView(); } });
["pointerup", "pointercancel"].forEach(t => svg.addEventListener(t, () => { drag = pan = kezd = null; svg.style.cursor = ""; }));
svg.addEventListener("click", () => { if (mozgott) return; if (nezet === "attekintes") valaszt(null); else fnValaszt(null); });
function fitBox(x0, y0, x1, y1) { const top = Math.min(Math.max(70, bar.offsetHeight + 24), H() * .4), pad = 24;  // a sáv sosem veheti el a gráf helyét
  const k = Math.max(.03, Math.min((W() - 2 * pad) / Math.max(1, x1 - x0), (H() - top - pad) / Math.max(1, y1 - y0), 1.6));
  view = {k, x: (W() - (x1 - x0) * k) / 2 - x0 * k, y: top + (H() - top - pad - (y1 - y0) * k) / 2 - y0 * k}; applyView(); }

// ================= ÁTTEKINTÉS: mindhárom fülön ugyanez =================
// nagy kör = folyamat / szabályzat / irányelv; kis sárga = a hozzá tartozó elem. Amelyik csak egyhez tartozik, az szorosan
// körülötte van; amelyik többhöz is, az köztük áll, és összeköti őket. Szürke vonal: az egyik mappája a másikban van.
let AKT = null, nezet = "";  // a megnyitott fül gráfja
const GRAFOK = {};
const ures = o => TAB[o.ful].tipusok.length ? !meglevo(o) : !o.dokumentumok.length;
const kod = o => o.azonosito || (o.nev.match(/^[A-Za-zÁÉÍÓÖŐÚÜŰ]{1,4}[-_ ]?\d[\w.]*/) || [o.csoport])[0];
function epit(t) {
  const nodes = [], byId = {}, edges = [], szin = Object.fromEntries(t.csoportok.map(c => [c.nev, c.szin]));
  const uj = n => { n.nb = new Set(); n.x = n.y = 0; nodes.push(byId[n.id] = n); return n; };
  const ujEl = (a, b, tobbi) => { edges.push({a, b, ...tobbi}); a.nb.add(b); b.nb.add(a); };
  t.objektumok.forEach(o => uj({id: "o:" + o.id, o, r: 17 + Math.min(11, 2.2 * meglevo(o)), szin: szin[o.csoport] || "#64748b", korul: []}));
  t.objektumok.forEach(o => { const s = byId["o:" + o.szulo]; if (s) ujEl(s, byId["o:" + o.id], {szulo: true, szin: "#94a3b8", cimkek: ["az egyik mappája a másikban van"]}); });
  DATA.elemek.forEach(e => {
    const ks = e.kapcsolatok.filter(k => byId["o:" + k.objektum]), os = [...new Set(ks.map(k => k.objektum))];
    if (!os.length) return;
    const cel = e.szabalyzat && byId["o:" + e.szabalyzat.objektum];
    if (cel) {  // hivatkozás egy meglévő szabályzatra: közvetlen nyíl a két nagy kör között, sárga pont nélkül
      os.filter(id => "o:" + id !== cel.id).forEach(id => { const k = ks.filter(x => x.objektum === id);
        ujEl(byId["o:" + id], cel, {nyil: true, szin: k[0].szin, cimkek: [...new Set(k.map(x => `${fnev(O[id])} → ${fnev(cel.o)}: ${x.minosito}`))]}); });
      return;
    }
    const n = uj({id: "e:" + e.id, e, r: os.length > 1 ? 8 + Math.min(8, os.length) : 5.5, fok: os.length});
    if (os.length === 1) { n.gazda = byId["o:" + os[0]]; n.gazda.korul.push(n); }
    os.forEach(id => { const k = ks.filter(x => x.objektum === id);
      ujEl(byId["o:" + id], n, {szin: k[0].szin, cimkek: [...new Set(k.map(x => x.tipus + (x.minosito ? ": " + x.minosito : "")))]}); });
  });
  // a saját elemek gyűrűkben a nagy kör körül; kor: a gyűrűkkel együtt ekkora, R: ekkora hely kell az egésznek
  nodes.filter(n => n.o).forEach(n => { let gy = n.r + 14, i = 0; n.kor = n.r;
    while (i < n.korul.length) { const fer = Math.min(Math.floor(2 * Math.PI * gy / 14), n.korul.length - i);
      for (let j = 0; j < fer; j++, i++) { const a = 2 * Math.PI * j / fer - Math.PI / 2 + gy; n.korul[i].dx = gy * Math.cos(a); n.korul[i].dy = gy * Math.sin(a); }
      n.kor = gy + 6; gy += 14; }
    n.R = Math.max(n.kor + 12, 42); });
  nodes.filter(n => n.e && !n.gazda).forEach(n => n.R = n.r + 3);
  return {t, nodes, byId, edges, valasztott: null, kesz: false,
          szuro: {csoport: new Set(), elemek: true, csakHibas: false, uresRejt: false, q: ""}};
}
// Elrendezés. Nincs taszítás, csak vonzás (a csoportja közepe és a közös elemek felé) és átfedésmentesítés: így semmi nem
// repülhet messzire, és az egész gráf kitölti a képet. Csak a láthatókból: szűrés után a maradék összébb húzódik.
function szet(ns, hez) {  // az átfedők széttolása, rácsos szomszédkereséssel; visszatérés: volt-e még átfedés
  const c = 2 * Math.max(1, ...ns.map(n => n.R)) + hez, racs = new Map(), kulcs = (i, j) => i * 100003 + j; let volt = false;
  ns.forEach((n, i) => { n.ci = Math.floor(n.x / c); n.cj = Math.floor(n.y / c); n.ix = i;
    const k = kulcs(n.ci, n.cj); racs.has(k) ? racs.get(k).push(n) : racs.set(k, [n]); });
  ns.forEach(a => { for (let i = -1; i < 2; i++) for (let j = -1; j < 2; j++) (racs.get(kulcs(a.ci + i, a.cj + j)) || []).forEach(b => {
    if (b.ix <= a.ix) return;
    let dx = b.x - a.x, dy = b.y - a.y; const d = Math.hypot(dx, dy), kell = a.R + b.R + hez;
    if (d >= kell - .01) return;
    if (d < .01) { const f = a.ix * 2.4 + b.ix; a.x -= Math.cos(f); a.y -= Math.sin(f); volt = true; return; }
    volt = volt || kell - d > 1; const t = (kell - d) / d, s = a.R * a.R / (a.R * a.R + b.R * b.R);
    a.x -= dx * t * (1 - s); a.y -= dy * t * (1 - s); b.x += dx * t * s; b.y += dy * t * s; }); });
  return volt;
}
function elrendez(G) {
  const ns = G.nodes.filter(n => !n.hidden && !n.gazda), nagyok = ns.filter(n => n.o), kozosok = ns.filter(n => n.e);
  if (!nagyok.length) return;
  const arany = Math.max(1, Math.min(2.2, W() / Math.max(200, H() - 90)));
  // a csoportok helye: területarányos körök egymás mellett, a képernyő arányában
  const cs = G.t.csoportok.map((c, i) => { const en = nagyok.filter(n => n.o.csoport === c.nev), a = i * 2.4;
    return {nev: c.nev, en, R: Math.sqrt(en.reduce((s, n) => s + (n.R + 5) ** 2, 0)) * 1.12, x: 90 * arany * Math.sqrt(i) * Math.cos(a), y: 90 * Math.sqrt(i) * Math.sin(a)}; }).filter(c => c.en.length);
  for (let i = 0; i < 250; i++) { cs.forEach(c => { c.x *= .985; c.y *= 1 - .015 * arany * arany; }); szet(cs, 20); }
  const kozep = Object.fromEntries(cs.map(c => [c.nev, c]));
  if (!G.kesz) cs.forEach(c => c.en.forEach((n, i) => { const rr = c.R * Math.sqrt((i + .5) / c.en.length); n.x = c.x + rr * Math.cos(i * 2.4); n.y = c.y + rr * Math.sin(i * 2.4); }));
  const atlag = ms => { let x = 0, y = 0; ms.forEach(m => { x += m.x; y += m.y; }); return [x / ms.length, y / ms.length]; };
  ns.forEach(n => n.lat = [...n.nb].filter(m => !m.hidden && !m.gazda));
  if (!G.kesz) kozosok.forEach(n => { if (n.lat.length) [n.x, n.y] = atlag(n.lat); });
  G.kesz = true;
  const huz = (n, [x, y], e) => { n.x += (x - n.x) * e; n.y += (y - n.y) * e; };
  for (let i = 0, N = 220; i < N; i++) { const a = 1 - i / N;
    nagyok.forEach(n => { const c = kozep[n.o.csoport]; huz(n, [c.x, c.y], .03 * a); if (n.lat.length) huz(n, atlag(n.lat), .05 * a); });
    kozosok.forEach(n => { if (n.lat.length) huz(n, atlag(n.lat), .2 * a); });
    szet(ns, 8); }
  for (let i = 0; i < 80 && szet(ns, 8); i++);
}
function rajz() {
  vp.innerHTML = ""; const g = el("g", {}, vp), eg = el("g", {}, g), ng = el("g", {}, g);
  AKT.edges.forEach(e => { e.line = el("line", {stroke: e.szin, "stroke-opacity": e.szulo ? .9 : e.b.gazda ? .5 : .6, "stroke-width": e.szulo ? 2.5 : e.nyil ? 2.2 : e.b.gazda ? 1 : 1.6, ...(e.nyil ? {"marker-end": "url(#nyil)"} : {})}, eg);
    el("title", {}, e.line).textContent = e.cimkek.join("\n"); });
  [...AKT.nodes].sort((a, b) => !!a.o - !!b.o).forEach(n => {
    const c = n.g = el("g", {class: n.o ? "ov-o" : "ov-e" + (n.gazda ? " sajat" : " kozos"), style: "cursor:pointer"}, ng);
    if (n.o) { const u = ures(n.o), fel = rov(kod(n.o), 9);
      n.korl = el("circle", {r: n.r, fill: u ? "#fff" : n.szin, stroke: n.o.hibak ? "var(--hiba)" : u ? n.szin : "#fff", "stroke-width": n.o.hibak ? 3 : 2, "stroke-dasharray": u ? "4 3" : ""}, c);
      el("text", {y: 4, "text-anchor": "middle", style: `font-size:${Math.min(12, 2.9 * n.r / fel.length)}px;font-weight:700;fill:${u ? n.szin : "#fff"}`}, c).textContent = fel;
      if (n.o.hibak) { el("circle", {r: 8, cx: n.r * .75, cy: -n.r * .75, fill: "var(--hiba)", stroke: "#fff", "stroke-width": 1}, c);
        el("text", {x: n.r * .75, y: -n.r * .75 + 3.5, "text-anchor": "middle", style: "fill:#fff;font-size:9.5px;font-weight:700"}, c).textContent = n.o.hibak; }
      n.felirat = el("text", {class: "lbl", y: n.kor + 13, "text-anchor": "middle"}, c);  // a kódja már a körben van
      n.felirat.textContent = rov((n.o.azonosito ? n.o.nev : n.o.nev.replace(kod(n.o), "").replace(/^[\s_:.–-]+/, "")) || n.o.nev, 24);
      el("title", {}, c).textContent = `${fnev(n.o)}\n${n.o.dokumentumok.length} dokumentum · ${meglevo(n.o)} tudáselem · ${n.o.hibak} hiba\nkattintás: részletek · dupla kattintás: részletes nézet`;
    } else {
      el("circle", {r: n.r, fill: "var(--entitas)", stroke: (n.e.hibak || []).length ? "var(--hiba)" : "#fff", "stroke-width": 1.5}, c);
      const bal = n.gazda && n.dx < 0;
      el("text", n.gazda ? {class: "lbl", x: bal ? -8 : 8, y: 4, "text-anchor": bal ? "end" : "start"} : {class: "lbl", y: n.r + 12, "text-anchor": "middle"}, c).textContent = rov(n.e.label, 30);
      el("title", {}, c).textContent = n.e.label + (n.fok > 1 ? `\nközös: ${n.fok} ${AKT.t.miben}` : "");
    }
    c.addEventListener("pointerdown", () => { drag = n; });
    c.addEventListener("click", ev => { ev.stopPropagation(); if (!mozgott) valaszt(n); });
    c.addEventListener("dblclick", ev => { ev.stopPropagation(); if (n.o) reszletes(n.o.id); });
  });
}
function rajzHely() {
  AKT.nodes.forEach(n => { if (n.gazda) { n.x = n.gazda.x + n.dx; n.y = n.gazda.y + n.dy; } n.g.setAttribute("transform", `translate(${n.x},${n.y})`); });
  AKT.edges.forEach(({a, b, line, nyil}) => { const d = Math.hypot(b.x - a.x, b.y - a.y) || 1, t = nyil ? Math.max(0, 1 - (b.r + 3) / d) : 1;  // a nyíl hegye a kör szélén
    line.setAttribute("x1", a.x); line.setAttribute("y1", a.y); line.setAttribute("x2", a.x + (b.x - a.x) * t); line.setAttribute("y2", a.y + (b.y - a.y) * t); });
}
function illeszt() { const ns = AKT.nodes.filter(n => !n.hidden); if (!ns.length) return;
  const m = (f, j) => ns.reduce((s, n) => Math[f](s, j(n)), f === "min" ? Infinity : -Infinity), sz = n => n.o ? Math.max(n.kor, 50) : n.r;
  fitBox(m("min", n => n.x - sz(n)), m("min", n => n.y - (n.kor || n.r) - 4), m("max", n => n.x + sz(n)), m("max", n => n.y + (n.kor || n.r) + 22)); }
const keresSzoveg = n => fold(n.o ? [fnev(n.o), n.o.terulet, ...n.o.dokumentumok.map(fajlnev), ...[...n.nb].filter(m => m.e).map(m => m.e.label)].join(" ") : n.e.label + " " + ((n.e.kozos || {}).email || ""));
// mi van kiemelve: a keresés találatai, vagy a kiválasztott és a szomszédai; nagy körnél a közös elemeken át kapcsolódó nagy körök is
function kiemel() {
  const q = fold(AKT.szuro.q), v = AKT.valasztott; let be = null, kozvetlen = null;
  if (q) be = new Set(AKT.nodes.filter(n => (n.keres = n.keres || keresSzoveg(n)).includes(q)));
  else if (v) { be = new Set([v, ...v.nb]); kozvetlen = new Set(be); if (v.o) v.nb.forEach(m => m.e && m.nb.forEach(x => be.add(x))); }
  const sok = v && [...v.nb].filter(m => m.gazda).length > 16;  // sok saját elemnél csak a közösek felirata látszik
  AKT.nodes.forEach(n => { n.g.classList.toggle("faded", !!be && !be.has(n));
    n.g.classList.toggle("show", !!kozvetlen && kozvetlen.has(n) && !(n.gazda && sok && n !== v)); if (n.o) n.korl.classList.toggle("kivalasztva", n === v); });
  AKT.edges.forEach(e => e.line.classList.toggle("faded", !!be && !(be.has(e.a) && be.has(e.b) && (!kozvetlen || kozvetlen.has(e.b) || e.a === v))));
}
function szur() {
  const s = AKT.szuro;
  AKT.nodes.forEach(n => { if (n.o) n.hidden = s.csoport.has(n.o.csoport) || (s.csakHibas && !n.o.hibak) || (s.uresRejt && ures(n.o)); });
  AKT.nodes.forEach(n => { if (n.e) n.hidden = !s.elemek || [...n.nb].every(m => m.hidden); n.g.style.display = n.hidden ? "none" : ""; });
  AKT.edges.forEach(e => e.line.style.display = e.a.hidden || e.b.hidden ? "none" : "");
  kiemel();
}
function ujra() { szur(); elrendez(AKT); rajzHely(); illeszt(); }
// legördülő lista (az áttekintésben és a részletes nézetben is): a választott folyamat / szabályzat / irányelv részletes, kártyás nézete
function valasztoLista(t, akt) {
  const lista = t.csoportok.map(c => `<optgroup label="${esc(c.nev)}">${t.objektumok.filter(o => o.csoport === c.nev)
    .sort((a, b) => fnev(a).localeCompare(fnev(b), "hu", {numeric: true})).map(o => `<option value="${esc(o.id)}"${o.id === akt ? " selected" : ""}>${esc(rov(fnev(o), 60))}</option>`).join("")}</optgroup>`).join("");
  return `<select id=valaszto class=btn title="A részletes, kártyás nézet megnyitása" onchange="this.value && reszletes(this.value)">${akt ? "" : "<option value=''>Részletes nézet…</option>"}${lista}</select>`;
}
function savRajz() {
  const s = AKT.szuro, t = AKT.t;
  bar.innerHTML = `<span id=filters></span>${valasztoLista(t)}
    <input id=q placeholder="Keresés…" value="${esc(s.q)}"><button class=btn onclick="illeszt()" title="Az egész gráf a képernyőre">Teljes gráf</button>`;
  const filt = document.getElementById("filters");
  const chip = (nev, pont, be, cb, tipp) => { const c = document.createElement("span"); c.className = "chip" + (be ? "" : " off"); c.title = tipp || "";
    c.innerHTML = `<span class=dot style="${pont}"></span>` + esc(nev); c.onclick = () => { cb(); c.classList.toggle("off"); ujra(); }; filt.appendChild(c); };
  t.csoportok.forEach(c => chip(`${c.nev} (${t.objektumok.filter(o => o.csoport === c.nev).length})`, "background:" + c.szin, !s.csoport.has(c.nev), () => s.csoport.has(c.nev) ? s.csoport.delete(c.nev) : s.csoport.add(c.nev)));
  if (t.tipusok.length) chip("kapcsolódó elemek", "background:var(--entitas)", s.elemek, () => { s.elemek = !s.elemek; });
  if (t.tipusok.length) chip("csak hibás", "background:var(--hiba)", s.csakHibas, () => { s.csakHibas = !s.csakHibas; });
  chip(`${t.tipusok.length ? "tudáselem" : "dokumentum"} nélküliek elrejtése (${t.objektumok.filter(ures).length})`, "background:#fff;border:1.5px dashed #64748b", s.uresRejt, () => { s.uresRejt = !s.uresRejt; },
    "A szaggatott, üres körök elrejtése: nincs hozzájuk dokumentum, vagy egyikből sem jött ki adat");
  document.getElementById("q").oninput = ev => { s.q = ev.target.value; kiemel(); };
}
function attekintes(k) {
  const t = TAB[k] || (AKT && AKT.t) || DATA.fulek[0];
  nezet = "attekintes"; drag = null; fulJelol(t.kod); history.replaceState(null, "", t.kod === "folyamatok" ? "#" : "#ful=" + t.kod);
  AKT = GRAFOK[t.kod] = GRAFOK[t.kod] || epit(t);
  savRajz(); rajz(); szur(); if (!AKT.kesz) elrendez(AKT); rajzHely(); illeszt(); valaszt(null);
}
function valaszt(n) {
  AKT.valasztott = n; kiemel();
  panel.innerHTML = !n ? fulPanel(AKT.t) : n.o ? objektumPanel(n.o, true) : entitasPanel(n.e); panel.scrollTop = 0;
}
// link egy másik folyamatra / szabályzatra / irányelvre. Áttekintésben a saját fülén középre hozza; ha egy szűrő elrejtette, visszakapcsolja
function ugras(id) {
  const o = O[id]; if (!o) return;
  if (nezet === "reszletes") { reszletes(id); return; }  // a részletes nézetből a másik részletes nézetébe lép
  if (nezet !== "attekintes" || AKT.t.kod !== o.ful) attekintes(o.ful);
  const n = AKT.byId["o:" + id], s = AKT.szuro;
  if (n.hidden) { s.csoport.delete(o.csoport); s.csakHibas = s.csakHibas && !!o.hibak; s.uresRejt = s.uresRejt && !ures(o); savRajz(); ujra(); }
  kozepre(n);
}
function kozepre(n) { const k = Math.max(view.k, 1.3); view = {k, x: W() / 2 - n.x * k, y: H() / 2 - n.y * k}; applyView(); valaszt(n); }
const elemre = id => { const n = AKT && AKT.byId["e:" + id]; if (nezet === "attekintes" && n && !n.hidden) kozepre(n); else panel.innerHTML = entitasPanel(E[id]); };
const objLink = id => O[id] ? `<a class=link data-id="${esc(id)}" onclick="ugras(this.dataset.id)">${esc(fnev(O[id]))}</a>` : esc(id);
const entLink = (id, nev) => `<a class=link data-id="${esc(id)}" onclick="elemre(this.dataset.id)">${esc(nev || E[id].label)}</a>`;
const objektumai = e => [...new Set(e.kapcsolatok.map(k => k.objektum))];
const hanyban = e => DATA.fulek.map(t => [objektumai(e).filter(id => O[id].ful === t.kod).length, t.miben]).filter(x => x[0]).map(x => x.join(" ")).join(" · ");
function fulPanel(t) {
  const os = t.objektumok, N = GRAFOK[t.kod].nodes.filter(n => n.e), kozos = N.filter(n => n.fok > 1).sort((a, b) => b.fok - a.fok);
  const tes = os.flatMap(o => o.tudaselemek), van = os.reduce((s, o) => s + meglevo(o), 0), hibas = os.filter(o => o.hibak).length;
  const nincs = t.kod === "folyamatok" ? `<b>${DATA.van_db ? "Az adatbázis üres" : "Nincs adatbázis"}</b>, ezért nincs mit kirajzolni. A teljes futás (py extract.py) készíti el.`
    : DATA.kategorizalva ? "A mappaszerkezetben nincs ilyen objektum." : "Még nincs hozzá adat: egy teljes futás (py extract.py) vagy a kategorizálás (py kategorizalas.py, utána py graf.py) készíti el.";
  return `<h2>${esc(t.cim)}</h2>${os.length ? "" : `<p>${nincs}</p>`}
    <div class=meta>Nagy kör: egy ${esc(t.mi)}. Kis sárga: a hozzá tartozó elem (pl. szerepkör, kontakt, hivatkozás, melléklet); ami többhöz is tartozik, az összeköti őket.
      Kattintás: részletek. Dupla kattintás: részletes nézet, melyik tudáselem melyik dokumentumból jön.</div>
    <div class=stat><div><b>${os.length}</b>${esc(t.mi)}</div><div><b>${new Set(os.flatMap(o => o.dokumentumok)).size}</b>dokumentum</div><div><b>${van}/${tes.length}</b>tudáselem</div>
      <div><b>${N.length}</b>kapcsolódó elem</div><div><b>${kozos.length}</b>közös elem</div><div><b style="color:var(--hiba)">${hibas}</b>hibás ${esc(t.mi)}</div></div>
    ${t.tipusok.length ? `<h3>Tudáselem-típusok</h3>${t.tipusok.map(x => { const en = tes.filter(y => y.tipus === x.kod);
      return `<div><span class=dot style="background:${x.szin}"></span> ${esc(x.megnevezes)}: <b>${en.filter(megvan).length}</b>/${en.length}</div>`; }).join("")}
    <h3>Leggyakoribb közös elemek</h3><ul class=lista>${kozos.slice(0, 12).map(n => `<li>${entLink(n.e.id)} <span class=meta>${n.fok} ${esc(t.miben)}</span></li>`).join("") || "<li class=meta>nincs</li>"}</ul>`
      : "<p><b>Ehhez a területhez még nincs tudáselem-típus</b>, ezért csak a nagy körök látszanak; a dokumentumaik a részletes nézetben.</p>"}
    ${t.hibak.length ? `<h3>Egyik nagy körhöz sem köthető hibák (${t.hibak.length})</h3>` + t.hibak.map(hibaHtml).join("") : ""}
    ${t.kivul.length ? `<h3>Egyik ${esc(t.mi)} mappájában sincs benne: ${t.kivul.length} fájl</h3><details><summary class=link>Lista</summary>${dokLista(t.kivul)}</details>` : ""}
    <h3>Jelmagyarázat</h3>${t.csoportok.map(c => `<div><span class=dot style="background:${c.szin}"></span> ${esc(c.nev)}</div>`).join("")}
    <div class=meta>a nagy kör mérete: hány tudáselem van meg; szaggatott, üres: ${t.tipusok.length ? "egy sincs" : "nincs dokumentuma"} · piros keret és szám: hibák · színes vonal: a tudáselem típusa ·
      szürke vonal: az egyik mappája a másikban van${t.kod === "szabalyzatok" ? " · nyíl két szabályzat között: az egyik hivatkozik a másikra (a kapcsolatai vagy a mellékletei között szerepel)" : ""} · görgő: nagyítás, húzás: mozgatás</div>
    ${DATA.kategorizalva ? `<p class=meta>A kategorizálás ideje: ${DATA.kategorizalva}</p>` : ""}`;
}
const SULY = {nagy: ["NAGY", "#991b1b", "#fef2f2", "var(--hiba)"], kicsi: ["kicsi", "#854d0e", "#fefce8", "var(--warn)"], info: ["info", "#475569", "#f8fafc", "#94a3b8"]};
const hibaHtml = h => { const s = SULY[h.sulyossag] || SULY.nagy;
  return `<div class=hiba style="border-left-color:${s[3]};background:${s[2]}"><b style="color:${s[1]}">${s[0]}</b> · <b>${esc(h.eset)}</b> · ${esc(h.tipus)}<br>${esc(h.szoveg)}</div>`; };
const SZINT = {biztos: "biztos", valoszinu: "valószínű", bizonytalan: "BIZONYTALAN"};
const EGYEZES = {valasztott: "választott", egyezik: "egyezik a választottal (megerősíti)", kis_elteres: "kicsit eltér",
                 elter: "ELLENTMOND (gyengíti)", nincs_osszevetes: "nincs összevetve"};
const allapotChip = t => `<span class="allapot ${t.allapot}">${esc(ALLAPOT[t.allapot] || t.allapot)}${t.megbizhatosag != null ? " · " + Math.round(t.megbizhatosag * 100) + "%" : ""}${t.szint ? " · " + SZINT[t.szint] : ""}</span>`;
const teElemek = t => !t.elemek.length ? "" : t.elemek.some(x => x.kapcsolodo) ? kapcsolodoLista(t) : (l => t.elemek.length > 10 ? `<details><summary class=link>${t.elemek.length} elem</summary>${l}</details>` : l)(
  `<ul class=lista>${t.elemek.map(x => x.melleklet ? mellekletSor(x.melleklet, x.id) : `<li>${entLink(x.id)}${x.minosito ? ` <span class=meta>${esc(x.minosito)}</span>` : ""}</li>`).join("")}</ul>`);
const forrasSor = t => t.forras_fajl ? `<div class=meta>forrás: ${fajlLink(t.forras_fajl)}${t.forras_hely ? " · " + esc(t.forras_hely) : ""}${t.forras_datum ? " · " + esc(t.forras_datum) : ""}</div>` : "";
function objektumPanel(o, gomb) {  // folyamat / szabályzat / irányelv: mindhárom fülön ugyanez
  const gyerek = TAB[o.ful].objektumok.filter(x => x.szulo === o.id), kozos = {};
  o.tudaselemek.forEach(t => t.elemek.forEach(x => objektumai(E[x.id]).forEach(id => { if (id !== o.id) (kozos[id] = kozos[id] || new Set()).add(E[x.id].label); })));
  const kz = Object.entries(kozos).sort((a, b) => b[1].size - a[1].size);
  return `<div class=meta>${esc(TAB[o.ful].mi)} · ${esc(o.terulet)}</div><h2>${esc(fnev(o))}</h2>
    <div class=meta>${o.dokumentumok.length} dokumentum · ${meglevo(o)}/${o.tudaselemek.length} tudáselem · ${o.hibak} hiba</div>
    ${gomb ? `<p><button class="btn primary" data-id="${esc(o.id)}" onclick="reszletes(this.dataset.id)">Részletes nézet megnyitása →</button></p>` : ""}
    ${O[o.szulo] ? `<h3>Ez alá tartozik</h3>${objLink(o.szulo)}` : ""}
    ${gyerek.length ? `<h3>Alá tartozik (${gyerek.length})</h3><ul class=lista>${gyerek.map(g => `<li>${objLink(g.id)}</li>`).join("")}</ul>` : ""}
    <h3>Tudáselemek</h3>${o.tudaselemek.map(t => `<div class=te><span class=dot style="background:${t.szin}"></span> <b>${esc(t.megnevezes)}</b> ${allapotChip(t)}
      ${t.elemek.length ? teElemek(t) : t.ertek_szoveg ? `<div class=ertek>${esc(rov(t.ertek_szoveg, 300))}</div>` : ""}
      ${t.hianyzo_dok ? `<div class=meta>hiányzik: ${esc(t.hianyzo_dok.join(", "))}</div>` : ""}${forrasSor(t)}
      ${t.hibak.map(hibaHtml).join("")}</div>`).join("") || "<div class=meta>Ehhez még nincs tudáselem.</div>"}
    ${kz.length ? `<h3>Közös elem köti össze ezekkel (${kz.length})</h3><ul class=lista>${kz.slice(0, 30).map(([id, s]) => `<li>${objLink(id)}<br><span class=meta>${esc(rov([...s].join(", "), 120))}</span></li>`).join("")}</ul>` : ""}
    ${o.dokumentumok.length ? `<details><summary class=link style="margin-top:14px">Dokumentumok (${o.dokumentumok.length})</summary>${dokLista(o.dokumentumok.map(d => [d, DATA.dokumentumok[d].kat]))}</details>` : ""}`;
}
const MEZO_NEV = {fajta: "fajta", megnevezes: "megnevezés", nev: "név", szerepkor: "szerepkör", email: "e-mail",
                 pozicio: "pozíció (egységes)", valtozatok: "így is írják", felirat: "a forrás így nevezi",
                 telefon: "telefon", url: "cím", cimke: "címke"};
function kartyaPanel(e) {  // kontakt / hivatkozás: maga az entitás egy kártya
  // fejben a közös, azonosító adatok; folyamatonként / szabályzatonként külön a szerep (megnevezés, szerepkör), a címkék, a forrás és a
  // megbízhatóság: más folyamatban más szerepben lehet
  const ertek = (m, v) => m === "url" ? `<a href="${esc(v)}" target=_blank>${esc(v)}</a>` : m === "email" ? `<a href="mailto:${esc(v)}">${esc(v)}</a>` : esc(v);
  const tabla = o => Object.keys(o).length ? `<table class=adat>${Object.entries(o).map(([m, v]) => `<tr><td class=meta>${esc(MEZO_NEV[m] || m)}</td><td>${ertek(m, v)}</td></tr>`).join("")}</table>` : "";
  const doboz = (k, fejlec) => `<div class=te>
      ${fejlec}
      <div class=meta>megbízhatóság: <b>${Math.round((k.megbizhatosag || 0) * 100)}%</b> · ${k.link ? "link mögött" : "csak szövegként (link nélkül)"}</div>
      ${tabla(k.adatok || {})}
      <ul class=lista>${(k.elofordulasok || []).map(o => `<li><b>${esc(o.dokumentum.split("/").pop())}</b>${o.hely ? ` <span class=meta>· ${esc(o.hely)}</span>` : ""}
        <br><span class=meta>${o.cimke || o.megnevezes ? `a forrásban: „${esc(o.cimke || o.megnevezes)}” · ` : "a forrásban felirat nélkül · "}${o.tooltip ? `tooltip: „${esc(o.tooltip)}” · ` : ""}${o.link ? "link" : "szöveg"}</span></li>`).join("")}</ul></div>`;
  return `<div class=meta>${(e.kozos || {}).url ? "hivatkozás" : "kontakt"}</div><h2>${esc(e.label)}</h2>
    <div class=meta>${hanyban(e)}</div>
    ${tabla(e.kozos || {})}
    ${(e.hibak || []).length ? `<h3>Hibalista (${e.hibak.length})</h3>` + e.hibak.map(hibaHtml).join("") : ""}
    ${DATA.fulek.map(t => [t, e.kapcsolatok.filter(k => O[k.objektum].ful === t.kod)]).filter(x => x[1].length).map(([t, ks]) =>
      `<h3>${esc(t.cim)} (${ks.length})</h3>` + ks.map(k => doboz(k, `<b>${objLink(k.objektum)}</b> <span class=meta>${esc(k.tipus)}</span>`)).join("")).join("")}`;
}
function entitasPanel(e) {
  if (e.kartya) return kartyaPanel(e);
  const by = {}; e.kapcsolatok.forEach(k => (by[k.objektum] = by[k.objektum] || []).push(k));
  const m = e.melleklet, szemelyek = m ? [] : [...new Set(e.kapcsolatok.map(k => Object.values(k.tobbi || {}).join(" ")).filter(Boolean))];
  return `<div class=meta>${m ? "melléklet" : e.szabalyzat ? "hivatkozott szabályzat" : e.kulso ? "külső dokumentum (jogszabály, szerződés)" : "kapcsolódó elem"}</div><h2>${esc(e.label)}</h2>
    <div class=meta>${hanyban(e)}</div>
    ${m ? `<ul class=lista>${mellekletSor(m)}</ul>` : ""}
    ${e.kapcsolodo ? `<ul class=lista>${kapcsolodoSor(e.kapcsolodo)}</ul>` : ""}
    ${e.szabalyzat ? `${e.szabalyzat.megvan ? `<p><button class="btn primary" data-id="${esc(e.szabalyzat.objektum)}" onclick="reszletes(this.dataset.id)">Részletes nézet megnyitása →</button></p>` : "<p>Nincs a forrásdokumentumok között, csak hivatkoznak rá.</p>"}${e.szabalyzat.url ? `<p><a class=link target=_blank href="${esc(e.szabalyzat.url)}">a hivatkozás linkje</a></p>` : ""}` : ""}
    ${szemelyek.length ? `<h3>Kiegészítő adat (pl. személy)</h3><div class=meta>${szemelyek.map(esc).join(" · ")}</div>` : ""}
    <h3>Itt szerepel</h3><ul class=lista>${Object.entries(by).map(([id, ks]) => `<li>${objLink(id)}<br>
      <span class=meta>${ks.map(k => esc(k.tipus + (k.minosito ? ": " + k.minosito : "") + (m && k.tobbi.nev ? ": " + k.tobbi.nev : ""))).join(" · ")}</span>
      ${ks.some(k => (k.dokumentumok || []).length) ? `<br><span class=meta>dokumentumok: ${esc([...new Set(ks.flatMap(k => k.dokumentumok || []))].map(fajlnev).join(", "))}</span>` : ""}</li>`).join("")}</ul>`;
}

// ================= RÉSZLETES NÉZET (bármelyik nagy körre): Dokumentumok -> Tudáselemek -> Entitások =================
let FN = null;
const katNev = d => d.kat.length ? d.kat.join(" + ") : BESNEK;
// mi lett a dokumentummal a kinyeréskor: jött belőle adat | kerestek benne, de nem volt | a kategóriájában egyik kinyerő sem keres
const dokSors = (d, adott) => adott ? "" : d.duplikatum ? " · duplikátum" : d.megnyitva ? " · nincs benne adat" : " · nem keresünk benne";
function reszletes(id) {
  const f = O[id]; if (!f) return;
  nezet = "reszletes"; drag = null; fulJelol(f.ful); history.replaceState(null, "", "#f=" + encodeURIComponent(id));
  bar.innerHTML = `<button class=btn onclick="attekintes('${f.ful}')">← Áttekintés</button>${valasztoLista(TAB[f.ful], id)}<h1>${esc(fnev(f))}</h1>
    <span class=meta>${esc(f.terulet)}</span>
    <span class=meta style="margin-left:auto">teli vonal: ebből lett a tudáselem · szaggatott: további jelölt · piros: eltérő jelölt · kék kártya: másik szabályzat</span>`;
  vp.innerHTML = ""; const g = el("g", {}, vp), eg = el("g", {}, g), ng = el("g", {}, g);
  const X = {dok: 0, te: 400, ent: 800}, DW = 290, TW = 300, EW = 220;
  // dokumentumok: előbb amelyik forrás, utána a többi típus szerint
  const forras = new Set(f.tudaselemek.flatMap(t => t.jeloltek.map(j => j.fajl)));
  const doks = f.dokumentumok.map(id => DATA.dokumentumok[id]).filter(Boolean)
    .sort((a, b) => (forras.has(b.id) - forras.has(a.id)) || (b.megnyitva - a.megnyitva) || (!a.kat.length - !b.kat.length) || katNev(a).localeCompare(katNev(b)) || a.nev.localeCompare(b.nev));
  const entIds = []; f.tudaselemek.forEach(t => t.elemek.forEach(x => { if (!entIds.includes(x.id)) entIds.push(x.id); }));
  const DH = 46, TH = 70, EH = 36, GAP = 12;
  const mag = [doks.length * (DH + GAP), f.tudaselemek.length * (TH + GAP), entIds.length * (EH + GAP)], max = Math.max(...mag, 100);
  const y0 = i => (max - mag[i]) / 2 + 30;
  FN = {f, kartyak: {}, elek: []};
  [["DOKUMENTUMOK", X.dok, DW], ["TUDÁSELEMEK", X.te, TW], ["KAPCSOLÓDÓ ELEMEK", X.ent, EW]].forEach(([t, x, w], i) =>
    el("text", {class: "oszlopfej", x: x + w / 2, y: y0(i) - 14, "text-anchor": "middle"}, ng).textContent = t + ` (${[doks, f.tudaselemek, entIds][i].length})`);
  const kartya = (id, x, y, w, h, opts) => {
    const c = el("g", {class: "card", transform: `translate(${x},${y})`, style: "cursor:pointer"}, ng);
    el("rect", {class: "box", width: w, height: h, rx: 10, fill: opts.fill || "#fff", stroke: opts.stroke || "#e2e8f0",
                "stroke-width": opts.sw || 1, "stroke-dasharray": opts.dash || "", opacity: opts.opacity || 1}, c);
    [].concat(opts.csik || []).forEach((sz, i, m) => el("rect", {y: i * h / m.length, width: 5, height: h / m.length, rx: m.length > 1 ? 0 : 2.5, fill: sz}, c));
    (opts.sorok || []).forEach((s, i) => el("text", {x: 14, y: 18 + i * 16, class: i ? "cimke" : "", style: i ? "" : "font-size:13px;font-weight:600;fill:#0f172a"}, c).textContent = s);
    if (opts.jel) { el("rect", {x: w - opts.jel.w - 10, y: 8, width: opts.jel.w, height: 18, rx: 9, fill: opts.jel.bg}, c);
      el("text", {x: w - opts.jel.w / 2 - 10, y: 21, "text-anchor": "middle", style: `font-size:10.5px;fill:${opts.jel.fg}`}, c).textContent = opts.jel.t; }
    if (opts.hiba) { el("circle", {cx: w - 4, cy: 4, r: 8, fill: "var(--hiba)"}, c);
      el("text", {x: w - 4, y: 7.5, "text-anchor": "middle", style: "fill:#fff;font-size:9.5px;font-weight:700"}, c).textContent = opts.hiba; }
    el("title", {}, c).textContent = opts.title || "";
    c.addEventListener("click", ev => { ev.stopPropagation(); fnValaszt(id); });
    FN.kartyak[id] = {g: c, x, y, w, h};
  };
  doks.forEach((d, i) => kartya("d:" + d.id, X.dok, y0(0) + i * (DH + GAP), DW, DH, {
    csik: d.kat.length ? d.kat.map(k => KAT_SZIN[k]) : "#cbd5e1", opacity: forras.has(d.id) ? 1 : .75, dash: forras.has(d.id) ? "" : "4 3",
    sorok: [rov(d.nev, 38), rov(katNev(d) + dokSors(d, forras.has(d.id)), 48)], title: d.id + "\n" + katNev(d) + dokSors(d, forras.has(d.id)) }));
  const JEL = {megbizhato: {t: "elsődleges", bg: "#dcfce7", fg: "#166534", w: 70}, potolt: {t: "gyengébb forrás", bg: "#fef9c3", fg: "#854d0e", w: 96},
               hianyzik: {t: "nincs benne", bg: "#fee2e2", fg: "#991b1b", w: 78}, nincs_dokumentum: {t: "nincs dokumentum", bg: "#f1f5f9", fg: "#475569", w: 104},
               nincs: {t: "nincs", bg: "#f1f5f9", fg: "#475569", w: 44}};
  f.tudaselemek.forEach((t, i) => { const van = megvan(t);
    const masodik = van ? (t.darab ? `${t.darab} elem · ` : "") + rov((t.ertek_szoveg || "").split("\n")[0], 36)
                        : t.allapot === "nincs_dokumentum" ? "hiányzik: " + rov((t.hianyzo_dok || []).join(", "), 30) : t.allapot === "nincs" ? "a dokumentumában nem szerepel" : "a forrásdokumentumban nem található";
    kartya("t:" + t.kulcs, X.te, y0(1) + i * (TH + GAP), TW, TH, {csik: t.szin, dash: van ? "" : "5 4", fill: van ? "#fff" : "#fafafa",
      stroke: t.hibak.length ? "var(--hiba)" : "#e2e8f0", sw: t.hibak.length ? 1.6 : 1, jel: JEL[t.allapot], hiba: t.hibak.length || 0,
      sorok: [t.megnevezes, masodik, van ? rov(t.gyujto ? new Set(t.jeloltek.map(j => j.fajl)).size + " dokumentumban" : t.forras + (t.forras_datum ? " · " + t.forras_datum : ""), 44) : ""], title: t.ertek_szoveg || ALLAPOT[t.allapot] }); });
  // kék: hivatkozás egy másik nagy körre (folyamat / szabályzat / irányelv); szaggatott, ha az nincs a források között. Sárga: minden más
  entIds.forEach((id, i) => { const e = E[id], n = objektumai(e).length, hiv = e.szabalyzat;
    kartya("e:" + id, X.ent, y0(2) + i * (EH + GAP), EW, EH, {fill: hiv ? "#eff6ff" : "#fffbeb", stroke: hiv ? "#60a5fa" : "#fcd34d", csik: hiv ? "#2563eb" : "var(--entitas)", dash: hiv && !hiv.megvan ? "5 4" : "",
      sorok: [rov(e.label, n > 1 ? 18 : 28)], jel: n > 1 ? {t: `${n} helyen`, bg: hiv ? "#dbeafe" : "#fef3c7", fg: hiv ? "#1e40af" : "#92400e", w: 56} : null,
      title: e.label + (hiv ? hiv.megvan ? "\ndupla kattintás: a részletes nézete" : "\nnincs a forrásdokumentumok között" : "") });
    if (hiv && O[hiv.objektum]) FN.kartyak["e:" + id].g.addEventListener("dblclick", ev => { ev.stopPropagation(); reszletes(hiv.objektum); }); });
  // élek
  const gorbe = (a, b, attrs, cimke) => { const x1 = a.x + a.w, y1 = a.y + a.h / 2, x2 = b.x, y2 = b.y + b.h / 2, dx = (x2 - x1) / 2;
    const p = el("path", {d: `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`, fill: "none", "marker-end": "url(#nyil)", ...attrs}, eg);
    if (cimke) el("title", {}, p).textContent = cimke; return p; };
  f.tudaselemek.forEach(t => { const tk = FN.kartyak["t:" + t.kulcs], elter = t.hibak.some(h => h.eset === "elter");
    const voltDok = new Set();
    t.jeloltek.forEach(j => { const dk = FN.kartyak["d:" + j.fajl]; if (!dk) return;
      if (t.gyujto) { if (voltDok.has(j.fajl)) return; voltDok.add(j.fajl); }  // gyűjtő: dokumentumonként egy él
      const valasztott = t.gyujto || j.fajl === t.forras_fajl;  // gyűjtő típus: minden dokumentumból jön adat
      const p = gorbe(dk, tk, {stroke: valasztott ? t.szin : (elter ? "var(--hiba)" : "#94a3b8"), "stroke-width": valasztott ? 2.6 : 1.4,
        "stroke-dasharray": valasztott ? "" : "6 4", opacity: valasztott ? .95 : .8},
        `${j.forras} -> ${t.megnevezes}${t.gyujto ? " (gyűjtő: minden dokumentumból)" : valasztott ? " (ebből lett a tudáselem)" : " (további jelölt)"}\n${rov(j.ertek_szoveg, 200)}`);
      FN.elek.push({p, a: "d:" + j.fajl, b: "t:" + t.kulcs}); });
    t.elemek.forEach(x => { const ek = FN.kartyak["e:" + x.id]; if (!ek) return;
      const p = gorbe(tk, ek, {stroke: t.szin, "stroke-width": 1.8, opacity: .75}, t.megnevezes + (x.minosito ? ": " + x.minosito : "")
        + (x.dokumentumok.length ? "\nDokumentumok: " + x.dokumentumok.map(fajlnev).join(", ") : ""));
      FN.elek.push({p, a: "t:" + t.kulcs, b: "e:" + x.id});
      x.dokumentumok.forEach(d => FN.elek.push({p: null, a: "d:" + d, b: "e:" + x.id}));  // kiemeléshez: dokumentum -> entitás
      if (x.minosito) { const mx = (tk.x + tk.w + ek.x) / 2, my = (tk.y + tk.h / 2 + ek.y + ek.h / 2) / 2;
        el("text", {x: mx, y: my - 3, "text-anchor": "middle", class: "lbl", style: "font-size:10px;fill:#475569"}, eg).textContent = x.minosito; } }); });
  fitBox(-20, 0, X.ent + EW + 20, max + 40);
  fnValaszt(null);
}
function fnValaszt(id) {
  if (!FN) return;
  const kapcs = new Set(id ? [id] : []);
  if (id) FN.elek.forEach(e => { if (e.a === id) kapcs.add(e.b); if (e.b === id) kapcs.add(e.a); });
  Object.entries(FN.kartyak).forEach(([k, c]) => { c.g.classList.toggle("faded", !!id && !kapcs.has(k)); c.g.classList.toggle("sel", k === id); });
  FN.elek.forEach(e => e.p && e.p.classList.toggle("faded", !!id && e.a !== id && e.b !== id));
  if (!id) { panel.innerHTML = objektumPanel(FN.f); return; }
  const [tip, kulcs] = [id.slice(0, 1), id.slice(2)];
  if (tip === "d") { const d = DATA.dokumentumok[kulcs];
    const ad = FN.f.tudaselemek.filter(t => t.jeloltek.some(j => j.fajl === kulcs));
    panel.innerHTML = `<div class=meta>dokumentum · ${esc(katNev(d))}</div><h2>${fajlLink(d.id)}</h2><div class="mono meta">${esc(d.id)}</div>
      ${!d.kat.length && d.megnyitva && d.kereses ? `<p class=meta>Egyik kategória sem igaz rá. A helye vagy a neve miatt átmenetileg úgy kerestünk benne, mintha ez lenne: ${esc(d.kereses)}.</p>` : ""}
      ${d.megnyitva ? `<p>${esc(d.cim || "")}</p><div class=meta>dátum: ${esc(d.datum || "?")}${d.azonosito ? " · azonosító: " + esc(d.azonosito) : ""}</div>` : ""}
      <h3>Ezekhez a tudáselemekhez ad adatot</h3>${ad.length ? ad.map(t => { const j = t.jeloltek.find(x => x.fajl === kulcs);
        return `<div class=te><b>${esc(t.megnevezes)}</b> ${j.fajl === t.forras_fajl ? '<span class="allapot megbizhato">ebből lett</span>' : '<span class=allapot>további jelölt</span>'}
          <div class=meta>${esc(j.hely || "")}</div><div class=ertek>${esc(rov(j.ertek_szoveg, 400))}</div></div>`; }).join("")
        : `<div class=meta>${d.duplikatum ? "Egyikhez sem: duplikátum, a másik példányát dolgoztuk fel." : d.megnyitva ? "Egyikhez sem: a kinyerők megnézték, de nem találtak benne adatot." : "Egyikhez sem: a kategóriájában egyik bekapcsolt kinyerő sem keres, ezért a kinyerés nem nyitotta meg."}</div>`}
      ${d.figyelmeztetes.length ? "<h3>Figyelmeztetések</h3>" + d.figyelmeztetes.map(w => `<div class=meta>• ${esc(w)}</div>`).join("") : ""}`;
  } else if (tip === "t") { const t = FN.f.tudaselemek.find(x => x.kulcs === kulcs);
    panel.innerHTML = `<div class=meta>tudáselem · ${esc(fnev(FN.f))}</div><h2>${esc(t.megnevezes)}</h2>${allapotChip(t)}
      ${t.raci ? `<h3>RACI-mátrix</h3>${raciTabla(t.raci)}` : t.ertek_szoveg ? `<h3>Érték</h3>${t.elemek.some(x => x.melleklet || x.kapcsolodo) ? teElemek(t) : `<div class=ertek>${esc(t.ertek_szoveg)}</div>`}` : ""}
      ${t.ertek_szoveg ? `
        <h3>Forrás</h3><div class=meta>${esc(t.forras)} · ${esc(t.forras_hely || "")} · ${esc(t.forras_datum || "?")}</div>${t.forras_fajl ? `<div>${fajlLink(t.forras_fajl)}</div>` : ""}` : ""}
      ${t.hianyzo_dok ? `<h3>Miért nincs</h3><div>Nincs hozzá forrásdokumentum: ${esc(t.hianyzo_dok.join(", "))}. A tudáselemet nem is kerestük.</div>` : ""}
      ${t.allapot === "hianyzik" ? `<h3>Miért nincs</h3><div>A forrásdokumentum megvan, de nem található benne (lásd a hibalistát).</div>` : ""}
      ${t.jeloltek.length > 1 ? `<h3>Jelöltek (${t.jeloltek.length})</h3>` + t.jeloltek.map(j => `<div class=te><b>${esc(j.forras)}</b>
        ${j.egyezes ? `<span class="allapot ${j.egyezes === "valasztott" || j.egyezes === "egyezik" ? "megbizhato" : ""}">${esc(EGYEZES[j.egyezes] || j.egyezes)}</span>` : ""}<div class="mono meta">${esc(j.fajl)}</div>
        <div class=meta>${esc(j.hely || "")} · ${esc(j.datum || "?")}${j.megbizhatosag != null ? " · " + Math.round(j.megbizhatosag * 100) + "%" : ""}</div>${j.raci ? raciTabla(j.raci, j.fajl === t.forras_fajl ? null : t.raci)
          : `<div class=ertek>${esc(rov(j.ertek_szoveg, 300))}</div>`}</div>`).join("") : ""}
      ${t.hibak.length ? `<h3>Hibalista (${t.hibak.length})</h3>` + t.hibak.map(hibaHtml).join("") : ""}`;
  } else { panel.innerHTML = entitasPanel(E[kulcs]); }
}

// ================= dokumentumok, mellékletek, fülek =================
const KAT_SZIN = {}, BESNEK = "Besorolatlan";  // a leggyakoribb kategóriák kapnak színt, mindhárom fülön ugyanazt; a többi szürke
(function () { const db = {}; Object.values(DATA.dokumentumok).forEach(d => d.kat.forEach(k => db[k] = (db[k] || 0) + 1));
  Object.keys(db).sort((a, b) => db[b] - db[a] || a.localeCompare(b)).forEach((k, i) => KAT_SZIN[k] = DATA.kat_szinek[i] || "#94a3b8"); })();
const MIBOL = {"kód": "a kódja", "sorszám": "a sorszáma", "kód és sorszám": "a szabályzat kódja és a sorszám"};
function mellekletSor(x, id) {  // id: a neve link a melléklet paneljére
  const hova = x.hogyan === "a szabályzaton belül" ? `magában a szabályzatban van: ${fajlLink(x.fajl)}`
    : [x.szabalyzat ? "lásd: " + objLink(x.szabalyzat) : "", x.fajl ? "→ " + fajlLink(x.fajl) : ""].filter(Boolean).join(" ") || (x.hivatkozott || x.fajta === "belső űrlap" ? "<span class=meta>nincs az állományban</span>" : x.fajta === "egyéb" ? "<span class=meta>nem keresünk hozzá fájlt</span>" : `<span class="allapot hianyzik">a fájlja nem található</span>${x.miert_nincs ? `<br><span class=meta>${esc(x.miert_nincs)}</span>` : ""}`);
  const fajta = x.hivatkozott ? "másik " + x.hivatkozott.slice(0, 2).toUpperCase() : x.fajta;
  const url = x.url && /^https?:/i.test(x.url) ? `<br><a class=link target=_blank href="${esc(x.url)}">az eredeti link</a>` : "";
  return `<li>${id ? entLink(id, x.nev) : esc(x.nev)}${[fajta, x.onallo].filter(Boolean).map(j => ` <span class=allapot>${esc(j)}</span>`).join("")}<br>${hova}${url}${MIBOL[x.hogyan] ? `<br><span class=meta>miből tudjuk: ${MIBOL[x.hogyan]}</span>` : ""}</li>`;
}
function kapcsolodoSor(x, id) {  // a „Hivatkozások és kapcsolatok” fejezet egy pontja, és amire mutat
  const url = x.url && /^https?:/i.test(x.url) ? `<br><a class=link target=_blank href="${esc(x.url)}">az eredeti link</a>` : "";
  return `<li>${id ? entLink(id, x.nev) : esc(x.nev)}${x.cel.map(c => `<br>→ ${[c.objektum ? objLink(c.objektum) : c.kod ? esc(c.kod) + " <span class=meta>nincs a forrásdokumentumok között</span>" : "", c.fajl ? fajlLink(c.fajl) : ""].filter(Boolean).join(" · ")}${c.hogyan === "név" ? " <span class=meta>(a pontos neve alapján)</span>" : ""}`).join("")}${url}</li>`;
}
function kapcsolodoLista(t) {  // felsorolásonként, a dokumentum sorrendjében
  const by = new Map(); t.elemek.filter(x => x.kapcsolodo).forEach(x => { const cs = x.kapcsolodo.csoport || ""; by.set(cs, [...(by.get(cs) || []), x]); });
  return [...by].map(([cs, xs]) => `${cs ? `<div class=meta style="margin-top:6px"><b>${esc(cs)}</b> (${xs.length})</div>` : ""}<ul class=lista>${xs.map(x => kapcsolodoSor(x.kapcsolodo, x.id)).join("")}</ul>`).join("");
}
const dokLista = dok => { const by = {}; dok.forEach(d => (d[1].length ? d[1] : [BESNEK]).forEach(k => (by[k] = by[k] || []).push(d)));
  return Object.keys(by).sort((a, b) => (a === BESNEK) - (b === BESNEK) || by[b].length - by[a].length).map(k => `<h3>${esc(k)} (${by[k].length})</h3><ul class=lista>${by[k].map(d =>
    `<li>${fajlLink(d[0])}${d[1].length > 1 ? `<br><span class=meta>${esc(d[1].join(" + "))}</span>` : ""}</li>`).join("")}</ul>`).join(""); };
function fulJelol(kod) { document.querySelectorAll("#fulek button").forEach(b => b.setAttribute("aria-selected", b.dataset.ful === kod)); }
document.getElementById("fulek").innerHTML = DATA.fulek.map(t => `<button role=tab data-ful="${t.kod}">${esc(t.cim)} <span>${t.objektumok.length}</span></button>`).join("")
  + `<span class=keszult>Készült: ${DATA.keszult}${DATA.van_db ? "" : " · nincs adatbázis"}</span>`;
document.querySelectorAll("#fulek button").forEach(b => b.onclick = () => attekintes(b.dataset.ful));

// indulás: #f=<objektum> -> részletes nézet, #ful=<fül>, különben a folyamatok áttekintése
const h = decodeURIComponent(location.hash || "");
if (h.startsWith("#f=") && O[h.slice(3)]) reszletes(h.slice(3)); else attekintes(h.startsWith("#ful=") ? h.slice(5) : "folyamatok");
</script></body></html>
"""


def write_graph(db_path, out_path, reg=None):
    """A gráf elkészítése a tudásbázisból a megadott HTML fájlba. Visszatérés: rövid összesítő szöveg."""
    from extract import olvasasra
    van_db = Path(db_path).is_file()
    con = olvasasra(db_path)
    try:
        teruletek, mikor = objektumok_be(Path(out_path).parent / "objektumok.json")
        g = {"keszult": time.strftime("%Y.%m.%d %H:%M"), "van_db": van_db, "kategorizalva": mikor, "kat_szinek": KAT_SZINEK,
             "forras_rel": forras_link(con, Path(out_path).parent) if van_db else None, **build_graph(con, reg, teruletek)}
    finally:
        con.close()
    data = json.dumps(g, ensure_ascii=False).replace("</", "<\\/")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(HTML.replace("__DATA__", data), encoding="utf-8")
    kozos = sum(1 for e in g["elemek"] if len({k["objektum"] for k in e["kapcsolatok"]}) > 1)
    db = {t["kod"]: len(t["objektumok"]) for t in g["fulek"]}
    return (f"{db['folyamatok']} folyamat, {len(g['dokumentumok'])} dokumentum, {len(g['elemek'])} entitás ({kozos} közös); "
            f"Szabályzatok: {db['szabalyzatok']}, Security: {db['security']}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tudásgráf HTML a tudásbázisból (automatikus, típusfüggetlen).")
    ap.add_argument("--db", default=str(HERE / "szabalyzat.db"))
    ap.add_argument("--ki", default=str(HERE / "kimenet" / "tudasgraf.html"))
    a = ap.parse_args()
    print(f"{a.ki}: {write_graph(a.db, a.ki)}")


if __name__ == "__main__":
    main()
