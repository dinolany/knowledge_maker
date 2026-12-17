"""Hasonló dokumentumok csoportosítása a FAJTÁJUK (nem a témájuk) szerint: a be nem sorolt fájlokból így látszik,
milyen új kategória kellene. Csak standard könyvtár, determinisztikus.

Egy fájl vektora: a név, a cím, a fejezetcímek, a címkék („Aláírás:”) és a táblázatfejlécek szavai + a szerkezete
(formátum, terjedelem, képek, számozott lépések, kitöltendő részek, RACI, ábra), TF-IDF súlyozva.
A folyószöveg szándékosan nincs benne, és kimaradnak a mappák nevében szereplő szavak is (a folyamat neve): különben
az egy folyamathoz tartozó fájlok kerülnének össze, nem az egyforma fajtájúak.
Csoportosítás: összevonó (átlagos hasonlóság), amíg két csoport legalább 'hasonlosag'-nyira hasonlít.
"""
import heapq
import math
import re
from collections import Counter
from pathlib import PurePosixPath

from common import STOP, norm
from eszkoztar.kategoria import JEL_NEV, nev_vagva, szetvagva

ZAJ = STOP | set("final vegleges draft tervezet copy masolat uj regi ver verzio version rev the of and for in to on".split())


def _szavak(s):
    return [w for w in norm(s).split() if len(w) > 2 and not re.search(r"\d", w) and w not in ZAJ]


def _mappa_szavak(j):
    return {w[:6] for r in PurePosixPath(j["fajl"]).parts[:-1] for w in _szavak(r)}


def nev_szavak(j):
    """A fájlnév szavai a mappák szavai (folyamatnév) nélkül."""
    mappa = _mappa_szavak(j)
    return [w for w in dict.fromkeys(_szavak(szetvagva(j["nev"]))) if w[:6] not in mappa]


def _terjedelem(j):
    n = j.get("oldalak")
    return None if not n else "1 oldal" if n == 1 else "2 oldal" if n == 2 else "3–10 oldal" if n <= 10 else "10+ oldal"


def _tulajdonsagok(j):
    """{tulajdonság: súly}"""
    t = Counter()
    for w in nev_szavak(j):
        t["w:" + w[:7]] += 3
    if j["olvasott"]:
        mappa = _mappa_szavak(j)
        for w in set(_szavak(j["cim"])):
            if w[:6] not in mappa:
                t["w:" + w[:7]] += 1.5
        for c in {norm(c) for c in j["cimsorok"]} | set(j["cimkek"]):
            t["c:" + c[:40]] += 1
        if _terjedelem(j):
            t["s:" + _terjedelem(j)] += 1
        for k in ("szamozott_lepesek", "sok_kep", "kitoltendo", "raci", "abra"):
            if j["jelek"][k]:
                t["s:" + JEL_NEV[k]] += 1
    t["s:" + j["formatum"]] += 1
    return t


def vektorok(jellemzok):
    nyers = [_tulajdonsagok(j) for j in jellemzok]
    df = Counter(k for t in nyers for k in t)
    out = []
    for t in nyers:
        v = {k: s * (1 if k.startswith("s:") else math.log(1 + len(nyers) / df[k])) for k, s in t.items()}
        h = math.sqrt(sum(x * x for x in v.values())) or 1
        out.append({k: x / h for k, x in v.items()})
    return out


def _cos(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b[k] for k, x in a.items() if k in b)


def csoportosit(vek, kuszob):
    """[[index, ...], ...]: a csoportok, a legnagyobbal kezdve; az egyelemű csoport a kilógó fájl."""
    tagok = {i: [i] for i in range(len(vek))}
    sim = {i: {} for i in tagok}
    kupac = []
    for i in range(len(vek)):
        for j in range(i + 1, len(vek)):
            s = _cos(vek[i], vek[j])
            if s > 0:
                sim[i][j] = sim[j][i] = s
                if s >= kuszob:
                    kupac.append((-s, i, j))
    heapq.heapify(kupac)
    uj = len(vek)
    while kupac:
        _, a, b = heapq.heappop(kupac)
        if a not in tagok or b not in tagok:
            continue
        na, nb = len(tagok[a]), len(tagok[b])
        sa, sb = sim.pop(a), sim.pop(b)
        sim[uj] = {}
        for k in sorted((set(sa) | set(sb)) - {a, b}):
            s = (na * sa.get(k, 0) + nb * sb.get(k, 0)) / (na + nb)
            sim[k].pop(a, None)
            sim[k].pop(b, None)
            sim[uj][k] = sim[k][uj] = s
            if s >= kuszob:
                heapq.heappush(kupac, (-s, k, uj))
        tagok[uj] = sorted(tagok.pop(a) + tagok.pop(b))
        uj += 1
    return sorted(tagok.values(), key=lambda t: (-len(t), t[0]))


def kozos(jellemzok):
    """Ami egy csoportban közös (a tagok legalább 60%-ánál): {"nev": [szavak], "cimsorok": [...], "szerkezet": [...]};
    ebből lehet új kategória feltétele."""
    kell = max(2, math.ceil(0.6 * len(jellemzok)))

    def gyakori(listak, n):
        db = Counter(x for lista in listak for x in dict.fromkeys(lista) if x)
        return [k for k, d in db.most_common() if d >= kell][:n]
    ekezetes = {norm(w): w.lower() for j in jellemzok for w in re.findall(r"[^\W\d_]+", nev_vagva(j["nev"]))}
    return {"nev": [ekezetes.get(w, w) for w in gyakori([nev_szavak(j) for j in jellemzok], 5)],
            "cimsorok": gyakori([[norm(c) for c in j.get("cimsorok", [])] + j.get("cimkek", []) for j in jellemzok], 6),
            "szerkezet": gyakori([[j["formatum"], _terjedelem(j)]
                                  + [JEL_NEV[k] for k, v in j.get("jelek", {}).items() if v and not k.startswith("csak")]
                                  for j in jellemzok], 6)}


def legkozelebbi(tagok, vek, kategoriak, minimum=0.2):
    """(kategória, hasonlóság): a csoporthoz leghasonlóbb, már besorolt kategória, vagy None.
    kategoriak: {kód: [index, ...]}"""
    legjobb = max(((sum(_cos(vek[i], vek[j]) for i in tagok for j in idx) / (len(tagok) * len(idx)), kod)
                   for kod, idx in kategoriak.items() if idx), default=None)
    return (legjobb[1], round(legjobb[0], 2)) if legjobb and legjobb[0] >= minimum else None
