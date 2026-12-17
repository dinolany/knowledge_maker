"""PDF olvasó (pdfplumber). Oldalanként a szavakból sorokat, a sorokból bekezdéseket épít; a vonalas táblázatokat
táblázatként adja. A címsort a betűméret és a félkövérség alapján ismeri fel (eszkoztar/_cimsor.py).
Az oldal tetején / alján lévő sáv élőfej / élőláb (config.json pdf.elofej_sav / elolab_sav, az oldalmagasság aránya).
Szkennelt oldal (nincs rajta szöveg): OCR (eszkoztar/olvaso_kep.py), ha a "kep" formátum be van kapcsolva és
elérhető; különben az oldal kimarad, és a riport jelzi.

Többhasábos / PPT-ből generált PDF: ahol egy sorban nagy vízszintes rés van (RES_MERET × betűméret), ott a sor
két darab (két szövegdoboz / hasáb); az egymás alatti, egymást vízszintesen fedő darabokból blokk lesz (egy blokk
= egy 'csoport', mint a PPTX szövegdoboza), és a bekezdések blokkonként, olvasási sorrendben épülnek.

Elforgatott szöveg (pl. egy RACI-mátrix 90°-ban álló oszlopfejlécei): előre nem tudjuk, mi lesz elforgatva, ezért
minden betűnél a saját iránya számít (a betű mátrixa: a, b = a szöveg irányvektora). A forgatott betűket a saját
irányukba vetítve olvassuk (forgatott_szoveg): a soron belül az irány mentén, a sorokat a rá merőleges tengely
szerint. Így bármilyen szögnél (90°, 270°, 180°, ferde) jó a betűsorrend; a pdfplumber szóépítése csak a vízszintes
szövegre jó (a 90°-os fejlécből „ylátzso igoJ” lenne). Táblázatban cellánként, a táblázaton kívül soronként.

Korlát: a vonal nélküli (csak szóközökkel igazított) táblázat bekezdésekként jelenik meg.
"""
import math
import re

from eszkoztar._cimsor import cimsorok_jelolese
from eszkoztar.elem import CIMKE, Elem
from eszkoztar.formatumok import hasznalhato

JEL = re.compile(r"^\s*[•\-–▪●*]\s+")
FELSOROLAS = re.compile(r"^\s*([•\-–▪●*]|\d+[.)]|[a-z]\))\s+")
RES_MERET = 3.0    # ekkora vízszintes rés (a betűméret többszöröse) egy sorban: két külön szövegdoboz / hasáb
BLOKK_TAV = 1.2    # ennél nagyobb függőleges távolság (betűméretben) után a darab új blokkot kezd


SOR_TUR_FORG = 0.5   # forgatott szövegnél: ennyi betűméreten belül egy sor (a merőleges tengely mentén)
SZOKOZ_FORG = 0.2    # forgatott szövegnél: ekkora rés (betűméretben) a betűk között szóköz


def _irany(c):
    """A betű szövegiránya egységvektorként (a mátrix a, b eleme); vízszintes: (1, 0)."""
    a, b = (c.get("matrix") or (1, 0, 0, 1, 0, 0))[:2]
    h = math.hypot(a, b) or 1
    return round(a / h, 3), round(b / h, 3)


def forgatott(c):
    """Nem vízszintes (elforgatott) betű-e."""
    return c.get("upright") is False or _irany(c) != (1.0, 0.0)


