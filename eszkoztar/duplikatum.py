"""Duplikátumok: ugyanaz a tartalom több fájlban (pl. Word + PDF-export, „másolat” a forrásmappában).

A forrásmappába mindenki mindent betesz, így gyakori, hogy ugyanaz a dokumentum több formátumban vagy több helyen is
ott van. Ilyenkor csak EGYET dolgozunk fel: azt, amelyiket a legkönnyebb (legpontosabban) olvasni.

  1. beolvasáskor (extract.py): minden dokumentum szövegéből TARTALMI UJJLENYOMAT (MinHash a szópárokból: a
     sortörés, az oldaltörés, az élőfej ismétlődése, a formátum nem számít) és az OLVASHATÓSÁG rangja
  2. a tudásbázis építésekor (tudas.py resolve): a legalább HASONLOSAG-ban azonos szövegű dokumentumok egy csoport
     (mindegy, hol vannak és mi a nevük); csoportonként az marad, amelyik
        a legkönnyebben olvasható (OLVASHATOSAG) > a frissebb > a folyamat mappájában lévő > a rövidebb útvonalú;
     a többi DUPLIKÁTUM: az adatbázisban megmarad (forrasdokumentum.duplikatum = a megtartott fájl), de a jelöltjei
     nem számítanak (nem lesz belőlük tudáselem, eltérés, hiba).
A rövid szöveg (MIN_SZO szónál kevesebb, pl. üres sablon) nem kap ujjlenyomatot: azt nem tekintjük duplikátumnak.
KÜLÖN VÁLTOZAT, nem duplikátum: ha mindkét dokumentum magában hordozza a dátumát (a fejlécben, nem a fájl
metaadatából) vagy a verziószámát, és ezek eltérnek. Egy régi változat szövege lehet 90% felett azonos (csak egy
név más), de az eltérését jelezni kell; a Word és a PDF-exportja viszont ugyanazt a fejlécdátumot hordozza.
"""
import re
import zlib

from common import norm

# Olvashatóság: kisebb = könnyebb. A szerkezet a fájlban van (cella, bekezdés, címsorstílus) vs. helyzetből /
# képből kell visszarakni.
OLVASHATOSAG = {"xlsx": 1, "docx": 2, "html": 3, "pptx": 4, "vsdx": 4, "pdf": 5, "kep": 6}
OCR_RANG = 6           # a szkennelt (OCR-rel olvasott) PDF olyan, mint a kép
HASONLOSAG = 0.9       # ennyi (becsült Jaccard a szópárokon) felett ugyanaz a tartalom
HOSSZ_ARANY = 0.8      # és a rövidebb legalább ennyi a hosszabb szószámának (egy kivonat nem duplikátum)
MIN_SZO = 30
PERM = 64              # a MinHash hossza
SAVOK = 16             # LSH: a gyors jelöltkereséshez (PERM / SAVOK érték egy sávban)
_P = (1 << 61) - 1
_EGYUTTHATOK = [((i * 0x9E3779B97F4A7C15 + 1) % _P | 1, (i * 0xC2B2AE3D27D4EB4F + 7) % _P) for i in range(PERM)]
_SZO = re.compile(r"\w+")


def olvashatosag(doc):
    """A dokumentum olvashatósági rangja (1 = legkönnyebb)."""
    if getattr(doc, "ocr_oldalak", None):
        return OCR_RANG
    return OLVASHATOSAG.get(doc.formatum, 5)


def ujjlenyomat(doc):
    """{"minhash": [...], "szavak": n} a dokumentum teljes szövegéből (élőfej, élőláb is), vagy None (rövid)."""
    szavak = []
    for e in doc._elemek:
        szavak += _SZO.findall(norm(e.szoveg or ""))
    if len(szavak) < MIN_SZO:
        return None
    parok = {zlib.crc32(f"{a} {b}".encode()) for a, b in zip(szavak, szavak[1:])}
    return {"minhash": [min((a * x + b) % _P for x in parok) for a, b in _EGYUTTHATOK], "szavak": len(szavak)}


def hasonlosag(a, b):
    """Két ujjlenyomat becsült hasonlósága (0..1)."""
    return sum(x == y for x, y in zip(a["minhash"], b["minhash"])) / PERM


def _datum_kulcs(d):
    return re.sub(r"\D", "", d or "")


def _kulon_valtozat(x, y):
    """A két dokumentum a saját fejléce szerint két különböző változat (más dátum vagy más verziószám)."""
    if x.get("datum_fejlecbol") and y.get("datum_fejlecbol") and _datum_kulcs(x["datum"]) != _datum_kulcs(y["datum"]):
        return True
    vx, vy = (x.get("verzio") or "").strip(), (y.get("verzio") or "").strip()
    return bool(vx and vy and vx != vy)


def duplikatumok(dokumentumok):
    """dokumentumok: [{"fajl", "ujj": ujjlenyomat | None, "rang", "datum", "mappaban": a folyamat mappájában van-e,
    "datum_fejlecbol": a dátum a dokumentum fejlécéből jön-e, "verzio"}] -> {duplikátum fájl: megtartott fájl}."""
    docs = [d for d in dokumentumok if d.get("ujj")]
    sor = PERM // SAVOK
    vodrok = {}
    for i, d in enumerate(docs):
        for s in range(SAVOK):
            vodrok.setdefault((s, tuple(d["ujj"]["minhash"][s * sor:(s + 1) * sor])), []).append(i)
    szulo = list(range(len(docs)))

    def gyoker(i):
        while szulo[i] != i:
            szulo[i] = szulo[szulo[i]]
            i = szulo[i]
        return i
    vizsgalt = set()
    for tagok in vodrok.values():
        for x in range(len(tagok)):
            for y in range(x + 1, len(tagok)):
                i, j = tagok[x], tagok[y]
                if (i, j) in vizsgalt:
                    continue
                vizsgalt.add((i, j))
                a, b = docs[i]["ujj"], docs[j]["ujj"]
                if _kulon_valtozat(docs[i], docs[j]):
                    continue
                if (min(a["szavak"], b["szavak"]) >= HOSSZ_ARANY * max(a["szavak"], b["szavak"])
                        and hasonlosag(a, b) >= HASONLOSAG):
                    szulo[gyoker(i)] = gyoker(j)
    csoportok = {}
    for i in range(len(docs)):
        csoportok.setdefault(gyoker(i), []).append(docs[i])
    out = {}
    for cs in csoportok.values():
        if len(cs) < 2:
            continue
        # a legkönnyebben olvasható > a frissebb > a folyamat mappájában lévő > a rövidebb útvonal > betűrend
        cs.sort(key=lambda d: (d["rang"], -int(_datum_kulcs(d["datum"]) or 0), not d.get("mappaban"),
                               len(d["fajl"]), d["fajl"]))
        out.update({d["fajl"]: cs[0]["fajl"] for d in cs[1:]})
    return out
