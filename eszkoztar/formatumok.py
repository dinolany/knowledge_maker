"""A forrásformátumok nyilvántartása: melyik formátumot melyik olvasó dolgozza fel, mit igényel, be van-e kapcsolva,
és elérhető-e a gépen.

config.json -> "formatumok": {"docx": true, "pdf": true, "kep": false, ...}
  kikapcsolt formátum: a fájljait a szinkron nem látja (a korábban feldolgozottak kikerülnek a tudásbázisból),
                       a többi formátum olvasása ettől függetlenül működik
  "kep" = OCR: képek ÉS a szkennelt PDF-oldalak; ha ki van kapcsolva, a szöveges PDF továbbra is olvasható,
                       a szkennelt oldalak kimaradnak (figyelmeztetéssel)
  bekapcsolt, de hiányzó csomag / program: a fájl feldolgozása érthető hibával áll le, a korábbi adata megmarad

  py extract.py --formatumok     melyik formátum be van-e kapcsolva és működik-e ezen a gépen
"""
import importlib.util
import shutil
from pathlib import Path

FORMATUMOK = {
    "docx": {"nev": "Word", "kiterjesztes": [".docx"], "olvaso": "olvaso_docx", "csomagok": [], "program": None},
    "pptx": {"nev": "PowerPoint", "kiterjesztes": [".pptx"], "olvaso": "olvaso_pptx", "csomagok": [], "program": None},
    "vsdx": {"nev": "Visio-rajz", "kiterjesztes": [".vsdx"], "olvaso": "olvaso_vsdx", "csomagok": [], "program": None},
    "xlsx": {"nev": "Excel (pl. BIC-mátrix)", "kiterjesztes": [".xlsx", ".xlsm"], "olvaso": "olvaso_xlsx",
             "csomagok": [], "program": None},
    "html": {"nev": "HTML (pl. BIC-export)", "kiterjesztes": [".html", ".htm"], "olvaso": "olvaso_html",
             "csomagok": [], "program": None},
    "pdf": {"nev": "PDF", "kiterjesztes": [".pdf"], "olvaso": "olvaso_pdf", "csomagok": ["pdfplumber"],
            "program": None},
    "kep": {"nev": "kép és szkennelt PDF (OCR)", "kiterjesztes": [".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"],
            "olvaso": "olvaso_kep", "csomagok": ["pytesseract", "PIL"], "program": "tesseract"},
}
KITERJESZTES = {k: f for f, d in FORMATUMOK.items() for k in d["kiterjesztes"]}
REGI_FORMATUM = {".doc": ".docx", ".ppt": ".pptx", ".xls": ".xlsx", ".vsd": ".vsdx"}


def bekapcsolva(cfg, formatum):
    """A config.json 'formatumok' kapcsolója; ami nincs felsorolva, az be van kapcsolva."""
    return bool(cfg.get("formatumok", {}).get(formatum, True))


def _program(cfg, formatum):
    if formatum != "kep":
        return None
    p = cfg.get("ocr", {}).get("program")
    if p and Path(p).exists():
        return p
    return shutil.which("tesseract")


def hianyzik(cfg, formatum):
    """Mi hiányzik a formátum olvasásához ezen a gépen (üres lista: minden megvan)."""
    d = FORMATUMOK[formatum]
    out = [f"Python-csomag: {c} (py -m pip install {'Pillow' if c == 'PIL' else c})"
           for c in d["csomagok"] if importlib.util.find_spec(c) is None]
    if d["program"] and not _program(cfg, formatum):
        out.append(f"program: {d['program']} (config.json ocr.program, vagy a PATH-on)")
    return out


def hasznalhato(cfg, formatum):
    return bekapcsolva(cfg, formatum) and not hianyzik(cfg, formatum)


def allapot(cfg):
    """Formátumonként: be van-e kapcsolva, mi hiányzik, használható-e."""
    return [{"formatum": f, "nev": d["nev"], "kiterjesztes": d["kiterjesztes"], "be": bekapcsolva(cfg, f),
             "hianyzik": hianyzik(cfg, f), "hasznalhato": hasznalhato(cfg, f)} for f, d in FORMATUMOK.items()]


def ellenoriz(cfg, formatum, fajl=""):
    """Leállít érthető hibával, ha a formátum ki van kapcsolva vagy hiányzik hozzá valami."""
    if not bekapcsolva(cfg, formatum):
        raise ValueError(f"{fajl}: a(z) {FORMATUMOK[formatum]['nev']} formátum ki van kapcsolva "
                         f"(config.json formatumok.{formatum})")
    h = hianyzik(cfg, formatum)
    if h:
        raise ValueError(f"{fajl}: a(z) {FORMATUMOK[formatum]['nev']} formátum olvasásához hiányzik: {'; '.join(h)}")
