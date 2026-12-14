"""Közös szövegkezelés: normalizálás, tokenizálás, determinisztikus szóillesztés.

Magyar szövegre nincs megbízható stemmer a standard libben, ezért egyszerű,
kiszámítható szabályokat használunk:
  - kisbetű + ékezet eltávolítása ("Beszerzési" -> "beszerzesi")
  - két szó egyezik, ha azonosak, vagy az egyik a másik eleje (min. 4 karakter),
    vagy az első 6 karakterük megegyezik ("beszerzest" ~ "beszerzesi").
Ez lefedi a ragozást és az összetett szavakat ("incidenskezeles" ~ "incidens").
"""
import os
import re
import unicodedata
from pathlib import Path

STOP = set("""
a az es s is ki kik kinek kit kie mi mit mik mikor hogyan hol hova honnan meddig
mennyi hany melyik mely milyen van vannak volt lesz nem egy ez ezt ezek ennek annak
azt arra erre kell kellene lehet kerem szeretnem tudni tudod mondd meg el be ha akkor
vagy de hogy mert szerint alapjan eseten soran illetve valamint vagyis on te en
""".split())

PREFIX_LEN = 6


# ---------- hosszú útvonalak (Windows) ----------
# A Windows alapból 260 karakternél elakad (MAX_PATH), és a LongPathsEnabled beállítás céges gépen gyakran ki van
# kapcsolva. A \\?\ előtagú („kiterjesztett”) útvonalra ez a korlát nem vonatkozik: a fájlokat így nyitjuk meg.
# Az adatbázisba, a riportba és a kijelzésbe az előtag nélküli útvonal kerül (sima_ut).
_ELO, _ELO_UNC = "\\\\?\\", "\\\\?\\UNC\\"


def hosszu_ut(p):
    r"""Az útvonal a hosszú (\\?\ előtagú) formában, abszolútként; Windowson kívül változatlan. None -> None."""
    if p is None:
        return None
    if os.name != "nt":
        return Path(p)
    s = str(p)
    if s.startswith(_ELO):
        return Path(s)
    s = os.path.abspath(s)
    return Path(_ELO_UNC + s[2:] if s.startswith("\\\\") else _ELO + s)


def sima_ut(p):
    r"""Az útvonal előtag nélkül (kijelzéshez, összevetéshez): \\?\C:\x -> C:\x, \\?\UNC\szerver\x -> \\szerver\x."""
    s = str(p)
    if s.startswith(_ELO_UNC):
        return "\\\\" + s[len(_ELO_UNC):]
    return s[len(_ELO):] if s.startswith(_ELO) else s


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def tokens(s: str) -> list[str]:
    return [t for t in norm(s).split() if t not in STOP and len(t) > 1]


def prefix(t: str, n: int = PREFIX_LEN) -> str:
    return t if len(t) <= n else t[:n]


def tok_match(a: str, b: str) -> bool:
    if a == b:
        return True
    if len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a)):
        return True
    return len(a) >= PREFIX_LEN and len(b) >= PREFIX_LEN and a[:PREFIX_LEN] == b[:PREFIX_LEN]


def any_match(t: str, pool) -> bool:
    return any(tok_match(t, p) for p in pool)
