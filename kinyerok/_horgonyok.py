"""Gyűjtés HORGONY szerint: egy jól felismerhető érték (e-mail-cím, URL) és a hozzá tartozó MEGNEVEZÉS.

A horgony a szövegben vagy a hivatkozás mögött van (Elem.linkek: DOCX, PPTX, PDF, HTML); a hivatkozás címe az
érvényes, ha a látható szöveg mást mutat. A megnevezés:
  1. ugyanabban a sorban a horgony előtti (ha nincs, utáni) rövid szöveg, vagy a hivatkozás látható szövege
     („Service Desk” -> mailto:servicedesk@...); 'Címke: X' alaknál az X (ha üres, a címke)
  2. ha a sorban nincs más, a fölötte lévő sor ugyanabban az egységben (PPTX: szövegdoboz, PDF: hasáb; DOCX-ben csak
     a közvetlenül előtte lévő bekezdés); megáll címkénél (pl. „Kontakt”), másik horgonynál, hosszú szövegnél
  3. táblázatban: a sor többi cellája
Ha a horgony egy hosszú mondatban van, a megnevezés üres marad (a mondat nem megnevezés).

Használja: kinyerok/folyamatkontakt.py (e-mail), kinyerok/folyamathivatkozas.py (URL).
"""
import re
from dataclasses import dataclass, field
from urllib.parse import quote, unquote

from common import norm

MEGNEVEZES_MAX = 80  # ennél hosszabb szöveg nem megnevezés (hanem pl. leíró mondat)
SZO_MAX = 8          # ...és ennél több szóból álló sem
FELFELE_MAX = 3      # ennyi sort néz vissza a horgony fölött ugyanabban az egységben

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"(?:https?://|www\.)[^\s<>\"'|]+|\\\\[^\s<>\"'|]+|file:/{1,3}[^\s<>\"'|]+", re.IGNORECASE)
TELEFON = re.compile(r"\+?\d[\d \-/()]{6,}\d")
# a hivatkozás ilyen látható szövege nem megnevezés: ilyenkor a sor többi része az
ALTALANOS_LINKSZOVEG = ["itt", "ide", "link", "megnyitás", "megnyit", "kattintson ide", "kattints ide", "letöltés",
                        "click here", "here", "open", "download", "more", "tovább", "részletek"]
_VEGE = ".,;:)]}>'\""


@dataclass
class Horgony:
    """minta: a horgony a szövegben · link_cim(cím) -> a hivatkozás normalizált címe, ha ilyen horgony, különben None
    · cimkek: a megnevezésből levágandó / megállító címkék (pl. „Kontakt”, „E-mail”)"""
    minta: re.Pattern
    link_cim: object
    cimkek: list = field(default_factory=list)

    def szovegbol(self, cim):
        return cim.rstrip(_VEGE).lower() if self.minta is EMAIL else cim.rstrip(_VEGE)


def mailto(cim):
    return cim.split(":", 1)[1].split("?")[0].strip().lower() if cim.lower().startswith("mailto:") else None


def web(cim):
    c = re.sub(r"[\s<>\"'|]", lambda m: quote(m.group(0)), cim.strip())  # a linkben szóköz is lehet („/Shared Documents/”): el ne vágódjon
    return c if re.match(r"(?i)^(https?://|www\.|file:|\\\\)", c) else None


LINK_JEL = "[link]"  # a jelölt szövegében: ez a cím link mögött volt (mailto: / hiperhivatkozás), nem csak szöveg
_TOOLTIP_JEL = re.compile(r"\s*\[tooltip: (.*?)\]\s*$")  # a jelölt szövegében: a link tooltipje


def jelek(link, tooltip):
    """A jelölt sorának vége: [link] és / vagy [tooltip: ...]."""
    return (f" {LINK_JEL}" if link else "") + (f" [tooltip: {tooltip}]" if tooltip else "")


def link_jel(sor):
    """(sor a jelek nélkül, link volt-e, tooltip vagy None)"""
    m = _TOOLTIP_JEL.search(sor)
    tooltip = m.group(1).strip() if m else None
    sor = sor[:m.start()] if m else sor
    return (sor.replace(LINK_JEL, "").rstrip(), True, tooltip) if LINK_JEL in sor else (sor, False, tooltip)


