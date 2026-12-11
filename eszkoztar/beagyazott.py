"""Beágyazott tartalom az Office-fájlokban (DOCX, PPTX, XLSX): beillesztett Visio-rajz és képek.

Beágyazott Visio-rajz (Wordbe / PowerPointba / Excelbe objektumként beillesztett ábra, dupla kattintásra Visio
nyílik): a fájlon belül ott van a teljes .vsdx (…/embeddings/*.vsdx). Ezt a Visio-olvasó olvassa
(eszkoztar/olvaso_vsdx.py), az alakzatai és a kapcsolatai az 'abra' területre kerülnek: a Folyamat ábra kinyerő
ugyanúgy látja, mint egy önálló Visio-fájlt.

Kép (PNG, JPG, EMF, WMF, SVG): szerkezet nincs benne, csak a listája (beagyazasok): a --szerkezet kiírja, és a
kinyerő figyelmeztethet, ha egy ábra csak képként van meg. A régi (bináris, .vsd) beágyazás oleObject*.bin: nem
olvassuk, csak a listában jelezzük.
"""
import io
import zipfile

KEP = {".png": "PNG kép", ".jpg": "JPG kép", ".jpeg": "JPG kép", ".gif": "GIF kép", ".bmp": "BMP kép",
       ".emf": "EMF vektoros kép", ".wmf": "WMF vektoros kép", ".svg": "SVG vektoros kép", ".tif": "TIFF kép",
       ".tiff": "TIFF kép"}
MAPPAK = ("word/", "ppt/", "xl/")


def beagyazasok(path, cfg):
    """-> (elemek: a beágyazott Visio-rajzok alakzatai és kapcsolatai, lista: [{"nev", "tipus"}])."""
    from eszkoztar.olvaso_vsdx import olvas as vsdx_olvas
    elemek, lista = [], []
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        return [], []
    with z:
        for i, nev in enumerate(sorted(n for n in z.namelist() if n.startswith(MAPPAK))):
            kis = nev.lower()
            if "/embeddings/" in kis and kis.endswith(".vsdx"):
                lista.append({"nev": nev, "tipus": "beágyazott Visio-rajz"})
                try:
                    ves, _ = vsdx_olvas(io.BytesIO(z.read(nev)), cfg)
                except Exception:  # sérült beágyazás: kimarad
                    continue
                for e in ves:
                    if e.tipus in ("alakzat", "kapcsolat") or (e.tipus == "bekezdes" and e.alakzat_tipus == "sav"):
                        e.terulet = "abra"
                        # több beágyazott rajz, több lap: az azonosítók ne ütközzenek; az oldal a befogadó
                        # dokumentumé (a Visio lapszáma ott nem értelmes)
                        elo = f"b{i}.{e.oldal}:"
                        e.azonosito = elo + e.azonosito if e.azonosito else e.azonosito
                        if e.tipus == "kapcsolat":
                            e.forras_id = elo + e.forras_id if e.forras_id else None
                            e.cel_id = elo + e.cel_id if e.cel_id else None
                        e.oldal = None
                        elemek.append(e)
            elif "/embeddings/" in kis:
                lista.append({"nev": nev, "tipus": "beágyazott objektum (nem olvasott, pl. régi .vsd)"})
            elif "/media/" in kis:
                ext = kis[kis.rfind("."):]
                if ext in KEP:
                    lista.append({"nev": nev, "tipus": KEP[ext]})
    return elemek, lista