def forgatott_sorok(chars):
    """Betűk -> [(szöveg, doboz)] soronként, minden betű a SAJÁT irányában olvasva (irányonként külön sorok).
    A doboz (x0, top, x1, bottom) oldalkoordinátában. Vízszintes betűkre is jó (akkor a szokásos olvasás)."""
    csoport = {}
    for c in chars:
        if (c.get("text") or "").strip() or c.get("text") == " ":
            csoport.setdefault(_irany(c), []).append(c)
    out = []
    for (dx, dy), cs in csoport.items():
        def menten(c):  # az origó a szöveg irányában (PDF-koordináta: y felfelé)
            m = c["matrix"]
            return m[4] * dx + m[5] * dy

        def keresztben(c):  # a szövegirányra merőlegesen ("felfelé" a szöveg saját keretében)
            m = c["matrix"]
            return -m[4] * dy + m[5] * dx
        sorok = []
        for c in sorted(cs, key=lambda c: -keresztben(c)):  # az első sor van legfelül (a szöveg keretében)
            if sorok and abs(sorok[-1][0] - keresztben(c)) <= SOR_TUR_FORG * (c.get("size") or 10):
                sorok[-1][1].append(c)
            else:
                sorok.append((keresztben(c), [c]))
        for _, sc in sorok:
            sc.sort(key=menten)
            szoveg, veg = "", None
            for c in sc:
                kiterj = abs(c["x1"] - c["x0"]) * abs(dx) + abs(c["bottom"] - c["top"]) * abs(dy)
                if veg is not None and menten(c) - veg > SZOKOZ_FORG * (c.get("size") or 10) and not szoveg.endswith(" "):
                    szoveg += " "
                szoveg += c["text"]
                veg = menten(c) + kiterj
            szoveg = re.sub(r"\s+", " ", szoveg).strip()
            if szoveg:
                out.append((szoveg, (min(c["x0"] for c in sc), min(c["top"] for c in sc),
                                     max(c["x1"] for c in sc), max(c["bottom"] for c in sc))))
    return out


def forgatott_szoveg(chars):
    """Betűk -> szöveg (a sorok szóközzel), minden betű a saját irányában olvasva (lásd forgatott_sorok)."""
    return " ".join(s for s, _ in forgatott_sorok(chars))


