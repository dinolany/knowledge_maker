"""A forrásállomány szétválogatása kategóriákba. CSAK besorol és listáz: nem nyer ki tudáselemet, az adatbázishoz
nem nyúl, a forrásfájlokat nem mozgatja.

  py kategorizalas.py                  a config.json forras_mappa (mappa vagy SharePointról letöltött .zip)
  py kategorizalas.py <mappa vagy zip>
  (az extract.py teljes futásának 1. és 2. lépése ugyanez; a 3. a kinyerés)
  py kategorizalas.py --ujra           minden fájl újraolvasása (különben csak az új / megváltozott)

Kimenet (kimenet/): kategoriak.html (térkép + listák), kategoriak.csv (Excelben szűrhető, fájlonként egy sor),
objektumok.json (a tudásgráf Szabályzatok és Security füléhez, graf.py).
  1. minden fájl jellemzői (eszkoztar/jellemzok.py); gyorsítótár: kimenet/kategoriak_gyorsitotar.json, így a
     kategoriak.json átírása után az újrafuttatás gyors
  2. besorolás igaz/hamis feltételekkel (kategoriak.json, eszkoztar/kategoria.py); ha több kategória is igaz: HIBRID
  3. a be nem soroltak klaszterezése (eszkoztar/klaszter.py): csoportok és KILÓGÓ fájlok -> új kategória ötletek
"""
import argparse
import csv
import functools
import html
import json
import sys
import time
from collections import Counter
from pathlib import Path

from common import hosszu_ut
from eszkoztar import forraszip, matrix, relativ_ut, terkep, vezerlo
from eszkoztar.folyamatlista import kihagyott_mappa
from eszkoztar.jellemzok import VERZIO, alap, jellemzok
from eszkoztar.kategoria import BESOROLATLAN, besorol, betolt, dokumentumtipus, tipus_nev
from eszkoztar.objektumlista import fajl_objektuma, fajl_terulete, objektum_nev, objektumok, teruletek
from eszkoztar.klaszter import csoportosit, kozos, legkozelebbi, vektorok

HERE = Path(__file__).resolve().parent
KIHAGY = {"thumbs.db", "desktop.ini"}


def _munkas(conn, cfg, olvasas):
    """Háttérfolyamat: fájlonként a jellemzők (időkorláttal, extract.Munkas)."""
    while True:
        try:
            path, rel = conn.recv()
        except (EOFError, OSError):
            return
        conn.send(("ok", jellemzok(Path(path), rel, cfg, olvasas)))


def fajlok(mappa, cfg=None):
    """[(útvonal a forráson belül, fájl)]: a forrás MINDEN fájlja, a nem olvasható formátumok (.doc, .msg ...) is;
    a rejtett és az Office-zárolási fájlok, és a kihagyott mappák (vezerlo.json) fájljai nem."""
    m = hosszu_ut(mappa)
    out = [f for f in m.rglob("*") if f.is_file() and not f.name.startswith("~$") and f.name.lower() not in KIHAGY
           and not any(r.startswith(".") for r in f.relative_to(m).parts)
           and not kihagyott_mappa(f.relative_to(m).parent.as_posix(), cfg)]
    return sorted(((relativ_ut(f, mappa), f) for f in out), key=lambda x: x[0].lower())


def _nagy(meret, szabalyok):
    return meret > szabalyok.get("olvasas", {}).get("nagy_mb", 5) * 1024 * 1024


@functools.lru_cache(maxsize=1)
def _forrastipusok():
    """A dokumentumtípusok, amelyek valamelyik kinyerő forrásai lehetnek (tudaselemek.json)."""
    d = json.loads((HERE / "tudaselemek.json").read_text(encoding="utf-8"))
    return {f["dokumentum_tipus"] for f in d["forrasok"].values()}


