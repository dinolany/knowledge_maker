"""A szabályzatok (SZ, UT, IE) elején lévő táblázat két sora: mikor lépett hatályba, és melyik MÁSIK szabályzatot helyezi hatályon
kívül. Az utóbbi értéke egy vagy több kód („SZ-012”), nem dátum; a hivatkozott szabályzat nem biztos, hogy a források között van.
Ha egy „Hatályon kívül helyezés” sorban mégis dátum áll, az a saját hatályának a vége.

Ebből lesz a tudáselem (kinyerok/birhataly.py), és a dokumentum dátuma is (eszkoztar/dokumentum.py): több változat közül a
később hatályba lépett számít. Ami se nem dátum, se nem kód („-”, „n/a”, „visszavonásig”), az üresnek számít.
"""
import re

from common import norm
from eszkoztar.elem import datum_normal
from eszkoztar.objektumlista import KOD

CIMKE_MAX = 60  # ennél hosszabb cella nem címke, hanem mondat
HELYEZI = "hatalyon_kivul_helyezi"  # a hivatkozott szabályzatok
MEZOK = ("hatalyba_lepes", "hatalyon_kivul", HELYEZI)
# a címke eleje (kisbetűvel, ékezet nélkül): „Hatályba lépés dátuma”, „Hatálybalépés”, „Hatályon kívül helyezés (dátum)”
CIMKEK = {
    "hatalyba_lepes": re.compile(r"(?:(?:a )?hatalyba ?(?:lepes\w*|lep|leptetes\w*|helyezes\w*)|hataly(?:ossag)? kezdete|hatalyos)\b(?! (?:valtozat|allapot|verzio))"),
    "hatalyon_kivul": re.compile(r"(?:(?:a )?hatalyon kivul(?: helyez(?:es\w*|ve))?(?! helyez)|hatalyvesztes\w*|hataly(?:ossag)? vege|hatalyat veszt\w*)\b"),
    # „Hatályon kívül helyezi”, „Hatályon kívül helyezett szabályzat(ok)”; a „helyező” nem: az ezt a szabályzatot váltja le
    HELYEZI: re.compile(r"(?:(?:a|az alabbi\w*) )?hatalyon kivul helyez(?:i|ik|ett\w*|endo)\b"),
}
URES = {"", "nincs", "nincs megadva", "nincs adat", "n a", "na", "nem relevans", "nem ertelmezheto", "ures", "x"}


def mezo(szoveg):
    """Melyik címke ez a cella, vagy None. A 'Hatályba léptette' nem az (az egy személy)."""
    if len(szoveg) > CIMKE_MAX:
        return None
    return next((m for m in MEZOK if CIMKEK[m].match(norm(szoveg))), None)


HONAP_ROVID = {"jan": "január", "feb": "február", "márc": "március", "ápr": "április", "máj": "május", "jún": "június", "júl": "július",
               "aug": "augusztus", "szept": "szeptember", "okt": "október", "nov": "november", "dec": "december"}


def datum(szoveg):
    """Az első dátum ÉÉÉÉ.HH.NN. alakban, vagy None. A '20250301' és a '01.03.2025' is dátum."""
    from eszkoztar.kategoria import teljes_datum
    szoveg = re.sub(r"\b(jan|feb|márc|ápr|máj|jún|júl|aug|szept|okt|nov|dec)r?\.", lambda m: HONAP_ROVID[m.group(1).lower()], szoveg or "", flags=re.I)
    d = datum_normal(szoveg) or teljes_datum(szoveg or "")
    return d.replace("-", ".") + "." if d and "-" in d else d


def _ertek(sorok, ri, ci, m):
    """A címke értékének cellái [(sor, oszlop)]: a címke cellája, tőle jobbra a következő címkéig, vagy (ha ott nincs) alatta, ha
    ott dátum vagy szabályzatkód van. Több hivatkozott szabályzat egymás alatt is lehet, amíg a címke oszlopa üres."""
    def jo(c):
        return datum(c) or m != "hatalyba_lepes" and KOD.search(c)
    sor, cella = sorok[ri], None
    if jo(sor[ci]):
        return [(ri, ci)]
    for oi, c in enumerate(sor[ci + 1:], ci + 1):
        if c.strip() == sor[ci].strip() or not c.strip():  # egyesített cella; üres cella
            continue
        if c.rstrip().endswith(":") or mezo(c) or not jo(c) and _cimke(c):
            break
        cella = (ri, oi)
        break
    if cella is None:
        if ri + 1 < len(sorok) and ci < len(sorok[ri + 1]) and not mezo(sorok[ri + 1][ci]) and jo(sorok[ri + 1][ci]):
            return [(ri + 1, ci)]
        return []
    out = [cella]
    if m != "hatalyba_lepes" and KOD.search(sor[cella[1]]):
        for r in range(ri + 1, len(sorok)):
            if sorok[r][ci].strip() or not KOD.search(sorok[r][cella[1]]):
                break
            out.append((r, cella[1]))
    return out