def _benne(c, doboz):
    x0, t, x1, b = doboz
    cx, cy = (c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2
    return x0 <= cx <= x1 and t <= cy <= b


def _tabla_sorai(page, t):
    """A vonalas táblázat cellái; ahol a cellában elforgatott betű van, a cella szövege a betűk saját irányában."""
    rows = t.extract()
    forg = [c for c in page.chars if forgatott(c)]
    if forg:
        for i, sor in enumerate(t.rows):
            for j, doboz in enumerate(sor.cells):
                if doboz and j < len(rows[i]) and any(_benne(c, doboz) for c in forg):
                    rows[i][j] = forgatott_szoveg([c for c in page.chars if _benne(c, doboz)])
    return [[(c or "").replace("\n", " ").strip() for c in r] for r in rows]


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
        darabok, akt = [], []
        for w in sorted(s["szavak"], key=lambda w: w["x0"]):  # nagy résnél új darab (másik szövegdoboz / hasáb)
            if akt and w["x0"] - akt[-1]["x1"] > RES_MERET * max(w["size"], akt[-1]["size"]):
                darabok.append(akt)
                akt = []
            akt.append(w)
        darabok.append(akt)
        for ws in darabok:
            out.append({"szoveg": " ".join(w["text"] for w in ws), "top": min(w["top"] for w in ws),
                        "bottom": max(w["bottom"] for w in ws), "x0": ws[0]["x0"], "x1": ws[-1]["x1"],
                        "meret": max(w["size"] for w in ws),
                        "felkover": all(_felkover(w["fontname"]) for w in ws), "betutipus": ws[0]["fontname"]})
    return out


def _blokkok(sorok):
    """Sordarabok -> blokkok (egy szövegdoboz / hasáb): a darab ahhoz a blokkhoz kerül, amelynek az alja közvetlenül
    fölötte van, és vízszintesen fedik egymást. A blokkok olvasási sorrendben (fentről lefelé, balról jobbra)."""
    blokkok = []
    for s in sorted(sorok, key=lambda s: (s["top"], s["x0"])):
        jo = [b for b in blokkok if -0.5 * s["meret"] <= s["top"] - b["bottom"] <= BLOKK_TAV * s["meret"]
              and min(b["x1"], s["x1"]) - max(b["x0"], s["x0"]) > 0]
        b = min(jo, key=lambda b: s["top"] - b["bottom"]) if jo else None
        if b is None:
            b = {"sorok": [], "top": s["top"], "x0": s["x0"], "x1": s["x1"], "bottom": s["bottom"]}
            blokkok.append(b)
        b["sorok"].append(s)
        b["x0"], b["x1"], b["bottom"] = min(b["x0"], s["x0"]), max(b["x1"], s["x1"]), max(b["bottom"], s["bottom"])
    return sorted(blokkok, key=lambda b: (b["top"], b["x0"]))


def _bekezdesek(sorok, oldal, csoport=None):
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
            akt["bottom"], akt["utolso_x1"], akt["x1"] = s["bottom"], s["x1"], max(akt["x1"], s["x1"])
    for b in out:  # a felsorolásjel nem része a szövegnek (mint a Wordben); a sorszám igen
        if b["lista"] is not None:
            b["sorok"][0] = JEL.sub("", b["sorok"][0])
    return [(b["top"], Elem("bekezdes", " ".join(b["sorok"]), oldal=oldal, stilus=b["betutipus"],
                            betumeret=round(b["meret"], 1), felkover=b["felkover"], lista=b["lista"],
                            doboz=(b["x0"], b["top"], b["x1"], b["bottom"]), csoport=csoport)) for b in out]


def _linkek_hozza(page, elemek):
    """A link-annotációk (pl. mailto:) a bekezdéshez / táblázatcellához, amelynek a területén vannak."""
    try:
        linkek = page.hyperlinks
    except Exception:  # sérült annotáció: a linkek kimaradnak, a szöveg megmarad
        return
    for h in linkek:
        cim = h.get("uri")
        if not cim:
            continue
        cx, cy = (h["x0"] + h["x1"]) / 2, (h["top"] + h["bottom"]) / 2
        for e in elemek:
            x0, top, x1, bottom = e.doboz or (None,) * 4
            if None in (x0, top, x1, bottom) or not (x0 - 2 <= cx <= x1 + 2 and top - 2 <= cy <= bottom + 2):
                continue
            szoveg = " ".join(w["text"] for w in page.crop((h["x0"], h["top"], h["x1"], h["bottom"])).extract_words())
            l = {"cim": cim, "szoveg": szoveg, "tooltip": (str(h.get("contents") or "").strip() or None)}
            if e.tipus == "tablazat":  # a cella: a táblázat sorai / oszlopai a doboz arányában (közelítés)
                l["sor"] = min(len(e.sorok) - 1, int((cy - top) / max(1, bottom - top) * len(e.sorok)))
            e.linkek = (e.linkek or []) + [l]
            break


def _modositva(meta):
    m = re.match(r"D:(\d{4})(\d{2})(\d{2})", (meta or {}).get("ModDate") or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None


def olvas(path, cfg):
    import pdfplumber
    pcfg = cfg.get("pdf", {})
    fej_sav, lab_sav = pcfg.get("elofej_sav", 0.07), pcfg.get("elolab_sav", 0.07)
    from kinyerok._raci import pdf_oldal
    elemek, ocr_oldalak, kihagyott, kepek, raci = [], [], [], 0, []
    with pdfplumber.open(path) as pdf:
        oldalszam = len(pdf.pages)  # a teljes, akkor is, ha csak az első oldalakat olvassuk (max_oldal: kategorizalas.py)
        for n, page in enumerate(pdf.pages[:pcfg.get("max_oldal")], start=1):
            kepek += sum(k["width"] >= 80 and k["height"] >= 40 for k in page.images)  # a logó, ikon nem számít
            if not page.chars:  # szkennelt oldal: OCR, ha a "kep" formátum be van kapcsolva és működik
                if len(ocr_oldalak) >= pcfg.get("max_ocr", n):  # kategorizálás: csak egy-két oldal, az OCR lassú
                    continue
                if hasznalhato(cfg, "kep"):
                    from eszkoztar.olvaso_kep import ocr_kep
                    elemek += ocr_kep(page.to_image(resolution=300).original, cfg, oldal=n)
                    ocr_oldalak.append(n)
                else:
                    kihagyott.append(n)
                continue
            try:  # a rácsvonal nélküli RACI-hoz a szavak helye kell: most, amíg az oldal nyitva van (kinyerok/_raci.py)
                raci += filter(None, [pdf_oldal(page, n)])
            except Exception:  # sérült oldal: nincs mátrix
                pass
            tablak = page.find_tables()
            dobozok = [t.bbox for t in tablak]

            def tablaban(w):
                cx, cy = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
                return any(x0 <= cx <= x1 and t <= cy <= b for x0, t, x1, b in dobozok)

            # a szavak csak a vízszintes betűkből; az elforgatott betűk a saját irányukban olvasva, soronként
            vizszintes = page.filter(lambda o: o.get("object_type") != "char" or not forgatott(o))
            szavak = [w for w in vizszintes.extract_words(extra_attrs=["size", "fontname"]) if not tablaban(w)]
            sorok = _sorok(szavak)
            h = page.height
            fej = [s for s in sorok if s["bottom"] < h * fej_sav]
            lab = [s for s in sorok if s["top"] > h * (1 - lab_sav)]
            torzs = [s for s in sorok if s not in fej and s not in lab]
            folyam = []  # (rendezési kulcs, elem): blokkonként, a blokkon belül fentről lefelé
            for i, b in enumerate(_blokkok(torzs), start=1):
                folyam += [((b["top"], b["x0"], top), e) for top, e in _bekezdesek(b["sorok"], n, f"{n}.{i}")]
            for szoveg, (x0, top, x1, bottom) in forgatott_sorok([c for c in page.chars if forgatott(c) and not tablaban(c)]):
                folyam.append(((top, x0, top), Elem("bekezdes", szoveg, oldal=n)))
            for t in tablak:
                rows = _tabla_sorai(page, t)
                rows = [r for r in rows if any(r)]
                if rows:
                    folyam.append(((t.bbox[1], t.bbox[0], t.bbox[1]), Elem("tablazat", "\n".join(" | ".join(r) for r in rows),
                                                                         oldal=n, sorok=rows, doboz=t.bbox)))
            _linkek_hozza(page, [e for _, e in folyam])
            elemek += [e for _, e in sorted(folyam, key=lambda x: x[0])]
            # vektoros folyamatábra (dobozok, nyilak, sávok) az 'abra' területre (eszkoztar/olvaso_pdf_abra.py)
            from eszkoztar.olvaso_pdf_abra import abra
            elemek += abra(page, n)
            for terulet, ss in (("elofej", fej), ("elolab", lab)):
                elemek += [Elem("bekezdes", s["szoveg"], oldal=n, terulet=terulet, betumeret=round(s["meret"], 1),
                                felkover=s["felkover"]) for s in ss]
        modositva = _modositva(pdf.metadata)
    cimsorok_jelolese([e for e in elemek if e.bizonyossag is None], pcfg.get("cimsor_meretkulonbseg", 1.5))
    figy = [f"szkennelt oldal(ak) OCR nélkül kimaradt(ak): {', '.join(map(str, kihagyott))}. oldal "
            f"(az OCR ki van kapcsolva vagy nem elérhető: config.json formatumok.kep)"] if kihagyott else []
    return elemek, {"oldal_ismert": True, "oldal_nev": "oldal", "modositva": modositva, "ocr_oldalak": ocr_oldalak,
                    "oldalszam": oldalszam, "kepek": kepek, "raci_szavak": raci,
                    "figyelmeztetesek": figy}
