"""Folyamatlépések tudáselem kinyerése.

Egy tudáselem = egy folyamat lépéseinek leírása EGYBEN (nem lépésenként külön tudáselem).
A végső, kifejtett választ az agent LLM-je írja meg ebből a leírásból.

Forrásonként egy metódus, a tudaselemek.json "forrasok" listájának neveivel:
  szabalyzat_matrix(doc)  -> csak a tárgyat adja: a mátrix minden sora egy folyamat, amelynek lehetnek lépései
                             (a tudaselemek.json-ban "csak_targy": értéket nem ad)
  folyamatleiras(doc)     -> a "Lépések" fejezet tartalma (bekezdések és táblázatsorok, sorrendben)

Tárgy: ugyanaz, mint a folyamatfelelősnél (szabályzat + folyamat), így a két tudáselem összekapcsolható.

Forma: {"lepesek": ["...", "...", ...]} — a fejezet bekezdései / táblázatsorai sorrendben;
a tudáselem szövege (ertek_szoveg) ugyanez soronként.
"""
import re

from common import norm
from extract import Jelolt, Kinyero

# a folyamatleírás ezen című fejezete tartalmazza a lépéseket (sorszám nélkül, kisbetű/ékezet nem számít)
LEPES_FEJEZETEK = ["lépések", "folyamat lépései", "folyamatlépések", "folyamat leírása", "tevékenységek"]
# a folyamatleírás fejlécének címkéje, amely a folyamat nevét adja (config.json metadata_labels kulcsa)
FEJLEC_FOLYAMAT = "folyamat"
# a szabályzat felelősségi mátrixa: ezekből az oszlopokból ismerjük fel (config.json matrix_columns kulcsai)
MATRIX_OSZLOPOK = ["folyamat", "felelos"]

_SORSZAM = re.compile(r"^\s*(\d+[.)]|[-–•*])\s*")
_SORSZAM_SZAM = re.compile(r"^\s*(\d+)[.)]")
TOLDALEK_MAX = 5  # "osztálynak" = "osztály" + "nak"; de "osztályvezető" nem "osztály" ragozott alakja


def _szo_illik(szo, minta):
    """A szöveg szava a minta ragozott alakja-e (pl. 'osztalynak' ~ 'osztaly', 'csoportot' ~ 'csoport')."""
    return szo.startswith(minta) and len(szo) - len(minta) <= TOLDALEK_MAX


def _emlitett(szavak, ismert):
    """A szövegben (szólista) említett ismert szereplők; a hosszabb megnevezés elsőbbséget kap,
    és egy szó csak egy szereplőhöz tartozhat ('jogi osztályvezető' nem egyben 'jogi osztály' is)."""
    foglalt, out = set(), []
    for minta in sorted(ismert, key=len, reverse=True):
        n = len(minta)
        for i in range(len(szavak) - n + 1):
            hely = set(range(i, i + n))
            if not hely & foglalt and all(_szo_illik(szavak[i + j], minta[j]) for j in range(n)):
                foglalt |= hely
                if minta not in out:
                    out.append(minta)
    return out


class Folyamatlepesek(Kinyero):
    tipus = "folyamatlepesek"

    # ---------- forrásonkénti kinyerés ----------
    def szabalyzat_matrix(self, doc):
        """Csak a tárgyak: a szabályzatban szereplő folyamatok (a lépéseket nem a szabályzat adja)."""
        szab = {"szabalyzat": doc.azonosito or doc.fajl, "szabalyzat_cim": doc.cim}
        return [Jelolt(targy={**szab, "folyamat": sor["folyamat"]}, ertek_szoveg="", hely=sor["_hely"])
                for sor in doc.tablazat_sorok(MATRIX_OSZLOPOK)]

    def folyamatleiras(self, doc):
        nev = doc.fejlec(FEJLEC_FOLYAMAT)
        if not nev:
            return []
        fz = doc.szakasz(*LEPES_FEJEZETEK)
        if fz.cim is None:
            return [Jelolt(targy={"folyamat": nev}, ertek_szoveg="", hely="nincs „Lépések” fejezet")]
        # bekezdésenként egy lépés; lépéstáblázatnál soronként (fejléc nélkül, cellák " | "-vel)
        return [Jelolt(targy={"folyamat": nev}, ertek_szoveg="\n".join(fz.sorok()), hely=fz.hely)]

    # ---------- forma ----------
    def ertelmez(self, szoveg):
        return {"lepesek": [s.strip() for s in szoveg.split("\n") if s.strip()]}

    def azonos(self, a, b):
        """Két leírás azonos, ha a lépések szövege (sorszám, kis/nagybetű, ékezet nélkül) ugyanaz."""
        def kulcs(v):
            return [norm(_SORSZAM.sub("", s)) for s in (v or {}).get("lepesek", [])]
        return kulcs(a) == kulcs(b)

    # ---------- ellenőrzések más tudáselemekkel (tudaselemek.json -> ellenorzesek) ----------
    def szereplok_a_lepesekben(self, vizsgalt, masik, kornyezet):
        """A lépésekben említett szereplők benne vannak-e a folyamat szereplői között (folyamatszereplők tudáselem).

        Melyik szó szereplő? Az, amelyik BÁRMELY folyamat szereplői között előfordul (szerepkör vagy név),
        pl. "Jogi osztály", "Költséghely-gazda". Más szót (pl. "szállító") nem tekintünk szereplőnek.
        Egy találat = egy szereplő, aki a lépésekben szerepel, de ennek a folyamatnak nem szereplője."""
        ismert = {}  # szereplő szavai -> megnevezése, az összes folyamat szereplőiből
        for e in kornyezet["tudaselemek"]:
            if e["tipus"] == masik["tipus"] and e["ertek"]:
                for p in e["ertek"]:
                    for nev in (p.get("szerepkor"), p.get("nev")):
                        if nev and norm(nev):
                            ismert.setdefault(tuple(norm(nev).split()), nev)
        sajat = {tuple(norm(n).split()) for p in masik["ertek"] for n in (p.get("szerepkor"), p.get("nev")) if n}
        talalt = {}  # szereplő -> lépések sorszáma
        for i, lepes in enumerate(vizsgalt["ertek"]["lepesek"], start=1):
            m = _SORSZAM_SZAM.match(lepes)
            sorszam = m.group(1) if m else str(i)
            for szavak in _emlitett(norm(lepes).split(), ismert):
                if szavak not in sajat:
                    talalt.setdefault(szavak, []).append(sorszam)
        szereplok = "; ".join(f"{p['szerep']}: {p.get('szerepkor') or ''}{' (' + p['nev'] + ')' if p.get('nev') else ''}"
                              for p in masik["ertek"])
        return [{"kulcs": " ".join(sz), "szereplo": ismert[sz], "lepesek": ", ".join(lp), "szereplok": szereplok}
                for sz, lp in talalt.items()]

    # ---------- ellenőrzés (riportba) ----------
    def ellenoriz(self, doc, forras, jeloltek):
        if forras == "folyamatleiras":
            return [f"nincs „Lépések” fejezet (keresett címek: {', '.join(LEPES_FEJEZETEK)})"
                    for j in jeloltek if not j.ertek_szoveg]
        return []
