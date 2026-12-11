"""Közös rész: RACI-mátrix felismerése egy dokumentum táblázataiban (Excel, Word, PDF, HTML).

RACI-mátrix: a sorok a tevékenységek (lépések), az oszlopok a szerepkörök, a cellákban R / A / C / I betűk
(akár több is: „A/R”, „R, C”). A fejlécsor a betűs sorok fölötti sor (a szerepkörök nevei); a tevékenység oszlopa az
első olyan oszlop, amelyben nem betűk, hanem szöveg áll.
"""
import re

BETU = re.compile(r"^\s*[RACI](\s*[,/;+]?\s*[RACI])*\s*$")  # "R", "A/R", "R, C", "AR"
MIN_BETU = 2  # ennyi RACI-betűs cella kell ahhoz, hogy a táblázatot RACI-mátrixnak tekintsük
SORREND = "RACI"


def betuk(cella):
    """A cella RACI-betűi sorrendben, ismétlés nélkül ("A/R" -> "RA"); nem RACI-cella: ""."""
    return "".join(b for b in SORREND if b in cella.upper()) if cella and BETU.match(cella) else ""


def matrixok(doc):
    """A dokumentum RACI-mátrixai: [(táblázat-elem, [(tevékenység, {szerepkör: betűk})])], a sorok sorrendjében."""
    out = []
    for t in doc.elemek():
        if t.tipus != "tablazat" or not t.sorok:
            continue
        sorok = t.sorok
        betus = [i for i, r in enumerate(sorok) if any(betuk(c) for c in r)]
        if sum(1 for r in sorok for c in r if betuk(c)) < MIN_BETU or not betus or betus[0] == 0:
            continue
        fej = sorok[betus[0] - 1]
        szerep_osz = sorted({j for i in betus for j, c in enumerate(sorok[i]) if betuk(c)})
        tev_osz = next((j for j in range(len(fej)) if j not in szerep_osz
                        and any(j < len(sorok[i]) and sorok[i][j].strip() for i in betus)), None)
        if tev_osz is None:
            continue
        sorlista = []
        for i in range(betus[0], len(sorok)):
            r = sorok[i]
            tev = r[tev_osz].strip() if tev_osz < len(r) else ""
            if not tev:
                continue
            kiosztas = {fej[j].strip(): betuk(r[j]) for j in szerep_osz
                        if j < len(r) and j < len(fej) and fej[j].strip() and betuk(r[j])}
            sorlista.append((tev, kiosztas))
        if sorlista:
            out.append((t, sorlista))
    return out
