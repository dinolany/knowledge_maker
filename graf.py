"""Tudásgráf: a tudásbázis (szabalyzat.db) AUTOMATIKUS megjelenítése egyetlen, önálló HTML fájlban.

  py graf.py                      -> kimenet/tudasgraf.html (böngészőben megnyitható, internet nem kell)
  py graf.py --ki masik.html --db szabalyzat.db
  (a py extract.py minden frissítés után magától elkészíti)

A gráf nem tud semmit az egyes tudáselem-típusokról: a tudáselemek szerkezetéből rajzol,
ezért egy új típus magától megjelenik rajta.

  tudáselem kulcsa = típus | tárgy  -> a TÁRGY egy csomópont; az azonos tárgyú tudáselemek ide futnak be
  tudáselem értéke:
    elemek listája (pl. személyek)  -> minden elem egy csomópont; az azonos elemek (más tudáselemben,
                                       más tárgynál is) egy csomópontba vonódnak -> így kapcsolódnak össze
    bármi más                       -> a tudáselem saját érték-csomópontja (a tartalma a részletekben)
  jelölt                            -> dokumentum -> tárgy él (melyik dokumentum adott jelöltet)
  hibalista                         -> piros jelölés a tárgyon (párosítatlan jelöltnél a dokumentumon)

Két általános megállapodás az értékek formájáról (nem típushoz kötött):
  ELEM_AZONOSITO  ha egy listaelemben van ilyen mező, az azonosítja (különben az összes mezője)
  EL_MINOSITO     ha egy listaelemben van ilyen mező, az az élre kerül (pl. a szereplő szerepe)

Csak OLVAS a tudásbázisból; a gráf nem kerül vissza az adatbázisba.
"""
import argparse
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from common import norm
import tudas

HERE = Path(__file__).parent

ELEM_AZONOSITO = ("nev",)
EL_MINOSITO = ("szerep",)

DOK_SZINEK = ["#2563eb", "#0d9488", "#0891b2", "#4f46e5"]
TIPUS_SZINEK = ["#475569", "#db2777", "#65a30d", "#9333ea", "#0e7490", "#b45309"]  # tudáselem-típusonként
TARGY_SZIN, ELEM_SZIN = "#7c3aed", "#f59e0b"


def _elem_kulcs(item):
    for m in ELEM_AZONOSITO:
        if item.get(m):
            return "e:" + norm(item[m])
    return "e:" + norm(" ".join(str(v) for k, v in item.items() if v and k not in EL_MINOSITO))


def _elem_cimke(item):
    azon = [str(item[m]) for m in ELEM_AZONOSITO if item.get(m)]
    tobbi = [str(v) for k, v in item.items() if v and k not in EL_MINOSITO and k not in ELEM_AZONOSITO]
    return " ".join(tobbi) + (f" ({azon[0]})" if azon and tobbi else azon[0] if azon else "")


def _elem_lista(ertek):
    return isinstance(ertek, list) and ertek and all(isinstance(x, dict) for x in ertek)


