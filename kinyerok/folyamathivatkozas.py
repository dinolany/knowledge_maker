"""FOLYAMATHIVATKOZÁSOK — a folyamat dokumentumaiban lévő hivatkozások (weboldal, SharePoint, fájl, alkalmazás).

GYŰJTŐ típus (kinyerok/_sablon.py GYUJTO): a folyamat MINDEN dokumentumából összegyűjti; a tudáselem az összes
hivatkozás egyben, mindegyik a dokumentumaival. Ugyanaz a módszer, mint a kontaktnál (kinyerok/_horgonyok.py):
a horgony az URL (a szövegben, vagy a hivatkozás mögött), a megnevezés a link szövege, vagy a mellette / fölötte
lévő szöveg ugyanabban az egységben.

A fájl felépítése (felülről lefelé):
  1. MI EZ            DEFINICIO     megnevezés, tárgy, forma
  2. FORRÁSOK         FORRASOK      a folyamat dokumentumtípusai
  3. KINYERÉS         a forrásmetódusok (itt mind ugyanaz), ertelmez()
  4. ÖSSZEHASONLÍTÁS  GYUJTO = True, elem_kulcs(): mikor ugyanaz két hivatkozás (pontosan ugyanaz az URL; csak a
                      formai különbség nem számít)
  5. HIBALISTA        HIBAK: minden eset kikapcsolva (egy hivatkozás = egy tudáselem, nincs hibakeresés)
  6. KÁRTYA           kartyak(): a folyamatonkénti hivatkozások kártyába fésülve, folyamatokon át (azonosság: az URL;
                      a név mindig a linkből képezve; folyamatonként a forrás feliratai); hibalista nincs
A hibakezelés menete a sablon kinyerőben van (kinyerok/_sablon.py), minden kinyerőnél ugyanaz.
"""
import re
from urllib.parse import parse_qsl, unquote, urlsplit

from common import norm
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
        """Ugyanaz a hivatkozás: pontosan ugyanaz az URL (url_kulcs: csak a formai különbség nem számít)."""
        return url_kulcs(h.get("url"))

    # ==============================================================================================
    # 6. KÁRTYA — a folyamatokon átívelő hivatkozáskártya (a folyamatonkénti hivatkozás-tudáselemekből)
    # ==============================================================================================
    def kartyak(self, elemek):
        """A folyamatonkénti hivatkozások kártyákba fésülve: lásd _kartyak()."""
        return _kartyak(elemek)


    def elem_megbizhatosag(self, h, szorzo):
        """Nem a forrástól függ (a szorzó nem számít), hanem a találat módjától: MEGBIZHATOSAG."""
        return MEGBIZHATOSAG["link" if h.get("link") else "szoveg"]

    def elem_szoveg(self, h):
        """A hivatkozás a listákban: az egységes neve (a kártyáé, minden folyamatnál ugyanaz; ha még nincs kártya: a
        forrás felirata) és az URL. Amit a forrás írt, az elofordulasok-ban marad."""
        return " – ".join(x for x in (h.get("kartya_nev") or h.get("megnevezes"), h.get("url")) if x)


# a SharePoint megosztási kiegészítői a lekérdezésben: nem a dokumentumot azonosítják, ezek nem számítanak
SHAREPOINT_KIEGESZITOK = {"web", "e", "csf", "wdorigin", "at"}


def _sharepoint_fajl(r):
    """A SharePoint ugyanarra a fájlra / mappára többféle linket ad; itt az az útvonal vagy azonosító, amelyik azonosítja, vagy None:
      /sites/IT/Dok/A.docx?d=w…&e=…             a fájl útvonala; a lekérdezés csak megosztási adat
      /:w:/r/sites/IT/Dok/A.docx?…              ugyanaz, megosztási előtaggal
      …/Forms/AllItems.aspx?id=/sites/IT/Dok/A.docx&parent=…   az id a fájl (vagy mappa) útvonala
      …/_layouts/15/Doc.aspx?sourcedoc={…}&file=A.docx          csak a dokumentum azonosítója (az útvonala nem derül ki belőle)"""
    ut = re.sub(r"(?i)^/:[a-z]+:/r(?=/)", "", unquote(r.path))
    q = {k.lower(): v for k, v in parse_qsl(r.query)}
    if q.get("id", "").startswith("/"):
        return q["id"]
    if q.get("sourcedoc"):
        return "/sourcedoc/" + q["sourcedoc"].strip("{}")
    if re.search(r"\.(?!aspx?$)[a-z][a-z0-9]{1,4}$", ut, re.I):
        return ut
    return None


def url_kulcs(url):
    """Az URL összevethető alakja. PONTOS egyezés: a lekérdezés (?...) is számít (SharePointon gyakran az azonosítja a
    dokumentumot, pl. AllItems.aspx?id=...). Csak a formai különbség nem: http / https, www., kis- és nagybetű, záró /,
    horgony (#...), %-kódolás (%20 = szóköz), a lekérdezés tagjainak sorrendje, utm_* követőparaméterek, és SharePointon
    a megosztási kiegészítők (SHAREPOINT_KIEGESZITOK); és ha a SharePoint-link egy fájlra mutat, csak az számít, MELYIK fájlra,
    nem az, hogy a link melyik formájában (_sharepoint_fajl)."""
    u = (url or "").strip()
    if "safelinks.protection.outlook.com" in u.lower():  # az Outlook átirányítása: a valódi link az url= tagban van
        u = next((v for k, v in parse_qsl(urlsplit(u).query) if k.lower() == "url"), u)
    if not re.match(r"(?i)^[a-z][a-z0-9+.-]*://", u):
        u = "http://" + u if u.lower().startswith("www.") else u
    r = urlsplit(u)
    host = r.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    sp = "sharepoint" in host
    if sp and (fajl := _sharepoint_fajl(r)):
        return (host + fajl.rstrip("/")).lower()
    q = sorted((k.lower(), v) for k, v in parse_qsl(r.query, keep_blank_values=True)
               if not k.lower().startswith("utm_") and not (sp and k.lower() in SHAREPOINT_KIEGESZITOK))
    eleje = (host + unquote(r.path)) if host else unquote(r.path if r.scheme else u.split("#")[0].split("?")[0])
    kulcs = eleje.rstrip("/") + ("?" + "&".join(f"{a}={b}" for a, b in q) if q else "")
    return kulcs.lower()