def _levagott(cim, lc, link):
    """A látható szövegben szóközös cím van, ezért csak az eleje illik a mintára; a teljes cím a link mögött áll."""
    return ((link.get("szoveg") or "").strip().lower().startswith(cim.lower())
            and unquote(lc).lower().startswith(unquote(cim).lower()))


def talalatok(e, h):
    """Az elem horgonyai sorrendben: [(cím, előtte, utána, link)]; link: a hivatkozás ({cim, szoveg, tooltip}), ha a
    cím hivatkozás mögött is ott van, különben None. A link címe az érvényes, ha a látható szöveg mást mutat
    (pl. 'Kontakt_kiss@...' -> 'kiss@...'); csak a link mögött lévő horgonynál az 'előtte' a link látható szövege."""
    linkek = [(c, l) for l in e.linkek or [] if "sor" not in l for c in [h.link_cim(l["cim"])] if c]
    out, eleje = [], 0
    for m in h.minta.finditer(e.szoveg):
        cim = h.szovegbol(m.group(0))
        lc, link = next(((lc, l) for lc, l in linkek if cim.lower().endswith(lc.lower()) or lc.lower().endswith(cim.lower())
                         or _levagott(cim, lc, l)),
                        (None, None))
        out.append((lc or cim, e.szoveg[eleje:m.start()], e.szoveg[m.end():], link))
        eleje = m.end()
    for lc, link in linkek:
        latszo = link.get("szoveg") or ""
        if not any(c == lc for c, _, _, _ in out):
            if not latszo.strip() or norm(latszo) in {norm(x) for x in ALTALANOS_LINKSZOVEG}:
                latszo = e.szoveg.replace(latszo, " ") if latszo.strip() else e.szoveg  # a sor többi része
            out.append((lc, latszo, "", link))
    if len(out) > 1:  # több horgony egy sorban: a horgony utáni rész a következőé
        out = [(c, elotte, "", link) for c, elotte, _, link in out]
    return out


def tisztit(szoveg, h):
    """Megnevezés-jelölt: e-mail, URL, telefonszám, címkék és elválasztók nélkül."""
    sz = TELEFON.sub(" ", URL.sub(" ", EMAIL.sub(" ", szoveg or "")))
    sz = re.sub(r"(?i)\b(e-?mail(\s*cím)?|mail|mobil|mobile|tel\.?|telefon(szám)?|phone)\b\s*:?", " ", sz)
    if h.cimkek:
        sz = re.sub(r"(?i)^\s*(" + "|".join(re.escape(c) for c in sorted(h.cimkek, key=len, reverse=True))
                    + r")\b\s*[:_\-–]?", " ", sz)
    sz = re.sub(r"\s+", " ", sz).strip(" ,;|–—-:_")
    if sz.count("(") > sz.count(")"):
        sz += ")"
    return sz.strip("()") if sz.startswith("(") and sz.endswith(")") else sz


def megnevezes(szoveg, h):
    """(megnevezés vagy None, mondat-e). 'Címke: X' -> X (ha üres: a címke). Hosszú mondat -> (None, True)."""
    sz = tisztit(szoveg, h)
    if ":" in sz:
        elotte, _, utana = sz.rpartition(":")
        sz = tisztit(utana, h) or tisztit(elotte, h)
    if len(sz) > MEGNEVEZES_MAX or len(sz.split()) > SZO_MAX:
        return None, True
    return sz or None, False


def cimke_sor(szoveg, h):
    return norm(szoveg.rstrip(" :")) in {norm(c) for c in h.cimkek}


def telefon(szoveg):
    m = TELEFON.search(URL.sub(" ", EMAIL.sub(" ", szoveg or "")))
    return re.sub(r"\s+", " ", m.group(0)).strip() if m and sum(ch.isdigit() for ch in m.group(0)) >= 7 else None


def _csak_telefon(e, h):
    return e.tipus == "bekezdes" and telefon(e.szoveg) and not tisztit(e.szoveg, h) and not talalatok(e, h)


