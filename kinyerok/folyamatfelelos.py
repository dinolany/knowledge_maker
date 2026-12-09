"""Folyamatfelelős tudáselem kinyerése.

Forrásonként egy metódus, a tudaselemek.json "forrasok" listájának neveivel:
  szabalyzat_matrix(doc)  -> a felelősségi mátrix "Felelős" oszlopa (üres cella is jelölt: a folyamat létezik)
  folyamatleiras(doc)     -> a fejléc "Folyamat:" + "Folyamatgazda:" sora, és ha van, a dokumentum mátrixa

Tárgy (tudaselemek.json -> targy): {"szabalyzat", "szabalyzat_cim", "folyamat"}.
  A szabályzat mátrixa a teljes kulcsot megadja (szabályzat + folyamat) -> ez hozza létre a tudáselemet.
  A folyamatleírás nem tudja, melyik szabályzathoz tartozik -> csak a folyamat nevét adja, azon párosítjuk.

Forma: egy vagy több személy, mindegyik {szerepkor, nev}.
  "Pénzügyi csoportvezető (Tóth Gábor)" -> szerepkör + név
  "Kiss Dániel"                         -> csak név
  "Gazdasági igazgató"                  -> csak szerepkör
  több személy elválasztója: ';', új sor, ' és ', '/'
"""
import re

from common import norm
from extract import Jelolt, Kinyero

_PAREN = re.compile(r"^(.*?)\s*\(([^()]*)\)\s*$")
_NAME_WORD = re.compile(r"^(dr\.?|[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+(-[A-ZÁÉÍÓÖŐÚÜŰ][a-záéíóöőúüű]+)?)$", re.I)
_SPLIT = re.compile(r"\s*(?:;|\n| és |/)\s*")

# a táblázat ezen oszlopai kellenek (a config.json matrix_columns kulcsai)
MATRIX_OSZLOPOK = ["folyamat", "felelos"]
# a folyamatleírás fejlécének címkéi (a config.json metadata_labels kulcsai)
FEJLEC_FOLYAMAT, FEJLEC_FELELOS = "folyamat", "felelos"


class Folyamatfelelos(Kinyero):
    tipus = "folyamatfelelos"

    # ---------- forrásonkénti kinyerés ----------
    def szabalyzat_matrix(self, doc):
        szab = {"szabalyzat": doc.azonosito or doc.fajl, "szabalyzat_cim": doc.cim}
        return [Jelolt(targy={**szab, "folyamat": sor["folyamat"]}, ertek_szoveg=sor["felelos"], hely=sor["_hely"])
                for sor in doc.tablazat_sorok(MATRIX_OSZLOPOK)]

    def folyamatleiras(self, doc):
        out = []
        nev = doc.fejlec(FEJLEC_FOLYAMAT)
        if nev:
            out.append(Jelolt(targy={"folyamat": nev}, ertek_szoveg=doc.fejlec(FEJLEC_FELELOS) or "", hely="fejléc"))
        out += [Jelolt(targy={"folyamat": sor["folyamat"]}, ertek_szoveg=sor["felelos"], hely=sor["_hely"])
                for sor in doc.tablazat_sorok(MATRIX_OSZLOPOK)]  # ha a folyamatleírásban is van mátrix
        return out

    # ---------- forma ----------
    def ertelmez(self, szoveg):
        return parse_persons(szoveg)

    def azonos(self, a, b):
        return same_persons(a, b)

    # ---------- ellenőrzések más tudáselemekkel (tudaselemek.json -> ellenorzesek) ----------
    def felelos_a_szereplok_kozott(self, vizsgalt, masik, kornyezet):
        """A folyamatfelelős megegyezik-e a folyamatszereplők között 'felelős' szerepben megadottal."""
        felelosok = [{"szerepkor": p.get("szerepkor"), "nev": p.get("nev")} for p in masik["ertek"]
                     if p.get("szerep") == "felelős"]
        if not felelosok:
            return [{"kulcs": "nincs", "problema": "a szereplők között nincs felelős szerepű szereplő"}]
        if not same_persons(vizsgalt["ertek"], felelosok):
            szoveg = "; ".join(f"{p['szerepkor'] or ''}{' (' + p['nev'] + ')' if p['nev'] else ''}" for p in felelosok)
            return [{"kulcs": "elter", "problema": f"a szereplők között más a felelős: {szoveg}"}]
        return []

    # ---------- ellenőrzés (riportba) ----------
    def ellenoriz(self, doc, forras, jeloltek):
        w = []
        if forras == "szabalyzat_matrix":
            if not jeloltek:
                w.append("nem található felelősségi mátrix (folyamat + felelős oszlopú táblázat)")
            w += [f"üres felelős: {j.targy['folyamat']}" for j in jeloltek if not j.ertek_szoveg.strip()]
        elif forras == "folyamatleiras" and not jeloltek:
            w.append("folyamatleírás, de nincs benne folyamat (fejléc 'Folyamat:' sor vagy mátrix táblázat)")
        return w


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