def _csak_eleje(j, b, szabalyok):
    """Nagy fájl, amelyből a 3. lépés (kinyerés) csak az elejét nézi, és csak kontaktot, hivatkozást keres benne:
    (mód, ok), különben None. Ilyen, ha a kategóriája nagyban_eleje (pl. user guide), vagy besorolatlan.
    Mód: "eleje", vagy "kihagy", ha már a kategorizálás sem tudta elolvasni (nem próbáljuk újra)."""
    if not _nagy(j["meret"], szabalyok):
        return None
    igaz = {k for k, _ in b["kategoriak"]}
    kat = [k for k in szabalyok["kategoriak"] if k["kod"] in igaz]
    # hibrid: ha van köztük olyan, amelyiket nagyban is végig kell olvasni (pl. folyamatleírás), akkor végigolvassuk
    if kat and (not any(k.get("nagyban_eleje") for k in kat)
                or any(not k.get("nagyban_eleje") and k.get("tipus", k["kod"]) in _forrastipusok() for k in kat)):
        return None
    return ("kihagy" if j["hiba"] else "eleje",
            f"{j['meret'] / 1048576:.0f} MB, {' + '.join(k['nev'] for k in kat) or 'besorolatlan'}")


def felmeres(mappa, cfg, szabalyok, tar_ut=None, ujra=False, csak_nagy=False):
    """Minden (csak_nagy: csak a nagy és a már ismert) fájl jellemzői: mindegyikbe belenéz, de csak egy kicsit (kategoriak.json "olvasas").
    tar_ut: gyorsítótár (méret + módosítás ideje szerint)."""
    olvasas = szabalyok.get("olvasas", {})
    from extract import Munkas
    # ami a jellemzőket befolyásolja: ha változik, a tár elavul
    kulcs = json.dumps([VERZIO, olvasas] + [cfg.get(k) for k in ("formatumok", "pdf", "ocr", "heading_styles", "vsdx")],
                       sort_keys=True)
    tar = {}
    if tar_ut and not ujra:
        try:
            t = json.loads(Path(tar_ut).read_text(encoding="utf-8"))
            tar = t["fajlok"] if t["kulcs"] == kulcs else {}
        except (OSError, ValueError, KeyError):
            pass
    lista, uj = fajlok(mappa, cfg), {}
    if csak_nagy:
        def ismert(rel, st):  # a korábbi kategorizálásból, megnyitás nélkül
            return rel in tar and tar[rel]["jel"] == [st.st_size, st.st_mtime_ns]
        lista = [(rel, f) for rel, f in lista if _nagy((st := f.stat()).st_size, szabalyok) or ismert(rel, st)]
    munkas, korlat = Munkas(cfg, olvasas, fo=_munkas), olvasas.get("idokorlat_mp", 60)
    try:
        for i, (rel, f) in enumerate(lista, 1):
            try:
                st = f.stat()
                jel = [st.st_size, st.st_mtime_ns]
                if rel in tar and tar[rel]["jel"] == jel:
                    uj[rel] = tar[rel]
                    continue
                print(f"[{i}/{len(lista)}] {rel} ...", end=" ", file=sys.stderr, flush=True)
                t0 = time.monotonic()
                allapot, j = munkas.feldolgoz(f, rel, korlat)
                if allapot != "ok":
                    j = {**alap(f, rel), "hiba": f"időtúllépés ({korlat} mp)" if allapot == "idotullepes" else str(j)}
                print(f"{time.monotonic() - t0:.1f} mp", file=sys.stderr, flush=True)
            except OSError as e:  # zárolt / eltűnt fájl: a többi megy tovább, a következő futás újrapróbálja
                jel = None
                j = {"fajl": rel, "nev": Path(rel).stem, "formatum": f.suffix.lower().lstrip("."), "meret": 0,
                     "olvasott": False, "hiba": str(e)}
            uj[rel] = {"jel": jel, "j": j}
    finally:
        munkas.leallit()
    if tar_ut:
        Path(tar_ut).parent.mkdir(parents=True, exist_ok=True)
        Path(tar_ut).write_text(json.dumps({"kulcs": kulcs, "fajlok": {**tar, **uj} if csak_nagy else uj}, ensure_ascii=False), encoding="utf-8")
    return [v["j"] for v in uj.values()]


