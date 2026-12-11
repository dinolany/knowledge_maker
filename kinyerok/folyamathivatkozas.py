"""FOLYAMATHIVATKOZÁSOK — a folyamat dokumentumaiban lévő hivatkozások (weboldal, SharePoint, fájl, alkalmazás).

GYŰJTŐ típus (kinyerok/_sablon.py GYUJTO): a folyamat MINDEN dokumentumából összegyűjti; a tudáselem az összes
hivatkozás egyben, mindegyik a dokumentumaival. Ugyanaz a módszer, mint a kontaktnál (kinyerok/_horgonyok.py):
a horgony az URL (a szövegben, vagy a hivatkozás mögött), a megnevezés a link szövege, vagy a mellette / fölötte
lévő szöveg ugyanabban az egységben.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy, forma
  2. FORRÁSOK         FORRASOK      a folyamat dokumentumtípusai
  3. KINYERÉS         a forrásmetódusok (itt mind ugyanaz), ertelmez()
  4. ÖSSZEHASONLÍTÁS  GYUJTO = True, elem_kulcs(): mikor ugyanaz két hivatkozás (az URL, lekérdezés nélkül)
  5. HIBALISTA        HIBAK: minden eset kikapcsolva (egy hivatkozás = egy tudáselem, nincs hibakeresés)
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
import re

from kinyerok import _horgonyok as hg
from kinyerok._sablon import Jelolt, Kinyero
from kinyerok._targyak import FOLYAMAT

# ==================================================================================================
# 1. MI EZ
# ==================================================================================================
DEFINICIO = {
    "megnevezes": "Folyamathivatkozások",
    "birtokos": "hivatkozásai",  # a hibaszövegben: „a(z) X folyamat hivatkozásai”
    "leiras": "A folyamat dokumentumaiban lévő hivatkozások (weboldal, SharePoint, fájl, alkalmazás), a megnevezésükkel; "
              "mindegyik a dokumentumaival.",
    "targy": FOLYAMAT,
    "forma": "{megnevezes, url, fajta, link, tooltip, dokumentumok, elofordulasok} (egy hivatkozás = egy tudáselem); fajta: SharePoint | "
             "fájl | weboldal; link: az URL hiperhivatkozás mögött volt (megbízhatóság: MEGBIZHATOSAG). "
             " A jelölt szövege soronként egy hivatkozás: „megnevezés – URL [link]”.",
}

# ==================================================================================================
# 2. FORRÁSOK — a folyamat összes dokumentumtípusa (gyűjtő típus: mindegyikből gyűjt)
# ==================================================================================================
FORRASOK = [
    {"forras": "one_pager", "szorzo": 0.9},
    {"forras": "folyamatleiras", "szorzo": 0.8},
    {"forras": "bic_word", "szorzo": 0.8},
    {"forras": "felhasznaloi_kezikonyv", "szorzo": 0.7},
    {"forras": "beallitasi_utmutato", "szorzo": 0.7},
    {"forras": "raci", "szorzo": 0.7},
    {"forras": "bic_abra", "szorzo": 0.7},
]

# --- a kinyeréshez használt nevek ---
# a megnevezésből levágandó címkék (fölötte keresve itt megállunk)
LINK_CIMKEK = ["link", "linkek", "hivatkozás", "hivatkozások", "url", "elérhetőség", "elérhető", "lásd", "see"]
HORGONY = hg.Horgony(hg.URL, hg.web, LINK_CIMKEK)


# --- megbízhatóság: NEM a forrástól függ, hanem attól, hogyan találtuk a hivatkozást ---
MEGBIZHATOSAG = {
    "link": 1.0,      # az URL hiperhivatkozás mögött van (bármelyik dokumentumban)
    "szoveg": 0.8,    # URL-szerű szöveg, link nélkül
}


class Folyamathivatkozas(Kinyero):
    tipus = "folyamathivatkozas"
    GYUJTO = True  # egy elem = egy tudáselem, a folyamat összes dokumentumából
    ELOFORDULAS_MEZOK = ("megnevezes", "tooltip", "link")  # előfordulásonként: felirat, tooltip, link vagy szöveg

    # ==============================================================================================
    # 3. KINYERÉS — minden forrásnál ugyanaz: URL mint horgony
    # ==============================================================================================
    def hivatkozasok(self, doc):
        """A dokumentum hivatkozásai: minden URL (a szövegben, vagy http(s) / fájl hivatkozás mögött; a mailto: a
        kontakthoz tartozik) a megnevezésével. Egy jelölt a dokumentumra, soronként egy hivatkozás."""
        out, latott = [], set()
        for m, c, _, hely, link, tooltip in hg.dokumentum_tetelek(doc, HORGONY):  # előfordulásonként egy jelölt
            sor = " – ".join(x for x in (m, c) if x) + hg.jelek(link, tooltip)
            if (sor, hely) not in latott:
                latott.add((sor, hely))
                out.append(Jelolt(targy={}, ertek_szoveg=sor, hely=hely))
        return out

    one_pager = folyamatleiras = bic_word = felhasznaloi_kezikonyv = beallitasi_utmutato = raci = bic_abra = hivatkozasok

    def ertelmez(self, szoveg):
        """Soronként „megnevezés – URL” -> [{megnevezes, url, fajta}]."""
        out = []
        for sor in (szoveg or "").split("\n"):
            sor, link, tooltip = hg.link_jel(sor)
            m = hg.URL.search(sor)
            if not m:
                continue
            url = m.group(0).rstrip(".,;:)]}>'\"")
            megnev = hg.tisztit(sor[:m.start()], HORGONY) or None
            out.append({"megnevezes": megnev, "url": url, "fajta": _fajta(url), "link": link, "tooltip": tooltip})
        return out

    # ==============================================================================================
    # 4. ÖSSZEHASONLÍTÁS — gyűjtő típus: az elem_kulcs() mondja meg, mikor ugyanaz két hivatkozás
    # ==============================================================================================
    def elem_kulcs(self, h):
        """Ugyanaz a hivatkozás: ugyanaz az URL kis/nagybetű, lekérdezés (?...), horgony (#...) és záró / nélkül."""
        return url_kulcs(h.get("url"))


    def elem_megbizhatosag(self, h, szorzo):
        """Nem a forrástól függ (a szorzó nem számít), hanem a találat módjától: MEGBIZHATOSAG."""
        return MEGBIZHATOSAG["link" if h.get("link") else "szoveg"]

    def elem_szoveg(self, h):
        return " – ".join(x for x in (h.get("megnevezes"), h.get("url")) if x)


def url_kulcs(url):
    u = re.split(r"[?#]", (url or "").strip())[0].rstrip("/").lower()
    return re.sub(r"^https?://(www\.)?|^www\.", "", u)


def _fajta(url):
    u = url.lower()
    if "sharepoint" in u:
        return "SharePoint"
    if u.startswith(("file:", "\\\\")):
        return "fájl"
    return "weboldal"


# ==================================================================================================
# 5. HIBALISTA — a hibaesetek a sablon kinyerőben (kinyerok/_sablon.py ALAP_HIBAK). A hivatkozás nem kötelező:
#    ha egy folyamat dokumentumaiban nincs, az nem hiba.
# ==================================================================================================
HIBAK = {  # egy hivatkozás = egy tudáselem; a hivatkozásoknál nincs hibakeresés
    "hianyzik": None,
    "elter": None,
    "kis_elteres": None,
    "tobb_jelolt": None,
    "nem_parositott": None,
}
