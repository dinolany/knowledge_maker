"""A szabályzatok (SZ, UT, IE) elején lévő táblázat két sora: hatályba lépés és hatályon kívül helyezés.

Ebből lesz a tudáselem (kinyerok/birhataly.py), és a dokumentum dátuma is (eszkoztar/dokumentum.py): több változat közül a
később hatályba lépett számít. Az érték dátum vagy üres; ami nem dátum („-”, „n/a”, „visszavonásig”), az üresnek számít.
"""
import re

from common import norm
from eszkoztar.elem import datum_normal

CIMKE_MAX = 60  # ennél hosszabb cella nem címke, hanem mondat
MEZOK = ("hatalyba_lepes", "hatalyon_kivul")
# a címke eleje (kisbetűvel, ékezet nélkül): „Hatályba lépés dátuma”, „Hatálybalépés”, „Hatályon kívül helyezés (dátum)”
CIMKEK = {
    "hatalyba_lepes": re.compile(r"(?:(?:a )?hatalyba ?(?:lepes\w*|lep|leptetes\w*|helyezes\w*)|hataly(?:ossag)? kezdete|hatalyos)\b(?! (?:valtozat|allapot|verzio))"),
    "hatalyon_kivul": re.compile(r"(?:(?:a )?hatalyon kivul(?: helyez(?:es\w*|ve))?(?! helyez)|hatalyvesztes\w*|hataly(?:ossag)? vege|hatalyat veszt\w*)\b"),
}
URES = {"", "nincs", "nincs megadva", "nincs adat", "n a", "na", "nem relevans", "nem ertelmezheto", "ures", "x"}


def mezo(szoveg):
    """Melyik címke ez a cella, vagy None. 'Hatályon kívül helyezett szabályzat' nem az (az egy másik dokumentumról szól),
    és a 'Hatályba léptette' sem (az egy személy)."""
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


def _ertek(sorok, ri, ci):
    """A címke értéke: a címke cellájában, tőle jobbra a következő címkéig, vagy (ha ott nincs) alatta, ha ott dátum van."""
    sor = sorok[ri]
    if datum(sor[ci]):
        return sor[ci]
    for c in sor[ci + 1:]:
        if c.strip() == sor[ci].strip() or not c.strip():  # egyesített cella; üres cella
            continue
        if c.rstrip().endswith(":") or mezo(c) or not datum(c) and _cimke(c):
            break
        return c
    if ri + 1 < len(sorok) and ci < len(sorok[ri + 1]) and not mezo(sorok[ri + 1][ci]) and datum(sorok[ri + 1][ci]):
        return sorok[ri + 1][ci]
    return ""


_MAS_CIMKE = re.compile(r"(?:bir gazda|verzio|valtozat|azonosito|jovahagy|kiad|keszit|ellenoriz|datum|ervenyes|felulvizsg|szabalyzat|"
                        r"dokumentum|statusz|oldal|minosites|cim\b)")


def _cimke(szoveg):
    return len(szoveg) <= CIMKE_MAX and bool(_MAS_CIMKE.match(norm(szoveg)))


def hatalyok(doc):
    """{"hatalyba_lepes": dátum | None, "hatalyon_kivul": dátum | None, "megjegyzes": {mező: a nem dátum szöveg},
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
                        talalt[m] = (_ertek(e.sorok, ri, ci), e.cella_hely(ri))
        if talalt:
            return _eredmeny(talalt)
    talalt = {}
    for e in doc.elemek():
        if e.cimsor and (e.szint or 0) > 0:
            break
        cimke, kettospont, ertek = e.szoveg.partition(":")
        m = mezo(cimke) if kettospont and e.tipus == "bekezdes" else None
        if m and m not in talalt:
            talalt[m] = (ertek, e.hely)
    return _eredmeny(talalt) if talalt else None


def _eredmeny(talalt):
    ertek = {m: datum(talalt[m][0]) if m in talalt else None for m in MEZOK}
    return {**ertek, "megjegyzes": {m: re.sub(r"\s+", " ", t).strip() for m, (t, _) in talalt.items() if not ertek[m] and norm(t) not in URES},
            "nincs_sor": [m for m in MEZOK if m not in talalt], "hely": next(iter(talalt.values()))[1]}