def kategorizal(jell, szabalyok, objektumlista=()):
    """A besorolás, a hibridek és a besorolatlanok csoportjai; minden lista a jell indexeivel."""
    nev = {k["kod"]: k["nev"] for k in szabalyok["kategoriak"]}
    bes = [besorol(j, szabalyok) for j in jell]
    kat, hibrid = {k: [] for k in nev}, {}
    for i, b in enumerate(bes):
        for k, _ in b["kategoriak"]:  # a hibrid mindegyikbe beletartozik
            kat[k].append(i)
        if len(b["kategoriak"]) > 1:
            hibrid.setdefault(" + ".join(nev[k] for k, _ in b["kategoriak"]), []).append(i)
    maradek = [i for i, b in enumerate(bes) if not b["kategoriak"]]
    vek = vektorok(jell)
    csoportok, kilogok = [], []
    for t in csoportosit([vek[i] for i in maradek], szabalyok.get("klaszter", {}).get("hasonlosag", 0.35)):
        tagok = [maradek[x] for x in t]
        kozel = legkozelebbi(tagok, vek, kat)
        adat = {"tagok": tagok, "kozel": (nev[kozel[0]], kozel[1]) if kozel else None}
        if len(tagok) > 1:
            csoportok.append({**adat, "kozos": kozos([jell[i] for i in tagok])})
        else:
            kilogok.append(adat)
    tipusok = {j["fajl"]: dokumentumtipus(j, szabalyok, b) for j, b in zip(jell, bes)}
    return {"nev": nev, "jell": jell, "tipusok": tipusok, "vek": vek,
            "nagyok": {j["fajl"]: m for j, b in zip(jell, bes) if (m := _csak_eleje(j, b, szabalyok))}, "objektumok": list(objektumlista),
            "obj": [fajl_objektuma(j["fajl"], objektumlista) for j in jell], "bes": bes, "kat": kat, "csoportok": csoportok, "kilogok": kilogok,
            "hibridek": dict(sorted(hibrid.items(), key=lambda x: -len(x[1])))}


def _kinyeresi(e, fajl):
    t = e["tipusok"][fajl][0]
    return "" if t == BESOROLATLAN else tipus_nev(t)


def _indok(e, b):
    """Miért ez a kategóriája; hibridnél kategóriánként."""
    kt = b["kategoriak"]
    return kt[0][1] if len(kt) == 1 else "; ".join(f"{e['nev'][k]}: {m}" for k, m in kt)


def csoport_nev(cs):
    k = cs["kozos"]
    return ", ".join(k["nev"][:3] or k["cimsorok"][:2] or k["szerkezet"][:2]) or "vegyes"


# ---------- kimenet ----------
def csv_ir(e, path, cfg):
    csoport = {i: f"{n}. csoport: {csoport_nev(c)}" for n, c in enumerate(e["csoportok"], 1) for i in c["tagok"]}
    csoport.update({k["tagok"][0]: "kilógó" for k in e["kilogok"]})
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["fájl", "terület", "objektum típusa", "objektum", "kategória", "biztos?", "miért", "hibrid", "majdnem", "csoport (besorolatlan)",
                    "formátum", "méret (MB)", "oldal", "van benne RACI", "van benne folyamatábra", "olvasási hiba", "nagy: a kinyerésnél", "típus a kinyerésnél"])
        for i, (j, b) in enumerate(zip(e["jell"], e["bes"])):
            jel = j.get("jelek", {})
            o = e["obj"][i]
            sor = [j["fajl"], fajl_terulete(j["fajl"], cfg), o["tipus"] if o else "", objektum_nev(o) if o else "", " + ".join(e["nev"][k] for k, _ in b["kategoriak"]) or "BESOROLATLAN",
                   "" if not b["kategoriak"] else "csak a név alapján" if b["bizonytalan"] else "igen", _indok(e, b),
                   "igen" if len(b["kategoriak"]) > 1 else "", "; ".join(e["nev"][k] for k, _ in b["majdnem"]),
                   csoport.get(i, ""), j["formatum"], f"{j['meret'] / 1048576:.2f}".replace(".", ","),
                   str(j.get("oldalak") or ""), "igen" if jel.get("raci") else "", "igen" if jel.get("abra") else "",
                   j["hiba"] or "", {"eleje": "csak az eleje", "kihagy": "kimarad"}.get(e["nagyok"].get(j["fajl"], ("",))[0], ""), _kinyeresi(e, j["fajl"])]
            w.writerow(["'" + x if x[:1] in ("=", "+", "-", "@") else x for x in sor])  # az Excel ne képletnek vegye


