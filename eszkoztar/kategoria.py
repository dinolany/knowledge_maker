"""Kategorizálás igaz/hamis feltételekkel: a kategoriak.json szabályai egy fájl jellemzőire (eszkoztar/jellemzok.py).

Egy feltétel eredménye: True | False | None (nem tudjuk: a fájl tartalma nem volt olvasható).

  {"nev": [szavak]}            a fájlnévben (a mappa nem számít)
  {"cim": [szavak]}            a dokumentum címében
  {"nev_cim": [szavak]}        a fájlnévben vagy a címben
  {"szoveg": [szavak]}         a szövegben bárhol
  {"cimsor": [szavak]}         valamelyik fejezetcímben
  {"cimke": [szavak]}          „Címke: érték” sor vagy táblázatfejléc
  {"cimsorok_mind": [címek]}   MINDEGYIK fejezetcím megvan (pontosan)
  {"ut": [minták]}             útvonalminta (dokumentum._illeszkedik): *BIR/*, FL-*
  {"objektum": "SZ"}           a BIR-ben melyik szabályzat mappájában van (SZ | UT | IE): bir_objektum()
  {"teljes_datum": true}       év + hónap + nap a fájlnévben vagy a címben, valódi naptári dátum
  {"datum_nevben": true}       ugyanez, csak a fájlnévben
  {"max_oldal": n}             legfeljebb n oldal / dia
  {"min_mb": n}                n MB-nál nagyobb
  {"jel": név}                 szerkezeti jel: lásd JEL_NEV
  {"legalabb": n, "ezekbol": [feltételek]}      {"mind": [feltételek]}
  {"formatum": [kiterjesztések]}   {"nem": feltétel}     kizáró feltételek: ha hamisak egy "mind"-ben, az „majdnem” sem
"""
import datetime
import functools
import json
import re
from pathlib import Path

from common import norm
from eszkoztar.dokumentum import _illeszkedik

JEL_NEV = {"szamozott_lepesek": "számozott lépések", "sok_kep": "sok kép", "kitoltendo": "kitöltendő részek",
           "raci": "RACI-tábla", "abra": "folyamatábra", "csak_raci": "RACI, más szöveg alig",
           "csak_abra": "folyamatábra, más szöveg alig"}
KULCSOK = {"nev", "cim", "nev_cim", "szoveg", "cimsor", "cimsorok_mind", "ut", "teljes_datum", "datum_nevben", "cimke", "max_oldal", "min_mb",
           "jel", "ezekbol", "mind", "formatum", "nem", "objektum"}
_DATUMOK = [(re.compile(r"(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)"), (1, 2, 3)),
            (re.compile(r"(?<!\d)(\d{4})[.\-_/ ]{1,2}(\d{1,2})[.\-_/ ]{1,2}(\d{1,2})(?!\d)"), (1, 2, 3)),
            (re.compile(r"(?<!\d)(\d{1,2})[.\-_/ ]{1,2}(\d{1,2})[.\-_/ ]{1,2}(\d{4})(?!\d)"), (3, 2, 1))]


def betolt(path):
    """A kategoriak.json ellenőrizve, az @listák feloldva. Hibás szabály: ValueError, a helyével."""
    with open(path, encoding="utf-8") as f:
        sz = json.load(f)
    listak = sz.get("listak", {})

    def feloldas(x, hol):
        if isinstance(x, str) and x.startswith("@"):
            if x[1:] not in listak:
                raise ValueError(f"{hol}: nincs ilyen lista: {x}")
            return feloldas(listak[x[1:]], hol)
        if isinstance(x, list):
            return [feloldas(y, hol) for y in x]
        if isinstance(x, dict):
            kulcs = set(x) - {"legalabb"}
            if len(kulcs) != 1 or not kulcs <= KULCSOK:
                raise ValueError(f"{hol}: ismeretlen feltétel: {json.dumps(x, ensure_ascii=False)} "
                                 f"(lehet: {', '.join(sorted(KULCSOK))})")
            if "jel" in x and x["jel"] not in JEL_NEV:
                raise ValueError(f"{hol}: ismeretlen jel: {x['jel']} (lehet: {', '.join(JEL_NEV)})")
            return {k: feloldas(v, hol) for k, v in x.items()}
        return x
    kodok = [k["kod"] for k in sz["kategoriak"]]
    for n, k in enumerate(sz["kategoriak"]):
        for resz in ("kell", "jelek", "kizarja"):
            k[resz] = feloldas(k.get(resz, []), f"{k['kod']}, {resz}")
        kk = k.get("kizarja_kategoria", [])
        for x in [] if kk == "*" else kk:
            if x not in kodok[:n]:
                raise ValueError(f"{k['kod']}, kizarja_kategoria: „{x}” nincs előtte a listában")
    return sz


