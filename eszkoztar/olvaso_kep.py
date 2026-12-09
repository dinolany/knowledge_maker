"""Kép olvasó OCR-rel (Tesseract, pytesseract). PNG, JPG, TIFF (többoldalas is), BMP; a szkennelt PDF-oldalakat is
ez olvassa. A Tesseract bekezdéseiből bekezdések lesznek; a címsort a sormagasság árulja el (eszkoztar/_cimsor.py).
Minden elem 'bizonyossag' mezője a felismerés átlagos bizonyossága (0-1).

Beállítás: config.json "ocr": {"program": a tesseract.exe útvonala, "nyelv": "hun+eng", "tessdata": a nyelvi
adatok mappája (a projekthez képest is megadható)}.

Korlát: táblázatot nem ismer fel (a cellák bekezdésként jönnek), a betűstílust (félkövér) nem látja.
"""
import os
from pathlib import Path
from statistics import median

from eszkoztar._cimsor import cimsorok_jelolese, torzs_meret
from eszkoztar.elem import CIMKE, Elem

HERE = Path(__file__).resolve().parent.parent


def _tesseract(cfg):
    import pytesseract
    o = cfg.get("ocr", {})
    if o.get("program") and Path(o["program"]).exists():
        pytesseract.pytesseract.tesseract_cmd = o["program"]
    td = Path(o.get("tessdata", "tessdata"))
    td = td if td.is_absolute() else HERE / td
    if td.exists():  # környezeti változóval: a szóközös útvonal sem gond
        os.environ["TESSDATA_PREFIX"] = str(td)
    return pytesseract, o.get("nyelv", "hun+eng"), "--psm 3"


def ocr_kep(kep, cfg, oldal=1):
    """Egy kép (PIL Image) -> elemek."""
    pytesseract, nyelv, beall = _tesseract(cfg)
    d = pytesseract.image_to_data(kep.convert("L"), lang=nyelv, config=beall, output_type=pytesseract.Output.DICT)
    sorok = {}
    for i, szo in enumerate(d["text"]):
        if not szo.strip() or float(d["conf"][i]) < 0:
            continue
        k = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
        sorok.setdefault(k, []).append(i)
    bekezdesek = []
    for (blokk, bek, _), idx in sorted(sorok.items()):
        idx.sort(key=lambda i: d["left"][i])
        sor = {"szoveg": " ".join(d["text"][i] for i in idx), "magassag": median(d["height"][i] for i in idx),
               "conf": [float(d["conf"][i]) for i in idx], "top": min(d["top"][i] for i in idx),
               "bottom": max(d["top"][i] + d["height"][i] for i in idx), "x0": min(d["left"][i] for i in idx)}
        akt = bekezdesek[-1] if bekezdesek else None
        if (akt and akt["kulcs"] == (blokk, bek) and abs(sor["magassag"] - akt["magassag"]) <= 0.25 * akt["magassag"]
                and not CIMKE.match(sor["szoveg"])):
            akt["sorok"].append(sor["szoveg"])
            akt["conf"] += sor["conf"]
            akt["bottom"] = sor["bottom"]
        else:
            bekezdesek.append({**sor, "kulcs": (blokk, bek), "sorok": [sor["szoveg"]]})
    elemek = [Elem("bekezdes", " ".join(b["sorok"]), oldal=oldal, betumeret=float(b["magassag"]),
                   doboz=(b["x0"], b["top"], None, b["bottom"]),
                   bizonyossag=round(sum(b["conf"]) / len(b["conf"]) / 100, 2)) for b in bekezdesek]
    alap = torzs_meret(elemek)
    if alap:
        cimsorok_jelolese(elemek, kulonbseg=0.35 * alap)  # az OCR sormagassága zajos (ékezet, nagybetű)
    return elemek


def olvas(path, cfg):
    from PIL import Image, ImageSequence
    elemek = []
    with Image.open(path) as kep:
        for n, lap in enumerate(ImageSequence.Iterator(kep), start=1):
            elemek += ocr_kep(lap.copy(), cfg, oldal=n)
    return elemek, {"oldal_ismert": True, "oldal_nev": "oldal", "modositva": None}
