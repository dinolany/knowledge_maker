"""Közös segédfüggvények: szerepkör és személy egy cella szövegéből, és az összevetésük.

  "Pénzügyi csoportvezető (Tóth Gábor)" -> szerepkör + név
  "Kiss Dániel"                         -> csak név
  "Gazdasági igazgató"                  -> csak szerepkör
  több személy elválasztója: ';', új sor, ' és ', '/'
"""
import re

from common import norm
from kinyerok._sablon import kicsi, nagy

_PAREN = re.compile(r"^(.*?)\s*\(([^()]*)\)\s*$")
_NAME_WORD = re.compile(r"^(dr\.?|[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+(-[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+)?)$", re.I)
_SPLIT = re.compile(r"\s*(?:;|\n| és |/)\s*")
# ha egy megnevezésben ilyen szó van, az csoport / szervezeti egység / postafiók, nem személynév (pl. „Service Desk”)
CSOPORT_SZAVAK = ["desk", "servicedesk", "helpdesk", "service", "support", "board", "team", "csapat", "csoport",
                  "osztály", "főosztály", "részleg", "iroda", "központ", "igazgatóság", "bizottság", "ügyfélszolgálat",
                  "titkárság", "group", "center", "centre", "office", "unit", "department", "admin", "info"]
_CSOPORT = {norm(c) for c in CSOPORT_SZAVAK}


def _looks_like_name(s):
    words = s.split()
    if not 2 <= len(words) <= 4 or any(norm(w) in _CSOPORT for w in words):
        return False
    return all(_NAME_WORD.match(w) and (w[0].isupper() or w.lower().startswith("dr")) for w in words)


def parse_persons(text):
    """Cella szövege -> [{"szerepkor": ..., "nev": ...}]."""
    out = []
    for part in _SPLIT.split((text or "").strip()):
        part = part.strip(" ,.")
        if not part:
            continue
        m = _PAREN.match(part)
        if m and _looks_like_name(m.group(2)):
            out.append({"szerepkor": m.group(1).strip() or None, "nev": m.group(2).strip()})
        elif _looks_like_name(part):
            out.append({"szerepkor": None, "nev": part})
        else:
            out.append({"szerepkor": part, "nev": None})
    return out


ALTALANOS_SZEREP = "résztvevő"  # ez a szerep nem mond semmit a felelősségről: nem mond ellent a konkrét szerepnek


def szemely_elteresek(a, b, a_nev="a tudáselem", b_nev="a másik forrás", szerep=False):
    """Két személylista különbségei, súlyossággal: [{"sulyossag": "kicsi" | "nagy", "leiras": ...}].
    Személyenként párosít: előbb a SZEREPKÖR szerint, ha nincs ilyen, a NÉV szerint.
      szerepkör egyezik, a név más                  -> kicsi (a név csak kiegészítő adat)
      szerepkör egyezik, az egyikben nincs név      -> nem eltérés
      a név egyezik, a szerepkör (pozíció) más      -> kicsi
      se a szerepkör, se a név nincs meg a másikban -> nagy
      szerep=True: a szerep (felelős, jóváhagyó, ...) is számít, ha mindkét forrás megadja (és nem „résztvevő”) -> kicsi
    Üres lista: azonosak. Az eltérések a sablon kinyerő nagy() / kicsi() alakjában (kinyerok/_sablon.py)."""
    out, b_maradek = [], list(b or [])

    def kulcs(p, m):
        return norm(p.get(m) or "")

    for pa in a or []:
        pb = next((x for x in b_maradek if kulcs(pa, "szerepkor") and kulcs(x, "szerepkor") == kulcs(pa, "szerepkor")), None)
        if pb is not None:
            if kulcs(pa, "nev") and kulcs(pb, "nev") and kulcs(pa, "nev") != kulcs(pb, "nev"):
                out.append(kicsi(f"„{pa['szerepkor']}”: más személy ({a_nev}: {pa['nev']}, {b_nev}: {pb['nev']})"))
        else:
            pb = next((x for x in b_maradek if kulcs(pa, "nev") and kulcs(x, "nev") == kulcs(pa, "nev")), None)
            if pb is not None and kulcs(pa, "szerepkor") != kulcs(pb, "szerepkor"):
                out.append(kicsi(f"„{pa['nev']}”: más a szerepköre ({a_nev}: {pa.get('szerepkor') or '—'}, "
                                 f"{b_nev}: {pb.get('szerepkor') or '—'})"))
            elif pb is None:
                out.append(nagy(f"„{megnevezes(pa)}” csak {a_nev} szerint szerepel, {b_nev} szerint se a szerepköre, "
                                f"se a neve nincs meg"))
                continue
        b_maradek.remove(pb)
        sa, sb = pa.get("szerep"), pb.get("szerep")
        if szerep and sa and sb and ALTALANOS_SZEREP not in (sa, sb) and sa != sb:
            out.append(kicsi(f"„{megnevezes(pa)}”: más a szerepe ({a_nev}: {sa}, {b_nev}: {sb})"))
    for pb in b_maradek:
        out.append(nagy(f"„{megnevezes(pb)}” csak {b_nev} szerint szerepel, {a_nev} szerint se a szerepköre, "
                        f"se a neve nincs meg"))
    return out


def szerepkor_kulcs(p):
    """A szereplő azonosítója: a szerepköre. Ha a forrás csak személynevet ad, kénytelenek vagyunk azt használni."""
    return norm(p.get("szerepkor") or p.get("nev") or "")


def megnevezes(p):
    """'Szerepkör (Név)' alak a hibaszövegekhez."""
    return f"{p.get('szerepkor') or ''}{' (' + p['nev'] + ')' if p.get('nev') else ''}".strip()