_STILUS = """body{font:15px/1.5 system-ui,sans-serif;margin:0 auto;max-width:1150px;padding:24px;color:#1d2433;background:#fff}
h1{font-size:24px}h2{font-size:19px;margin-top:36px}table{border-collapse:collapse;width:100%}
td,th{text-align:left;vertical-align:top;padding:6px 10px;border-bottom:1px solid #e3e6ec;overflow-wrap:anywhere}
th{font-weight:600}.n{text-align:right;width:60px}details{border:1px solid #d9dde5;border-radius:6px;margin:8px 0;padding:8px 14px}
summary{cursor:pointer;font-weight:600}.m{color:#5c667a;font-size:13px}.f{color:#8a4b00;font-size:13px}
input{font:inherit;padding:8px 10px;width:100%;box-sizing:border-box;border:1px solid #b9c0cd;border-radius:6px}"""
_SZURO = """document.getElementById('sz').oninput=function(){var q=this.value.toLowerCase();
document.querySelectorAll('tr.d').forEach(function(r){r.hidden=!!q&&r.textContent.toLowerCase().indexOf(q)<0});
document.querySelectorAll('details').forEach(function(d){var v=d.querySelector('tr.d:not([hidden])');d.hidden=!!q&&!v;d.open=!!q&&!!v})}"""


