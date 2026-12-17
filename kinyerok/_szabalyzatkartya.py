"""SZABÁLYZATKÁRTYA — egy hivatkozott szabályzat (SZ, UT, IE) egy kártya, bárhány szabályzat hivatkozik rá.

A merge lépésben fut (tudas.py _kartyak, a kinyerés és a feloldás után), ugyanúgy, mint a kontaktkártya. Csak a kész
tudáselemekből dolgozik, az eredménye az adatbázis entitas_kartya táblájába kerül; a gráf csak kirajzolja.

  MIBŐL       a „Hivatkozások és kapcsolatok” fejezet pontjai (kinyerok/birkapcsolat.py); a mellékletek közül a „szabályzat” fajtájúak
              (kinyerok/birmelleklet.py)
  AZONOSSÁG   ugyanaz a KÓD = ugyanaz a szabályzat: azonos(). Elválasztó, kis- és nagybetű, vezető nulla nem számít
              („UT-034” = „UT_34” = „ut 34”). A név, a link és minden más nem számít
  KÜLSŐ       jogszabály és kollektív szerződés: külön kártya, az azonosságuk: kinyerok/_egyezes.py kulso_dokumentumok()
  OBJEKTUM    ha ilyen kódú mappa van a források között, a kártya ahhoz az objektumhoz van kötve; ha nincs, az nem hiba
"""
from eszkoztar.objektumlista import kod_kulcs, objektum_nev

from common import norm


def azonos(a, b):
    """Két szabályzatkód ugyanaz-e."""
    return kod_kulcs(a) == kod_kulcs(b)


def sajat_kod(kod, szabalyzat):
    """A szabályzat a saját kódjára hivatkozik-e; a kód folytatása is az övé: az SZ-008-ban az „SZ-008-1” nem másik szabályzat."""
    sajat = kod_kulcs(szabalyzat["azonosito"] or "")
    return bool(sajat) and f"{kod_kulcs(kod)} ".startswith(sajat + " ")


def _hivatkozasok(ertek):
    """Egy tudáselem hivatkozásai más szabályzatokra: [(kód, megnevezés, link, hogyan hivatkozik rá)]."""
    if "kapcsolodok" in ertek:
        return [(k["kod"], None, ertek.get("url") if len(ertek["kapcsolodok"]) == 1 else None, "kapcsolódó") for k in ertek["kapcsolodok"] or [] if k["kod"]]
    return [(ertek["hivatkozott"], ertek.get("megnevezes"), ertek.get("url"), "melléklete")] if ertek.get("hivatkozott") else []


class Szabalyzatkartya:
    """A kinyerő mellé öröklendő: class Birmelleklet(Szabalyzatkartya, Kinyero)."""
    KARTYA_KORNYEZET = True  # a kartyak() megkapja a szabályzatok listáját is

    def kartyak(self, elemek, kornyezet):
        kartyak = []
        for e in elemek:
            for kod, nev, url, hogyan in _hivatkozasok(e["ertek"] or {}):
                k = next((k for k in kartyak if azonos(k["kod"], kod)), None)
                if k is None:
                    o = next((o for o in kornyezet["szabalyzatok"] if o["azonosito"] and azonos(o["azonosito"], kod)), None)
                    k = {"kod": kod, "objektum": o, "nev": None, "url": None, "hivatkozok": []}
                    kartyak.append(k)
                k["nev"], k["url"] = k["nev"] or nev, k["url"] or url
                k["hivatkozok"].append({"tudaselem": e["tudaselem"], "szabalyzat": e["folyamat"], "hogyan": hogyan, "kod": kod})
        return [{"kulcs": f"szabalyzat:{kod_kulcs(k['kod'])}", "megnevezes": _megnevezes(k),
                 "adatok": {"kod": k["kod"], "szabalyzat": k["objektum"]["kulcs"] if k["objektum"] else None, "url": k["url"],
                            "hivatkozok": k["hivatkozok"]}} for k in kartyak] + _kulso_kartyak(elemek), []


def _kulso_kartyak(elemek):
    kartyak = {}
    for e in elemek:
        for d in (e["ertek"] or {}).get("kulso") or []:
            k = kartyak.setdefault(d["kulcs"], {"kulcs": d["kulcs"], "megnevezes": d["nev"], "adatok": {"kulso": True, "hivatkozok": []}})
            k["adatok"]["hivatkozok"].append({"tudaselem": e["tudaselem"], "szabalyzat": e["folyamat"], "hogyan": "kapcsolódó", "kod": d["kulcs"]})
    return list(kartyak.values())


def _megnevezes(k):
    if k["objektum"]:
        return objektum_nev(k["objektum"])
    return k["nev"] if k["nev"] and norm(k["nev"]).startswith(norm(k["kod"])) else " ".join(x for x in (k["kod"], k["nev"]) if x)
