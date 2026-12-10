"""A tudásbázis kimenetei: amit a tudásbázisból másnak odaadunk. Csak OLVAS a DB-ből.

  kimenet/
    tudasbazis.html          EMBERNEK: tárgyanként a tudáselemek (érték, forrás, állapot) és a hibáik, nyomtatható
    tudasgraf.html           EMBERNEK: a tudásgráf (graf.py)
    dataverse/
      tudaselem.csv / .json        COPILOTNAK: Dataverse tábla, tudáselemenként egy sor (kulcs = alternatív kulcs)
      tudaselem_hiba.csv / .json   a hibalista, ugyanígy (Power Automate ebből dolgozik)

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

ALLAPOT_NEV = {"megbizhato": "megbízható", "potolt": "nem az elsődleges forrásból", "hianyzik": "nincs"}

TUDASELEM_OSZLOPOK = ["kulcs", "tipus", "tipus_megnevezes", "targy_megnevezes", "targy", "ertek", "allapot",
                      "megbizhatosag", "forras_fajl", "forras_hely", "forras_datum", "hibak_szama", "hibak", "leiras"]
HIBA_OSZLOPOK = ["kulcs", "tudaselem_kulcs", "tipus", "tipus_megnevezes", "eset", "eset_leiras", "targy_megnevezes",
                 "dokumentum", "szoveg", "eszlelve"]


def _eset_leiras(reg, tipus, eset):
    t = reg["tipusok"].get(tipus, {})
    return (t.get("hibak", {}).get(eset) or t.get("ellenorzesek", {}).get(eset) or {}).get("leiras", "")


def hiba_sorok(con, reg):
    con.row_factory = sqlite3.Row
    out = []
    for h in con.execute("SELECT * FROM tudaselem_hiba ORDER BY targy_megnevezes, tipus, eset, id"):
        out.append({"kulcs": h["kulcs"], "tudaselem_kulcs": h["tudaselem_kulcs"] or "", "tipus": h["tipus"],
                    "tipus_megnevezes": reg["tipusok"].get(h["tipus"], {}).get("megnevezes", h["tipus"]),
                    "eset": h["eset"], "eset_leiras": _eset_leiras(reg, h["tipus"], h["eset"]),
                    "targy_megnevezes": h["targy_megnevezes"] or "", "dokumentum": h["dokumentum"] or "",
                    "szoveg": h["szoveg"], "eszlelve": h["eszlelve"]})
    return out


def leiras(sor, hibak):
    """Önmagában érthető szöveg egy tudáselemről: ezt keresi és ebből idéz a Copilot."""
    t = [f"{sor['tipus_megnevezes']} – {sor['targy_megnevezes']}"]
    t.append(sor["ertek"] if sor["ertek"] else "Nincs adat: a feldolgozott dokumentumok egyike sem adja meg.")
    if sor["forras_fajl"]:
        datum = (sor["forras_datum"] or "?").rstrip(".")
        t.append(f"Forrás: {sor['forras_fajl']}, {sor['forras_hely'] or '?'}, dátum: {datum}.")
    t.append(f"Állapot: {ALLAPOT_NEV.get(sor['allapot'], sor['allapot'])}"
             + (f", megbízhatóság: {round(sor['megbizhatosag'] * 100)}%." if sor["megbizhatosag"] is not None else "."))
    if hibak:
        t.append("Ismert problémák:\n" + "\n".join(f"- {h['szoveg']}" for h in hibak))
    return "\n".join(t)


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
               "allapot": e["allapot"], "megbizhatosag": e["megbizhatosag"], "forras_fajl": e["forras_fajl"] or "",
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


def emberi_html(elemek, hibak, reg):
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
    elemek = list(elemek) + list(hianyzok.values())
    targyak = defaultdict(list)
    for s in sorted(elemek, key=lambda s: s["targy_megnevezes"] or ""):
        targyak[s["targy_megnevezes"]].append(s)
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
.potolt {{ background:#fef9c3; }} .hianyzik {{ background:#fee2e2; }}
.hiba {{ border-left:3px solid #dc2626; background:#fef2f2; padding:5px 8px; margin:4px 0; font-size:14px; }}
.hiba b {{ color:#dc2626; }} a {{ color:#2563eb; text-decoration:none; }} ul.toc {{ columns:2; }}
</style></head><body>
<h1>Tudásbázis</h1><div class="meta">Készült: {datetime.now():%Y.%m.%d. %H:%M} · {len(elemek) - len(hianyzok)} tudáselem, {len(targyak)} folyamat,
{len(hibak)} hiba ({hibas_targy} tárgyon). A tartalom a dokumentumokból automatikusan kinyert adat, forrással együtt.</div>
<h2>Áttekintés</h2><table><tr><th>Tudáselem</th><th>van</th><th>elsődleges forrásból</th><th>más forrásból</th><th>nincs</th></tr>"""]
    for t in reg["tipusok"].values():
        a = allapotok.get(t["megnevezes"], {})
        o.append(f"<tr><td>{_e(t['megnevezes'])}</td><td>{sum(a.values()) - a.get('hianyzik', 0)}</td><td>{a.get('megbizhato', 0)}</td>"
                 f"<td>{a.get('potolt', 0)}</td><td>{a.get('hianyzik', 0)}</td></tr>")
    o.append("</table>")
    if esetek:
        o.append("<table><tr><th>Hiba</th><th>Tudáselem</th><th>Mit jelent</th><th>db</th></tr>")
        for (tn, eset, lei), n in sorted(esetek.items(), key=lambda x: -x[1]):
            o.append(f"<tr><td>{_e(eset)}</td><td>{_e(tn)}</td><td>{_e(lei)}</td><td>{n}</td></tr>")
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
            o.append(f'<div class="ertek">{_e(s["ertek"])}</div>' if s["ertek"]
                     else '<div class="ertek nincs">Nincs tudáselem: a feldolgozott dokumentumok egyike sem adja meg.</div>')
            if s["forras_fajl"]:
                o.append(f'<div class="meta">Forrás: {_e(s["forras_fajl"])} · {_e(s["forras_hely"])} · {_e(s["forras_datum"])}</div>')
            o.extend(f'<div class="hiba"><b>{_e(h["eset"])}</b> · {_e(h["szoveg"])}</div>'
                     for h in hibak if h["tudaselem_kulcs"] == s["kulcs"])
            o.append("</div>")
    targy_nelkul = [h for h in hibak if not h["tudaselem_kulcs"]]
    if targy_nelkul:
        o.append("<h2>Tudáselemhez nem köthető hibák</h2>")
        o.extend(f'<div class="hiba"><b>{_e(h["eset"])}</b> · {_e(h["tipus_megnevezes"])} · {_e(h["dokumentum"])}<br>'
                 f'{_e(h["szoveg"])}</div>' for h in targy_nelkul)
    o.append("</body></html>")
    return "\n".join(o)


def write_kimenet(db_path, ki, reg=None):
    """Az emberi és a Copilot-forrás elkészítése. Visszatérés: rövid összesítő szöveg."""
    reg = reg or tudas.load_registry()
    ki = Path(ki)
    (ki / "dataverse").mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    try:
        hibak = hiba_sorok(con, reg)
        elemek = tudaselem_sorok(con, reg, hibak)
    finally:
        con.close()
    _irj(ki / "dataverse", "tudaselem", TUDASELEM_OSZLOPOK, elemek)
    _irj(ki / "dataverse", "tudaselem_hiba", HIBA_OSZLOPOK, hibak)
    (ki / "tudasbazis.html").write_text(emberi_html(elemek, hibak, reg), encoding="utf-8")
    return f"{len(elemek)} tudáselem, {len(hibak)} hiba"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="A tudásbázis kimenetei: emberi HTML + Dataverse tábla (CSV/JSON).")
    ap.add_argument("--db", default=str(HERE / "szabalyzat.db"))
    ap.add_argument("--ki", default=str(HERE / "kimenet"))
    a = ap.parse_args()
    print(f"{a.ki}: {write_kimenet(a.db, a.ki)}")


if __name__ == "__main__":
    main()
