"""Megnevezések (szerepkör, pozíció, csoportnév) egyezése: mikor ugyanaz két, másképp leírt megnevezés.

Két sáv (az entitásfeloldás szokásos felosztása):
  BIZTOS   egyezik()  -> automatikusan összevonható; a szabály neve visszakövethető
             1. azonos         kis- és nagybetű, ékezet, írásjel nem számít („Governance Leader” = „governance leader”)
             2. kötőjel        kötőjel, egybe- vagy különírás nem számít („change-manager” = „change manager” = „changemanager”)
             3. szórend        ugyanazok a szavak más sorrendben („leader governance” = „governance leader”)
             4. rövidítés      a ponttal rövidített szó a másik szó eleje, a többi szó egyezik („gov. leader” = „governance leader”)
             5. szótár         az egyezesek.json rövidítései és szinonimái („mgr” = „manager”, „folyamatgazda” = „process owner”)
  JAVASLAT javaslat() -> soha nem von össze; a hibalistára kerül „valószínűleg ugyanaz”-ként. Ha tényleg ugyanaz,
           vedd fel az egyezesek.json-ba, és onnantól a szótár szabálya biztosan összeköti.
             betűszó           csupa nagybetű, 2–5 betű = a másik szavainak kezdőbetűi („GL” ~ „governance leader”)
             hasonló írásmód   elírás, ragozás („governance leadr” ~ „governance leader”), HASONLOSAG felett
"""
import json
import re
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from common import norm

SZOTAR_PATH = Path(__file__).resolve().parent.parent / "egyezesek.json"
HASONLOSAG = 0.85      # javaslat: ennyire hasonló írásmód (0–1, a normalizált szövegen)
MIN_ROVIDITES = 2      # a rövidítés legalább ennyi betű („g.” nem rövidítés)

_SZO = re.compile(r"[^\s\-–—/_]+")


@lru_cache(maxsize=None)
def _szotar(path=SZOTAR_PATH):
    """egyezesek.json -> (rövidítések: {szó: kifejtés}, szinonimák: {megnevezés: a csoport első tagja})."""
    try:
        d = json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        d = {}
    rov = {norm(k): norm(v) for k, v in (d.get("roviditesek") or {}).items() if norm(k) and norm(v)}
    szin = {}
    for csoport in d.get("szinonimak") or []:
        tagok = [norm(x) for x in csoport if norm(x)]
        for t in tagok:
            szin[t] = tagok[0]
    return rov, szin


def szavak(s):
    """A megnevezés szavai: [(normalizált szó, rövidítés-e)]; rövidítés: ponttal végződik („gov.”).
    A szótár rövidítései kifejtve; ha az egész megnevezés szinonima, a csoportja első tagja."""
    rov, szin = _szotar()
    out = []
    for m in _SZO.finditer(s or ""):
        t = m.group(0)
        for i, n in enumerate(norm(t).split()):
            if n in rov:
                out += [(x, False) for x in rov[n].split()]
            else:
                out.append((n, t.endswith(".") and i == len(norm(t).split()) - 1))
    egesz = " ".join(n for n, _ in out)
    if egesz in szin:
        return [(x, False) for x in szin[egesz].split()]
    return out


def _rovid_egyezik(a, b):
    """Szavanként (sorrendben): egyezik, vagy az egyik ponttal rövidített, és a másik eleje."""
    if len(a) != len(b):
        return False
    volt = False
    for (x, rx), (y, ry) in zip(a, b):
        if x == y:
            continue
        if rx and len(x) >= MIN_ROVIDITES and y.startswith(x) or ry and len(y) >= MIN_ROVIDITES and x.startswith(y):
            volt = True
            continue
        return False
    return volt


def egyezik(a, b):
    """BIZTOS egyezés: a szabály neve (azonos | kötőjel | szórend | rövidítés | szótár), vagy None."""
    if not a or not b:
        return None
    sa, sb = szavak(a), szavak(b)
    na, nb = " ".join(x for x, _ in sa), " ".join(x for x, _ in sb)
    if not na or not nb:
        return None
    nyers = norm(a) == norm(b)
    if na == nb:
        return "azonos" if nyers else "szótár"
    if na.replace(" ", "") == nb.replace(" ", ""):
        return "kötőjel"
    if sorted(na.split()) == sorted(nb.split()):
        return "szórend"
    if _rovid_egyezik(sa, sb):
        return "rövidítés"
    return None


