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

Három fül: Folyamatok (az alábbi két nézettel), Szabályzatok (SZ, UT, IE) és Security (ISS, CSD). A két utóbbi NEM az
adatbázisból jön, hanem a kategorizálás kimenetéből (kimenet/objektumok.json): az objektumok és a dokumentumaik,
kattintásra kategóriánként; tudáselem még nincs hozzájuk.

A Folyamatok két nézete:
  Áttekintés     a folyamatok (szín: Process Landscape terület) és a közös entitások: mely folyamatokat köt össze
                 ugyanaz a szerepkör
  Folyamatnézet  egy folyamat: Dokumentumok -> Tudáselemek -> Entitások oszlopokban; látszik, melyik tudáselem
                 pontosan melyik dokumentumból jött (a választott forrás teli, a többi jelölt szaggatott vonal)

A gráf nem tud semmit az egyes tudáselem-típusokról: a tudáselemek szerkezetéből rajzol, ezért egy új típus
magától megjelenik rajta. Két általános megállapodás az értékek formájáról (nem típushoz kötött):
  ELEM_AZONOSITO  egy listaelemben az első ilyen kitöltött mező azonosítja az entitást (szerepkör, nem a személy!;
                  kontaktnál a csoport megnevezése, a név, végül az e-mail-cím)
  EL_MINOSITO     ha egy listaelemben van ilyen mező, az az élre kerül (pl. a szereplő szerepe)