_mintak = {}


def _szo_minta(szo):
    """'*kérelem*' -> regex a normalizált szövegre: egész szavak, a * a szó elején / végén bármi,
    a # a végén szám lehet (form# ~ form, form2), a $ a név vége (utána legfeljebb szám, pl. másolat sorszáma)."""
    if szo not in _mintak:
        reszek = []
        for s in szo.split():
            n = norm(s).replace(" ", " +")
            if n:
                reszek.append(("[a-z0-9]*" if s.startswith("*") else "") + n + ("[a-z0-9]*" if s.endswith("*") else "[0-9]*" if s.endswith("#") else ""))
        _mintak[szo] = re.compile(r"(?<![a-z0-9])" + " +".join(reszek)
                                  + (r"(?: \d+)*(?= \||$)" if szo.endswith("$") else r"(?![a-z0-9])"))
    return _mintak[szo]


def _talal(szoveg, szavak):
    return next((s for s in szavak if _szo_minta(s).search(szoveg)), None)


def nev_vagva(nev):
    """A fájlnév a nagybetűknél is szavakra vágva: UserGuide -> User Guide."""
    return re.sub(r"(?<=[a-záéíóöőúüű])(?=[A-ZÁÉÍÓÖŐÚÜŰ])", " ", nev)


def szetvagva(nev):
    """Ugyanez normalizálva: UserGuide -> user guide."""
    return norm(nev_vagva(nev))


def teljes_datum(szoveg):
    """Az első valódi naptári dátum ISO alakban, vagy None. A 20269941 nem dátum."""
    for minta, (e, h, n) in _DATUMOK:
        for m in minta.finditer(szoveg or ""):
            try:
                d = datetime.date(int(m.group(e)), int(m.group(h)), int(m.group(n)))
            except ValueError:
                continue
            if 1990 <= d.year <= 2099:
                return d.isoformat()
    return None


def _idez(szo):
    return f"„{szo.replace('*', '').replace('#', '').replace('$', '')}”"


def _kulcs(f):
    return next((k, v) for k, v in f.items() if k != "legalabb")


_BIR_MAPPA = re.compile(r"(SZ|UT|IE)(?:[-_ ].*)?\d", re.I)  # mint a config.json objektumlista mappái: SZ-012_Beszerzés, SZ012 Beszerzés
_BIR_KOD = re.compile(r"(?<![^\W_])(SZ|UT|IE)[-_ ]?(?:[A-Z]{1,6}[-_ ]?)?\d", re.I)


def bir_objektum(fajl):
    """SZ | UT | IE: a BIR-ben melyik fajta szabályzat mappájában van a fájl (a hozzá legközelebbi), vagy None. Ha a nevében
    más szabályzat kódja áll (UT-034 … az SZ-012 mappájában), az a fajta számít."""
    *mappak, nev = fajl.split("/")
    gy = next((i for i, m in enumerate(mappak) if norm(m).endswith("bir")), len(mappak))
    mappa = next((m.group(1).upper() for x in reversed(mappak[gy + 1:]) if (m := _BIR_MAPPA.match(x.strip()))), None)
    kodok = [m.group(1).upper() for m in _BIR_KOD.finditer(nev.rpartition(".")[0])] if mappa else []
    return kodok[0] if kodok and mappa not in kodok else mappa


def leiras(f):
    """A feltétel emberi leírása (a „majdnem” jelzéshez: mi hiányzik)."""
    k, v = _kulcs(f)
    if k == "ezekbol":
        return f"legalább {f.get('legalabb', 1)} ezekből: (" + "; ".join(leiras(x) for x in v) + ")"
    if k == "mind":
        return "(" + " és ".join(leiras(x) for x in v) + ")"
    if k == "jel":
        return JEL_NEV[v]
    if k == "nem":
        return "nem igaz, hogy " + leiras(v)
    if k == "formatum":
        return " / ".join(v)
    if k == "objektum":
        return f"{v} mappájában"
    if k == "max_oldal":
        return f"legfeljebb {v} oldal"
    if k == "min_mb":
        return f"{v} MB felett"
    if k == "datum_nevben":
        return "teljes dátum a névben"
    if k == "teljes_datum":
        return "teljes dátum a névben vagy a címben"
    hol = {"nev": "a névben", "cim": "a címben", "nev_cim": "a névben vagy a címben", "szoveg": "a szövegben",
           "cimsor": "fejezetcímben", "cimke": "címkében", "cimsorok_mind": "minden fejezet", "ut": "útvonal"}[k]
    return f"{hol} " + ", ".join(_idez(s) for s in v[:4]) + (", …" if len(v) > 4 else "")


