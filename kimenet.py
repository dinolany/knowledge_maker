"""A tudásbázis kimenetei: amit a tudásbázisból másnak odaadunk. Csak OLVAS a DB-ből.

  kimenet/
    tudasbazis.html          EMBERNEK: tárgyanként a tudáselemek (érték, forrás, állapot) és a hibáik, nyomtatható
    tudasgraf.html           EMBERNEK: a tudásgráf (graf.py)
    dataverse/
      tudaselem.csv / .json        COPILOTNAK: Dataverse tábla, tudáselemenként egy sor (kulcs = alternatív kulcs)
      tudaselem_hiba.csv / .json   a hibalista, ugyanígy (Power Automate ebből dolgozik)
      dokumentaltsag.csv / .json   folyamatonként: mely forrásdokumentumok vannak meg, és ami hiányzik, miatta mely
                                   tudáselemek nem kereshetők (a Copilot így meg tudja mondani, MIÉRT nincs adat)
    dokumentaltsag.csv       EMBERNEK: ugyanez mátrixként, Excelben nyitható (sor: folyamat, oszlop: dokumentum)

  py kimenet.py [--db szabalyzat.db] [--ki kimenet]
  (a py extract.py minden frissítés után magától elkészíti)

Típusfüggetlen: a nevek (típus, hibaeset leírása) a tudaselemek.json-ból jönnek, egy új típus magától megjelenik.
A kód nem dönt arról, mikor válaszol az LLM: a Copilot ezt a táblát kapja forrásnak, a triggert ott állítjuk be.
"""
import argparse
import csv
import html
import json
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import tudas

HERE = Path(__file__).parent

ALLAPOT_NEV = {"megbizhato": "megbízható", "potolt": "nem az elsődleges forrásból", "hianyzik": "nincs",
               "nincs_dokumentum": "nincs forrásdokumentum"}
SZINT_NEV = {"biztos": "biztos", "valoszinu": "valószínű",
             "bizonytalan": "bizonytalan: nem biztos adat, a forrásban ellenőrizendő"}

TUDASELEM_OSZLOPOK = ["kulcs", "tipus", "tipus_megnevezes", "targy_megnevezes", "targy", "ertek", "allapot",
                      "megbizhatosag", "szint", "forras_fajl", "forras_hely", "forras_datum", "hibak_szama", "hibak", "leiras"]
HIBA_OSZLOPOK = ["kulcs", "tudaselem_kulcs", "tipus", "tipus_megnevezes", "eset", "sulyossag", "eset_leiras",
                 "targy_megnevezes", "dokumentum", "szoveg", "eszlelve"]


def _eset_leiras(reg, tipus, eset):
    t = reg["tipusok"].get(tipus, {})
    return (t.get("hibak", {}).get(eset) or t.get("ellenorzesek", {}).get(eset)
            or t.get("kartya_hibak", {}).get(eset) or {}).get("leiras", "")


def hiba_sorok(con, reg):
    con.row_factory = sqlite3.Row
    out = []
    for h in con.execute("SELECT * FROM tudaselem_hiba ORDER BY targy_megnevezes, tipus, eset, id"):
        out.append({"kulcs": h["kulcs"], "tudaselem_kulcs": h["tudaselem_kulcs"] or "", "tipus": h["tipus"],
                    "tipus_megnevezes": reg["tipusok"].get(h["tipus"], {}).get("megnevezes", h["tipus"]),
                    "eset": h["eset"], "eset_leiras": _eset_leiras(reg, h["tipus"], h["eset"]),
                    "targy_megnevezes": h["targy_megnevezes"] or "", "dokumentum": h["dokumentum"] or "",
                    "szoveg": h["szoveg"], "eszlelve": h["eszlelve"],
                    "sulyossag": (h["sulyossag"] if "sulyossag" in h.keys() else None) or "nagy"})
    return out


def leiras(sor, hibak):
    """Önmagában érthető szöveg egy tudáselemről: ezt keresi és ebből idéz a Copilot."""
    t = [f"{sor['tipus_megnevezes']} – {sor['targy_megnevezes']}"]
    t.append(sor["ertek"] if sor["ertek"] else "Nincs adat: a feldolgozott dokumentumok egyike sem adja meg.")
    if sor["forras_fajl"]:
        datum = (sor["forras_datum"] or "?").rstrip(".")
        t.append(f"Forrás: {sor['forras_fajl']}, {sor['forras_hely'] or '?'}, dátum: {datum}.")
    t.append(f"Állapot: {ALLAPOT_NEV.get(sor['allapot'], sor['allapot'])}"
             + (f", megbízhatóság: {round(sor['megbizhatosag'] * 100)}%" if sor["megbizhatosag"] is not None else "")
             + (f" ({SZINT_NEV.get(sor['szint'], sor['szint'])})." if sor.get("szint") else "."))
    if hibak:
        t.append("Ismert problémák:\n" + "\n".join(f"- {h['szoveg']}" for h in hibak))
    return "\n".join(t)


