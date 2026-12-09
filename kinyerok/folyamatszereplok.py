"""Folyamatszereplők (résztvevők) tudáselem kinyerése.

Egy tudáselem = egy folyamat összes szereplője, mindegyik a folyamatban betöltött szerepével
(felelős, jóváhagyó, közreműködő, vagy amit a forrás ír).

Forrásonként egy metódus, a tudaselemek.json "forrasok" listájának neveivel:
  szabalyzat_matrix(doc)  -> a felelősségi mátrix sora: Felelős / Jóváhagyó / Közreműködő oszlop
                             (ez a szabályzat definíciója a szereplőkről; üres sor is jelölt: a folyamat létezik)
  folyamatleiras(doc)     -> a folyamatleírás "Szereplők" fejezete: táblázat (Szereplő | Szerep)
                             vagy "Szerep: szereplő" bekezdések

Tárgy: ugyanaz, mint a folyamatfelelősnél és a folyamatlépéseknél (szabályzat + folyamat).

Érték szövege: soronként "Szerep: szereplő(k)", pl.
  Felelős: Jogi osztályvezető (Szabó Eszter)
  Jóváhagyó: Vezérigazgató
Forma: [{"szerep": "felelős", "szerepkor": "Jogi osztályvezető", "nev": "Szabó Eszter"}, ...]
"""
from common import norm
from extract import Jelolt, Kinyero
from kinyerok.folyamatfelelos import parse_persons

# a mátrix szereplő-oszlopai (config.json matrix_columns kulcsai) és a szerep neve
MATRIX_SZEREPEK = {"felelos": "Felelős", "jovahagyo": "Jóváhagyó", "kozremukodo": "Közreműködő"}
# a mátrixot erről ismerjük fel
MATRIX_OSZLOPOK = ["folyamat", "felelos"]
# a folyamatleírás szereplő-fejezetének címei, és a táblázat oszlopai
SZEREPLO_FEJEZETEK = ["szereplők", "résztvevők", "szerepkörök"]
OSZLOP_SZEREPLO = ["szereplő", "résztvevő", "szerepkör", "munkakör"]
OSZLOP_SZEREP = ["szerep", "szerepe", "feladat", "felelősség"]
FEJLEC_FOLYAMAT = "folyamat"

# a szerep egységes neve (normalizált előtag -> név), hogy a források összevethetők legyenek
_SZEREP_NEV = [("felel", "felelős"), ("vegrehajt", "felelős"), ("jovahagy", "jóváhagyó"), ("engedely", "jóváhagyó"),
               ("kozremuk", "közreműködő"), ("bevont", "közreműködő"), ("tajekoztat", "tájékoztatandó")]


def szerep_nev(s):
    n = norm(s)
    return next((nev for elotag, nev in _SZEREP_NEV if n.startswith(elotag)), (s or "").strip().lower())


class Folyamatszereplok(Kinyero):
    tipus = "folyamatszereplok"

    # ---------- forrásonkénti kinyerés ----------
    def szabalyzat_matrix(self, doc):
        szab = {"szabalyzat": doc.azonosito or doc.fajl, "szabalyzat_cim": doc.cim}
        out = []
        for sor in doc.tablazat_sorok(MATRIX_OSZLOPOK):
            sorok = [f"{cimke}: {sor[k]}" for k, cimke in MATRIX_SZEREPEK.items() if sor.get(k)]
            out.append(Jelolt(targy={**szab, "folyamat": sor["folyamat"]}, ertek_szoveg="\n".join(sorok),
                              hely=sor["_hely"]))
        return out

    def folyamatleiras(self, doc):
        nev = doc.fejlec(FEJLEC_FOLYAMAT)
        fz = doc.szakasz(*SZEREPLO_FEJEZETEK) if nev else None
        if not fz:
            return []
        sorok = []
        for t in fz.tablazatok():
            tabla = t.sorok
            fej = [norm(c) for c in tabla[0]]
            i_sz = next((i for i, h in enumerate(fej) if any(norm(o) in h for o in OSZLOP_SZEREPLO)), 0)
            i_r = next((i for i, h in enumerate(fej) if i != i_sz and any(h.startswith(norm(o)) for o in OSZLOP_SZEREP)), 1)
            for r in tabla[1:]:
                if len(r) > max(i_sz, i_r) and r[i_sz].strip():
                    sorok.append(f"{r[i_r].strip() or 'szereplő'}: {r[i_sz].strip()}")
        sorok += [e.szoveg for e in fz.bekezdesek() if ":" in e.szoveg]  # "Jóváhagyó: Vezérigazgató" bekezdések
        return [Jelolt(targy={"folyamat": nev}, ertek_szoveg="\n".join(sorok), hely=fz.hely)]

    # ---------- forma ----------
    def ertelmez(self, szoveg):
        out = []
        for sor in szoveg.split("\n"):
            if ":" not in sor:
                continue
            szerep, kik = sor.split(":", 1)
            out += [{"szerep": szerep_nev(szerep), **p} for p in parse_persons(kik)]
        return out

    def azonos(self, a, b):
        """Ugyanazok a szereplők ugyanabban a szerepben. A személyt a neve azonosítja, ha van, különben a szerepköre."""
        def kulcs(v):
            return {(p["szerep"], norm(p["nev"] or p["szerepkor"] or "")) for p in v or []}
        return kulcs(a) == kulcs(b)

    # ---------- ellenőrzés (riportba) ----------
    def ellenoriz(self, doc, forras, jeloltek):
        if forras == "szabalyzat_matrix":
            return [f"nincs megadva szereplő: {j.targy['folyamat']}" for j in jeloltek if not j.ertek_szoveg]
        return []