def ertekel(f, j):
    """(True | False | None, indok, a névből is jön-e jel rá) egy feltételre."""
    olv = j["olvasott"]
    k, v = _kulcs(f)
    if k == "formatum":
        return j["formatum"] in v, "", False
    if k == "nem":
        r = ertekel(v, j)[0]
        return None if r is None else not r, "", False
    if k in ("ezekbol", "mind"):
        resz = [ertekel(x, j) for x in v]
        if k == "mind" and any(r[0] is False and _kulcs(x)[0] in ("formatum", "nem") for x, r in zip(v, resz)):
            return False, "", False
        kell = len(resz) if k == "mind" else f.get("legalabb", 1)
        igaz = [r for r in resz if r[0]]
        nevbol = any(r[2] for r in igaz)
        if len(igaz) >= kell:
            return True, ", ".join(r[1] for r in igaz if r[1]), nevbol
        lehet = len(igaz) + sum(r[0] is None for r in resz) >= kell
        return (None if lehet else False), "", nevbol
    if k in ("nev", "nev_cim"):
        t = _talal(norm(j["nev"]) + " | " + szetvagva(j["nev"]), v)
        if t:
            return True, f"a névben {_idez(t)}", True
        if k == "nev":
            return False, "", False
        k = "cim"
    if k == "ut":
        t = next((m for m in v if _illeszkedik(j["fajl"], m)), None)
        return bool(t), f"útvonal / név: {t}" if t else "", bool(t)
    if k == "objektum":
        ok = bir_objektum(j["fajl"]) == v
        return ok, f"{v} mappájában van, és nem melléklet" if ok else "", False
    if k == "min_mb":
        return j["meret"] > v * 1024 * 1024, f"{j['meret'] / 1024 / 1024:.1f} MB", False
    if k == "datum_nevben":
        d = teljes_datum(j["nev"])
        return bool(d), f"dátum a névben ({d})" if d else "", False
    if k == "teljes_datum":
        d = teljes_datum(j["nev"])
        if d:
            return True, f"dátum a névben ({d})", False
        d = teljes_datum(j.get("cim"))
        return (True, f"dátum a címben ({d})", False) if d else (False if olv else None, "", False)
    if not olv:
        return None, "", False
    if k == "cim":
        t = _talal(norm(j["cim"]), v)
        return bool(t), f"a címben {_idez(t)}" if t else "", bool(t)
    if k == "szoveg":
        t = _talal(j["szoveg"], v)
        return bool(t), f"a szövegben {_idez(t)}" if t else "", False
    if k == "cimsor":
        c = next((c for c in j["cimsorok"] if _talal(norm(c), v)), None)
        return bool(c), f"fejezet: „{c}”" if c else "", False
    if k == "cimke":
        c = next((c for c in j["cimkek"] if _talal(c, v)), None)
        return bool(c), f"címke: „{c}”" if c else "", False
    if k == "cimsorok_mind":
        van = {norm(c) for c in j["cimsorok"]}
        ok = all(norm(c) in van for c in v)
        return ok, "fejezetek: " + ", ".join(f"„{c}”" for c in v) if ok else "", False
    if k == "max_oldal":
        if j["oldalak"] is None:  # pl. Excel, HTML: nincs oldalszáma
            return None, "", False
        return j["oldalak"] <= v, f"{j['oldalak']} oldal", False
    return bool(j["jelek"][v]), JEL_NEV[v], False  # jel