def bekezdes_tetelek(e, h, tel=False):
    """Egy bekezdés horgonyai -> [(megnevezés, cím, telefon, link)]; link: a hivatkozás dict vagy None.
    A megnevezés sorrendje: ugyanabban a sorban (előtte / utána, vagy a link beszédes szövege) -> a link tooltipje ->
    fölötte, ugyanabban az egységben. tel=True: telefonszám is (ugyanabból a sorból, vagy a
    közvetlenül alatta / fölötte lévő, csak telefonszámos sorból)."""
    out = []
    cimek = talalatok(e, h)
    for cim, elotte, utana, link in cimek:
        megnev, mondat = megnevezes(elotte, h)
        if not megnev and not mondat:
            megnev, mondat = megnevezes(utana, h)
        t = telefon(elotte + " " + utana) if tel else None
        if not megnev and link and link.get("tooltip"):  # a link tooltipje (képernyőtipp)
            megnev, mondat = megnevezes(link["tooltip"], h)
        if not megnev and not mondat and len(cimek) == 1:  # fölötte, ugyanabban az egységben
            for f in list(e.elotte())[::-1][:FELFELE_MAX if e.csoport is not None else 1]:
                if f.tipus == "tablazat" or (e.csoport is not None and f.csoport != e.csoport) or talalatok(f, h):
                    break
                if e.csoport is None and f.cimsor:
                    break
                if tel and _csak_telefon(f, h):
                    t = t or telefon(f.szoveg)
                    continue
                if cimke_sor(f.szoveg, h):
                    break
                megnev, mondat = megnevezes(f.szoveg, h)
                if megnev or mondat:
                    break
        if tel and not t and len(cimek) == 1:  # közvetlenül alatta egy csak telefonszámos sor
            k = e.kovetkezo()
            if k is not None and (e.csoport is None or k.csoport == e.csoport) and _csak_telefon(k, h):
                t = telefon(k.szoveg)
        out.append((megnev, cim, t, link))
    return out


def tabla_tetelek(e, h, tel=False):
    """Táblázat: soronként a horgonyok (a cellák szövegében vagy a cella hivatkozásában). A megnevezés sorrendje:
    a horgony saját cellája (a link látható szövege / a cella szövege a cím nélkül) -> ha a sorban csak ez az egy
    horgony van: a sor többi cellája -> a link tooltipje."""
    out = []
    for ri, sor in enumerate(e.sorok):
        cimek = {}  # cím -> (oszlop vagy None, link vagy None)
        for oi, cella in enumerate(sor):
            for m in h.minta.finditer(cella):
                cimek.setdefault(h.szovegbol(m.group(0)).lower(), [h.szovegbol(m.group(0)), oi, None])
        for l in e.linkek or []:
            c = h.link_cim(l["cim"]) if l.get("sor") == ri else None
            if c:
                for k in [k for k in cimek if k != c.lower() and _levagott(k, c, l)]:
                    del cimek[k]
                x = cimek.setdefault(c.lower(), [c, l.get("oszlop"), None])
                x[0], x[2] = c, l  # a link címe az érvényes
                x[1] = x[1] if l.get("oszlop") is None else l["oszlop"]
        if not cimek:
            continue
        t = next((x for x in (telefon(c) for c in sor) if x), None) if tel else None
        for c, oi, link in cimek.values():
            megnev = None
            if link and link.get("szoveg") and norm(link["szoveg"]) not in {norm(x) for x in ALTALANOS_LINKSZOVEG}:
                megnev = megnevezes(link["szoveg"], h)[0]
            if not megnev and oi is not None and oi < len(sor):
                megnev = megnevezes(sor[oi], h)[0]
            if not megnev and len(cimek) == 1:
                megnev = "; ".join(n for i, x in enumerate(sor) if i != oi for n in [megnevezes(x, h)[0]] if n) or None
            if not megnev and link and link.get("tooltip"):
                megnev = megnevezes(link["tooltip"], h)[0]
            out.append((megnev, c, t, link))
    return out


def dokumentum_tetelek(doc, h, tel=False):
    """A dokumentum törzsének összes horgonya: [(megnevezés, cím, telefon, hely, link, tooltip)], ismétlés nélkül;
    link: hivatkozás mögött is ott volt-e (bool) · tooltip: a link tooltipje, ha van."""
    out, latott = [], set()
    for e in doc.elemek():
        for megnev, cim, t, link in (tabla_tetelek(e, h, tel) if e.tipus == "tablazat" else bekezdes_tetelek(e, h, tel)):
            tetel = (megnev, cim, t, e.hely, link is not None, (link or {}).get("tooltip"))
            if tetel not in latott:
                latott.add(tetel)
                out.append(tetel)
    return out