def _betuszo(rovid, hosszu):
    r = (rovid or "").strip().strip(".")
    if not (2 <= len(r) <= 5 and r.isalpha() and r.isupper()):
        return False
    szo = [x for x, _ in szavak(hosszu)]
    return len(szo) == len(r) and "".join(w[0] for w in szo) == r.lower()


def javaslat(a, b):
    """LEHETSÉGES egyezés (csak javaslat, ha biztos nincs): betűszó | hasonló írásmód, vagy None."""
    if not a or not b or egyezik(a, b):
        return None
    if _betuszo(a, b) or _betuszo(b, a):
        return "betűszó"
    na, nb = " ".join(x for x, _ in szavak(a)), " ".join(x for x, _ in szavak(b))
    if na and nb and SequenceMatcher(None, na, nb).ratio() >= HASONLOSAG:
        return "hasonló írásmód"
    return None


def csoportosit(megnevezesek):
    """A megnevezések csoportjai a BIZTOS szabályok szerint (ha A=B és B=C, egy csoport):
    [[(megnevezés, szabály, amivel bekerült | None az elsőnél), ...], ...] a felbukkanás sorrendjében."""
    uniq = list(dict.fromkeys(m for m in megnevezesek if m))
    szulo = list(range(len(uniq)))
    szabaly = {}

    def gyoker(i):
        while szulo[i] != i:
            i = szulo[i]
        return i

    for i in range(len(uniq)):
        for j in range(i):
            s = egyezik(uniq[i], uniq[j])
            if s:
                szabaly.setdefault(uniq[i], s)
                gi, gj = gyoker(i), gyoker(j)
                if gi != gj:
                    szulo[max(gi, gj)] = min(gi, gj)
    csoportok = {}
    for i, m in enumerate(uniq):
        csoportok.setdefault(gyoker(i), []).append((m, szabaly.get(m)))
    return list(csoportok.values())


def egyseges(elofordulasok):
    """Egy entitás egységes megnevezése az előfordulásaiból.
    elofordulasok: [(megnevezés, folyamat, megbízhatóság)]
    -> (alak | None, változatok [{szoveg, szabaly}], csoportok): a biztosan egyező megnevezések csoportjai közül az,
    amelyik a legtöbb folyamatban szerepel (egyenlőnél a megbízhatóbb), annak legteljesebb alakja."""
    elo = [(m, f, mb or 0) for m, f, mb in elofordulasok if m]
    csoportok = csoportosit([m for m, _, _ in elo])
    if not csoportok:
        return None, [], []

    def suly(cs):
        tagok = {m for m, _ in cs}
        x = [(f, mb) for m, f, mb in elo if m in tagok]
        return len({f for f, _ in x}), max(mb for _, mb in x)
    legjobb = max(csoportok, key=suly)
    alak = teljes_alak([m for m, _ in legjobb])
    return alak, [{"szoveg": m, "szabaly": egyezik(m, alak) or s} for m, s in legjobb if m != alak], csoportok


def javaslatok(csoportok):
    """A csoportok közti javaslatok (betűszó, hasonló írásmód): [(a, b, szabály)], csoportpáronként legfeljebb egy."""
    out = []
    for i, a in enumerate(csoportok):
        for b in csoportok[i + 1:]:
            talalt = next(((x, y, s) for x, _ in a for y, _ in b if (s := javaslat(x, y))), None)
            if talalt:
                out.append(talalt)
    return out


def teljes_alak(alakok):
    """Egy csoport legteljesebb alakja: nincs benne rövidítés, a legtöbb szó, a leghosszabb; egyenlőnél az első."""
    return max(alakok, key=lambda a: (not any(r for _, r in szavak(a)) and "." not in a, len(szavak(a)), len(a),
                                      -alakok.index(a)))