def hivatkozott(szoveg, linkek=(), csak_kod=False):
    """A hivatkozott szabályzatok: [{"kod", "megnevezes", "url"}]. 'SZ-012 Beszerzés, UT-34' -> kettő. Ha nincs benne SZ / UT / IE
    kód, de van benne szám vagy link (pl. régi iktatószám), az egész szöveg egy hivatkozás; csak_kod: ilyenkor üres."""
    linkek = [l for l in linkek if re.match(r"https?:", l.get("cim") or "", re.I)]

    def url(kod):
        return next((l["cim"] for l in linkek if kod in (l.get("szoveg") or "")), linkek[0]["cim"] if len(linkek) == len(talalt) == 1 else None)
    szoveg = re.sub(r"\s+", " ", szoveg or "").strip()
    talalt = list(KOD.finditer(szoveg))
    if not talalt:
        if csak_kod or norm(szoveg) in URES or not (linkek or re.search(r"\d", szoveg)):
            return []
        return [{"kod": szoveg, "megnevezes": None, "url": linkek[0]["cim"] if linkek else None}]
    out = []
    for m, kov in zip(talalt, [*talalt[1:], None]):
        nev = re.sub(r"(?:\b(?:és|valamint|illetve|a|az)\b|[\s,;/+&(])+$", "", szoveg[m.end():kov.start() if kov else None]).lstrip(" ,;:/_.–—-)")
        if nev.count("(") != nev.count(")"):
            nev = nev.strip("() ")
        if not any(x["kod"] == m.group(0) for x in out):
            out.append({"kod": m.group(0), "megnevezes": nev if re.search(r"[^\W\d_]{2}", nev) else None, "url": url(m.group(0))})
    return out


_MAS_CIMKE = re.compile(r"(?:bir gazda|verzio|valtozat|azonosito|jovahagy|kiad|keszit|ellenoriz|datum|ervenyes|felulvizsg|szabalyzat|"
                        r"dokumentum|statusz|oldal|minosites|cim\b)")


def _cimke(szoveg):
    return len(szoveg) <= CIMKE_MAX and bool(_MAS_CIMKE.match(norm(szoveg)))


def hatalyok(doc):
    """{"hatalyba_lepes": dátum | None, "hatalyon_kivul": dátum | None, "hatalyon_kivul_helyezi": [{kod, megnevezes, url}],
    "megjegyzes": {mező: a szöveg, ha se nem dátum, se nem hivatkozás},
    "nincs_sor": [mező, amelynek sora sincs], "hely": ...} vagy None, ha egyik sor sincs meg.
    Hol: a dokumentum elején (az első fejezet előtt) lévő táblázatok; ha ott nincs: az első táblázat, amelyben van ilyen sor;
    az élőfej táblázatai; végül a dokumentum eleji „Hatályba lépés: …” sorok."""
    tablak = [e for e in doc.elemek() if e.tipus == "tablazat"]
    eleje = [e for e in tablak if e.fejezet is None]
    for csoport in [eleje, *[[e] for e in tablak if e not in eleje], [e for e in doc.elofej() if e.tipus == "tablazat"]]:
        talalt = {}
        for e in csoport:
            for ri, sor in enumerate(e.sorok or []):
                for ci, c in enumerate(sor):
                    m = mezo(c)
                    if m and m not in talalt:
                        cellak = _ertek(e.sorok, ri, ci, m)
                        szoveg = " ; ".join(e.sorok[r][o].partition(":")[2] if o == ci and r == ri and ":" in e.sorok[r][o] else e.sorok[r][o]
                                            for r, o in cellak)
                        talalt[m] = (szoveg, e.cella_hely(ri), [l for l in e.linkek or [] if (l.get("sor"), l.get("oszlop")) in cellak])
        if talalt:
            return _eredmeny(talalt)
    talalt = {}
    for e in doc.elemek():
        if e.cimsor and (e.szint or 0) > 0:
            break
        cimke, kettospont, ertek = e.szoveg.partition(":")
        m = mezo(cimke) if kettospont and e.tipus == "bekezdes" else None
        if m and m not in talalt:
            talalt[m] = (ertek, e.hely, e.linkek or [])
    return _eredmeny(talalt) if talalt else None


def _eredmeny(talalt):
    hely = next(iter(talalt.values()))[1]
    hiv = []
    for m in (HELYEZI, "hatalyon_kivul"):  # a „Hatályon kívül helyezés” sorban is állhat kód; ha dátum áll ott, az a saját vége
        if m in talalt:
            uj = hivatkozott(talalt[m][0], talalt[m][2], csak_kod=m != HELYEZI and bool(datum(talalt[m][0])))
            if uj and m != HELYEZI:
                del talalt[m]
            hiv += [x for x in uj if x["kod"] not in {y["kod"] for y in hiv}]
            if uj:
                talalt[HELYEZI] = ("", hely, [])
    ertek = {m: datum(talalt[m][0]) if m in talalt else None for m in MEZOK if m != HELYEZI}
    ertek[HELYEZI] = hiv
    return {**ertek, "megjegyzes": {m: re.sub(r"\s+", " ", t).strip() for m, (t, *_) in talalt.items() if not ertek[m] and norm(t) not in URES},
            "nincs_sor": [*(["hatalyba_lepes"] if "hatalyba_lepes" not in talalt else []),
                          *([HELYEZI] if not {HELYEZI, "hatalyon_kivul"} & set(talalt) else [])], "hely": hely}