def build_graph(con, reg=None):
    reg = reg or tudas.load_registry()
    con.row_factory = sqlite3.Row
    nodes, edges, csoportok = {}, {}, {}

    def csoport(kod, nev, szin, alak="circle", r=8, minor=False, horgony=False):
        csoportok.setdefault(kod, {"kod": kod, "nev": nev, "szin": szin, "alak": alak, "r": r, "minor": minor,
                                   "horgony": horgony})
        return kod

    def node(nid, cs, label, **info):
        n = nodes.setdefault(nid, {"id": nid, "csoport": cs, "label": label, "info": {}, "hibak": []})
        n["info"].update({k: v for k, v in info.items() if v is not None})
        return n

    def edge(s, t, cimke, szin, potolt=False):
        e = edges.setdefault((s, t), {"s": s, "t": t, "cimkek": [], "szin": szin, "potolt": potolt})
        if cimke not in e["cimkek"]:
            e["cimkek"].append(cimke)
        e["potolt"] = e["potolt"] and potolt

    tipus_szin = {k: TIPUS_SZINEK[i % len(TIPUS_SZINEK)] for i, k in enumerate(reg["tipusok"])}
    # az elsődleges források dokumentumtípusai a "horgonyok" (a gráf ezek köré rendeződik)
    horgony_tipusok = {tudas.forras_def(reg, t, t["forrasok"][0])["dokumentum_tipus"] for t in reg["tipusok"].values()
                       if t["forrasok"]}

    # dokumentumok
    dok_tipusok = sorted({r[0] for r in con.execute("SELECT DISTINCT dokumentum_tipus FROM forrasdokumentum")})
    for d in con.execute("SELECT * FROM forrasdokumentum"):
        cs = csoport("dok:" + d["dokumentum_tipus"], d["dokumentum_tipus"],
                     DOK_SZINEK[dok_tipusok.index(d["dokumentum_tipus"]) % len(DOK_SZINEK)], "rect", 15,
                     horgony=d["dokumentum_tipus"] in horgony_tipusok)
        node("d:" + d["fajl"], cs, d["azonosito"] or d["fajl"].split("_")[0].rsplit(".", 1)[0],
             fajl=d["fajl"], cim=d["cim"], datum=d["datum"], gazda=d["gazda"], verzio=d["verzio"])

    # tudáselemek: tárgy-csomópont + érték-csomópont(ok)
    for e in con.execute("SELECT * FROM tudaselem ORDER BY id"):
        tdef = reg["tipusok"].get(e["tipus"])
        if not tdef:
            continue
        targy = json.loads(e["targy"])
        tid = "t:" + e["kulcs"].split("|", 1)[1]
        tn = node(tid, csoport("targy", "folyamat", TARGY_SZIN, r=11),
                  targy.get("folyamat") or e["targy_megnevezes"], targy=targy, megnevezes=e["targy_megnevezes"])
        ertek = json.loads(e["ertek"]) if e["ertek"] else None
        tn["info"].setdefault("tudaselemek", []).append({
            "tipus": tdef["megnevezes"], "kulcs": e["kulcs"], "allapot": e["allapot"], "ertek_szoveg": e["ertek_szoveg"],
            "megbizhatosag": e["megbizhatosag"], "forras_fajl": e["forras_fajl"], "forras_hely": e["forras_hely"],
            "forras_datum": e["forras_datum"]})
        if ertek is None:
            continue
        potolt = e["allapot"] == "potolt"
        if _elem_lista(ertek):
            cs = csoport("elem", "listaelem (több tudáselem közös eleme lehet)", ELEM_SZIN, minor=True)
            for item in ertek:
                eid = _elem_kulcs(item)
                node(eid, cs, _elem_cimke(item))
                minosito = next((item[m] for m in EL_MINOSITO if item.get(m)), None)
                edge(tid, eid, tdef["megnevezes"] + (f": {minosito}" if minosito else ""), tipus_szin[e["tipus"]], potolt)
        else:
            darab = next((len(v) for v in ertek.values() if isinstance(v, list)), None) if isinstance(ertek, dict) else None
            cs = csoport("ertek:" + e["tipus"], tdef["megnevezes"] + " (érték)", tipus_szin[e["tipus"]], r=6, minor=True)
            node("v:" + e["kulcs"], cs, tdef["megnevezes"] + (f" ({darab})" if darab else ""),
                 tipus=tdef["megnevezes"], ertek_szoveg=e["ertek_szoveg"],
                 forras=f"{e['forras_fajl']} · {e['forras_hely'] or ''} · {e['forras_datum'] or '?'}")
            edge(tid, "v:" + e["kulcs"], tdef["megnevezes"], tipus_szin[e["tipus"]], potolt)

    # jelöltek: dokumentum -> tárgy
    for j in con.execute("SELECT j.tipus, j.tudaselem_kulcs, d.fajl FROM tudaselem_jelolt j "
                         "JOIN forrasdokumentum d ON d.id = j.dokumentum_id"):
        tid = ("t:" + j["tudaselem_kulcs"].split("|", 1)[1]) if j["tudaselem_kulcs"] else None
        if tid in nodes:
            edge("d:" + j["fajl"], tid, "jelölt", "#cbd5e1")

    # hibalista
    for h in con.execute("SELECT * FROM tudaselem_hiba ORDER BY id"):
        hid = ("t:" + h["tudaselem_kulcs"].split("|", 1)[1]) if h["tudaselem_kulcs"] else "d:" + h["dokumentum"]
        if hid not in nodes and h["tudaselem_kulcs"]:  # folyamat, amelyhez nincs tudáselem (csak hiba)
            targy = json.loads(h["targy"] or "{}")
            node(hid, csoport("targy", "folyamat", TARGY_SZIN, r=11), targy.get("folyamat") or h["targy_megnevezes"],
                 targy=targy, megnevezes=h["targy_megnevezes"])
        if hid in nodes:
            tdef = reg["tipusok"].get(h["tipus"], {})
            nodes[hid]["hibak"].append({"eset": h["eset"], "tipus": tdef.get("megnevezes", h["tipus"]), "szoveg": h["szoveg"]})

    return {"csoportok": list(csoportok.values()), "nodes": list(nodes.values()), "edges": list(edges.values())}