Csak OLVAS a tudásbázisból; a gráf nem kerül vissza az adatbázisba.
"""
import argparse
import json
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


FULEK = [  # a Folyamatok melletti fülek: (kód, cím, a config.json objektumlista "terulet" neve, mik az objektumai)
    ("szabalyzatok", "Szabályzatok", "Szabályzat landscape", "szabályzat (SZ), utasítás (UT) vagy IE"),
    ("security", "Security", "Security landscape", "ISS vagy CSD irányelv")]
KAT_SZINEK = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]  # a leggyakoribb dokumentumkategóriák; a többi szürke


def objektum_fulek(path):
    """A FULEK adatai a kategorizálás kimenetéből; ha még nem készült el (vagy sérült), üres fülek."""
    try:
        t = {x["nev"]: x for x in json.loads(Path(path).read_text(encoding="utf-8"))}
        mikor = time.strftime("%Y.%m.%d %H:%M", time.localtime(Path(path).stat().st_mtime))
    except (OSError, ValueError):
        t, mikor = {}, ""
    return {"van_objektum": bool(t), "kategorizalva": mikor, "kat_szinek": KAT_SZINEK, "ob_szinek": TERULET_SZINEK,
            "fulek": [{"kod": k, "cim": c, "mi": mi, "objektumok": t.get(n, {}).get("objektumok", []),
                       "kivul": t.get(n, {}).get("kivul", [])} for k, c, n, mi in FULEK]}


def dokumentumok_kategoriai(g, path):
    """A folyamatok dokumentumai a kategorizálásból (kimenet/objektumok.json): a folyamat mappájának MINDEN fájlja, a kategóriáival; az is, amelyiket a
    kinyerés nem nyitotta meg (a kategóriájában egyik kinyerő sem keres). Az üres kategórialista: besorolatlan."""
    tovabbi = g.pop("tovabbi_dokumentumok", {})
    try:
        t = next(x for x in json.loads(Path(path).read_text(encoding="utf-8")) if x["nev"] == FOLYAMAT_TERULET)
    except (OSError, ValueError, StopIteration):
        return g
    mappak = {f["mappa"]: f for f in g["folyamatok"]}
    for o in t["objektumok"]:
        for fajl, kat in o["dok"]:
            d = g["dokumentumok"].get(fajl)
            if d:
                d["kat"] = kat
            elif o["id"] in mappak:
                g["dokumentumok"][fajl] = {**tovabbi.get(fajl, {"id": fajl, "nev": fajl.rsplit("/", 1)[-1], "megnyitva": False,
                                                                "figyelmeztetes": []}), "kat": kat}
                mappak[o["id"]]["dokumentumok"].append(fajl)
    g["folyamaton_kivul"] = t["kivul"]
    return g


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


def build_graph(con, reg=None):
    reg = reg or tudas.load_registry()
    con.row_factory = sqlite3.Row
    tipusok = list(reg["tipusok"])
    tipus_szin = {k: TIPUS_SZINEK[i % len(TIPUS_SZINEK)] for i, k in enumerate(tipusok)}

    # folyamatok (a horgony)
    folyamatok = {}
    for r in con.execute("SELECT azonosito, nev, terulet, mappa FROM folyamat ORDER BY mappa"):
        f = dict(r)
        fk = folyamat_kulcs(f)
        folyamatok[fk] = {"id": fk, "nev": f["nev"], "azonosito": f["azonosito"], "terulet": f["terulet"] or "",
                          "fo_terulet": (f["terulet"] or "—").split(" / ")[0], "mappa": f["mappa"],
                          "dokumentumok": [], "tudaselemek": [], "hibak": 0}
    teruletek = sorted({f["fo_terulet"] for f in folyamatok.values()})

    # dokumentumok
    dokumentumok = {}
    for d in con.execute("SELECT * FROM forrasdokumentum"):
        dokumentumok[d["fajl"]] = {
            "id": d["fajl"], "nev": d["fajl"].rsplit("/", 1)[-1], "tipus": d["dokumentum_tipus"],
            # kat: a kategóriái (kategoriak.json); a kategorizálás pontosítja (dokumentumok_kategoriai)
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
    hibak, egyeb_hibak = defaultdict(list), []
    for h in con.execute("SELECT * FROM tudaselem_hiba ORDER BY id"):
        item = {"eset": h["eset"], "tipus": reg["tipusok"].get(h["tipus"], {}).get("megnevezes", h["tipus"]),
                "szoveg": h["szoveg"], "dokumentum": h["dokumentum"],
                "sulyossag": (h["sulyossag"] if "sulyossag" in h.keys() else None) or "nagy"}
        (hibak[h["tudaselem_kulcs"]] if h["tudaselem_kulcs"] else egyeb_hibak).append(item)

    # entitáskártyák (pl. kontaktkártya, tudas.py _kartyak): tudáselem -> a kártyája
    kartya_of = {}
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='entitas_kartya'").fetchone():
        for k in con.execute("SELECT kulcs, megnevezes, adatok FROM entitas_kartya"):
            kd = {"kulcs": k["kulcs"], "megnevezes": k["megnevezes"], **json.loads(k["adatok"])}
            for fo in kd["folyamatok"]:
                kartya_of[fo["tudaselem"]] = (kd, fo)

    # tudáselemek (minden folyamatnál minden típus: a hiányzó is, az okával) és az entitások
    elemek = {}
    sorok = {r["kulcs"]: r for r in con.execute("SELECT * FROM tudaselem")}
    for fk, f in folyamatok.items():
        for tk, kulcs, r in _folyamat_tudaselemei(fk, tipusok, reg, sorok):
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
                if _elem_lista(ertek):
                    for item in ertek:
                        if te["gyujto"]:  # kontakt / hivatkozás: saját kártya (az entitás maga az elem)
                            _kartya(elemek, item, fk, tdef, tipus_szin[tk], te,
                                    kartya_of.get(f"{kulcs}|{item.get('_kulcs')}"), hibak)
                            continue
                        ek = _elem_kulcs(item)
                        e = elemek.setdefault(ek, {"id": ek, "label": _elem_cimke(item), "kapcsolatok": []})
                        minosito = next((item[m] for m in EL_MINOSITO if item.get(m)), None)
                        tobbi = _elem_tobbi(item)
                        te["elemek"].append({"id": ek, "minosito": minosito, "tobbi": tobbi,
                                             "dokumentumok": item.get("dokumentumok") or []})  # gyűjtő típusnál
                        e["kapcsolatok"].append({"folyamat": fk, "tipus": tdef["megnevezes"], "szin": tipus_szin[tk],
                                                 "minosito": minosito, "tobbi": tobbi,
                                                 "dokumentumok": item.get("dokumentumok") or []})
            elif (fk, tk) in nincs_dok:
                te.update(allapot="nincs_dokumentum", hianyzo_dok=nincs_dok[(fk, tk)])
            else:
                te["allapot"] = "hianyzik"
            for j in te["jeloltek"]:  # név szerint kapcsolódó (nem a mappájában lévő) dokumentum is a folyamaté
                if j["fajl"] not in f["dokumentumok"] and j["fajl"] in dokumentumok:
                    f["dokumentumok"].append(j["fajl"])
            f["tudaselemek"].append(te)
            f["hibak"] += len(te["hibak"])

    hasznalt = {d for f in folyamatok.values() for d in f["dokumentumok"]}
    return {
        "tipusok": [{"kod": k, "megnevezes": reg["tipusok"][k]["megnevezes"], "szin": tipus_szin[k]} for k in tipusok],
        "teruletek": [{"nev": t, "szin": TERULET_SZINEK[i % len(TERULET_SZINEK)]} for i, t in enumerate(teruletek)],
        "folyamatok": list(folyamatok.values()),
        "dokumentumok": {k: v for k, v in dokumentumok.items() if k in hasznalt},
        "tovabbi_dokumentumok": {k: v for k, v in dokumentumok.items() if k not in hasznalt},  # pl. duplikátum
        "elemek": list(elemek.values()),
        "egyeb_hibak": egyeb_hibak,
    }


def _folyamat_tudaselemei(fk, tipusok, reg, sorok):
    """Egy folyamat tudáselemei típusonként: [(típus, kulcs, DB-sor vagy None)]. Gyűjtő típusnál (kontakt,
    hivatkozás) a DB-ben elemenként egy tudáselem van ("<típus>|<folyamat>|<elem>"); a gráfban ezek EGY dobozba
    kerülnek típusonként (pl. „Kontaktok”), a dokumentumaikhoz menő élekkel, és mindegyik elem külön entitás."""
    out = []
    for tk in tipusok:
        kulcs = f"{tk}|{fk}"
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


def _kartya(elemek, item, fk, tdef, szin, te, kartya=None, hibak=None):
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
    for k in KARTYA_KOZOS:
        if not kd and item.get(k) and not e["kozos"].get(k):
            e["kozos"][k] = item[k]
    te["elemek"].append({"id": ek, "minosito": None, "tobbi": {}, "dokumentumok": item.get("dokumentumok") or []})
    e["kapcsolatok"].append({"folyamat": fk, "tipus": tdef["megnevezes"], "szin": szin, "minosito": None, "tobbi": {},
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
  #filters { display:flex; gap:8px; flex-wrap:wrap; flex:1 1 320px; max-height:66px; overflow-y:auto; }  /* sok terület: görgethető, ne takarja ki a gráfot */
  .chip { display:inline-flex; align-items:center; gap:5px; border:1px solid var(--line); border-radius:999px;
          padding:2px 9px; font-size:12.5px; cursor:pointer; user-select:none; background:#fff; white-space:nowrap; }
  .chip.off { opacity:.4; } .dot { width:10px; height:10px; border-radius:50%; display:inline-block; }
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
  .stat b { font-size:20px; display:block; }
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
  .ov-e .lbl { display:none; } .ov-e.show .lbl, .zoomed .ov-e.big .lbl { display:block; }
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
const F = Object.fromEntries(DATA.folyamatok.map(f => [f.id, f]));
const E = Object.fromEntries(DATA.elemek.map(e => [e.id, e]));
const TER = Object.fromEntries(DATA.teruletek.map(t => [t.nev, t.szin]));
const ALLAPOT = {megbizhato: "elsődleges forrásból", potolt: "gyengébb forrásból", hianyzik: "a dokumentumban nincs meg",
                 nincs_dokumentum: "nincs forrásdokumentum"};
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
const meglevo = f => f.tudaselemek.filter(t => t.allapot === "megbizhato" || t.allapot === "potolt").length;

// ---------- nagyítás / mozgatás (mindkét nézet) ----------
let view = {x: 0, y: 0, k: 1}, pan = null, drag = null;
const applyView = () => { vp.setAttribute("transform", `translate(${view.x},${view.y}) scale(${view.k})`);
  svg.classList.toggle("zoomed", view.k >= 1.4); };
svg.addEventListener("wheel", ev => { ev.preventDefault(); const k = Math.min(4, Math.max(0.15, view.k * (ev.deltaY < 0 ? 1.12 : 1/1.12)));
  const r = svg.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
  view.x = mx - (mx - view.x) * k / view.k; view.y = my - (my - view.y) * k / view.k; view.k = k; applyView(); }, {passive: false});
const toWorld = ev => { const r = svg.getBoundingClientRect(); return [(ev.clientX - r.left - view.x) / view.k, (ev.clientY - r.top - view.y) / view.k]; };
svg.addEventListener("pointerdown", ev => { if (drag) return; pan = [ev.clientX - view.x, ev.clientY - view.y]; svg.style.cursor = "grabbing"; });
svg.addEventListener("pointermove", ev => { if (drag) { [drag.x, drag.y] = toWorld(ev); nezet === "objektum" ? obRender() : ovRender(); }
  else if (pan) { view.x = ev.clientX - pan[0]; view.y = ev.clientY - pan[1]; applyView(); } });
svg.addEventListener("pointerup", () => { drag = null; pan = null; svg.style.cursor = "grab"; });
function fitBox(x0, y0, x1, y1) { const top = Math.min(Math.max(70, bar.offsetHeight + 36), H() * .4), pad = 40;  // a sáv sosem veheti el a gráf helyét
  const k = Math.max(.03, Math.min((W() - 2 * pad) / Math.max(1, x1 - x0), (H() - top - pad) / Math.max(1, y1 - y0), 1.6));
  view = {k, x: (W() - (x1 - x0) * k) / 2 - x0 * k, y: top + (H() - top - pad - (y1 - y0) * k) / 2 - y0 * k}; applyView(); }

// ================= ÁTTEKINTÉS: folyamatok és közös entitások =================
const OV = {nodes: [], edges: [], byId: {}, nb: {}};
(function epit() {
  DATA.folyamatok.forEach(f => OV.nodes.push({id: "f:" + f.id, f, r: 9 + Math.min(9, 3 * meglevo(f)), szin: TER[f.fo_terulet] || "#64748b"}));
  DATA.elemek.forEach(e => { const fk = [...new Set(e.kapcsolatok.map(k => k.folyamat))];
    OV.nodes.push({id: "e:" + e.id, e, r: 4 + Math.min(7, 1.5 * fk.length), szin: "var(--entitas)", fokszam: fk.length}); });
  OV.nodes.forEach(n => { OV.byId[n.id] = n; OV.nb[n.id] = new Set([n.id]); });
  const seen = {};
  DATA.elemek.forEach(e => e.kapcsolatok.forEach(k => { const s = "f:" + k.folyamat, t = "e:" + e.id, key = s + "|" + t;
    if (!OV.byId[s]) return;
    if (!seen[key]) { seen[key] = {s, t, cimkek: [], szin: k.szin}; OV.edges.push(seen[key]); }
    seen[key].cimkek.push(k.tipus + (k.minosito ? ": " + k.minosito : ""));
    OV.nb[s].add(t); OV.nb[t].add(s); }));
  // kezdő hely: területenként egy-egy csoport körben; az entitás a folyamatai közepén
  const ter = DATA.teruletek.map(t => t.nev), R = 140 + 45 * ter.length;
  const center = Object.fromEntries(ter.map((t, i) => { const a = 2 * Math.PI * i / Math.max(1, ter.length) - Math.PI / 2;
    return [t, [R * Math.cos(a), R * Math.sin(a)]]; }));
  const db = {};
  OV.nodes.filter(n => n.f).forEach(n => { const c = center[n.f.fo_terulet] || [0, 0], i = db[n.f.fo_terulet] = (db[n.f.fo_terulet] || 0) + 1;
    const a = i * 2.4, rr = 18 * Math.sqrt(i); n.x = c[0] + rr * Math.cos(a); n.y = c[1] + rr * Math.sin(a); });
  OV.nodes.filter(n => n.e).forEach((n, i) => { const fs = [...OV.nb[n.id]].map(id => OV.byId[id]).filter(m => m.f);
    n.x = fs.length ? fs.reduce((s, m) => s + m.x, 0) / fs.length + 20 * Math.cos(i) : R * 1.6 * Math.cos(i);
    n.y = fs.length ? fs.reduce((s, m) => s + m.y, 0) / fs.length + 20 * Math.sin(i) : R * 1.6 * Math.sin(i); });
  OV.nodes.forEach(n => { n.vx = n.vy = 0; });
})();
let ovAlpha = 1;
function ovTick() {
  const ns = OV.nodes.filter(n => !n.hidden);
  for (let i = 0; i < ns.length; i++) for (let j = i + 1; j < ns.length; j++) {
    const a = ns[i], b = ns[j]; let dx = b.x - a.x, dy = b.y - a.y, d2 = dx*dx + dy*dy || 1;
    const f = (a.f && b.f ? 3200 : 1400) / d2 * ovAlpha, d = Math.sqrt(d2); dx /= d; dy /= d;
    a.vx -= dx*f; a.vy -= dy*f; b.vx += dx*f; b.vy += dy*f; }
  OV.edges.forEach(e => { const a = OV.byId[e.s], b = OV.byId[e.t]; if (a.hidden || b.hidden) return;
    let dx = b.x - a.x, dy = b.y - a.y; const d = Math.sqrt(dx*dx + dy*dy) || 1, f = (d - 70) * 0.04 * ovAlpha;
    dx /= d; dy /= d; a.vx += dx*f; a.vy += dy*f; b.vx -= dx*f; b.vy -= dy*f; });
  ns.forEach(n => { const g = OV.nb[n.id].size > 1 ? 0.004 : 0.02; n.vx -= n.x * g * ovAlpha; n.vy -= n.y * g * ovAlpha;
    if (n !== drag) { n.x += n.vx; n.y += n.vy; } n.vx *= 0.6; n.vy *= 0.6; });
  ovAlpha = Math.max(ovAlpha * 0.985, 0.02);
}
let ovG = null;
function ovRajz() {
  vp.innerHTML = ""; ovG = el("g", {}, vp);
  const eg = el("g", {}, ovG), ng = el("g", {}, ovG);
  OV.edges.forEach(e => { e.line = el("line", {stroke: e.szin, "stroke-opacity": .55, "stroke-width": 1.4}, eg);
    el("title", {}, e.line).textContent = e.cimkek.join("\n"); });
  OV.nodes.forEach(n => {
    const g = el("g", {class: n.e ? "ov-e" + (n.fokszam > 1 ? " big" : "") : "ov-f", style: "cursor:pointer"}, ng);
    if (n.f) { const ures = !meglevo(n.f);
      el("circle", {r: n.r, fill: ures ? "#fff" : n.szin, stroke: n.f.hibak ? "var(--hiba)" : (ures ? n.szin : "#fff"),
                    "stroke-width": n.f.hibak ? 3 : 2, "stroke-dasharray": ures ? "3 2" : ""}, g);
      if (n.f.hibak) { el("circle", {r: 7, cx: n.r * .75, cy: -n.r * .75, fill: "var(--hiba)"}, g);
        el("text", {x: n.r * .75, y: -n.r * .75 + 3.5, "text-anchor": "middle", style: "fill:#fff;font-size:9px;font-weight:700"}, g).textContent = n.f.hibak; }
      el("text", {class: "lbl", y: n.r + 13, "text-anchor": "middle"}, g).textContent = rov(fnev(n.f), 34);
    } else {
      el("circle", {r: n.r, fill: "var(--entitas)", stroke: "#fff", "stroke-width": 1.5}, g);
      el("text", {class: "lbl", y: n.r + 12, "text-anchor": "middle"}, g).textContent = rov(n.e.label, 30);
    }
    el("title", {}, g).textContent = n.f ? fnev(n.f) + "\nkattintás: részletek · dupla kattintás: folyamatnézet" : n.e.label;
    n.g = g;
    g.addEventListener("pointerdown", ev => { ev.stopPropagation(); drag = n; ovAlpha = Math.max(ovAlpha, .3); svg.setPointerCapture(ev.pointerId); });
    g.addEventListener("click", ev => { ev.stopPropagation(); ovValaszt(n); });
    g.addEventListener("dblclick", ev => { ev.stopPropagation(); if (n.f) folyamatNezet(n.f.id); });
  });
}
function ovRender() {
  OV.edges.forEach(e => { const a = OV.byId[e.s], b = OV.byId[e.t]; e.line.style.display = a.hidden || b.hidden ? "none" : "";
    e.line.setAttribute("x1", a.x); e.line.setAttribute("y1", a.y); e.line.setAttribute("x2", b.x); e.line.setAttribute("y2", b.y); });
  OV.nodes.forEach(n => { n.g.style.display = n.hidden ? "none" : ""; n.g.setAttribute("transform", `translate(${n.x},${n.y})`); });
}
function ovFit() { const ns = OV.nodes.filter(n => !n.hidden); if (!ns.length) return;
  fitBox(Math.min(...ns.map(n => n.x)) - 30, Math.min(...ns.map(n => n.y)) - 30, Math.max(...ns.map(n => n.x)) + 30, Math.max(...ns.map(n => n.y)) + 40); }
const ovSzuro = {teruletek: new Set(), entitasok: true, csakHibas: false, uresRejt: false, q: ""};
function ovSzur() {
  OV.nodes.forEach(n => {
    if (n.f) n.hidden = ovSzuro.teruletek.has(n.f.fo_terulet) || (ovSzuro.csakHibas && !n.f.hibak)
      || (ovSzuro.uresRejt && !meglevo(n.f));
    else n.hidden = !ovSzuro.entitasok || ![...OV.nb[n.id]].some(id => id !== n.id && !OV.byId[id].hidden);
  });
  const q = fold(ovSzuro.q);
  OV.nodes.forEach(n => n.g.classList.toggle("faded", !!q && !fold(n.f ? fnev(n.f) + " " + n.f.terulet : n.e.label).includes(q)));
  ovAlpha = Math.max(ovAlpha, .3); ovRender();
}
function ovValaszt(n) {
  OV.nodes.forEach(m => { const be = !!n && OV.nb[n.id].has(m.id); m.g.classList.toggle("faded", !!n && !be); m.g.classList.toggle("show", be); });
  OV.edges.forEach(e => e.line.classList.toggle("faded", !!n && e.s !== n.id && e.t !== n.id));
  if (!n) { panel.innerHTML = attekintesPanel(); return; }
  if (n.f) { panel.innerHTML = folyamatPanel(n.f) + `<p><button class="btn primary" onclick="folyamatNezet('${n.f.id}')">Folyamatnézet megnyitása →</button></p>`; return; }
  panel.innerHTML = entitasPanel(n.e);
}
function attekintesPanel() {
  const fs = DATA.folyamatok, osszes = fs.length * DATA.tipusok.length, van = fs.reduce((s, f) => s + meglevo(f), 0);
  const nincsDok = fs.reduce((s, f) => s + f.tudaselemek.filter(t => t.allapot === "nincs_dokumentum").length, 0);
  const hibas = fs.filter(f => f.hibak).length, kozos = DATA.elemek.filter(e => new Set(e.kapcsolatok.map(k => k.folyamat)).size > 1);
  return `<h2>Tudásgráf</h2><div class=meta>Folyamatközpontú tudásgráf: a folyamatok (szín: terület) és a közös entitások
    (sárga, pl. szerepkör), amelyek több folyamatot összekötnek. Egy folyamatra kattintva részletek, dupla kattintással
    folyamatnézet: melyik tudáselem melyik dokumentumból jön.</div>
    <div class=stat><div><b>${fs.length}</b>folyamat</div><div><b>${van}/${osszes}</b>tudáselem</div><div><b>${DATA.elemek.length}</b>entitás</div>
    <div><b>${nincsDok}</b>nincs dokumentum hozzá</div><div><b style="color:var(--hiba)">${hibas}</b>hibás folyamat</div><div><b>${kozos.length}</b>közös entitás</div></div>
    ${fs.length ? "" : `<p><b>${DATA.van_db ? "Az adatbázis üres" : "Nincs adatbázis"}</b>, ezért nincs mit kirajzolni. A teljes futás (py extract.py) készíti el.</p>`}
    <h3>Tudáselem-típusok</h3>${DATA.tipusok.map(t => { const n = fs.filter(f => f.tudaselemek.some(x => x.tipus === t.kod && (x.allapot === "megbizhato" || x.allapot === "potolt"))).length;
      return `<div><span class=dot style="background:${t.szin}"></span> ${esc(t.megnevezes)}: <b>${n}</b>/${fs.length}</div>`; }).join("")}
    <h3>Leggyakoribb közös entitások</h3><ul class=lista>${kozos.sort((a, b) => b.kapcsolatok.length - a.kapcsolatok.length).slice(0, 12)
      .map(e => `<li><a class=link onclick="ovValaszt(OV.byId['e:${e.id}'])">${esc(e.label)}</a> <span class=meta>${new Set(e.kapcsolatok.map(k => k.folyamat)).size} folyamat</span></li>`).join("") || "<li class=meta>nincs</li>"}</ul>
    ${DATA.egyeb_hibak.length ? `<h3>Folyamathoz nem köthető hibák (${DATA.egyeb_hibak.length})</h3>` + DATA.egyeb_hibak.map(hibaHtml).join("") : ""}
    ${(DATA.folyamaton_kivul || []).length ? `<h3>Egyik folyamat mappájában sincs benne: ${DATA.folyamaton_kivul.length} fájl</h3><details><summary class=link>Lista</summary>${dokLista(DATA.folyamaton_kivul)}</details>` : ""}
    <h3>Jelmagyarázat</h3><div class=meta>kör = folyamat (mérete: hány tudáselem van meg; szaggatott, üres: egy sincs) ·
    piros keret + szám = hibák · sárga = közös entitás · él színe = a tudáselem típusa · görgő: nagyítás, húzás: mozgatás</div>`;
}
const SULY = {nagy: ["NAGY", "#991b1b", "#fef2f2", "var(--hiba)"], kicsi: ["kicsi", "#854d0e", "#fefce8", "var(--warn)"], info: ["info", "#475569", "#f8fafc", "#94a3b8"]};
const hibaHtml = h => { const s = SULY[h.sulyossag] || SULY.nagy;
  return `<div class=hiba style="border-left-color:${s[3]};background:${s[2]}"><b style="color:${s[1]}">${s[0]}</b> · <b>${esc(h.eset)}</b> · ${esc(h.tipus)}<br>${esc(h.szoveg)}</div>`; };
const SZINT = {biztos: "biztos", valoszinu: "valószínű", bizonytalan: "BIZONYTALAN"};
const EGYEZES = {valasztott: "választott", egyezik: "egyezik a választottal (megerősíti)", kis_elteres: "kicsit eltér",
                 elter: "ELLENTMOND (gyengíti)", nincs_osszevetes: "nincs összevetve"};
const allapotChip = t => `<span class="allapot ${t.allapot}">${esc(ALLAPOT[t.allapot] || t.allapot)}${t.megbizhatosag != null ? " · " + Math.round(t.megbizhatosag * 100) + "%" : ""}${t.szint ? " · " + SZINT[t.szint] : ""}</span>`;
function folyamatPanel(f) {
  return `<div class=meta>folyamat · ${esc(f.terulet)}</div><h2>${esc(fnev(f))}</h2>
    <div class=meta>${f.dokumentumok.length} dokumentum · ${meglevo(f)}/${f.tudaselemek.length} tudáselem · ${f.hibak} hiba</div>
    <h3>Tudáselemek</h3>${f.tudaselemek.map(t => `<div class=te><span class=dot style="background:${t.szin}"></span> <b>${esc(t.megnevezes)}</b> ${allapotChip(t)}
      ${t.ertek_szoveg ? `<div class=ertek>${esc(rov(t.ertek_szoveg, 300))}</div>` : ""}
      ${t.hianyzo_dok ? `<div class=meta>hiányzik: ${esc(t.hianyzo_dok.join(", "))}</div>` : ""}
      ${t.hibak.map(hibaHtml).join("")}</div>`).join("")}`;
}
const MEZO_NEV = {fajta: "fajta", megnevezes: "megnevezés", nev: "név", szerepkor: "szerepkör", email: "e-mail",
                 pozicio: "pozíció (egységes)", valtozatok: "így is írják", felirat: "a forrás így nevezi",
                 telefon: "telefon", url: "cím", cimke: "címke"};
function kartyaPanel(e) {  // kontakt / hivatkozás: maga az entitás egy kártya
  // fejben a közös, azonosító adatok; folyamatonként külön a szerep (megnevezés, szerepkör), a címkék, a forrás és a
  // megbízhatóság: más folyamatban más szerepben lehet
  const ertek = (m, v) => m === "url" ? `<a href="${esc(v)}" target=_blank>${esc(v)}</a>` : m === "email" ? `<a href="mailto:${esc(v)}">${esc(v)}</a>` : esc(v);
  const tabla = o => Object.keys(o).length ? `<table class=adat>${Object.entries(o).map(([m, v]) => `<tr><td class=meta>${esc(MEZO_NEV[m] || m)}</td><td>${ertek(m, v)}</td></tr>`).join("")}</table>` : "";
  const fk = [...new Set(e.kapcsolatok.map(k => k.folyamat))];
  return `<div class=meta>${esc(e.kartya.toLowerCase())}</div><h2>${esc(e.label)}</h2>
    <div class=meta>${fk.length} folyamatban szerepel</div>
    ${tabla(e.kozos || {})}
    ${(e.hibak || []).length ? `<h3>Hibalista (${e.hibak.length})</h3>` + e.hibak.map(hibaHtml).join("") : ""}
    <h3>Folyamatonként</h3>${e.kapcsolatok.map(k => `<div class=te>
      <a class=link onclick="folyamatNezet('${k.folyamat}')"><b>${esc(fnev(F[k.folyamat]))}</b></a>
      <div class=meta>megbízhatóság: <b>${Math.round((k.megbizhatosag || 0) * 100)}%</b> · ${k.link ? "link mögött" : "csak szövegként (link nélkül)"}</div>
      ${tabla(k.adatok || {})}
      <ul class=lista>${(k.elofordulasok || []).map(o => `<li><b>${esc(o.dokumentum.split("/").pop())}</b>${o.hely ? ` <span class=meta>· ${esc(o.hely)}</span>` : ""}
        <br><span class=meta>${o.cimke || o.megnevezes ? `a forrásban: „${esc(o.cimke || o.megnevezes)}” · ` : "a forrásban felirat nélkül · "}${o.tooltip ? `tooltip: „${esc(o.tooltip)}” · ` : ""}${o.link ? "link" : "szöveg"}</span></li>`).join("")}</ul></div>`).join("")}`;
}
function entitasPanel(e) {
  if (e.kartya) return kartyaPanel(e);
  const by = {}; e.kapcsolatok.forEach(k => (by[k.folyamat] = by[k.folyamat] || []).push(k));
  const szemelyek = [...new Set(e.kapcsolatok.map(k => Object.values(k.tobbi || {}).join(" ")).filter(Boolean))];
  return `<div class=meta>entitás (közös elem)</div><h2>${esc(e.label)}</h2>
    <div class=meta>${Object.keys(by).length} folyamatban szerepel</div>
    ${szemelyek.length ? `<h3>Kiegészítő adat (pl. személy)</h3><div class=meta>${szemelyek.map(esc).join(" · ")}</div>` : ""}
    <h3>Folyamatok</h3><ul class=lista>${Object.entries(by).map(([fk, ks]) => `<li><a class=link onclick="folyamatNezet('${fk}')">${esc(fnev(F[fk]))}</a><br>
      <span class=meta>${ks.map(k => esc(k.tipus + (k.minosito ? ": " + k.minosito : ""))).join(" · ")}</span>
      ${ks.some(k => (k.dokumentumok || []).length) ? `<br><span class=meta>dokumentumok: ${esc([...new Set(ks.flatMap(k => k.dokumentumok || []))].map(d => d.split("/").pop()).join(", "))}</span>` : ""}</li>`).join("")}</ul>`;
}
function ovBar() {
  bar.innerHTML = `<h1>Tudásgráf</h1><span class=meta>Áttekintés</span><span id=filters></span>
    <select id=valaszto class=btn><option value="">Folyamatnézet…</option>${DATA.folyamatok.map(f => `<option value="${esc(f.id)}">${esc(rov(fnev(f), 60))}</option>`).join("")}</select>
    <input id=q placeholder="Keresés…" value="${esc(ovSzuro.q)}">`;
  const filt = document.getElementById("filters");
  DATA.teruletek.forEach(t => { const c = document.createElement("span"); c.className = "chip" + (ovSzuro.teruletek.has(t.nev) ? " off" : "");
    c.innerHTML = `<span class=dot style="background:${t.szin}"></span>${esc(t.nev)}`;
    c.onclick = () => { ovSzuro.teruletek.has(t.nev) ? ovSzuro.teruletek.delete(t.nev) : ovSzuro.teruletek.add(t.nev); c.classList.toggle("off"); ovSzur(); };
    filt.appendChild(c); });
  const ent = document.createElement("span"); ent.className = "chip" + (ovSzuro.entitasok ? "" : " off");
  ent.innerHTML = `<span class=dot style="background:var(--entitas)"></span>entitások`;
  ent.onclick = () => { ovSzuro.entitasok = !ovSzuro.entitasok; ent.classList.toggle("off"); ovSzur(); }; filt.appendChild(ent);
  const hib = document.createElement("span"); hib.className = "chip" + (ovSzuro.csakHibas ? "" : " off");
  hib.innerHTML = `<span class=dot style="background:var(--hiba)"></span>csak hibás`;
  hib.onclick = () => { ovSzuro.csakHibas = !ovSzuro.csakHibas; hib.classList.toggle("off"); ovSzur(); }; filt.appendChild(hib);
  const nUres = DATA.folyamatok.filter(f => !meglevo(f)).length;  // nincs tudáselem -> entitás sem kapcsolódik hozzá
  const ures = document.createElement("span"); ures.className = "chip" + (ovSzuro.uresRejt ? "" : " off");
  ures.title = "A tudáselem nélküli folyamatok (szaggatott, üres kör) elrejtése: nincs hozzájuk forrásdokumentum, "
    + "vagy egyikből sem jött ki adat. Melyik dokumentum hiányzik: kattints a folyamatra, vagy kimenet/dokumentaltsag.csv.";
  ures.innerHTML = `<span class=dot style="background:#fff;border:1.5px dashed #64748b"></span>tudáselem nélküliek elrejtése (${nUres})`;
  ures.onclick = () => { ovSzuro.uresRejt = !ovSzuro.uresRejt; ures.classList.toggle("off"); ovSzur(); ovFit(); };
  filt.appendChild(ures);
  document.getElementById("q").oninput = ev => { ovSzuro.q = ev.target.value; ovSzur(); };
  document.getElementById("valaszto").onchange = ev => ev.target.value && folyamatNezet(ev.target.value);
}
let nezet = "", ovKesz = false;
function attekintes() {
  nezet = "attekintes"; fulJelol("folyamatok"); history.replaceState(null, "", "#");
  ovBar(); ovRajz();
  if (!ovKesz) { const elore = Math.max(60, Math.min(500, Math.floor(2e7 / Math.max(1, OV.nodes.length) ** 2)));
    for (let i = 0; i < elore; i++) ovTick(); ovKesz = true; }
  ovSzur(); ovRender(); ovFit(); ovValaszt(null);
}
(function loop() { if (nezet === "attekintes" && ovG && (ovAlpha > 0.021 || drag)) { ovTick(); ovRender(); } requestAnimationFrame(loop); })();
svg.addEventListener("click", () => { if (nezet === "attekintes") ovValaszt(null); else if (nezet === "objektum") obValaszt(null); else fnValaszt(null); });

// ================= FOLYAMATNÉZET: Dokumentumok -> Tudáselemek -> Entitások =================
let FN = null;
const katNev = d => d.kat.length ? d.kat.join(" + ") : BESNEK;
// mi lett a dokumentummal a kinyeréskor: jött belőle adat | kerestek benne, de nem volt | a kategóriájában egyik kinyerő sem keres
const dokSors = (d, adott) => adott ? "" : d.duplikatum ? " · duplikátum" : d.megnyitva ? " · nincs benne adat" : " · nem keresünk benne";
function folyamatNezet(fk) {
  const f = F[fk]; if (!f) return;
  nezet = "folyamat"; fulJelol("folyamatok"); history.replaceState(null, "", "#f=" + encodeURIComponent(fk));
  bar.innerHTML = `<button class=btn onclick="attekintes()">← Áttekintés</button><h1>${esc(fnev(f))}</h1>
    <span class=meta>${esc(f.terulet)}</span>
    <span class=meta style="margin-left:auto">teli vonal: ebből lett a tudáselem · szaggatott: további jelölt · piros: eltérő jelölt</span>`;
  vp.innerHTML = ""; ovG = null; const g = el("g", {}, vp), eg = el("g", {}, g), ng = el("g", {}, g);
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
  [["DOKUMENTUMOK", X.dok, DW], ["TUDÁSELEMEK", X.te, TW], ["ENTITÁSOK", X.ent, EW]].forEach(([t, x, w], i) =>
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
               hianyzik: {t: "nincs benne", bg: "#fee2e2", fg: "#991b1b", w: 78}, nincs_dokumentum: {t: "nincs dokumentum", bg: "#f1f5f9", fg: "#475569", w: 104}};
  f.tudaselemek.forEach((t, i) => { const van = t.allapot === "megbizhato" || t.allapot === "potolt";
    const masodik = van ? (t.darab != null ? `${t.darab} elem · ` : "") + rov((t.ertek_szoveg || "").split("\n")[0], 36)
                        : t.allapot === "nincs_dokumentum" ? "hiányzik: " + rov((t.hianyzo_dok || []).join(", "), 30) : "a forrásdokumentumban nem található";
    kartya("t:" + t.kulcs, X.te, y0(1) + i * (TH + GAP), TW, TH, {csik: t.szin, dash: van ? "" : "5 4", fill: van ? "#fff" : "#fafafa",
      stroke: t.hibak.length ? "var(--hiba)" : "#e2e8f0", sw: t.hibak.length ? 1.6 : 1, jel: JEL[t.allapot], hiba: t.hibak.length || 0,
      sorok: [t.megnevezes, masodik, van ? rov(t.gyujto ? new Set(t.jeloltek.map(j => j.fajl)).size + " dokumentumban" : t.forras + (t.forras_datum ? " · " + t.forras_datum : ""), 44) : ""], title: t.ertek_szoveg || ALLAPOT[t.allapot] }); });
  entIds.forEach((id, i) => { const e = E[id], n = new Set(e.kapcsolatok.map(k => k.folyamat)).size;
    kartya("e:" + id, X.ent, y0(2) + i * (EH + GAP), EW, EH, {fill: "#fffbeb", stroke: "#fcd34d", csik: "var(--entitas)",
      sorok: [rov(e.label, 28)], jel: n > 1 ? {t: `${n} folyamat`, bg: "#fef3c7", fg: "#92400e", w: 66} : null, title: e.label }); });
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
        + (x.dokumentumok.length ? "\nDokumentumok: " + x.dokumentumok.map(d => d.split("/").pop()).join(", ") : ""));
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
  if (!id) { panel.innerHTML = folyamatPanel(FN.f); return; }
  const [tip, kulcs] = [id.slice(0, 1), id.slice(2)];
  if (tip === "d") { const d = DATA.dokumentumok[kulcs];
    const ad = FN.f.tudaselemek.filter(t => t.jeloltek.some(j => j.fajl === kulcs));
    panel.innerHTML = `<div class=meta>dokumentum · ${esc(katNev(d))}</div><h2>${esc(d.nev)}</h2><div class="mono meta">${esc(d.id)}</div>
      ${!d.kat.length && d.megnyitva && d.kereses ? `<p class=meta>Egyik kategória sem igaz rá. A helye vagy a neve miatt átmenetileg úgy kerestünk benne, mintha ez lenne: ${esc(d.kereses)}.</p>` : ""}
      <p>${esc(d.cim || "")}</p><div class=meta>dátum: ${esc(d.datum || "?")}${d.azonosito ? " · azonosító: " + esc(d.azonosito) : ""}</div>
      <h3>Ezekhez a tudáselemekhez ad adatot</h3>${ad.length ? ad.map(t => { const j = t.jeloltek.find(x => x.fajl === kulcs);
        return `<div class=te><b>${esc(t.megnevezes)}</b> ${j.fajl === t.forras_fajl ? '<span class="allapot megbizhato">ebből lett</span>' : '<span class=allapot>további jelölt</span>'}
          <div class=meta>${esc(j.hely || "")}</div><div class=ertek>${esc(rov(j.ertek_szoveg, 400))}</div></div>`; }).join("")
        : `<div class=meta>${d.duplikatum ? "Egyikhez sem: duplikátum, a másik példányát dolgoztuk fel." : d.megnyitva ? "Egyikhez sem: a kinyerők megnézték, de nem találtak benne adatot." : "Egyikhez sem: a kategóriájában egyik bekapcsolt kinyerő sem keres, ezért a kinyerés nem nyitotta meg."}</div>`}
      ${d.figyelmeztetes.length ? "<h3>Figyelmeztetések</h3>" + d.figyelmeztetes.map(w => `<div class=meta>• ${esc(w)}</div>`).join("") : ""}`;
  } else if (tip === "t") { const t = FN.f.tudaselemek.find(x => x.kulcs === kulcs);
    panel.innerHTML = `<div class=meta>tudáselem · ${esc(fnev(FN.f))}</div><h2>${esc(t.megnevezes)}</h2>${allapotChip(t)}
      ${t.raci ? `<h3>RACI-mátrix</h3>${raciTabla(t.raci)}` : t.ertek_szoveg ? `<h3>Érték</h3><div class=ertek>${esc(t.ertek_szoveg)}</div>` : ""}
      ${t.ertek_szoveg ? `
        <h3>Forrás</h3><div class=meta>${esc(t.forras)} · ${esc(t.forras_hely || "")} · ${esc(t.forras_datum || "?")}</div><div class="mono meta">${esc(t.forras_fajl)}</div>` : ""}
      ${t.hianyzo_dok ? `<h3>Miért nincs</h3><div>Nincs hozzá forrásdokumentum: ${esc(t.hianyzo_dok.join(", "))}. A tudáselemet nem is kerestük.</div>` : ""}
      ${t.allapot === "hianyzik" ? `<h3>Miért nincs</h3><div>A forrásdokumentum megvan, de nem található benne (lásd a hibalistát).</div>` : ""}
      ${t.jeloltek.length > 1 ? `<h3>Jelöltek (${t.jeloltek.length})</h3>` + t.jeloltek.map(j => `<div class=te><b>${esc(j.forras)}</b>
        ${j.egyezes ? `<span class="allapot ${j.egyezes === "valasztott" || j.egyezes === "egyezik" ? "megbizhato" : ""}">${esc(EGYEZES[j.egyezes] || j.egyezes)}</span>` : ""}<div class="mono meta">${esc(j.fajl)}</div>
        <div class=meta>${esc(j.hely || "")} · ${esc(j.datum || "?")}${j.megbizhatosag != null ? " · " + Math.round(j.megbizhatosag * 100) + "%" : ""}</div>${j.raci ? raciTabla(j.raci, j.fajl === t.forras_fajl ? null : t.raci)
          : `<div class=ertek>${esc(rov(j.ertek_szoveg, 300))}</div>`}</div>`).join("") : ""}
      ${t.hibak.length ? `<h3>Hibalista (${t.hibak.length})</h3>` + t.hibak.map(hibaHtml).join("") : ""}`;
  } else { panel.innerHTML = entitasPanel(E[kulcs]); }
}

// ================= SZABÁLYZATOK, SECURITY: objektumok a mappaszerkezetből =================
// kör = szabályzat / utasítás / irányelv, a típusa színével (mérete: hány dokumentuma van); a dokumentumok a panelen;
// vonal = az egyik objektum mappája a másikban van. Tudáselem még nincs hozzájuk.
const KAT_SZIN = {};  // a leggyakoribb kategóriák kapnak színt, mindhárom fülön ugyanazt; a többi szürke
(function () { const db = {}, szamol = k => db[k] = (db[k] || 0) + 1;
  DATA.fulek.forEach(t => t.objektumok.forEach(o => o.dok.forEach(d => d[1].forEach(szamol))));
  Object.values(DATA.dokumentumok).forEach(d => d.kat.forEach(szamol));
  Object.keys(db).sort((a, b) => db[b] - db[a] || a.localeCompare(b)).forEach((k, i) => KAT_SZIN[k] = DATA.kat_szinek[i] || "#94a3b8"); })();
const BESNEK = "Besorolatlan", katok = d => d[1].length ? d[1] : [BESNEK];
const fajlnev = p => p.split("/").pop();
let OB = null;  // a megnyitott fül gráfja
const OBK = {};
function obEpit(t) {
  const tipusok = [...new Set(t.objektumok.map(o => o.tipus))], byId = {};
  const nodes = [...t.objektumok].sort((a, b) => a.nev.localeCompare(b.nev, "hu", {numeric: true})).map(o => {
    const R = 15 + Math.min(11, 2 * Math.sqrt(o.dok.length));  // SZ, MF, ML: fél szélesség a felirattal, fel és le
    return byId[o.id] = {o, R, szin: DATA.ob_szinek[tipusok.indexOf(o.tipus) % DATA.ob_szinek.length],
      SZ: Math.max(R, Math.min(o.nev.length, 26) * 3.2) + 9, MF: R + 6, ML: R + 24, gyerek: []}; });
  const edges = [];
  nodes.forEach(n => { const s = byId[n.o.szulo]; if (s) { edges.push([s, n]); s.gyerek.push(n); n.szulo = s; } });
  return {t, nodes, edges, byId, tipusok, valasztott: null, szuro: {tipus: new Set(), ures: false, q: ""}};
}
// hely: egy család (az objektum, alatta az alá tartozók) egy fa; a családok sorokban, típusonként új sorban kezdve.
// Csak a látható objektumokból, így szűrés után a maradék tölti ki a képet
function obHely() {
  const lat = n => n.gyerek.filter(g => !g.hidden), ossz = n => lat(n).reduce((s, g) => s + g.w, 0);
  const mer = n => { const gy = lat(n); gy.forEach(mer); n.w = Math.max(2 * n.SZ, ossz(n));
    n.h = n.MF + n.ML + (gy.length ? 16 + Math.max(...gy.map(g => g.h)) : 0); };
  const tesz = (n, x, y) => { n.x = x + n.w / 2; n.y = y + n.MF; let gx = x + (n.w - ossz(n)) / 2;
    lat(n).forEach(g => { tesz(g, gx, y + n.MF + n.ML + 16); gx += g.w; }); };
  const fok = OB.nodes.filter(n => !n.hidden && (!n.szulo || n.szulo.hidden)); fok.forEach(mer);
  const elrendez = szeles => { let y = 0, max = 0;  // visszatérés: ekkora nagyítással fér ki
    OB.tipusok.forEach(tp => { let sor = [], x = 0;
      const zar = () => { if (!sor.length) return; let sx = 0; sor.forEach(n => { tesz(n, sx, y); sx += n.w; });
        max = Math.max(max, sx); y += Math.max(...sor.map(n => n.h)) + 14; sor = []; x = 0; };
      fok.filter(n => n.o.tipus === tp).forEach(n => { if (x + n.w > szeles) zar(); sor.push(n); x += n.w; });
      zar(); y += 26; });
    return Math.min((W() - 80) / Math.max(1, max), (H() - 180) / Math.max(1, y)); };
  let jo = [0, 700];  // a sorok szélessége: amelyikkel a legnagyobb a kép
  for (let sz = 500; sz < 12000; sz *= 1.08) { const k = elrendez(sz); if (k > jo[0]) jo = [k, sz]; }
  elrendez(jo[1]); obRender(); obFit();
}
function obNezet(kod) {
  const t = DATA.fulek.find(x => x.kod === kod); if (!t) return attekintes();
  nezet = "objektum"; ovG = null; drag = null; history.replaceState(null, "", "#ful=" + kod); fulJelol(kod);
  OB = OBK[kod] = OBK[kod] || obEpit(t);
  vp.innerHTML = ""; const g = el("g", {}, vp), eg = el("g", {}, g), ng = el("g", {}, g);
  OB.edges.forEach(e => e.line = el("line", {stroke: "#94a3b8", "stroke-width": 1.8}, eg));
  OB.nodes.forEach(n => { const c = n.g = el("g", {style: "cursor:pointer"}, ng);
    const van = n.o.dok.length;
    n.kor = el("circle", {r: n.R, fill: van ? n.szin : "#fff", stroke: van ? "#fff" : n.szin, "stroke-width": 2, "stroke-dasharray": van ? "" : "3 2"}, c);
    el("text", {y: 4, "text-anchor": "middle", style: `font-size:11px;font-weight:700;fill:${van ? "#fff" : n.szin}`}, c).textContent = n.o.tipus;
    el("text", {class: "lbl", y: n.R + 13, "text-anchor": "middle"}, c).textContent = rov(n.o.nev, 26);
    el("title", {}, c).textContent = `${n.o.nev}\n${n.o.dok.length} dokumentum`;
    c.addEventListener("pointerdown", ev => { ev.stopPropagation(); drag = n; });
    c.addEventListener("click", ev => { ev.stopPropagation(); obValaszt(n); }); });
  obBar(); obSzur(); obHely(); obValaszt(null);
}
function obRender() {
  OB.edges.forEach(({0: a, 1: b, line}) => { line.setAttribute("x1", a.x); line.setAttribute("y1", a.y); line.setAttribute("x2", b.x); line.setAttribute("y2", b.y); });
  OB.nodes.forEach(n => n.g.setAttribute("transform", `translate(${n.x},${n.y})`));
}
function obFit() { const ns = OB.nodes.filter(n => !n.hidden); if (!ns.length) return;
  const m = (f, j) => Math[f](...ns.map(j)); fitBox(m("min", n => n.x - n.SZ), m("min", n => n.y - n.R), m("max", n => n.x + n.SZ), m("max", n => n.y + n.ML)); }
function obSzur() {
  const s = OB.szuro, q = fold(s.q);
  OB.nodes.forEach(n => { n.hidden = s.tipus.has(n.o.tipus) || (s.ures && !n.o.dok.length); n.g.style.display = n.hidden ? "none" : "";
    n.g.classList.toggle("faded", q ? !fold(n.o.nev + " " + n.o.dok.map(d => fajlnev(d[0])).join(" ")).includes(q) : !!OB.valasztott && !obKozel(OB.valasztott).has(n));
 });
  OB.edges.forEach(e => e.line.style.display = e[0].hidden || e[1].hidden ? "none" : "");
}
function obBar() {  // ugyanúgy, mint a folyamatoknál: színes gombok, legördülő lista, keresés
  const s = OB.szuro;
  bar.innerHTML = `<h1>${esc(OB.t.cim)}</h1><span id=filters></span>
    <select id=valaszto class=btn><option value="">Ugrás ide…</option>${OB.tipusok.map(t => `<optgroup label="${esc(t)}">${OB.nodes.map((n, i) =>
      n.o.tipus === t ? `<option value="${i}">${esc(rov(n.o.nev, 60))}</option>` : "").join("")}</optgroup>`).join("")}</select>
    <input id=q placeholder="Keresés…" value="${esc(s.q)}">`;
  const filt = document.getElementById("filters");
  const chip = (nev, pont, be, cb) => { const c = document.createElement("span"); c.className = "chip" + (be ? "" : " off");
    c.innerHTML = `<span class=dot style="${pont}"></span>` + esc(nev); c.onclick = () => { cb(); c.classList.toggle("off"); obSzur(); obHely(); }; filt.appendChild(c); };
  OB.tipusok.forEach((t, i) => chip(`${t} (${OB.nodes.filter(n => n.o.tipus === t).length})`, "background:" + DATA.ob_szinek[i % DATA.ob_szinek.length],
    !s.tipus.has(t), () => s.tipus.has(t) ? s.tipus.delete(t) : s.tipus.add(t)));
  if (OB.nodes.length) chip(`dokumentum nélküliek elrejtése (${OB.nodes.filter(n => !n.o.dok.length).length})`, "background:#fff;border:1.5px dashed #64748b", s.ures, () => { s.ures = !s.ures; });
  document.getElementById("q").oninput = ev => { s.q = ev.target.value; obSzur(); };
  document.getElementById("valaszto").onchange = ev => { if (ev.target.value) obUgras(OB.nodes[ev.target.value]); };
}
function obUgras(n) {  // kiválasztja és középre hozza; ha egy szűrő elrejtette, előbb visszakapcsolja
  if (n.hidden) { OB.szuro.tipus.delete(n.o.tipus); if (!n.o.dok.length) OB.szuro.ures = false; obBar(); obSzur(); obHely(); }
  obValaszt(n); const k = Math.max(view.k, 1.1); view = {k, x: W() / 2 - n.x * k, y: H() / 2 - n.y * k}; applyView();
}
const dokLista = dok => { const by = {}; dok.forEach(d => katok(d).forEach(k => (by[k] = by[k] || []).push(d)));
  return Object.keys(by).sort((a, b) => (a === BESNEK) - (b === BESNEK) || by[b].length - by[a].length).map(k => `<h3>${esc(k)} (${by[k].length})</h3><ul class=lista>${by[k].map(d =>
    `<li title="${esc(d[0])}">${esc(fajlnev(d[0]))}${d[1].length > 1 ? `<br><span class=meta>${esc(d[1].join(" + "))}</span>` : ""}</li>`).join("")}</ul>`).join(""); };
const obLink = n => `<a class=link onclick="obUgras(OB.nodes[${OB.nodes.indexOf(n)}])">${esc(n.o.nev)}</a>`;
const obKozel = n => new Set([n, n.szulo, ...n.gyerek]);
function obValaszt(n) {
  OB.valasztott = n; obSzur();
  OB.nodes.forEach(m => { m.kor.setAttribute("stroke", m === n ? "#0f172a" : m.o.dok.length ? "#fff" : m.szin); m.kor.setAttribute("stroke-width", m === n ? 4 : 2); });
  OB.edges.forEach(e => e.line.classList.toggle("faded", !!n && e[0] !== n && e[1] !== n));
  if (n) { panel.innerHTML = `<div class=meta>${esc(n.o.tipus)}</div><h2>${esc(n.o.nev)}</h2><div class="mono meta">${esc(n.o.id)}</div>
    ${n.szulo ? `<h3>Ez alá tartozik</h3>${obLink(n.szulo)}` : ""}
    ${n.gyerek.length ? `<h3>Alá tartozik (${n.gyerek.length})</h3><ul class=lista>${n.gyerek.map(g => `<li>${obLink(g)}</li>`).join("")}</ul>` : ""}
    <p class=meta>${n.o.dok.length} dokumentum. Tudáselem még nincs hozzá.</p>${dokLista(n.o.dok)}`; return; }
  const t = OB.t, osszes = OB.nodes.reduce((s, m) => s + m.o.dok.length, 0);
  panel.innerHTML = `<h2>${esc(t.cim)}</h2>${OB.nodes.length ? `<div class=stat>${OB.tipusok.map(x => `<div><b>${OB.nodes.filter(m => m.o.tipus === x).length}</b>${esc(x)}</div>`).join("")}
      <div><b>${osszes}</b>dokumentum</div></div>
    <p class=meta>Kör: ${esc(t.mi)}; minél nagyobb, annál több a dokumentuma. Vonal: az egyik mappája a másikban van.
      A szaggatott, üres körhöz nincs dokumentum. Kattintás: a dokumentumok listája. Ezekhez még nincsenek tudáselemek.</p>
    <p class=meta>A kategorizálás ideje: ${DATA.kategorizalva}</p>`
    : `<p>${DATA.van_objektum ? "A mappaszerkezetben nincs ilyen objektum." : "Még nincs hozzá adat: egy teljes futás (py extract.py) vagy a kategorizálás (py kategorizalas.py, utána py graf.py) készíti el."}</p>`}
    ${t.kivul.length ? `<h3>Egyik objektum mappájában sincs benne: ${t.kivul.length} fájl</h3><details><summary class=link>Lista</summary>${dokLista(t.kivul)}</details>` : ""}`;
}
function fulJelol(kod) { document.querySelectorAll("#fulek button").forEach(b => b.setAttribute("aria-selected", b.dataset.ful === kod)); }
document.getElementById("fulek").innerHTML = [["folyamatok", "Folyamatok", DATA.folyamatok.length], ...DATA.fulek.map(t => [t.kod, t.cim, t.objektumok.length])]
  .map(([k, c, n]) => `<button role=tab data-ful="${k}">${esc(c)} <span>${n}</span></button>`).join("")
  + `<span class=keszult>Készült: ${DATA.keszult}${DATA.van_db ? "" : " · nincs adatbázis"}</span>`;
document.querySelectorAll("#fulek button").forEach(b => b.onclick = () => b.dataset.ful === "folyamatok" ? attekintes() : obNezet(b.dataset.ful));

// indulás: #f=<folyamat> -> folyamatnézet, #ful=<fül>, különben áttekintés
const h = decodeURIComponent((location.hash || "").replace(/^#f=/, ""));
if (h && F[h]) { attekintesElokeszit(); folyamatNezet(h); } else if (/^#ful=/.test(location.hash)) obNezet(location.hash.slice(5)); else attekintes();
function attekintesElokeszit() { if (!ovKesz) { for (let i = 0; i < 200; i++) ovTick(); ovKesz = true; } }
</script></body></html>
"""


