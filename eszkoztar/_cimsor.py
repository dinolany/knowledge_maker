"""Címsorfelismerés betűméretből (PDF, kép): ahol nincs stílus, a méret és a félkövérség árulja el a címet."""
from collections import Counter

from eszkoztar.elem import CIMKE

_ZARO = (".", ",", ";", ":")


def torzs_meret(bekezdesek):
    """A törzsszöveg mérete: a leggyakoribb méret, a szöveg hosszával súlyozva."""
    c = Counter()
    for e in bekezdesek:
        if e.betumeret:
            c[round(e.betumeret * 2) / 2] += len(e.szoveg)
    return c.most_common(1)[0][0] if c else None


def cimsorok_jelolese(elemek, kulonbseg=1.5, max_hossz=120):
    """A bekezdésekből címsor lesz, ha rövid, nem mondatvégi írásjellel zárul, és a törzsnél legalább
    'kulonbseg' ponttal nagyobb, vagy azonos méretű, de félkövér ('Címke: érték' sor soha nem cím). Szint a méret szerint (nagyobb = magasabb);
    ha a legnagyobb méretű címsor egyetlen, és a dokumentum legelején áll, az a dokumentumcím (0. szint)."""
    torzs = [e for e in elemek if e.terulet == "torzs" and e.tipus == "bekezdes"]
    alap = torzs_meret(torzs)
    if alap is None:
        return
    cimek = []
    for e in torzs:
        sz = e.szoveg.rstrip()
        if not sz or len(sz) > max_hossz or sz.endswith(_ZARO) or not e.betumeret or CIMKE.match(sz):
            continue
        if e.betumeret >= alap + kulonbseg or (e.felkover and e.betumeret >= alap - 0.5):
            cimek.append(e)
    meretek = sorted({round(e.betumeret * 2) / 2 for e in cimek}, reverse=True)
    for e in cimek:
        e.tipus, e.szint, e.lista = "cimsor", meretek.index(round(e.betumeret * 2) / 2) + 1, None
    legnagyobb = [e for e in cimek if e.szint == 1]
    if len(legnagyobb) == 1 and legnagyobb[0] is torzs[0]:
        legnagyobb[0].szint = 0
        for e in cimek:
            if e is not legnagyobb[0]:
                e.szint -= 1