HTML = r"""<!DOCTYPE html>
<html lang="hu"><head><meta charset="utf-8"><title>Tudásgráf</title>
<style>
  :root { --bg:#f8fafc; --ink:#0f172a; --muted:#64748b; --line:#cbd5e1; --hiba:#dc2626; }
  * { box-sizing:border-box; } body { margin:0; font:14px/1.4 system-ui,Segoe UI,sans-serif; color:var(--ink); background:var(--bg); }
  #app { display:grid; grid-template-columns: 1fr 360px; height:100vh; }
  #stage { position:relative; overflow:hidden; } svg { width:100%; height:100%; cursor:grab; display:block; }
  #bar { position:absolute; top:10px; left:10px; right:10px; display:flex; gap:12px; flex-wrap:wrap; align-items:center;
         background:#fffd; border:1px solid var(--line); border-radius:8px; padding:8px 10px; }
  #filters { display:flex; gap:12px; flex-wrap:wrap; }
  #bar label { display:flex; align-items:center; gap:5px; white-space:nowrap; cursor:pointer; }
  .dot { width:11px; height:11px; border-radius:50%; display:inline-block; }
  #q { padding:4px 8px; border:1px solid var(--line); border-radius:6px; min-width:180px; }
  #panel { border-left:1px solid var(--line); background:#fff; overflow:auto; padding:16px; }
  #panel h2 { margin:0 0 4px; font-size:17px; } #panel h3 { margin:16px 0 6px; font-size:13px; text-transform:uppercase; color:var(--muted); letter-spacing:.04em; }
  .meta { color:var(--muted); font-size:12px; } .hiba { border-left:3px solid var(--hiba); background:#fef2f2; padding:6px 8px; margin:6px 0; border-radius:4px; font-size:13px; }
  .hiba b { color:var(--hiba); } .te { border:1px solid var(--line); border-radius:6px; padding:8px; margin:6px 0; }
  .allapot { font-size:11px; padding:1px 6px; border-radius:10px; background:#e2e8f0; } .allapot.megbizhato { background:#dcfce7; } .allapot.potolt { background:#fef9c3; } .allapot.hianyzik { background:#fee2e2; }
  .stat { display:flex; gap:14px; flex-wrap:wrap; margin:8px 0; } .stat div b { font-size:20px; display:block; }
  text { pointer-events:none; font-size:11px; fill:#1e293b; paint-order:stroke; stroke:#f8fafc; stroke-width:3px; }
  .faded { opacity:.12; } .minor text { display:none; } .zoomed .minor text, .minor.show text { display:block; } line.potolt { stroke-dasharray:5 4; }
</style></head><body>
<div id="app"><div id="stage">
  <div id="bar"><b>Tudásgráf</b><span id="filters"></span><input id="q" placeholder="Keresés…"></div>
  <svg id="svg"><g id="vp"><g id="edges"></g><g id="nodes"></g></g></svg>
</div><div id="panel"></div></div>
<script>
// ha bármi elromlik, ne maradjon üres a lap: a hiba kiíródik
window.onerror = (msg, src, line) => { const p = document.getElementById("panel");
  if (p) p.innerHTML = `<h2>Hiba a rajzolásban</h2><p>${String(msg)}</p><div class=meta>sor: ${line}</div>`; };
const DATA = __DATA__;
const CS = Object.fromEntries(DATA.csoportok.map(c => [c.kod, c]));
const NS = "http://www.w3.org/2000/svg", svg = document.getElementById("svg"), vp = document.getElementById("vp");
const byId = Object.fromEntries(DATA.nodes.map(n => [n.id, n]));
const W = () => svg.clientWidth, H = () => svg.clientHeight;
const nb = {}; DATA.nodes.forEach(n => nb[n.id] = new Set([n.id]));
DATA.edges = DATA.edges.filter(e => byId[e.s] && byId[e.t]);  // hiányzó végpontú él nem állíthatja le a rajzot
DATA.edges.forEach(e => { nb[e.s].add(e.t); nb[e.t].add(e.s); });
// kezdő elrendezés: a horgony-dokumentumok (amelyek a tárgyakat létrehozzák) körben, a többi a szomszédja mellett
(function initLayout() {
  const anchors = DATA.nodes.filter(n => CS[n.csoport].horgony), R = 120 + 60 * anchors.length, placed = new Set();
  const put = (n, x, y) => { n.x = x; n.y = y; n.vx = n.vy = 0; placed.add(n.id); };
  anchors.forEach((n, i) => { const a = 2 * Math.PI * i / anchors.length; put(n, W()/2 + R * Math.cos(a), H()/2 + R * Math.sin(a)); });
  let frontier = anchors.slice(), guard = 0;
  while (placed.size < DATA.nodes.length && guard++ < 50) {
    const next = [];
    frontier.forEach(p => { const kids = [...nb[p.id]].map(id => byId[id]).filter(k => !placed.has(k.id));
      kids.forEach((k, i) => { const a = 2 * Math.PI * i / Math.max(kids.length, 1) + guard; put(k, p.x + 70 * Math.cos(a), p.y + 70 * Math.sin(a)); next.push(k); }); });
    if (!next.length) break;
    frontier = next;
  }
  // ami nem kapcsolódik a horgonyokhoz (pl. jelölt nélküli szabályzatok): rácsban a kör mellett; így MINDEN
  // csomópontnak van kezdő helye (különben a hiányzó hely NaN-ként az egész rajzot elrontja)
  const rest = DATA.nodes.filter(n => !placed.has(n.id)), cols = Math.max(1, Math.ceil(Math.sqrt(rest.length)));
  rest.forEach((n, i) => put(n, W()/2 + R * 1.3 + 50 * (i % cols), H()/2 - R + 50 * Math.floor(i / cols)));
})();

// ---- rajz ----
const el = (tag, attrs, parent) => { const x = document.createElementNS(NS, tag); for (const k in attrs) x.setAttribute(k, attrs[k]); parent && parent.appendChild(x); return x; };
DATA.edges.forEach(e => { const jelolt = e.cimkek.length === 1 && e.cimkek[0] === "jelölt";
  e.jelolt = jelolt; e.line = el("line", {stroke: e.szin, "stroke-width": jelolt ? 1 : 1.8, class: e.potolt ? "potolt" : ""}, document.getElementById("edges"));
  e.line.appendChild(el("title", {})).textContent = e.cimkek.join("\n") + (e.potolt ? "\n(pótolt, nem az elsődleges forrásból)" : ""); });
DATA.nodes.forEach(n => {
  const c = CS[n.csoport], g = el("g", {style: "cursor:pointer"}, document.getElementById("nodes"));
  if (c.minor) g.classList.add("minor");
  const stroke = n.hibak.length ? "var(--hiba)" : "#fff", sw = n.hibak.length ? 3 : 1.5;
  c.alak === "rect" ? el("rect", {width: c.r*2, height: c.r*1.5, x: -c.r, y: -c.r*0.75, rx: 3, fill: c.szin, stroke, "stroke-width": sw}, g)
                    : el("circle", {r: c.r, fill: c.szin, stroke, "stroke-width": sw}, g);
  if (n.hibak.length) { el("circle", {r: 7, cx: c.r, cy: -c.r, fill: "var(--hiba)"}, g);
    el("text", {x: c.r, y: -c.r + 3.5, "text-anchor": "middle", style: "fill:#fff;stroke:none;font-size:9px;font-weight:700"}, g).textContent = n.hibak.length; }
  el("text", {x: 0, y: c.r + 13, "text-anchor": "middle"}, g).textContent = n.label;
  n.g = g; g.addEventListener("pointerdown", ev => startDrag(ev, n)); g.addEventListener("click", ev => { ev.stopPropagation(); select(n); });
});

// ---- erőtér ----
let alpha = 1, view = {x: 0, y: 0, k: 1}, drag = null, pan = null;
function tick() {
  const ns = DATA.nodes.filter(n => !n.hidden);
  for (let i = 0; i < ns.length; i++) for (let j = i + 1; j < ns.length; j++) {
    const a = ns[i], b = ns[j]; let dx = b.x - a.x, dy = b.y - a.y, d2 = dx*dx + dy*dy || 1; const f = 2600 / d2 * alpha;
    const d = Math.sqrt(d2); dx /= d; dy /= d; a.vx -= dx*f; a.vy -= dy*f; b.vx += dx*f; b.vy += dy*f; }
  DATA.edges.forEach(e => { const a = byId[e.s], b = byId[e.t]; if (a.hidden || b.hidden) return;
    const L = e.jelolt ? 80 : CS[b.csoport].minor && CS[b.csoport].r < 8 ? 45 : 80; let dx = b.x - a.x, dy = b.y - a.y; const d = Math.sqrt(dx*dx + dy*dy) || 1;
    const f = (d - L) * (e.jelolt ? 0.09 : 0.03) * alpha; dx /= d; dy /= d; a.vx += dx*f; a.vy += dy*f; b.vx -= dx*f; b.vy -= dy*f; });
  ns.forEach(n => { const g = nb[n.id].size > 1 ? 0.006 : 0.06;  // a kapcsolat nélküli csomópont ne sodródjon el
    n.vx += (W()/2 - n.x) * g * alpha; n.vy += (H()/2 - n.y) * g * alpha;
    if (n !== drag) { n.x += n.vx; n.y += n.vy; } n.vx *= 0.6; n.vy *= 0.6; });
  alpha = Math.max(alpha * 0.985, 0.02);
}
function render() {
  DATA.edges.forEach(e => { const a = byId[e.s], b = byId[e.t]; e.line.style.display = (a.hidden || b.hidden) ? "none" : "";
    e.line.setAttribute("x1", a.x); e.line.setAttribute("y1", a.y); e.line.setAttribute("x2", b.x); e.line.setAttribute("y2", b.y); });
  DATA.nodes.forEach(n => { n.g.style.display = n.hidden ? "none" : ""; n.g.setAttribute("transform", `translate(${n.x},${n.y})`); });
}
const applyView = () => { vp.setAttribute("transform", `translate(${view.x},${view.y}) scale(${view.k})`); svg.classList.toggle("zoomed", view.k >= 1.5); };
function fit() {
  const ns = DATA.nodes.filter(n => !n.hidden); if (!ns.length) return;
  const xs = ns.map(n => n.x), ys = ns.map(n => n.y), pad = 60, top = 70;
  const x0 = Math.min(...xs) - pad, x1 = Math.max(...xs) + pad, y0 = Math.min(...ys) - pad, y1 = Math.max(...ys) + pad;
  const k = Math.min(W() / (x1 - x0), (H() - top) / (y1 - y0), 2);
  view = {k, x: (W() - (x1 - x0) * k) / 2 - x0 * k, y: top + (H() - top - (y1 - y0) * k) / 2 - y0 * k}; applyView();
}
// az elrendezés előre kiszámolva; nagy gráfnál kevesebb lépés (a lépés a csomópontok számával négyzetesen nő),
// a többit az animáció végzi
const ELORE = Math.max(60, Math.min(600, Math.floor(2e7 / Math.max(1, DATA.nodes.length) ** 2)));
for (let i = 0; i < ELORE; i++) tick();
render(); fit();
(function loop() { if (alpha > 0.021 || drag) { tick(); render(); } requestAnimationFrame(loop); })();

// ---- nagyítás, mozgatás, húzás ----
svg.addEventListener("wheel", ev => { ev.preventDefault(); const k = Math.min(4, Math.max(0.2, view.k * (ev.deltaY < 0 ? 1.12 : 1/1.12)));
  const r = svg.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
  view.x = mx - (mx - view.x) * k / view.k; view.y = my - (my - view.y) * k / view.k; view.k = k; applyView(); }, {passive: false});
const toWorld = ev => { const r = svg.getBoundingClientRect(); return [(ev.clientX - r.left - view.x) / view.k, (ev.clientY - r.top - view.y) / view.k]; };
function startDrag(ev, n) { ev.stopPropagation(); drag = n; alpha = Math.max(alpha, 0.3); svg.setPointerCapture(ev.pointerId); }
svg.addEventListener("pointerdown", ev => { pan = [ev.clientX - view.x, ev.clientY - view.y]; svg.style.cursor = "grabbing"; });
svg.addEventListener("pointermove", ev => { if (drag) { [drag.x, drag.y] = toWorld(ev); render(); } else if (pan) { view.x = ev.clientX - pan[0]; view.y = ev.clientY - pan[1]; applyView(); } });
svg.addEventListener("pointerup", () => { drag = null; pan = null; svg.style.cursor = "grab"; });
svg.addEventListener("click", () => select(null));

// ---- szűrők, keresés (a csoportok az adatból jönnek) ----
const hidden = new Set(), filt = document.getElementById("filters");
let csakHibas = false;
const applyFilter = () => { const keep = new Set(); DATA.nodes.filter(n => n.hibak.length).forEach(n => nb[n.id].forEach(x => keep.add(x)));
  DATA.nodes.forEach(n => n.hidden = hidden.has(n.csoport) || (csakHibas && !keep.has(n.id))); alpha = 0.5; render(); };
DATA.csoportok.forEach(c => { const n = DATA.nodes.filter(x => x.csoport === c.kod).length;
  const l = document.createElement("label"); l.innerHTML = `<input type=checkbox checked> <span class=dot style="background:${c.szin}"></span>${esc(c.nev)} (${n})`;
  l.querySelector("input").onchange = ev => { ev.target.checked ? hidden.delete(c.kod) : hidden.add(c.kod); applyFilter(); };
  filt.appendChild(l); });
const hl = document.createElement("label"); hl.innerHTML = `<input type=checkbox> csak a hibás tárgyak`;
hl.querySelector("input").onchange = ev => { csakHibas = ev.target.checked; applyFilter(); };
filt.appendChild(hl);
const fold = s => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
document.getElementById("q").oninput = ev => { const q = fold(ev.target.value);
  DATA.nodes.forEach(n => n.g.classList.toggle("faded", !!q && !fold(n.label + " " + JSON.stringify(n.info)).includes(q))); };

// ---- részletek ----
function esc(s) { return String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }
const hibaHtml = hs => hs.map(h => `<div class=hiba><b>${esc(h.eset)}</b> · ${esc(h.tipus)}<br>${esc(h.szoveg)}</div>`).join("");
const kapcsolatok = n => DATA.edges.filter(e => e.s === n.id || e.t === n.id).map(e => {
  const m = byId[e.s === n.id ? e.t : e.s]; return `<li><b>${esc(m.label)}</b> <span class=meta>${esc(CS[m.csoport].nev)}</span><br>${e.cimkek.map(esc).join("; ")}${e.potolt ? " <span class=meta>(pótolt)</span>" : ""}</li>`; }).join("");
function select(n) {
  DATA.nodes.forEach(x => { x.g.classList.toggle("faded", !!n && !nb[n.id].has(x.id)); x.g.classList.toggle("show", !!n && nb[n.id].has(x.id)); });
  DATA.edges.forEach(e => e.line.classList.toggle("faded", !!n && e.s !== n.id && e.t !== n.id));
  const p = document.getElementById("panel");
  if (!n) { p.innerHTML = overview(); return; }
  const i = n.info; let h = `<div class=meta>${esc(CS[n.csoport].nev)}</div><h2>${esc(n.label)}</h2>`;
  if (i.targy) h += `<div class=meta>${Object.entries(i.targy).map(([k, v]) => esc(k) + ": " + esc(v)).join(" · ")}</div>`;
  if (i.fajl) h += `<div class=meta>${esc(i.fajl)}</div><p>${esc(i.cim)}</p><div class=meta>dátum: ${esc(i.datum)}${i.gazda ? " · gazda: " + esc(i.gazda) : ""}</div>`;
  if (i.tudaselemek) { h += `<h3>Tudáselemek</h3>`;
    i.tudaselemek.forEach(te => { h += `<div class=te><b>${esc(te.tipus)}</b> <span class="allapot ${te.allapot}">${esc(te.allapot)}${te.megbizhatosag != null ? " · " + Math.round(te.megbizhatosag*100) + "%" : ""}</span>`;
      h += te.ertek_szoveg ? `<div style="white-space:pre-line;margin-top:4px">${esc(te.ertek_szoveg)}</div>` : `<div class=meta>nincs érték (NaN)</div>`;
      if (te.forras_fajl) h += `<div class=meta>${esc(te.forras_fajl)} · ${esc(te.forras_hely)} · ${esc(te.forras_datum)}</div>`; h += `</div>`; }); }
  if (i.ertek_szoveg && !i.tudaselemek) h += `<div style="white-space:pre-line;margin-top:8px">${esc(i.ertek_szoveg)}</div><div class=meta>${esc(i.forras)}</div>`;
  if (n.hibak.length) h += `<h3>Hibalista (${n.hibak.length})</h3>` + hibaHtml(n.hibak);
  h += `<h3>Kapcsolatok</h3><ul>${kapcsolatok(n)}</ul>`;
  p.innerHTML = h;
}
function overview() {
  const hs = DATA.nodes.flatMap(n => n.hibak), by = {}; hs.forEach(h => by[h.eset] = (by[h.eset] || 0) + 1);
  return `<h2>Tudásgráf</h2><div class=meta>automatikusan a tudásbázisból: tárgy = a tudáselem kulcsa, a többi az értékéből · kattints egy csomópontra</div>
    <div class=stat>${DATA.csoportok.map(c => `<div><b style="color:${c.szin}">${DATA.nodes.filter(n => n.csoport === c.kod).length}</b>${esc(c.nev)}</div>`).join("")}
    <div><b style="color:var(--hiba)">${hs.length}</b>hiba</div></div>
    <h3>Hibák esetenként</h3><ul>${Object.entries(by).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<li>${esc(k)}: ${v}</li>`).join("")}</ul>
    <h3>Jelmagyarázat</h3><div class=meta>él színe = a tudáselem típusa · vékony szürke él = jelölt (a dokumentum adatot ad a tárgyhoz) ·
    szaggatott = pótolt · piros keret + szám = hibák · görgő = nagyítás, húzás = mozgatás</div>`;
}
select(null);
</script></body></html>
"""


def write_graph(db_path, out_path):
    """A gráf elkészítése a tudásbázisból a megadott HTML fájlba. Visszatérés: rövid összesítő szöveg."""
    con = sqlite3.connect(db_path)
    try:
        g = build_graph(con)
    finally:
        con.close()
    data = json.dumps(g, ensure_ascii=False).replace("</", "<\\/")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(HTML.replace("__DATA__", data), encoding="utf-8")
    db = defaultdict(int)
    for n in g["nodes"]:
        db[n["csoport"]] += 1
    nev = {c["kod"]: c["nev"].split(" (")[0] for c in g["csoportok"]}
    return f"{len(g['nodes'])} csomópont ({', '.join(f'{nev[k]}: {v}' for k, v in db.items())}), {len(g['edges'])} él"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tudásgráf HTML a tudásbázisból (automatikus, típusfüggetlen).")
    ap.add_argument("--db", default=str(HERE / "szabalyzat.db"))
    ap.add_argument("--ki", default=str(HERE / "kimenet" / "tudasgraf.html"))
    a = ap.parse_args()
    print(f"{a.ki}: {write_graph(a.db, a.ki)}")


if __name__ == "__main__":
    main()