def write_graph(db_path, out_path, reg=None):
    """A gráf elkészítése a tudásbázisból a megadott HTML fájlba. Visszatérés: rövid összesítő szöveg."""
    from extract import olvasasra
    van_db = Path(db_path).is_file()
    con = olvasasra(db_path)
    try:
        g = {"keszult": time.strftime("%Y.%m.%d %H:%M"), "van_db": van_db, **dokumentumok_kategoriai(build_graph(con, reg), Path(out_path).parent / "objektumok.json"),
             **objektum_fulek(Path(out_path).parent / "objektumok.json")}
    finally:
        con.close()
    data = json.dumps(g, ensure_ascii=False).replace("</", "<\\/")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(HTML.replace("__DATA__", data), encoding="utf-8")
    kozos = sum(1 for e in g["elemek"] if len({k["folyamat"] for k in e["kapcsolatok"]}) > 1)
    return (f"{len(g['folyamatok'])} folyamat, {len(g['dokumentumok'])} dokumentum, {len(g['elemek'])} entitás "
            f"({kozos} közös); " + ", ".join(f"{t['cim']}: {len(t['objektumok'])}" for t in g["fulek"]))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tudásgráf HTML a tudásbázisból (automatikus, típusfüggetlen).")
    ap.add_argument("--db", default=str(HERE / "szabalyzat.db"))
    ap.add_argument("--ki", default=str(HERE / "kimenet" / "tudasgraf.html"))
    a = ap.parse_args()
    print(f"{a.ki}: {write_graph(a.db, a.ki)}")


if __name__ == "__main__":
    main()
