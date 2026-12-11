"""PDF-be rajzolt (vektoros) folyamatábra: alakzatok, sávok és nyilak a rajzelemekből.

A Visio / BIC ábrából exportált PDF-ben a rajz megmarad vektorként: a doboz téglalap vagy görbe, a döntés rombusz,
a nyíl vonal (vagy megtört vonal) és a végén egy kis kitöltött háromszög. Ebből visszarakjuk ugyanazt, amit a Visio
olvasó ad (eszkoztar/olvaso_vsdx.py), így a kinyerőnek mindegy, honnan jön az ábra:
  alakzat    a doboz szövege (a benne lévő betűk, elforgatva is), alakzat_tipus: 'Process' | 'Decision' |
             'Start/End' (lekerekített / ovális), sav: a sáv felirata, amelyben áll
  kapcsolat  két alakzat között: a nyíl iránya a nyílhegyből (ha nincs: fentről lefelé, balról jobbra), felirata a
             vonal mellett álló szöveg (pl. „igen”)
  sáv        nagy téglalap, amelyben legalább két alakzat áll; a felirata a bal vagy a felső szélén (gyakran 90°-ban)
Az elemek a 'abra' területre kerülnek: a szöveges kinyerőket (fejezetek, bekezdések) nem zavarják; a doboz szövege
a bekezdések között is megmarad.

Csak akkor ábra, ha legalább ABRA_MIN_ALAKZAT alakzat és legalább egy nyíl összeköti őket (egy keretes szövegdoboz
nem ábra). Ez a rajzból KÖVETKEZTETÉS (nem a fájlban tárolt szerkezet, mint a Visiónál), ezért a kinyerő kisebb
megbízhatósággal veszi.
Korlát: szkennelt (képként beillesztett) ábrából nem jön szerkezet; a vonalak kereszteződésénél, a két végén is
nyílhegyes vonalnál és a nem a dobozba futó nyílnál bizonytalan.
"""
import math

from eszkoztar.elem import Elem

ABRA_MIN_ALAKZAT = 2
MAX_RAJZELEM = 5000       # ennél több rajzelemű oldal nem folyamatábra (pl. műszaki rajz), kihagyjuk
MIN_W, MIN_H = 20, 10     # ennél kisebb zárt alakzat nem doboz (pl. nyílhegy)
NYILHEGY_MAX = 14         # ekkora (pt) zárt, kitöltött alakzat nyílhegy
VEG_TUR = 2.5             # ennyin belül két vonalvég összeér
DOBOZ_TUR = 5             # a nyíl vége ennyire lehet a doboztól
CIMKE_TAV = 14            # a nyíl felirata legfeljebb ilyen messze a vonaltól
CIMKE_MAX_HOSSZ = 40      # ennél hosszabb szöveg nem nyílfelirat (hanem pl. a mellette álló bekezdés)
SAV_FEJ = 40              # a sáv felirata a bal / felső szélétől ennyin belül


def _bbox(o):
    return (o["x0"], o["top"], o["x1"], o["bottom"])