def html_ir(e, path, forras, cfg):
    h = html.escape

    def jegyzetek(j, b):
        jegyzet = ["csak a név alapján"] if b["bizonytalan"] else []
        jegyzet += [f"majdnem {e['nev'][k]}; {m}" for k, m in b["majdnem"] if not b["kategoriak"]]
        if j["hiba"]:
            jegyzet.append("nem olvasható: " + j["hiba"])
        if not b["kategoriak"] and _kinyeresi(e, j["fajl"]):
            jegyzet.append(f"a kinyerésnél átmenetileg: {_kinyeresi(e, j['fajl'])}")
        if j["fajl"] in e["nagyok"]:
            jegyzet.append("NAGY: " + ("a kinyerésből kimarad" if j["hiba"] else
                                       "csak az elejét nézzük, kontaktot és hivatkozást keresünk benne"))
        return jegyzet

    def sor(i):
        j, b = e["jell"][i], e["bes"][i]
        mappa, _, fnev = j["fajl"].rpartition("/")
        return (f'<tr class="d"><td>{h(fnev)}<div class="m">{h(mappa)}</div></td><td>{h(_indok(e, b))}'
                + "".join(f'<div class="f">{h(x)}</div>' for x in jegyzetek(j, b))
                + f'</td><td class="n">{j.get("oldalak") or "–"}</td><td class="n">{j["meret"] / 1048576:.1f}</td></tr>')

    def blokk(cim, idx, alatta=""):
        return (f"<details><summary>{h(cim)} ({len(idx)})</summary>" + (f'<p class="m">{h(alatta)}</p>' if alatta else "")
                + '<table><tr><th>Fájl</th><th>Miért</th><th class="n">Oldal</th><th class="n">MB</th></tr>'
                + "".join(sor(i) for i in idx) + "</table></details>")

    t = terkep.terkep(e, e["vek"], csoport_nev)
    kozel_nev = {c["tagok"][0]: c["kozel"] for c in e["kilogok"]}
    for p in t["pontok"]:  # a súgóbuborék szövege: f = [fájlnév, mappa], m = [kategória, jegyzetek ...]
        j, b = e["jell"][p["i"]], e["bes"][p["i"]]
        mappa, _, fnev = j["fajl"].rpartition("/")
        kz = kozel_nev.get(p["i"])
        p["f"] = [fnev, mappa]
        p["m"] = ([f"{e['nev'][k]}: {m}" for k, m in b["kategoriak"]] or ["Besorolatlan"]) + jegyzetek(j, b) \
            + ([f"leginkább erre hasonlít: {kz[0]} ({kz[1]:.2f})"] if kz else [])
        del p["i"]
    n, bn = len(e["jell"]), sum(bool(b["kategoriak"]) for b in e["bes"])
    nincs = "<p>Nincs ilyen.</p>"
    r = [f'<!DOCTYPE html><html lang="hu"><meta charset="utf-8"><title>Dokumentumkategóriák</title><style>{_STILUS}{terkep.STILUS}{matrix.STILUS}</style>',
         f"<h1>Dokumentumkategóriák</h1><p>{n} fájl, ebből {bn} besorolva, {n - bn} besorolatlan. "
         f'<span class="m">Készült: {time.strftime("%Y.%m.%d %H:%M")} · Forrás: {h(str(forras))}</span></p>',
         '<input id="sz" placeholder="Szűrés fájlnévre, mappára, indokra" aria-label="Szűrés">', "<h2>Térkép</h2>",
         terkep.html_resz(Counter(p["t"] for p in t["pontok"])),
         "<h2>Objektumok és dokumentumaik</h2>", matrix.HTML, "<h2>Kategóriák</h2>"]
    r += [blokk(e["nev"][k], idx) for k, idx in e["kat"].items() if idx]
    ures = [e["nev"][k] for k, idx in e["kat"].items() if not idx]
    if ures:
        r.append(f'<p class="m">Nincs benne fájl: {h(", ".join(ures))}.</p>')
    r.append('<h2>Hibridek</h2><p class="m">Több kategória is igaz rájuk, egyenrangúan. A fenti listában mindegyik kategóriájuknál szerepelnek.</p>')
    r += [blokk(k, idx) for k, idx in e["hibridek"].items()] or [nincs]
    r.append('<h2>Besorolatlan: hasonló fájlok csoportjai</h2><p class="m">Egyik kategória sem igaz rájuk, de egymásra '
             "hasonlítanak: ezekből lehet új kategória.</p>")
    for i, c in enumerate(e["csoportok"], 1):
        mi = [f"{cim}: {', '.join(c['kozos'][x])}" for x, cim in
              (("nev", "a nevekben"), ("cimsorok", "fejezetek, címkék"), ("szerkezet", "szerkezet")) if c["kozos"][x]]
        kozel = f"Legközelebbi meglévő kategória: {c['kozel'][0]} ({c['kozel'][1]:.2f})." if c["kozel"] else \
            "Egyik meglévő kategóriára sem hasonlít."
        r.append(blokk(f"{i}. csoport: {csoport_nev(c)}", c["tagok"], (f"Közös: {'; '.join(mi)}. " if mi else "") + kozel))
    if not e["csoportok"]:
        r.append(nincs)
    r.append('<h2>Besorolatlan: kilógó fájlok</h2><p class="m">Egyik másik besorolatlan fájlra sem hasonlítanak eléggé.</p>')
    kilogo = {}
    for c in e["kilogok"]:
        cim = f"Leginkább erre hasonlít: {c['kozel'][0]}" if c["kozel"] else "Egyik kategóriára sem hasonlít"
        kilogo.setdefault(cim, []).append(c["tagok"][0])
    r += [blokk(k, idx) for k, idx in sorted(kilogo.items(), key=lambda x: -len(x[1]))] or [nincs]
    adat, mx = (json.dumps(x, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
                for x in (t, matrix.matrix(e, cfg)))
    r.append(f"<script>{_SZURO}</script><script>var TERKEP={adat};\n{terkep.SZKRIPT}</script>"
             f"<script>var MATRIX={mx};\n{matrix.SZKRIPT}</script></html>")
    Path(path).write_text("\n".join(r), encoding="utf-8")


def kiir(e):
    print(f"{len(e['jell'])} fájl\n")
    for k, idx in e["kat"].items():
        print(f"  {e['nev'][k]:<42} {len(idx):>5}")
    print(f"  {'BESOROLATLAN':<42} {sum(not b['kategoriak'] for b in e['bes']):>5}")
    if e["objektumok"]:
        print(f"\nEgyik objektumhoz sem tartozó fájl: {sum(o is None for o in e['obj'])}")
    atm = Counter(_kinyeresi(e, j["fajl"]) for j, b in zip(e["jell"], e["bes"]) if not b["kategoriak"])
    if atm:
        print("A besorolatlanok a kinyerésnél, átmenetileg: "
              + ", ".join(f"{t or 'nem keresünk bennük'}: {n}" for t, n in atm.most_common()))
    if e["hibridek"]:
        print("\nHibridek (több kategória is igaz, a fenti számokban mindegyiknél benne vannak):")
        for k, idx in e["hibridek"].items():
            print(f"  {len(idx):>4}  {k}")
    if e["csoportok"]:
        print("\nCsoportok a besorolatlanok között (új kategória ötletek):")
        for c in e["csoportok"]:
            print(f"  {len(c['tagok']):>4}  {csoport_nev(c)}")
    if e["nagyok"]:
        print(f"\nNagy fájl, csak az elejéből kontakt és hivatkozás: {sum(m == 'eleje' for m, _ in e['nagyok'].values())}, "
              f"olvashatatlan, kimarad: {sum(m == 'kihagy' for m, _ in e['nagyok'].values())}")
    print(f"\nKilógó fájl: {len(e['kilogok'])}")
    hibak = Counter("időtúllépés" if j["hiba"].startswith("időtúllépés") else f".{j['formatum']}"
                    for j in e["jell"] if j["hiba"])
    if hibak:
        print("Nem olvasható, csak a név számított: " + ", ".join(f"{k}: {n}" for k, n in hibak.most_common()))


def landscapek(mappa, cfg):
    """1. lépés: a mappaszerkezetből a landscape-ek (folyamat, szabályzat, security) objektumai; kiírja, melyikben mennyi."""
    lista = objektumok(mappa, cfg)
    for t, gyoker in teruletek(cfg):
        db = Counter(o["tipus"] for o in lista if o["terulet"] == t)
        print(f"  {t:<24} " + (", ".join(f"{n} {x}" for x, n in db.items()) or f"nincs benne objektum (keresett mappa: {gyoker})"))
    if cfg.get("kihagyott_mappak"):
        m = hosszu_ut(mappa)
        ki = Counter(k for f in m.rglob("*") if f.is_file() and (k := kihagyott_mappa(f.relative_to(m).parent.as_posix(), cfg)))
        print("  Kihagyott mappák (vezerlo.json): " + (", ".join(f"{k} ({n} fájl)" for k, n in sorted(ki.items())) or
              f"nincs ilyen mappa ({', '.join(cfg['kihagyott_mappak'])})"))
    return lista


def csak_nagyok(mappa, cfg, szabalyok, ki, ujra=False):
    """Ha a kategorizálás ki van kapcsolva: csak a nagy fájlokba néz bele, hogy a kinyerők ne rágják végig őket;
    a többi típusa a korábbi kategorizálásból, ha volt és a fájl azóta nem változott.
    Visszatérés, mint a futas()-é, de csak ezekről a fájlokról."""
    jell = felmeres(mappa, cfg, szabalyok, ki and Path(ki) / "kategoriak_gyorsitotar.json", ujra, csak_nagy=True)
    bes = [besorol(j, szabalyok) for j in jell]
    return ({j["fajl"]: m for j, b in zip(jell, bes) if (m := _csak_eleje(j, b, szabalyok))},
            {j["fajl"]: dokumentumtipus(j, szabalyok, b) for j, b in zip(jell, bes)})


def futas(mappa, cfg, szabalyok, ki, forras=None, ujra=False, lista=None):
    """2. lépés: minden fájl kategóriája: kategoriak.html + .csv a ki mappába (ha van), összesítés a konzolra.
    lista: az 1. lépés objektumai. Visszatérés a 3. lépésnek: ({nagy fájl: (mód, ok)}, {fájl: (dokumentumtípus, indok)})."""
    ki = Path(ki) if ki else None
    if ki:
        ki.mkdir(parents=True, exist_ok=True)
    jell = felmeres(mappa, cfg, szabalyok, ki and ki / "kategoriak_gyorsitotar.json", ujra)
    e = kategorizal(jell, szabalyok, objektumok(mappa, cfg) if lista is None else lista)
    kiir(e)
    if ki:
        html_ir(e, ki / "kategoriak.html", forras or mappa, cfg)
        (ki / "objektumok.json").write_text(json.dumps(matrix.grafadat(e, cfg), ensure_ascii=False), encoding="utf-8")  # graf.py
        print(f"\nRészletek: {ki / 'kategoriak.html'}")
        try:
            csv_ir(e, ki / "kategoriak.csv", cfg)
            print(f"Excelhez:  {ki / 'kategoriak.csv'}")
        except PermissionError:
            print(f"A {ki / 'kategoriak.csv'} nyitva van (Excel?), nem frissült: zárd be, és futtasd újra.")
    return e["nagyok"], e["tipusok"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="A forrásállomány szétválogatása kategóriákba (az adatbázishoz nem nyúl).")
    ap.add_argument("src", nargs="?", help="mappa vagy .zip; alapból a config.json forras_mappa")
    ap.add_argument("--ujra", action="store_true", help="minden fájl újraolvasása")
    ap.add_argument("--config", default=str(HERE / "config.json"))
    ap.add_argument("--vezerlo", help="alapból a vezerlo.json; innen csak a kihagyott_mappak számít")
    ap.add_argument("--szabalyok", default=str(HERE / "kategoriak.json"))
    ap.add_argument("--kimenet", default=str(HERE / "kimenet"))
    a = ap.parse_args()
    from extract import forras_mappa
    with open(a.config, encoding="utf-8") as f:
        cfg = json.load(f)
    try:
        cfg["kihagyott_mappak"] = vezerlo.betolt(a.vezerlo)["kihagyott_mappak"]
    except ValueError as e:
        ap.error(str(e))
    try:
        szabalyok = betolt(a.szabalyok)
    except (ValueError, KeyError) as e:
        ap.error(f"hibás szabályfájl ({a.szabalyok}): {e}")
    src = a.src or forras_mappa(cfg)
    mappa = forraszip.forras(src)
    if not mappa or not hosszu_ut(mappa).is_dir():
        ap.error(f"a forrás nem létezik: {src}")
    print("1. Mappaszerkezet: landscape-ek")
    lista = landscapek(mappa, cfg)
    print("\n2. Dokumentumok kategorizálása", flush=True)
    futas(mappa, cfg, szabalyok, a.kimenet, src, a.ujra, lista)
    if Path(a.kimenet).resolve() == HERE / "kimenet":  # a gráf is a mostani állapotot mutassa (az adatbázist csak olvassa)
        from extract import kimenet_kinyeres_nelkul
        kimenet_kinyeres_nelkul(HERE / "szabalyzat.db", a.kimenet)


if __name__ == "__main__":
    main()
