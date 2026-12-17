"""A szabályzatok (SZ, UT, IE) elején lévő táblázat „Hatályba lépés” sora.

Ebből lesz a tudáselem (kinyerok/birhataly.py), és a dokumentum dátuma is (eszkoztar/dokumentum.py): több változat közül a
később hatályba lépett számít. Az érték dátum vagy üres; ami nem dátum („-”, „n/a”), az üresnek számít.
A „Hatályon kívül helyezi” sort szándékosan nem olvassuk ki: a szabályzat saját korábbi változatára mutat (az SZ-008 v6 az
SZ-008 v5-re), nem másik szabályzatra. Csak mint címkét ismerjük, hogy az értéke ne keveredjen a hatályba lépéshez.
"""
import re

from common import norm
from eszkoztar.elem import datum_normal

CIMKE_MAX = 60  # ennél hosszabb cella nem címke, hanem mondat
MEZOK = ("hatalyba_lepes", "hatalyon_kivul")  # az utóbbi csak címke
# a címke eleje (kisbetűvel, ékezet nélkül): „Hatályba lépés dátuma”, „Hatálybalépés”, „Hatályon kívül helyezés (dátum)”
CIMKEK = {
    "hatalyba_lepes": re.compile(r"(?:(?:a )?hatalyba ?(?:lepes\w*|lep|leptetes\w*|helyezes\w*)|hataly(?:ossag)? kezdete|hatalyos)\b(?! (?:valtozat|allapot|verzio))"),
    "hatalyon_kivul": re.compile(r"(?:(?:a|az alabbi\w*) )?hatalyon kivul\b|(?:hatalyvesztes\w*|hataly(?:ossag)? vege|hatalyat veszt\w*)\b"),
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
    """{"hatalyba_lepes": dátum | None, "megjegyzes": a szöveg, ha nem dátum | None, "hely": ...} vagy None, ha nincs ilyen sor.
    Hol: a dokumentum elején (az első fejezet előtt) lévő táblázatok; ha ott nincs: az első táblázat, amelyben van ilyen sor;
    az élőfej táblázatai; végül a dokumentum eleji „Hatályba lépés: …” sor."""
    tablak = [e for e in doc.elemek() if e.tipus == "tablazat"]
    for e in [*[e for e in tablak if e.fejezet is None], *[e for e in tablak if e.fejezet is not None],
              *[e for e in doc.elofej() if e.tipus == "tablazat"]]:
        for ri, sor in enumerate(e.sorok or []):
            for ci, cella in enumerate(sor):
                if mezo(cella) == "hatalyba_lepes":
                    return _eredmeny(_ertek(e.sorok, ri, ci), e.cella_hely(ri))
    for e in doc.elemek():
        if e.cimsor and (e.szint or 0) > 0:
            break
        cimke, kettospont, ertek = e.szoveg.partition(":")
        if kettospont and e.tipus == "bekezdes" and mezo(cimke) == "hatalyba_lepes":
            return _eredmeny(ertek, e.hely)
    return None


def _eredmeny(szoveg, hely):
    d = datum(szoveg)
    return {"hatalyba_lepes": d, "megjegyzes": None if d or norm(szoveg) in URES else re.sub(r"\s+", " ", szoveg).strip(), "hely": hely}
