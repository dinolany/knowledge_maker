"""PDF olvasó (pdfplumber). Oldalanként a szavakból sorokat, a sorokból bekezdéseket épít; a vonalas táblázatokat
táblázatként adja. A címsort a betűméret és a félkövérség alapján ismeri fel (eszkoztar/_cimsor.py).
Az oldal tetején / alján lévő sáv élőfej / élőláb (config.json pdf.elofej_sav / elolab_sav, az oldalmagasság aránya).
Szkennelt oldal (nincs rajta szöveg): OCR (eszkoztar/olvaso_kep.py), ha a "kep" formátum be van kapcsolva és
elérhető; különben az oldal kimarad, és a riport jelzi.

Korlát: a vonal nélküli (csak szóközökkel igazított) táblázat bekezdésekként jelenik meg.
"""
import re

from eszkoztar._cimsor import cimsorok_jelolese
from eszkoztar.elem import CIMKE, Elem
from eszkoztar.formatumok import hasznalhato

JEL = re.compile(r"^\s*[•\-–▪●*]\s+")
FELSOROLAS = re.compile(r"^\s*([•\-–▪●*]|\d+[.)]|[a-z]\))\s+")


def _felkover(fontname):
    f = (fontname or "").lower()
    return any(x in f for x in ("bold", "black", "heavy", "semibold"))


def _sorok(szavak):
    """Szavak -> sorok: {szoveg, top, bottom, x0, meret, felkover, betutipus}."""
    sorok = []
    for w in sorted(szavak, key=lambda w: (round(w["top"]), w["x0"])):
        s = sorok[-1] if sorok else None
        if s and abs(w["top"] - s["top"]) <= max(2.0, 0.3 * w["size"]):
            s["szavak"].append(w)
        else:
            sorok.append({"top": w["top"], "szavak": [w]})
    out = []
    for s in sorok:
        ws = sorted(s["szavak"], key=lambda w: w["x0"])
        out.append({"szoveg": " ".join(w["text"] for w in ws), "top": min(w["top"] for w in ws),
                    "bottom": max(w["bottom"] for w in ws), "x0": ws[0]["x0"], "x1": ws[-1]["x1"], "meret": max(w["size"] for w in ws),
                    "felkover": all(_felkover(w["fontname"]) for w in ws), "betutipus": ws[0]["fontname"]})
    return out


def _bekezdesek(sorok, oldal):
    """Egymás alatti, azonos méretű és vastagságú, sűrűn szedett sorok egy bekezdés. Új bekezdést kezd:
    a felsorolásjel, a 'Címke: érték' sor, és ha az előző sor rövid volt (nem ért ki a sor végéig)."""
    out, akt = [], None
    szeles = max((s["x1"] for s in sorok), default=0)
    for s in sorok:
        uj = (akt is None or abs(s["meret"] - akt["meret"]) > 0.5 or s["felkover"] != akt["felkover"]
              or s["top"] - akt["bottom"] > 0.6 * s["meret"] or FELSOROLAS.match(s["szoveg"])
              or CIMKE.match(s["szoveg"]) or akt["utolso_x1"] < szeles - 0.25 * (szeles - akt["x0"]))
        if uj:
            akt = {**s, "sorok": [s["szoveg"]], "lista": 0 if FELSOROLAS.match(s["szoveg"]) else None, "utolso_x1": s["x1"]}
            out.append(akt)
        else:
            akt["sorok"].append(s["szoveg"])
            akt["bottom"], akt["utolso_x1"] = s["bottom"], s["x1"]
    for b in out:  # a felsorolásjel nem része a szövegnek (mint a Wordben); a sorszám igen
        if b["lista"] is not None:
            b["sorok"][0] = JEL.sub("", b["sorok"][0])
    return [(b["top"], Elem("bekezdes", " ".join(b["sorok"]), oldal=oldal, stilus=b["betutipus"],
                            betumeret=round(b["meret"], 1), felkover=b["felkover"], lista=b["lista"],
                            doboz=(b["x0"], b["top"], None, b["bottom"]))) for b in out]


def _modositva(meta):
    m = re.match(r"D:(\d{4})(\d{2})(\d{2})", (meta or {}).get("ModDate") or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None


def olvas(path, cfg):
    import pdfplumber
    pcfg = cfg.get("pdf", {})
    fej_sav, lab_sav = pcfg.get("elofej_sav", 0.07), pcfg.get("elolab_sav", 0.07)
    elemek, ocr_oldalak, kihagyott = [], [], []
    with pdfplumber.open(path) as pdf:
        for n, page in enumerate(pdf.pages, start=1):
            if not page.chars:  # szkennelt oldal: OCR, ha a "kep" formátum be van kapcsolva és működik
                if hasznalhato(cfg, "kep"):
                    from eszkoztar.olvaso_kep import ocr_kep
                    elemek += ocr_kep(page.to_image(resolution=300).original, cfg, oldal=n)
                    ocr_oldalak.append(n)
                else:
                    kihagyott.append(n)
                continue
            tablak = page.find_tables()
            dobozok = [t.bbox for t in tablak]

            def tablaban(w):
                cx, cy = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
                return any(x0 <= cx <= x1 and t <= cy <= b for x0, t, x1, b in dobozok)

            szavak = [w for w in page.extract_words(extra_attrs=["size", "fontname"]) if not tablaban(w)]
            sorok = _sorok(szavak)
            h = page.height
            fej = [s for s in sorok if s["bottom"] < h * fej_sav]
            lab = [s for s in sorok if s["top"] > h * (1 - lab_sav)]
            torzs = [s for s in sorok if s not in fej and s not in lab]
            folyam = _bekezdesek(torzs, n)
            for t in tablak:
                rows = [[(c or "").replace("\n", " ").strip() for c in r] for r in t.extract()]
                rows = [r for r in rows if any(r)]
                if rows:
                    folyam.append((t.bbox[1], Elem("tablazat", "\n".join(" | ".join(r) for r in rows), oldal=n,
                                                   sorok=rows, doboz=t.bbox)))
            elemek += [e for _, e in sorted(folyam, key=lambda x: x[0])]
            for terulet, ss in (("elofej", fej), ("elolab", lab)):
                elemek += [Elem("bekezdes", s["szoveg"], oldal=n, terulet=terulet, betumeret=round(s["meret"], 1),
                                felkover=s["felkover"]) for s in ss]
        modositva = _modositva(pdf.metadata)
    cimsorok_jelolese([e for e in elemek if e.bizonyossag is None], pcfg.get("cimsor_meretkulonbseg", 1.5))
    figy = [f"szkennelt oldal(ak) OCR nélkül kimaradt(ak): {', '.join(map(str, kihagyott))}. oldal "
            f"(az OCR ki van kapcsolva vagy nem elérhető: config.json formatumok.kep)"] if kihagyott else []
    return elemek, {"oldal_ismert": True, "oldal_nev": "oldal", "modositva": modositva, "ocr_oldalak": ocr_oldalak,
                    "figyelmeztetesek": figy}
