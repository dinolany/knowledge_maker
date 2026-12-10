"""Közös segédfüggvények: szerepkör és személy egy cella szövegéből, és az összevetésük.

  "Pénzügyi csoportvezető (Tóth Gábor)" -> szerepkör + név
  "Kiss Dániel"                         -> csak név
  "Gazdasági igazgató"                  -> csak szerepkör
  több személy elválasztója: ';', új sor, ' és ', '/'
"""
import re

from common import norm

_PAREN = re.compile(r"^(.*?)\s*\(([^()]*)\)\s*$")
_NAME_WORD = re.compile(r"^(dr\.?|[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+(-[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+)?)$", re.I)
_SPLIT = re.compile(r"\s*(?:;|\n| és |/)\s*")


def _looks_like_name(s):
    words = s.split()
    if not 2 <= len(words) <= 4:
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


def same_persons(a, b):
    """Ugyanazokat jelöli-e: ha mindkettőben vannak nevek, a nevek számítanak, különben a szerepkörök."""
    na = {norm(p["nev"]) for p in a if p["nev"]}
    nb = {norm(p["nev"]) for p in b if p["nev"]}
    if na and nb:
        return na == nb
    return {norm(p["szerepkor"] or "") for p in a} == {norm(p["szerepkor"] or "") for p in b}


def szerepkor_kulcs(p):
    """A szereplő azonosítója: a szerepköre. Ha a forrás csak személynevet ad, kénytelenek vagyunk azt használni."""
    return norm(p.get("szerepkor") or p.get("nev") or "")


def megnevezes(p):
    """'Szerepkör (Név)' alak a hibaszövegekhez."""
    return f"{p.get('szerepkor') or ''}{' (' + p['nev'] + ')' if p.get('nev') else ''}".strip()