def _kozep(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def _benne(p, b, tur=0):
    return b[0] - tur <= p[0] <= b[2] + tur and b[1] - tur <= p[1] <= b[3] + tur


def _pts(o):
    if o.get("pts"):
        return [tuple(p) for p in o["pts"]]
    x0, t, x1, b = _bbox(o)
    return [(x0, t), (x1, t), (x1, b), (x0, b), (x0, t)]


def _zart(o):
    p = _pts(o)
    return o.get("object_type") == "rect" or (len(p) >= 3 and math.dist(p[0], p[-1]) <= VEG_TUR) or bool(o.get("fill"))


def _fajta(o):
    """A doboz fajtája az alakjából: téglalap -> Process; rombusz (4 csúcs az oldalfelezőkön) -> Decision;
    görbe (lekerekített, ovális) -> Start/End."""
    if o.get("object_type") == "rect":
        return "Process"
    p, b = _pts(o), _bbox(o)
    cx, cy = _kozep(b)
    w, h = b[2] - b[0], b[3] - b[1]
    csucsok = {(round(x), round(y)) for x, y in p}
    felezok = [(cx, b[1]), (b[2], cy), (cx, b[3]), (b[0], cy)]
    if len(csucsok) <= 5 and all(any(math.dist(f, c) <= max(2, 0.08 * max(w, h)) for c in csucsok) for f in felezok):
        return "Decision"
    if len(csucsok) <= 5:
        return "Process"
    return "Start/End"


def _szakasz_tav(p, a, b):
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def abra(page, n):
    """Az oldal folyamatábrája Elem-listaként (alakzatok, kapcsolatok, 'Sáv: …' bekezdések), vagy [] ha nincs."""
    from eszkoztar.olvaso_pdf import forgatott_sorok, _benne as betu_benne
    objs = list(page.rects) + list(page.curves) + list(page.lines)
    if len(objs) < 3 or len(objs) > MAX_RAJZELEM:
        return []
    chars = [c for c in page.chars if (c.get("text") or "").strip()]
    zart = [o for o in objs if _zart(o)]
    hegyek = [o for o in zart if max(o["x1"] - o["x0"], o["bottom"] - o["top"]) <= NYILHEGY_MAX]
    jeloltek = [o for o in zart if o["x1"] - o["x0"] >= MIN_W and o["bottom"] - o["top"] >= MIN_H]
    jeloltek = [o for o in jeloltek if (o["x1"] - o["x0"]) < page.width * 0.95]  # az oldalkeret nem doboz

    def szoveg(b):
        return " ".join(s for s, _ in forgatott_sorok([c for c in chars if betu_benne(c, b)]))

    # 1. szöveges zárt alakzatok (a legkisebbtől): amelyik kisebbet tartalmaz, az keret (sáv / medence), nem doboz
    dobozok, keretek_ = [], []
    for o in sorted(jeloltek, key=lambda o: (o["x1"] - o["x0"]) * (o["bottom"] - o["top"])):
        b = _bbox(o)
        if any(_benne(_kozep(d["b"]), b) for d in dobozok):
            keretek_.append(b)
            continue
        sz = szoveg(b)
        if sz:
            dobozok.append({"b": b, "szoveg": sz, "fajta": _fajta(o)})
    # 2. sáv: keret, amelyben doboz áll; a fejléce a bal / felső szélén álló doboz (gyakran 90°-os felirattal),
    #    vagy ha nincs külön fejlécdoboz, a szélénél álló, dobozon kívüli szöveg
    savok, fejlecek = [], set()
    for b in keretek_:
        fej = [i for i, d in enumerate(dobozok) if _benne(_kozep(d["b"]), b)
               and (abs(d["b"][0] - b[0]) <= VEG_TUR or abs(d["b"][1] - b[1]) <= VEG_TUR)
               and ((d["b"][3] - d["b"][1]) >= 3 * (d["b"][2] - d["b"][0]) or (d["b"][2] - d["b"][0]) >= 3 * (d["b"][3] - d["b"][1]))]
        if fej:
            felirat = dobozok[fej[0]]["szoveg"]
            fejlecek.add(fej[0])
        else:
            szelso = [c for c in chars if betu_benne(c, b) and not any(betu_benne(c, d["b"]) for d in dobozok)
                      and ((c["x0"] - b[0]) <= SAV_FEJ or (c["top"] - b[1]) <= SAV_FEJ * 0.5)]
            felirat = " ".join(s for s, _ in forgatott_sorok(szelso))
        if felirat:
            savok.append({"b": b, "felirat": felirat, "terulet": (b[2] - b[0]) * (b[3] - b[1])})
    fej_dobozok = [dobozok[i]["b"] for i in fejlecek]
    dobozok = [d for i, d in enumerate(dobozok) if i not in fejlecek]
    savok = [s for s in savok if any(_benne(_kozep(d["b"]), s["b"]) for d in dobozok)]
    # a sáv a legkisebb, amely a dobozt tartalmazza (a medence / oldalkeret nem)
    for d in dobozok:
        sav = min((s for s in savok if _benne(_kozep(d["b"]), s["b"])), key=lambda s: s["terulet"], default=None)
        d["sav"] = sav["felirat"] if sav else None

    # nyilak: a nyitott vonalak (és a megtört vonal darabjai) összefűzve; a két szabad vég egy-egy dobozhoz ér
    keretek = [d["b"] for d in dobozok] + keretek_ + fej_dobozok
    vonalak = [o for o in objs if not _zart(o) and not any(_bbox(o) == k for k in keretek)]
    szakaszok = [_pts(o) for o in vonalak]
    szulo = list(range(len(szakaszok)))

    def gy(i):
        while szulo[i] != i:
            szulo[i] = szulo[szulo[i]]
            i = szulo[i]
        return i
    racs = {}  # a vonalvégek rácsba sorolva: csak a szomszédos rácscellák végeit kell összevetni (gyors sok vonalnál)
    for i, s in enumerate(szakaszok):
        for p in (s[0], s[-1]):
            racs.setdefault((int(p[0] // VEG_TUR), int(p[1] // VEG_TUR)), []).append((i, p))
    for (gx, gy_), tagok in racs.items():
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i, p in tagok:
                    for j, q in racs.get((gx + dx, gy_ + dy), []):
                        if i < j and math.dist(p, q) <= VEG_TUR:
                            szulo[gy(i)] = gy(j)
    lancok = {}
    for i in range(len(szakaszok)):
        lancok.setdefault(gy(i), []).append(szakaszok[i])

    def doboz_a(p):
        jo = [(i, d) for i, d in enumerate(dobozok) if _benne(p, d["b"], DOBOZ_TUR)]
        return min(jo, key=lambda x: math.dist(p, _kozep(x[1]["b"])))[0] if jo else None

    def hegy_a(p):
        return any(math.dist(p, _kozep(_bbox(h))) <= NYILHEGY_MAX * 0.8 for h in hegyek)

    # a nyilak lehetséges feliratai: a dobozon és a sáv fejlécén kívüli szövegsorok (egészben, nem betűnként)
    szabad_betuk = [c for c in chars if not any(betu_benne(c, d["b"]) for d in dobozok)
                    and not any(betu_benne(c, f) for f in fej_dobozok)
                    and not any(betu_benne(c, s["b"]) and ((c["x0"] - s["b"][0]) <= SAV_FEJ) for s in savok)]
    feliratok = [(sz, b) for sz, b in forgatott_sorok(szabad_betuk) if len(sz) <= CIMKE_MAX_HOSSZ]
    elek, felhasznalt = [], set()
    for darabok in lancok.values():
        vegek = [p for s in darabok for p in (s[0], s[-1])]
        szabad = [p for p in vegek if sum(math.dist(p, q) <= VEG_TUR for q in vegek) == 1]
        if len(szabad) != 2:
            continue
        a, b = szabad
        da, db = doboz_a(a), doboz_a(b)
        if da is None or db is None or da == db:
            continue
        ha, hb = hegy_a(a), hegy_a(b)
        if ha and not hb:
            da, db = db, da
        elif not ha and not hb and (a[1], a[0]) > (b[1], b[0]):  # nyílhegy nélkül: fentről lefelé, balról jobbra
            da, db = db, da
        # a felirat: a vonal mellett álló szövegsor (a doboza bármely sarka / közepe a vonal közelében)
        cimke = []
        for i, (sz, fb) in enumerate(feliratok):
            pontok = [(fb[0], fb[1]), (fb[2], fb[1]), (fb[0], fb[3]), (fb[2], fb[3]), _kozep(fb)]
            if i not in felhasznalt and min(_szakasz_tav(p, x, y) for p in pontok for s in darabok
                                             for x, y in zip(s, s[1:])) <= CIMKE_TAV:
                cimke.append(sz)
                felhasznalt.add(i)
        cimke = " ".join(cimke)
        elek.append((da, db, cimke))

    if len(dobozok) < ABRA_MIN_ALAKZAT or not elek:
        return []
    out = [Elem("bekezdes", f"Sáv: {s['felirat']}", oldal=n, terulet="abra", alakzat_tipus="sav") for s in savok
           if any(d["sav"] == s["felirat"] for d in dobozok)]
    for i, d in enumerate(dobozok):
        out.append(Elem("alakzat", d["szoveg"], oldal=n, terulet="abra", azonosito=f"pdf{n}.{i}",
                        alakzat_tipus=d["fajta"], sav=d["sav"], doboz=d["b"]))
    for k, (a, b, cimke) in enumerate(elek):
        out.append(Elem("kapcsolat", cimke, oldal=n, terulet="abra", azonosito=f"pdf{n}.k{k}",
                        forras_id=f"pdf{n}.{a}", cel_id=f"pdf{n}.{b}"))
    return out