DOKUMENTALTSAG_OSZLOPOK = ["kulcs", "folyamat", "folyamat_azonosito", "terulet", "megvan", "hianyzik",
                           "nem_kereshetok", "gyengebb_forrasbol", "leiras"]


def dokumentaltsag_sorok(dok, reg):
    """A dokumentáltsági mátrix Dataverse-sorai: folyamatonként egy, önmagában érthető leírással."""
    def nevek(kodok):
        return tudas._tipusnevek(reg, list(dict.fromkeys(kodok)))
    out = []
    for s in dok["folyamatok"]:
        nev = f"„{s['folyamat']}” folyamat" + (f" ({s['folyamat_azonosito']})" if s["folyamat_azonosito"] else "")
        megvan = [f"{dok['oszlopok'][d]}: {', '.join(p.rsplit('/', 1)[-1] for p in fs)}"
                  for d, fs in s["dokumentumok"].items() if fs]
        hiany = [h["megnevezes"] for h in s["hianyzo"]]
        nk = [k for h in s["hianyzo"] for k in h["nem_kereshetok"]]
        gy = [k for h in s["hianyzo"] for k in h["gyengebb"]]
        t = [f"A(z) {nev} dokumentáltsága."]
        t.append("Meglévő forrásdokumentumok: " + ("; ".join(megvan) if megvan else "egy sincs") + ".")
        if hiany:
            t.append("Hiányzó forrásdokumentumok: " + ", ".join(tudas._kis(h) for h in hiany) + ".")
        if nk:
            t.append(f"Emiatt ezek a tudáselemek nincsenek a tudásbázisban (nem volt miben keresni): {nevek(nk)}.")
        if gy:
            t.append(f"Csak gyengébb forrásból kinyerve (az elsődleges forrás dokumentuma hiányzik): {nevek(gy)}.")
        out.append({"kulcs": s["folyamat_kulcs"], "folyamat": s["folyamat"], "folyamat_azonosito": s["folyamat_azonosito"],
                    "terulet": s["terulet"], "megvan": "; ".join(megvan), "hianyzik": ", ".join(hiany),
                    "nem_kereshetok": nevek(nk), "gyengebb_forrasbol": nevek(gy), "leiras": " ".join(t)})
    return out


def tudaselem_sorok(con, reg, hibak=None):
    con.row_factory = sqlite3.Row
    hibak = hiba_sorok(con, reg) if hibak is None else hibak
    by = defaultdict(list)
    for h in hibak:
        by[h["tudaselem_kulcs"]].append(h)
    sorrend = {t: i for i, t in enumerate(reg["tipusok"])}
    out = []
    for e in con.execute("SELECT * FROM tudaselem"):
        tdef = reg["tipusok"].get(e["tipus"], {})
        sor = {"kulcs": e["kulcs"], "tipus": e["tipus"], "tipus_megnevezes": tdef.get("megnevezes", e["tipus"]),
               "targy_megnevezes": e["targy_megnevezes"], "targy": e["targy"], "ertek": e["ertek_szoveg"] or "",
               "allapot": e["allapot"], "megbizhatosag": e["megbizhatosag"],
               "szint": e["szint"] or "", "forras_fajl": e["forras_fajl"] or "",
               "forras_hely": e["forras_hely"] or "", "forras_datum": e["forras_datum"] or "",
               "hibak_szama": len(by[e["kulcs"]]), "hibak": "\n".join(h["szoveg"] for h in by[e["kulcs"]])}
        sor["leiras"] = leiras(sor, by[e["kulcs"]])
        out.append(sor)
    out.sort(key=lambda s: (s["targy_megnevezes"], sorrend.get(s["tipus"], 99)))
    return out