def _egy(k, j, igazak):
    """Egy kategória: (állapot, indok).
    igen | bizonytalan: a neve szerint az, a többi feltétel nem ellenőrizhető | majdnem: a neve szerint az, de
    valamelyik feltétel hamis | nem"""
    if k.get("formatumok") and j["formatum"] not in k["formatumok"]:
        return "nem", ""
    kk = k.get("kizarja_kategoria", [])
    if (igazak if kk == "*" else igazak & set(kk)) or any(ertekel(f, j)[0] for f in k["kizarja"]):
        return "nem", ""
    kell = [ertekel(f, j) for f in k["kell"]]
    jelek = [ertekel(f, j) for f in k["jelek"]]
    min_jel = k.get("legalabb", 1) if jelek else 0
    jel_igaz, jel_lehet = sum(r[0] is True for r in jelek), sum(r[0] is not False for r in jelek)
    nevbol = any(r[2] for r in kell + jelek)
    indok = "; ".join(r[1] for r in kell + jelek if r[0])
    if all(r[0] for r in kell) and jel_igaz >= min_jel:
        return "igen", indok
    if not nevbol:
        return "nem", ""
    if not any(r[0] is False for r in kell) and jel_lehet >= min_jel:
        return "bizonytalan", (indok or "a neve szerint") + "; a többi feltétel nem ellenőrizhető"
    if k.get("majdnem") is False:
        return "nem", ""
    hiany = [leiras(f) for f, r in zip(k["kell"], kell) if r[0] is False]
    if jel_lehet < min_jel:
        hiany.append(" vagy ".join(leiras(f) for f in k["jelek"]))
    return "majdnem", "hiányzik: " + "; ".join(hiany)


def besorol(j, szabalyok):
    """{"kategoriak": [(kód, indok)]: MINDEN igaz kategória, a szabályok sorrendjében, egyenrangúan; üres: besorolatlan,
     "bizonytalan": mindegyik csak a név alapján igaz, "majdnem": [(kód, indok)]}."""
    igazak, biztos, gyenge, majdnem = set(), [], [], []
    for k in szabalyok["kategoriak"]:
        allapot, indok = _egy(k, j, igazak)
        if allapot == "igen":
            igazak.add(k["kod"])
            biztos.append((k["kod"], indok))
            if k.get("kizarolagos"):
                biztos, gyenge = [(k["kod"], indok)], []
                break
        elif allapot == "bizonytalan":
            igazak.add(k["kod"])
            gyenge.append((k["kod"], indok))
        elif allapot == "majdnem":
            majdnem.append((k["kod"], indok))
    sorrend = [k["kod"] for k in szabalyok["kategoriak"]]
    mind = sorted(biztos + gyenge, key=lambda x: sorrend.index(x[0]))
    return {"kategoriak": mind, "bizonytalan": bool(mind) and not biztos, "majdnem": majdnem}


# ---------- a dokumentumtípus: ez dönti el, melyik kinyerő keres a dokumentumban ----------
FAJL = Path(__file__).resolve().parent.parent / "kategoriak.json"
BESOROLATLAN = "besorolatlan"  # nincs típusa: egyik kinyerő sem keres benne
SZABALYZATOK = {"sz", "ut", "ie", "iss", "csd"}


@functools.lru_cache(maxsize=1)
def alap_szabalyok():
    return betolt(FAJL)


def dokumentumtipus(j, szabalyok=None, b=None):
    """(típus, indok) a jellemzőkből. A típus a kategória; ha több is igaz, mind, + jellel ("folyamatleiras+urlap"); a besorolatlan fájlnál ÁTMENETILEG: amelyik kategória a
    neve szerint majdnem igaz rá, különben a helye szerint (kategoriak.json besorolatlan_tipusa), különben BESOROLATLAN."""
    szabalyok = szabalyok or alap_szabalyok()
    b = b or besorol(j, szabalyok)
    kat = {k["kod"]: k for k in szabalyok["kategoriak"]}
    if b["kategoriak"]:
        tipusok = dict.fromkeys(kat[k].get("tipus", k) for k, _ in b["kategoriak"])
        return "+".join(tipusok), "; ".join(dict.fromkeys(i for _, i in b["kategoriak"] if i))
    if b["majdnem"]:
        kod, indok = b["majdnem"][0]
        return kat[kod].get("tipus", kod), f"besorolatlan, majdnem {kat[kod]['nev']} ({indok})"
    for tipus, mintak in szabalyok.get("besorolatlan_tipusa", {}).items():
        m = next((m for m in mintak if _illeszkedik(j["fajl"], m)), None)
        if m:
            return tipus, f"besorolatlan, a helye szerint ({m})"
    return BESOROLATLAN, "egyik kategória sem igaz rá"


def tipus_nev(tipus):
    nev = {k["kod"]: k["nev"] for k in alap_szabalyok()["kategoriak"]}
    return " + ".join(nev.get(t, t.capitalize()) for t in tipus.split("+"))
