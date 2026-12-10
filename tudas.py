"""Tudáselemek feloldása: jelöltek -> választott érték + megbízhatóság + hibalista.

A szabályokat típusonként a kinyerő fájl írja le (kinyerok/<típus>.py: források prioritási sorrendben, szorzóval,
és a "HIBAK": mely eseteket listázzuk a jelöltek és a tudáselem összehasonlításakor); lásd load_registry.
Ez a modul csak végrehajtja őket. Senkinek nem küld semmit: a hibalistát az LLM és a Power Automate dolgozza fel.

Minden frissítés (extract.py) után lefut, ugyanabban a tranzakcióban:
  bemenet:  tudaselem_jelolt   (az extract.py tölti: minden forrás minden talált értéke)
  kimenet:  tudaselem          kulcsonként a választott érték (NULL = NaN, nincs meg sehol)
            tudaselem_hiba     a tudáselemek hibalistája (a pillanatnyi állapot: ami megszűnt, törlődik;
                               ami megmaradt, megtartja az azonosítóját és az 'eszlelve' dátumát)

Áttekintés (a szabályzatok és folyamatleírások minőségéről):
  py tudas.py                       lefedettség típusonként + hibalista
  py tudas.py --json                ugyanez gépi formában (Power Automate)
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from common import norm

HERE = Path(__file__).parent
REGISTRY_PATH = HERE / "tudaselemek.json"

def load_registry(path=REGISTRY_PATH):
    """A tudáselem-definíció összerakva.
      tudaselemek.json        a bekapcsolt típusok listája + a dokumentumforrások (melyik dokumentumtípus, melyik dátum)
      kinyerok/<típus>.py     a típus teljes leírása: DEFINICIO (megnevezés, tárgy, forma), FORRASOK (sorrend,
                              szorzó, tárgyat létrehozó / csak tárgyat adó forrás), HIBAK, ELLENORZESEK
    Eredmény: reg["forrasok"] a JSON-ból, reg["tipusok"][kód] = a típus leírása (lásd tipus_definicio)."""
    reg = json.load(open(path, encoding="utf-8"))
    return {**reg, "tipusok": {kod: tipus_definicio(kod, reg) for kod in reg["tipusok"]}}


def tipus_definicio(kod, reg):
    """Egy típus leírása a kinyerőjéből (kinyerok/<kód>.py). A FORRASOK listából lesz a 'forrasok' (nevek,
    prioritási sorrendben) és a 'forras_beallitas' (forrásonként: megbizhatosag = szorzo, targyat_letrehoz, csak_targy)."""
    import importlib
    try:
        mod = importlib.import_module(f"kinyerok.{kod}")
    except ModuleNotFoundError as e:
        raise RuntimeError(f"A(z) '{kod}' tudáselem-típushoz nincs kinyerő: kinyerok/{kod}.py ({e})") from e
    hiany = [n for n in ("DEFINICIO", "FORRASOK", "HIBAK") if not hasattr(mod, n)]
    if hiany:
        raise RuntimeError(f"kinyerok/{kod}.py: hiányzik: {', '.join(hiany)}")
    forrasok, beallitas = [], {}
    for f in mod.FORRASOK:
        nev = f["forras"]
        if nev not in reg["forrasok"]:
            raise RuntimeError(f"kinyerok/{kod}.py, FORRASOK: ismeretlen forrás: '{nev}' "
                               f"(a tudaselemek.json 'forrasok' része sorolja fel: {', '.join(reg['forrasok'])})")
        if not f.get("csak_targy") and f.get("szorzo") is None:
            raise RuntimeError(f"kinyerok/{kod}.py, FORRASOK: a(z) '{nev}' forrásnak nincs szorzója")
        forrasok.append(nev)
        beallitas[nev] = {"megbizhatosag": f.get("szorzo"), "targyat_letrehoz": bool(f.get("targyat_letrehoz")),
                          "csak_targy": bool(f.get("csak_targy"))}
    return {**mod.DEFINICIO, "forrasok": forrasok, "forras_beallitas": beallitas,
            "hibak": mod.HIBAK, "ellenorzesek": getattr(mod, "ELLENORZESEK", {})}


# ---------- feloldás ----------

def _fmt(template, **kw):
    return template.format_map(defaultdict(lambda: "?", {k: (v if v not in (None, "") else "?") for k, v in kw.items()}))


# ---------- források: a közös leírás + a típus saját beállításai ----------

def forras_def(reg, tdef, forras):
    """Egy forrás leírása ennél a típusnál: a közös 'forrasok' leírás, felülírva a típus 'forras_beallitas'-ával
    (pl. más megbízhatóság, vagy 'csak_targy': a forrás csak a tárgyat hozza létre, értéket nem ad)."""
    return {**reg["forrasok"][forras], **tdef.get("forras_beallitas", {}).get(forras, {})}


def ertek_forrasok(reg, tdef):
    """Az értéket adó források prioritási sorrendben (a 'csak_targy' források nélkül)."""
    return [f for f in tdef["forrasok"] if not forras_def(reg, tdef, f).get("csak_targy")]


# ---------- tárgy: a definíció "targy" része alapján ----------

def _kulcs_resz(ertek, mezo_def):
    return (ertek or "").strip() if mezo_def.get("egyeztetes") == "pontos" else norm(ertek)


def targy_kulcs(tipus_kod, tdef, targy):
    """A tudáselem egyedi kulcsa: típus | a kulcsmezők értékei. None, ha valamelyik kulcsmező hiányzik.
    Pl. 'folyamatfelelos|SZ-PU-001|szamlabefogadas'. Újraépítéskor és új dokumentumverziónál is ugyanaz marad."""
    t = tdef["targy"]
    if not all((targy.get(m) or "").strip() for m in t["kulcs"]):
        return None
    return "|".join([tipus_kod] + [_kulcs_resz(targy[m], t["mezok"].get(m, {})) for m in t["kulcs"]])


def targy_parositas(tdef, targy):
    """A párosítás kulcsa: a 'parositas' mezők normalizált értéke. None, ha valamelyik hiányzik."""
    mezok = tdef["targy"]["parositas"]
    if not all((targy.get(m) or "").strip() for m in mezok):
        return None
    return "|".join(norm(targy[m]) for m in mezok)


def targy_megnevezes(tdef, targy):
    """A tárgy emberi olvasásra. A hiányzó mezők kimaradnak (a kiürült zárójellel együtt)."""
    sablon = tdef["targy"].get("megnevezes", "{" + "}, {".join(tdef["targy"]["kulcs"]) + "}")
    txt = sablon.format_map(defaultdict(str, {k: v or "" for k, v in targy.items()}))
    txt = re.sub(r"\(\s*(?:,\s*)*\)", "", txt)
    return re.sub(r"\s+", " ", re.sub(r"\(\s*,\s*|,\s*\)", lambda m: "(" if "(" in m.group(0) else ")", txt)).strip()


def targy_ellenoriz(tipus_kod, tdef, targy, letrehozo):
    """Hibaüzenet, ha a kinyerő által adott tárgy nem felel meg a definíciónak (különben None)."""
    t = tdef["targy"]
    if not isinstance(targy, dict):
        return f"a tárgy legyen dict a {list(t['mezok'])} mezőkkel, nem {type(targy).__name__}"
    ismeretlen = [m for m in targy if m not in t["mezok"]]
    if ismeretlen:
        return f"ismeretlen tárgymező(k): {', '.join(ismeretlen)} (a definícióban: {', '.join(t['mezok'])})"
    kell = t["kulcs"] if letrehozo else t["parositas"]
    hiany = [m for m in kell if not (targy.get(m) or "").strip()]
    if hiany:
        return (f"hiányzó tárgymező(k): {', '.join(hiany)} "
                f"({'a tárgyat létrehozó forrásnak a kulcs minden mezőjét' if letrehozo else 'a párosításhoz ezeket'} meg kell adnia)")
    return None


def _jelolt_info(c):
    """Egy jelölt a hibalistában: honnan, hol, mit mond."""
    return {"forras": c["forras"], "fajl": c["fajl"], "hely": c["hely"], "datum": c["datum"],
            "targy": c["targy"], "ertek_szoveg": c["ertek_szoveg"], "ertek": c["ertek"],
            "megbizhatosag": c["megbizhatosag"]}


def resolve(con, reg=None):
    """A jelöltekből újraszámolja a tudaselem táblát és a hibalistát. A hívó tranzakcióján belül fut.

    Lépések típusonként:
      1. tárgyak: a tárgyat létrehozó forrás minden jelöltje egy tudáselem-kulcs (akkor is, ha üres az értéke)
      2. a többi forrás jelöltjei a tárgyhoz kapcsolódnak: ha a teljes kulcsuk ismert és létezik -> ahhoz,
         különben a definíció 'parositas' mezői alapján (pl. a folyamat neve)
      3. érték: a forrás-sorrendben első, nem üres jelölt (azonos forrásnál a frissebb dátum)
      4. összehasonlítás: a típus "hibak" listájában szereplő esetek kerülnek a hibalistába
         (hianyzik / potolt / elter / nem_parositott)
    Végül, amikor már minden tudáselem megvan:
      5. ellenőrzések: a típus "ellenorzesek" része szerint a tudáselemet vagy a jelöltjeit összeveti
         egy másik típusú tudáselemmel (pl. a lépéseket a szereplőkkel), és a talált hibákat listázza"""
    reg = reg or load_registry()
    from extract import load_kinyerok  # körkörös import elkerülése
    kinyerok = load_kinyerok(reg)
    cur = con.execute("SELECT j.*, d.fajl FROM tudaselem_jelolt j "
                      "JOIN forrasdokumentum d ON d.id = j.dokumentum_id ORDER BY j.id")
    cols = [c[0] for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur]
    for r in rows:
        r["ertek"] = json.loads(r["ertek"]) if r["ertek"] else None
        r["targy"] = json.loads(r["targy"])
    con.execute("DELETE FROM tudaselem")
    hibak = {}
    tudaselemek = {}  # kulcs -> a feloldott tudáselem (az ellenőrzésekhez)

    for tipus_kod, t in reg["tipusok"].items():
        order = ertek_forrasok(reg, t)
        birtokos = t.get("birtokos", t["megnevezes"].lower())
        esetek = t.get("hibak", {})
        fdef = {f: forras_def(reg, t, f) for f in t["forrasok"]}
        creating = {f for f, d in fdef.items() if d.get("targyat_letrehoz")}
        trows = [r for r in rows if r["tipus"] == tipus_kod and r["forras"] in fdef]

        def hiba(eset, subj, cand, fajl, jeloltek, **kw):
            """Felvesz egy hibát a listára, ha az eset szerepel a típus definíciójában.
            subj: a tudáselem (tárgy); ha nincs (párosítatlan jelölt), cand: a jelölt."""
            if eset not in esetek:
                return
            kw = {k: v.replace("\n", "; ") if isinstance(v, str) else v for k, v in kw.items()}  # egysoros szöveg
            targy = subj["targy"] if subj else cand["targy"]
            megnev = subj["megnevezes"] if subj else cand["targy_megnevezes"]
            key = f"{eset}|{subj['kulcs']}" if subj else f"{eset}|{tipus_kod}|{fajl}|{cand['parositas']}"
            hibak[key] = {
                "tudaselem_kulcs": subj["kulcs"] if subj else None, "tipus": tipus_kod, "eset": eset,
                "targy": json.dumps(targy, ensure_ascii=False), "targy_megnevezes": megnev, "dokumentum": fajl,
                "szoveg": _fmt(esetek[eset]["szoveg"], **{**targy, "targy": megnev, "fajl": fajl,
                                                          "tipus_birtokos": birtokos, **kw}),
                "jeloltek": json.dumps([_jelolt_info(c) for c in jeloltek], ensure_ascii=False)}

        subjects = {}
        for r in trows:
            if r["forras"] in creating:
                s = subjects.setdefault(r["targy_kulcs"], {"kulcs": r["targy_kulcs"], "targy": r["targy"],
                                                           "megnevezes": r["targy_megnevezes"], "fajl": r["fajl"],
                                                           "jeloltek": []})
                s["jeloltek"].append(r)
        by_par = defaultdict(list)
        for s in subjects.values():
            by_par[targy_parositas(t, s["targy"])].append(s)
        unmatched = {}
        for r in trows:
            if r["forras"] in creating:
                continue
            targets = [subjects[r["targy_kulcs"]]] if r["targy_kulcs"] in subjects else by_par.get(r["parositas"], [])
            for s in targets:
                s["jeloltek"].append(r)
            if not targets:
                unmatched[(r["fajl"], r["parositas"])] = r

        for s in subjects.values():
            cs = sorted((c for c in s["jeloltek"] if c["ertek"]),
                        key=lambda c: (order.index(c["forras"]), -_date_key(c["datum"])))
            best = cs[0] if cs else None
            targy_json = json.dumps(s["targy"], ensure_ascii=False)
            tudaselemek[s["kulcs"]] = {
                "kulcs": s["kulcs"], "tipus": tipus_kod, "targy": s["targy"], "megnevezes": s["megnevezes"],
                "ertek": best["ertek"] if best else None, "ertek_szoveg": best["ertek_szoveg"] if best else None,
                "forras": best["forras"] if best else None, "fajl": best["fajl"] if best else s["fajl"],
                "hely": best["hely"] if best else None, "datum": best["datum"] if best else None,
                "megbizhatosag": best["megbizhatosag"] if best else None, "jeloltek": s["jeloltek"]}
            if best:
                allapot = "megbizhato" if best["forras"] == order[0] else "potolt"
                con.execute("INSERT INTO tudaselem (kulcs, tipus, targy, targy_megnevezes, ertek, ertek_szoveg, forras, "
                            "forras_fajl, forras_hely, forras_datum, megbizhatosag, allapot, jeloltek) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (s["kulcs"], tipus_kod, targy_json, s["megnevezes"],
                             json.dumps(best["ertek"], ensure_ascii=False), best["ertek_szoveg"], best["forras"],
                             best["fajl"], best["hely"], best["datum"], best["megbizhatosag"], allapot, len(s["jeloltek"])))
                f = fdef[best["forras"]]
                if allapot == "potolt":
                    hiba("potolt", s, None, best["fajl"], s["jeloltek"],
                         forras=f["megnevezes"].lower(), datum_megnevezes=f["datum_megnevezes"],
                         datum=best["datum"], ertek=best["ertek_szoveg"])
                others = [c for c in cs[1:] if not kinyerok[tipus_kod].azonos(c["ertek"], best["ertek"])]
                if others:
                    hiba("elter", s, None, others[0]["fajl"], [best] + others,
                         ertek=best["ertek_szoveg"], forras=f["megnevezes"].lower(), forras_fajl=best["fajl"],
                         elteresek="; ".join(f"{fdef[c['forras']]['megnevezes'].lower()} "
                                             f"({c['fajl']}, {c['datum'] or '?'}): {c['ertek_szoveg']}" for c in others))
            else:
                con.execute("INSERT INTO tudaselem (kulcs, tipus, targy, targy_megnevezes, ertek, megbizhatosag, allapot, "
                            "jeloltek) VALUES (?,?,?,?,NULL,NULL,'hianyzik',?)",
                            (s["kulcs"], tipus_kod, targy_json, s["megnevezes"], len(s["jeloltek"])))
                hiba("hianyzik", s, None, s["fajl"], s["jeloltek"],
                     forrasok=", ".join(fdef[x]["megnevezes"].lower() for x in order))

        for r in unmatched.values():
            hiba("nem_parositott", None, r, r["fajl"], [r])

    _ellenorzesek(reg, kinyerok, tudaselemek, hibak)
    _sync_hibak(con, hibak)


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
                                                             "ertek": (v["ertek_szoveg"] or "").replace("\n", "; "),
                                                             "masik_ertek": (masik["ertek_szoveg"] or "").replace("\n", "; "),
                                                             **talalat}),
                            "jeloltek": json.dumps([_jelolt_info(v),
                                                    {"osszevetve": masik["kulcs"], **_jelolt_info(masik)}],
                                                   ensure_ascii=False)}


def _date_key(d):
    """'2025.11.20.' / '2025-11-20' -> 20251120 (rendezéshez; ismeretlen = 0)."""
    digits = re.sub(r"\D", "", d or "")
    return int(digits[:8]) if len(digits) >= 8 else 0


def _sync_hibak(con, hibak):
    """A hibalista a pillanatnyi állapotot mutatja. Ami megmaradt, megtartja az id-jét és az 'eszlelve'
    dátumát (így a Power Automate felismeri az újat); ami megszűnt, törlődik."""
    from extract import now_iso  # körkörös import elkerülése
    now = now_iso()
    existing = {r[0] for r in con.execute("SELECT kulcs FROM tudaselem_hiba")}
    cols = ["tudaselem_kulcs", "tipus", "eset", "targy", "targy_megnevezes", "dokumentum", "szoveg", "jeloltek"]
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
    cur = con.execute("SELECT id, eset, szoveg, jeloltek, eszlelve FROM tudaselem_hiba WHERE tudaselem_kulcs=? "
                      "ORDER BY id", (tudaselem_kulcs,))
    return [{"id": r[0], "eset": r[1], "szoveg": r[2], "jeloltek": json.loads(r[3] or "[]"), "eszlelve": r[4]}
            for r in cur]


# ---------- áttekintés ----------

def overview(con, reg=None):
    reg = reg or load_registry()
    out = {"tipusok": {}, "hibak": []}
    for tipus_kod, t in reg["tipusok"].items():
        rows = con.execute("SELECT allapot, count(*) FROM tudaselem WHERE tipus=? GROUP BY allapot",
                           (tipus_kod,)).fetchall()
        by = defaultdict(int, dict(rows))
        esetek = dict(con.execute("SELECT eset, count(*) FROM tudaselem_hiba WHERE tipus=? GROUP BY eset", (tipus_kod,)))
        out["tipusok"][tipus_kod] = {"megnevezes": t["megnevezes"], "osszes": sum(by.values()),
                                     "megbizhato": by["megbizhato"], "potolt": by["potolt"], "hianyzik": by["hianyzik"],
                                     "hibak": esetek}
    cols = ["id", "tudaselem_kulcs", "tipus", "eset", "targy", "targy_megnevezes", "dokumentum", "szoveg",
            "jeloltek", "eszlelve"]
    for r in con.execute(f"SELECT {', '.join(cols)} FROM tudaselem_hiba ORDER BY tipus, eset, id"):
        d = dict(zip(cols, r))
        d["jeloltek"] = json.loads(d["jeloltek"] or "[]")
        d["targy"] = json.loads(d["targy"] or "{}")
        out["hibak"].append(d)
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tudáselemek áttekintése és hibalistája.")
    ap.add_argument("--db", default=str(HERE / "szabalyzat.db"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    con = sqlite3.connect(a.db)
    ov = overview(con)
    if a.json:
        print(json.dumps(ov, ensure_ascii=False, indent=2))
        return
    print("Lefedettség (folyamatonként):")
    for t in ov["tipusok"].values():
        n = t["osszes"] or 1
        print(f"  {t['megnevezes']:<16} {t['osszes']:>3} tudáselem | elsődleges forrásból: {t['megbizhato']} "
              f"({t['megbizhato'] / n:.0%}) | pótolt: {t['potolt']} | hiányzik: {t['hianyzik']}")
    print(f"\nHibalista: {len(ov['hibak'])}")
    for h in ov["hibak"]:
        print(f"  #{h['id']} [{h['eset']}] {h['szoveg']}")
        print(f"       tudáselem: {h['tudaselem_kulcs'] or '— (nincs)'}  · észlelve: {h['eszlelve']}")


if __name__ == "__main__":
    main()