# a link útvonalában ezek nem mondanak semmit a tartalomról: a rövid névből kimaradnak
URES_UTVONAL = {"sites", "teams", "forms", "allitems aspx", "layouts", "15", "16", "doc aspx", "shared documents",
                "megosztott dokumentumok", "dokumentumok", "documents", "pages", "sitepages", "index html", "index aspx",
                "default aspx", "home aspx", "r", "s", "personal", "wikipages"}


def url_rovid(url):
    """Rövid, olvasható név a linkből, ha nincs használható felirat: a hely (SharePointon „SharePoint”, különben a
    domain) és az útvonal beszédes részei, „ › ” jellel; legfeljebb az utolsó két rész.
    pl. https://pelda.sharepoint.com/sites/penzugy/szamlarogzites.docx -> „SharePoint › penzugy › szamlarogzites.docx”
        https://portal.pelda.hu/szallitok -> „portal.pelda.hu › szallitok”"""
    u = (url or "").strip()
    if u.startswith(("\\\\", "//")):  # hálózati megosztás: \\szerver\mappa\fájl
        host, _, utvonal = u.lstrip("\\/").replace("\\", "/").partition("/")
        query = ""
    else:
        r = urlsplit(u if re.match(r"(?i)^[a-z][a-z0-9+.-]*://", u) else "http://" + u)
        host, utvonal, query = r.netloc.lower(), unquote(r.path), r.query
        host = host[4:] if host.startswith("www.") else host
    for k, v in parse_qsl(query):  # SharePoint: ?id=/sites/.../X.docx -> az id a valódi útvonal
        if k.lower() in ("id", "sourcedoc", "file") and "/" in v:
            utvonal = unquote(v)
    reszek = [x for x in re.split(r"[/\\]+", utvonal) if x and norm(x) not in URES_UTVONAL]
    hely = "SharePoint" if "sharepoint" in host else (host or None)
    return " › ".join([x for x in [hely] if x] + reszek[-2:]) or (url or "?")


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


# ==================================================================================================
# 6. KÁRTYA — egy hivatkozás = egy kártya, folyamatokon át (mint a kontaktkártya, kinyerok/folyamatkontakt.py)
#   AZONOSSÁG   ugyanoda mutat (url_kulcs: formai különbség és a SharePoint-linkek formája nem számít) -> mindig összevonjuk; más URL -> más hivatkozás
#   NÉV         MINDIG a linkből képezve (url_rovid), akkor is, ha a forrásban van felirat: a link melletti szöveg
#               sokszor nem név (pl. „0-24 elérhető”), a link viszont egyértelmű
#   FOLYAMATONKÉNT  minek nevezte a forrás: a feliratok (a link szövege, tooltip, a mellette álló szöveg), ahogy az
#               adott folyamat dokumentumai írják; a semmitmondók („itt”, „link” …) és az URL-szerűek nélkül
#   HIBALISTA   nincs: ami egyezik, az biztosan ugyanaz (összevonjuk); ami nem, az másik hivatkozás
# ==================================================================================================
KARTYA_HIBAK = {}  # nincs: két egyező link biztosan ugyanoda mutat; a felirat csak megjelenítés


def _felirat(h):
    """Egy előfordulás használható felirata (vagy None): nem semmitmondó, nem URL."""
    altalanos = {norm(x) for x in hg.ALTALANOS_LINKSZOVEG}
    for x in (h.get("megnevezes"), h.get("tooltip")):
        if x and norm(x) not in altalanos and not hg.URL.search(x) and norm(x) != norm(h.get("url")):
            return x.strip()
    return None


def _kartyak(elemek):
    """elemek: [{"tudaselem", "folyamat", "folyamat_nev", "ertek": hivatkozás, "megbizhatosag"}] -> (kártyák, []).
    Egy kártya: {"kulcs": "url:<url_kulcs>", "megnevezes": a linkből (url_rovid), "adatok": {url, fajta,
    megbizhatosag, folyamatok: [{folyamat, folyamat_nev, tudaselem, felirat: a forrás feliratai, megbizhatosag}]}}."""
    csop = {}
    for e in elemek:
        csop.setdefault(url_kulcs(e["ertek"].get("url")), []).append(e)
    kartyak, hibak = [], []
    for k, es in csop.items():
        folyamatok = []
        for e in es:
            h = e["ertek"]
            feliratok = [f for f in [_felirat(h)] + [_felirat({**o, "url": h.get("url")})
                                                     for o in h.get("elofordulasok") or []] if f]
            folyamatok.append({"folyamat": e["folyamat"], "folyamat_nev": e["folyamat_nev"], "tudaselem": e["tudaselem"],
                               "felirat": " · ".join(dict.fromkeys(feliratok)) or None,
                               "megbizhatosag": e["megbizhatosag"]})
        url = es[0]["ertek"].get("url")
        kartyak.append({"kulcs": f"url:{k}", "megnevezes": url_rovid(url), "adatok": {
            "url": url, "fajta": es[0]["ertek"].get("fajta"),
            "megbizhatosag": max(e["megbizhatosag"] or 0 for e in es), "folyamatok": folyamatok}})

    return kartyak, hibak