def _irj(mappa, nev, oszlopok, sorok):
    with open(mappa / f"{nev}.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, oszlopok)
        w.writeheader()
        w.writerows({k: ("" if s[k] is None else s[k]) for k in oszlopok} for s in sorok)
    (mappa / f"{nev}.json").write_text(json.dumps(sorok, ensure_ascii=False, indent=1), encoding="utf-8")


def _e(s):
    return html.escape(str(s or ""))


def emberi_html(elemek, hibak, reg, dok=None, van_db=True):
    """A tudásbázis olvasható formában: tárgyanként a tudáselemek, alatta a hibáik; a végén a tárgy nélküli hibák."""
    # a folyamat, amelyhez egy típusból nincs tudáselem (csak 'hianyzik' hiba): üres helyként jelenik meg
    kulcsok = {s["kulcs"] for s in elemek}
    hianyzok = {}
    for h in hibak:
        if h["tudaselem_kulcs"] and h["tudaselem_kulcs"] not in kulcsok:
            x = hianyzok.setdefault(h["tudaselem_kulcs"], {
                "kulcs": h["tudaselem_kulcs"], "tipus_megnevezes": h["tipus_megnevezes"],
                "targy_megnevezes": h["targy_megnevezes"], "allapot": "hianyzik", "ertek": None,
                "megbizhatosag": None, "forras_fajl": None, "hibak_szama": 0})
            x["hibak_szama"] += 1
    # a folyamat, amelyhez egy típusnak nincs forrásdokumentuma (dokumentáltsági mátrix): nem kerestük
    for sor in (dok or {}).get("folyamatok", []):
        targy = {k: v for k, v in {"folyamat": sor["folyamat"], "folyamat_azonosito": sor["folyamat_azonosito"],
                                   "terulet": sor["terulet"]}.items() if v}
        hianyzo_dok = defaultdict(list)
        for h in sor["hianyzo"]:
            for tk in h["nem_kereshetok"]:
                hianyzo_dok[tk].append(tudas._kis(h["megnevezes"]))
        for tk, dokok in hianyzo_dok.items():
            if tk in reg["tipusok"] and f"{tk}|{sor['folyamat_kulcs']}" not in kulcsok:
                hianyzok[f"{tk}|{sor['folyamat_kulcs']}"] = {
                    "kulcs": f"{tk}|{sor['folyamat_kulcs']}", "tipus_megnevezes": reg["tipusok"][tk]["megnevezes"],
                    "targy_megnevezes": tudas.targy_megnevezes(reg["tipusok"][tk], targy),
                    "allapot": "nincs_dokumentum", "ertek": None, "megbizhatosag": None, "forras_fajl": None,
                    "hibak_szama": 0, "nincs_dok": ", ".join(dokok)}
    elemek = list(elemek) + list(hianyzok.values())
    targyak = defaultdict(list)
    for s in sorted(elemek, key=lambda s: s["targy_megnevezes"] or ""):
        targyak[s["targy_megnevezes"]].append(s)
    szab = {tk for tk, t in reg["tipusok"].items() if tudas.horgony(t) == "szabalyzat"}
    n_szab = len({s["targy_megnevezes"] for s in elemek if s["kulcs"].split("|", 1)[0] in szab})
    hibas_targy = sum(1 for ss in targyak.values() if any(s["hibak_szama"] for s in ss))
    esetek = defaultdict(int)
    for h in hibak:
        esetek[(h["tipus_megnevezes"], h["eset"], h["eset_leiras"])] += 1
    allapotok = defaultdict(lambda: defaultdict(int))
    for s in elemek:
        allapotok[s["tipus_megnevezes"]][s["allapot"]] += 1

    o = [f"""<!DOCTYPE html><html lang="hu"><head><meta charset="utf-8"><title>Tudásbázis</title><style>
body {{ font:15px/1.5 Segoe UI,system-ui,sans-serif; color:#0f172a; max-width:980px; margin:0 auto; padding:24px; }}
h1 {{ margin-bottom:0; }} h2 {{ margin:32px 0 6px; padding-top:12px; border-top:2px solid #e2e8f0; font-size:19px; }}
.meta {{ color:#64748b; font-size:13px; }} table {{ border-collapse:collapse; width:100%; margin:8px 0; }}
td, th {{ border:1px solid #e2e8f0; padding:5px 8px; text-align:left; vertical-align:top; font-size:14px; }} th {{ background:#f1f5f9; }}
.te {{ border:1px solid #e2e8f0; border-radius:6px; padding:10px 12px; margin:8px 0; page-break-inside:avoid; }}
.ertek {{ white-space:pre-line; margin:6px 0; }} .nincs {{ color:#94a3b8; font-style:italic; }}
.all {{ font-size:12px; padding:1px 8px; border-radius:10px; background:#e2e8f0; }} .megbizhato {{ background:#dcfce7; }}
.potolt {{ background:#fef9c3; }} .hianyzik {{ background:#fee2e2; }} .nincs_dokumentum {{ background:#e2e8f0; }}
.hiba {{ border-left:3px solid #dc2626; background:#fef2f2; padding:5px 8px; margin:4px 0; font-size:14px; }}
.hiba.kicsi {{ border-left-color:#ca8a04; background:#fefce8; }} .hiba.info {{ border-left-color:#94a3b8; background:#f8fafc; }}
.suly {{ font-size:11px; font-weight:700; text-transform:uppercase; padding:0 6px; border-radius:8px; background:#fee2e2; color:#991b1b; }}
.suly.kicsi {{ background:#fef9c3; color:#854d0e; }} .suly.info {{ background:#e2e8f0; color:#475569; }}
.hiba b {{ color:#dc2626; }} a {{ color:#2563eb; text-decoration:none; }} ul.toc {{ columns:2; }}
</style></head><body>
<h1>Tudásbázis</h1><div class="meta">Készült: {datetime.now():%Y.%m.%d. %H:%M} · {len(elemek) - len(hianyzok)} tudáselem, {len(targyak) - n_szab} folyamat{f", {n_szab} szabályzat" if n_szab else ""},
{len(hibak)} hiba ({hibas_targy} tárgyon). A tartalom a dokumentumokból automatikusan kinyert adat, forrással együtt.</div>
{'' if van_db else '<p><b>Nincs adatbázis</b>, ezért üres. A teljes futás (py extract.py) készíti el.</p>'}
<h2>Áttekintés</h2><table><tr><th>Tudáselem</th><th>van</th><th>elsődleges forrásból</th><th>más forrásból</th><th>a dokumentumban nincs meg</th><th>nincs forrásdokumentum</th></tr>"""]
    for t in reg["tipusok"].values():
        a = allapotok.get(t["megnevezes"], {})
        o.append(f"<tr><td>{_e(t['megnevezes'])}</td><td>{a.get('megbizhato', 0) + a.get('potolt', 0)}</td><td>{a.get('megbizhato', 0)}</td>"
                 f"<td>{a.get('potolt', 0)}</td><td>{a.get('hianyzik', 0)}</td><td>{a.get('nincs_dokumentum', 0)}</td></tr>")
    o.append("</table>")
    if esetek:
        o.append("<table><tr><th>Hiba</th><th>Tudáselem</th><th>Mit jelent</th><th>db</th></tr>")
        for (tn, eset, lei), n in sorted(esetek.items(), key=lambda x: -x[1]):
            o.append(f"<tr><td>{_e(eset)}</td><td>{_e(tn)}</td><td>{_e(lei)}</td><td>{n}</td></tr>")
        o.append("</table>")
    if dok and dok["folyamatok"]:
        oszl = dok["oszlopok"]
        hianyos = [s for s in dok["folyamatok"] if s["hianyzo"]]
        o.append(f'<h2>Dokumentáltság</h2><div class="meta">A folyamatok dokumentumai (a mappájuk szerint). Ahol a '
                 f'forrásdokumentum hiányzik (NINCS), ott a tudáselemet nem is keressük: ezek nem hibák, hanem dokumentációs hiányok. '
                 f'{len(hianyos)} folyamat hiányos a {len(dok["folyamatok"])}-ból. (Excelben: dokumentaltsag.csv)</div>')
        o.append("<table><tr><th>Folyamat</th>" + "".join(f"<th>{_e(m)}</th>" for m in oszl.values())
                 + "<th>emiatt nem kereshető</th><th>csak gyengébb forrásból</th></tr>")
        for s in dok["folyamatok"]:
            nk = tudas._tipusnevek(reg, list(dict.fromkeys(k for h in s["hianyzo"] for k in h["nem_kereshetok"])))
            gy = tudas._tipusnevek(reg, list(dict.fromkeys(k for h in s["hianyzo"] for k in h["gyengebb"])))
            cellak = "".join(f'<td>{_e(", ".join(p.rsplit("/", 1)[-1] for p in s["dokumentumok"][d]))}</td>'
                             if s["dokumentumok"][d] else ('<td class="hianyzik">NINCS</td>'
                                                           if d in dok["forras_oszlopok"] else '<td>—</td>')
                             for d in oszl)
            o.append(f"<tr><td>{_e(s['folyamat_azonosito'])} {_e(s['folyamat'])}</td>{cellak}"
                     f"<td>{_e(nk)}</td><td>{_e(gy)}</td></tr>")
        o.append("</table>")
    ids = {t: f"t{i}" for i, t in enumerate(targyak)}
    o.append('<h2>Tartalom</h2><ul class="toc">' + "".join(
        f'<li><a href="#{ids[t]}">{_e(t)}</a>{" ⚠" if any(s["hibak_szama"] for s in ss) else ""}</li>'
        for t, ss in targyak.items()) + "</ul>")

    for t, ss in targyak.items():
        o.append(f'<h2 id="{ids[t]}">{_e(t)}</h2>')
        for s in ss:
            mb = f" · {round(s['megbizhatosag'] * 100)}%" if s["megbizhatosag"] is not None else ""
            o.append(f'<div class="te"><b>{_e(s["tipus_megnevezes"])}</b> '
                     f'<span class="all {s["allapot"]}">{_e(ALLAPOT_NEV.get(s["allapot"], s["allapot"]))}{mb}</span>')
            if s["ertek"]:
                o.append(f'<div class="ertek">{_e(s["ertek"])}</div>')
            elif s.get("nincs_dok"):
                o.append(f'<div class="ertek nincs">Nincs tudáselem: nincs forrásdokumentum hozzá ({_e(s["nincs_dok"])}), '
                         'ezért nem is kerestük.</div>')
            else:
                o.append('<div class="ertek nincs">Nincs tudáselem: a forrásdokumentum megvan, de nem adja meg.</div>')
            if s["forras_fajl"]:
                o.append(f'<div class="meta">Forrás: {_e(s["forras_fajl"])} · {_e(s["forras_hely"])} · {_e(s["forras_datum"])}</div>')
            o.extend(f'<div class="hiba {h["sulyossag"]}"><span class="suly {h["sulyossag"]}">{_e(h["sulyossag"])}</span> <b>{_e(h["eset"])}</b> · {_e(h["szoveg"])}</div>'
                     for h in hibak if h["tudaselem_kulcs"] == s["kulcs"])
            o.append("</div>")
    targy_nelkul = [h for h in hibak if not h["tudaselem_kulcs"]]
    if targy_nelkul:
        o.append("<h2>Tudáselemhez nem köthető hibák</h2>")
        o.extend(f'<div class="hiba {h["sulyossag"]}"><span class="suly {h["sulyossag"]}">{_e(h["sulyossag"])}</span> <b>{_e(h["eset"])}</b> · {_e(h["tipus_megnevezes"])} · {_e(h["dokumentum"])}<br>'
                 f'{_e(h["szoveg"])}</div>' for h in targy_nelkul)
    o.append("</body></html>")
    return "\n".join(o)


def write_kimenet(db_path, ki, reg=None):
    """Az emberi és a Copilot-forrás elkészítése. Visszatérés: rövid összesítő szöveg."""
    reg = reg or tudas.load_registry()
    ki = Path(ki)
    (ki / "dataverse").mkdir(parents=True, exist_ok=True)
    from extract import olvasasra
    con = olvasasra(db_path)
    try:
        hibak = hiba_sorok(con, reg)
        elemek = tudaselem_sorok(con, reg, hibak)
        dok = tudas.dokumentaltsag(con, reg)
    finally:
        con.close()
    _irj(ki / "dataverse", "tudaselem", TUDASELEM_OSZLOPOK, elemek)
    _irj(ki / "dataverse", "tudaselem_hiba", HIBA_OSZLOPOK, hibak)
    _irj(ki / "dataverse", "dokumentaltsag", DOKUMENTALTSAG_OSZLOPOK, dokumentaltsag_sorok(dok, reg))
    tudas.matrix_csv(dok, reg, ki / "dokumentaltsag.csv")
    (ki / "tudasbazis.html").write_text(emberi_html(elemek, hibak, reg, dok, Path(db_path).is_file()), encoding="utf-8")
    hianyos = sum(1 for s in dok["folyamatok"] if s["hianyzo"])
    return f"{len(elemek)} tudáselem, {len(hibak)} hiba, {hianyos} hiányosan dokumentált folyamat"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="A tudásbázis kimenetei: emberi HTML + Dataverse tábla (CSV/JSON).")
    ap.add_argument("--db", default=str(HERE / "szabalyzat.db"))
    ap.add_argument("--ki", default=str(HERE / "kimenet"))
    a = ap.parse_args()
    print(f"{a.ki}: {write_kimenet(a.db, a.ki)}")
    import graf
    print(f"tudasgraf.html: {graf.write_graph(a.db, Path(a.ki) / 'tudasgraf.html')}")


if __name__ == "__main__":
    main()
