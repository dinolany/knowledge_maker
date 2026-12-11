"""Közös rész: RACI-mátrix felismerése egy dokumentumban (Excel, Word, PDF, HTML).

RACI-mátrix: a sorok a tevékenységek (lépések), az oszlopok a szerepkörök, a cellákban R / A / C / I betűk
(akár több is: „A/R”, „R, C”, „(R)”, kisbetűvel is).
  szerepkör-oszlop  amelyikben legalább egy betűs cella van; legalább MIN_SZEREPKOR ilyen oszlop kell (így a
                    jelmagyarázat, pl. „R | Felelős”, nem mátrix)
  fejléc            oszloponként a betűs sorok fölötti legközelebbi kitöltött cella (több soros fejlécnél is,
                    pl. egy „Szerepkörök” sor alatt a szerepkörök nevei); ha a név a jobbra lévő, a törzsben üres
                    oszlopban folytatódik (PDF-ben szétesett fejléc), hozzáfűzi
  tevékenység       balról az első nem betűs oszlop, amelyben a sorok legalább felében szöveg áll (a sorszám-
                    oszlop nem); az eredeti sorszám / felsorolásjel lemarad
  folytatás         a fejléc nélküli, ugyanannyi oszlopos táblázat (új oldal a PDF-ben, üres sor utáni blokk az
                    Excelben) az előző mátrix folytatása
Ha egy dokumentumban több mátrix van, a legnagyobb számít. PDF-ben, ha rácsvonal nélkül nem ismerhető fel
táblázat, a szavak helyéből rakja össze (_pdf_szavakbol: az oszlopok a különálló betűk helyei).
"""
import re

from common import norm

BETU = re.compile(r"^\s*[(\[]?\s*[RACI](\s*[,/;+&]?\s*[RACI])*\s*[)\]*]?\s*$", re.I)
MIN_BETU = 2       # ennyi betűs cella kell egy mátrixhoz
MIN_SZEREPKOR = 2  # ennyi szerepkör-oszlop kell (a jelmagyarázatnak csak egy betűs oszlopa van)
SORREND = "RACI"
_SORSZAM = re.compile(r"^\s*(\d+(\.\d+)*[.)]?|[a-z][.)]|[-–•*])\s+", re.I)


def betuk(cella):
    """A cella RACI-betűi sorrendben, ismétlés nélkül ("A/R" -> "RA"); nem RACI-cella: ""."""
    return "".join(b for b in SORREND if b in cella.upper()) if cella and BETU.match(cella) else ""


def sorszam_nelkul(s):
    """A tevékenység szövege az eredeti sorszám / felsorolásjel nélkül ("1.2. Kivizsgálás" -> "Kivizsgálás")."""
    return re.sub(r"\s+", " ", _SORSZAM.sub("", s or "")).strip()


def _betuszam(s):  # a szöveg betűinek száma
    return sum(ch.isalpha() for ch in s or "")


def _matrix(sorok, elozo=None, racs=None):
    """Egy táblázat sorai -> (fejléc {oszlop: szerepkör}, [(tevékenység, {szerepkör: betűk})], oszlopszám) vagy None.
    elozo: az előző mátrix fejléce és oszlopszáma (fejléc nélküli folytatáshoz) · racs: az egyesített cellák
    lefedése (Elem.racs, DOCX): a fejlécben az egyesített cella szövege az összes átfogott oszlopé."""
    if not sorok:
        return None
    if racs:  # a fejléchez: az egyesített cella szövege minden átfogott oszlopban
        teli = [[r[f[j]] if j < len(f) and f[j] < len(r) else r[j] for j in range(len(r))] for r, f in zip(sorok, racs)]
    else:
        teli = sorok
    betus = [i for i, r in enumerate(sorok) if any(betuk(c) for c in r)]
    if sum(1 for i in betus for c in sorok[i] if betuk(c)) < MIN_BETU:
        return None
    osz = max(len(r) for r in sorok)
    szerep_osz = sorted({j for i in betus for j, c in enumerate(sorok[i]) if betuk(c)})
    if len(szerep_osz) < MIN_SZEREPKOR:
        return None
    elso = betus[0]
    ures = {k for k in range(osz) if k not in szerep_osz  # a törzsben üres oszlop (pl. szétesett fejlécszó)
            and not any(k < len(sorok[i]) and sorok[i][k].strip() for i in betus)}
    fej = {}
    for j in szerep_osz:  # a legközelebbi kitöltött, nem betűs cella a betűs sorok fölött
        hi = next((i for i in range(elso - 1, -1, -1)
                   if j < len(teli[i]) and teli[i][j].strip() and not betuk(teli[i][j])), None)
        if hi is None:
            fej[j] = None
            continue
        nev, k = [teli[hi][j].strip()], j + 1
        while not racs and k in ures and k < len(sorok[hi]) and sorok[hi][k].strip():  # PDF: „Compliance | csapat”
            nev.append(sorok[hi][k].strip())
            k += 1
        fej[j] = " ".join(nev)
    if not any(fej.values()):
        if not elozo or elozo[1] != osz:  # se fejléc, se folytatható előző mátrix
            return None
        fej = elozo[0]
        szerep_osz = sorted(fej)
    # a tevékenység: balról az első nem betűs oszlop, amelyben a betűs sorok legalább felében szöveg áll
    # (a sorszám-oszlopban nincs, a leírás / kimenet oszlopok általában utána jönnek)
    tev_osz = next((j for j in range(osz) if j not in szerep_osz
                    and 2 * sum(1 for i in betus if j < len(sorok[i]) and _betuszam(sorszam_nelkul(sorok[i][j])))
                    >= len(betus)), None)
    if tev_osz is None:
        return None
    sorlista = []
    for i in betus:
        r = sorok[i]
        tev = sorszam_nelkul(r[tev_osz]) if tev_osz < len(r) else ""
        if tev:
            sorlista.append((tev, {fej[j]: betuk(r[j]) for j in szerep_osz
                                   if j < len(r) and fej.get(j) and betuk(r[j])}))
    return (fej, sorlista, osz) if sorlista else None


def _tablakbol(tablak):
    """[(hely, sorok)] -> [(hely, [(tevékenység, {szerepkör: betűk})], [szerepkörök a fejléc sorrendjében])], a
    folytatásokat az előzőhöz fűzve."""
    out, elozo = [], None
    for hely, sorok, *racs in tablak:
        m = _matrix(sorok, elozo, racs[0] if racs else None)
        if not m:
            continue
        fej, sorlista, osz = m
        if elozo and fej is elozo[0] and out:
            out[-1] = (out[-1][0], out[-1][1] + sorlista, out[-1][2])
        else:
            out.append((hely, sorlista, list(dict.fromkeys(fej[j] for j in sorted(fej) if fej[j]))))
        elozo = (fej, osz)
    return out


SOR_TUR = 3       # PDF: ennyi pont eltérésen belül egy sorban van két szó
KULON = 12        # PDF: ennyi pont szabad hely kell egy betű két oldalán, hogy önálló RACI-cella legyen
OSZLOP_TUR = 20   # PDF: ennyi ponton belül ugyanabban az oszlopban van két betű


def _pdf_szavakbol(path):
    """PDF rácsvonal nélkül: a mátrix a szavak helyéből. Az oszlopok a különálló R/A/C/I betűk helyei (a határ két
    szomszédos oszlop között félúton); a fejléc a betűs sorok fölötti sor(ok) szavai oszloponként; a tevékenység az
    első oszlophatártól balra eső szöveg. -> [(hely, sorok)] a _matrix() bemenetének alakjában."""
    import pdfplumber
    from eszkoztar.olvaso_pdf import forgatott, forgatott_szoveg
    out = []
    with pdfplumber.open(path) as pdf:
        for n, page in enumerate(pdf.pages, start=1):
            sorok = []
            forg = [c for c in page.chars if forgatott(c)]  # elforgatott (pl. 90°-os) fejlécek betűi
            vizszintes = page.filter(lambda o: o.get("object_type") != "char" or not forgatott(o))
            for w in sorted(vizszintes.extract_words(), key=lambda w: (round(w["top"]), w["x0"])):
                if sorok and abs(sorok[-1][0] - w["top"]) <= SOR_TUR:
                    sorok[-1][1].append(w)
                else:
                    sorok.append((w["top"], [w]))
            sorok = [sorted(ws, key=lambda w: w["x0"]) for _, ws in sorok]
            betu = []  # (sor, szó): önálló betűcella
            for si, ws in enumerate(sorok):
                for k, w in enumerate(ws):
                    bal = w["x0"] - ws[k - 1]["x1"] if k else 99
                    jobb = ws[k + 1]["x0"] - w["x1"] if k + 1 < len(ws) else 99
                    if betuk(w["text"]) and bal > KULON and jobb > KULON and k:
                        betu.append((si, w))
            kozepek = []
            for x in sorted((w["x0"] + w["x1"]) / 2 for _, w in betu):
                if kozepek and x - kozepek[-1][-1] <= OSZLOP_TUR:
                    kozepek[-1].append(x)
                else:
                    kozepek.append([x])
            if len(kozepek) < MIN_SZEREPKOR:
                continue
            kp = [sum(k) / len(k) for k in kozepek]
            hatar = [kp[0] - (kp[1] - kp[0]) / 2] + [(a + b) / 2 for a, b in zip(kp, kp[1:])] + [page.width + 1]

            def oszlop(w):
                x = (w["x0"] + w["x1"]) / 2
                return next((j for j in range(len(kp)) if hatar[j] <= x < hatar[j + 1]), None)

            betus_sorok = sorted({si for si, _ in betu})
            tabla = []
            fej_si = next((si for si in range(betus_sorok[0] - 1, -1, -1)
                           if len({oszlop(w) for w in sorok[si]} - {None}) * 2 >= len(kp)), None)
            fej_sorok = [] if fej_si is None else ([fej_si - 1] if fej_si and all(oszlop(w) is not None
                                                                                   for w in sorok[fej_si - 1]) else []) + [fej_si]
            fej = [""] * (len(kp) + 1)
            for si in fej_sorok:  # több soros (tördelt) fejléc: oszloponként összefűzve
                for w in sorok[si]:
                    j = oszlop(w)
                    if j is not None:
                        fej[j + 1] = (fej[j + 1] + " " + w["text"]).strip()
            # elforgatott fejléc (bármilyen szögben): oszloponként a betűs sorok fölötti forgatott betűk, a saját
            # irányukban olvasva; ha a szerepkör-oszlopok legalább felénél van ilyen, a fejléc ez (a vízszintes sorok
            # fölötte, pl. a jelmagyarázat, nem fejléc)
            elso = min(w["top"] for _, w in betu)
            forg_fej = [forgatott_szoveg([c for c in forg if c["bottom"] <= elso + SOR_TUR and oszlop(c) == j])
                        for j in range(len(kp))]
            if sum(1 for x in forg_fej if x) * 2 >= len(kp):
                fej = [""] + forg_fej
            tabla.append(fej)
            for si in betus_sorok:
                r = [""] * (len(kp) + 1)
                r[0] = " ".join(w["text"] for w in sorok[si] if w["x1"] <= hatar[0])
                for w in sorok[si]:
                    j = oszlop(w)
                    if j is not None and betuk(w["text"]):
                        r[j + 1] = w["text"]
                tabla.append(r)
            out.append((f"{n}. oldal", tabla))
    return out


def matrix(doc):
    """A dokumentum RACI-mátrixa (a legnagyobb): (hely, [(tevékenység, {szerepkör: betűk})], [szerepkörök]) vagy
    None."""
    tablak = [(t.hely, t.sorok, t.racs) for t in doc.elemek() if t.tipus == "tablazat" and t.sorok]
    talalt = _tablakbol(tablak)
    if not talalt and doc.formatum == "pdf":
        try:
            talalt = _tablakbol(_pdf_szavakbol(doc.path))
        except Exception:  # sérült PDF: nincs mátrix
            talalt = []
    return max(talalt, key=lambda m: sum(len(k) for _, k in m[1]) + len(m[1]), default=None)


# ---------- a RACI mint ADAT (struktúra, nem szöveg) ----------
# {"szerepkorok": [szerepkör, ...], "lepesek": [{"lepes": tevékenység, "kiosztas": {szerepkör: "R" | "A" | "RA" ...}}]}
# Ebből jön a Folyamat RACI tudáselem értéke, és ebből (szöveg nélkül) a szereplők és a lépések.
SZEREP = {"A": "jóváhagyó", "R": "végrehajtó", "C": "közreműködő", "I": "tájékoztatandó"}  # erősség szerinti sorrend
# (R: a lépés végrehajtója, NEM a folyamatfelelős; a „felelős” szerep a folyamatleírás kifejezett felelőse)


def raci(doc):
    """A dokumentum RACI-mátrixa adatként: (hely, {"szerepkorok", "lepesek"}) vagy None. Dokumentumonként egyszer
    számolja (a RACI, a szereplők és a lépések kinyerője is ezt használja)."""
    if not hasattr(doc, "_raci_adat"):
        m = matrix(doc)
        if not m:
            doc._raci_adat = None
        else:
            hely, sorok, fejlec = m
            hasznalt = {sz for _, k in sorok for sz in k}
            szerepkorok = [sz for sz in fejlec if sz in hasznalt]  # a fejléc sorrendjében
            doc._raci_adat = (hely, {"szerepkorok": szerepkorok,
                                     "lepesek": [{"lepes": tev, "kiosztas": dict(k)} for tev, k in sorok]})
    return doc._raci_adat


def hosszu(adat):
    """A RACI hosszú alakban (mint egy adatbázistábla): [(lépés sorszáma, lépés, szerepkör, betű)]."""
    return [(i, l["lepes"], sz, b) for i, l in enumerate(adat["lepesek"], start=1)
            for sz, bs in l["kiosztas"].items() for b in bs]


def szereplok(adat):
    """Szerepkörönként a legerősebb betűje szerinti szerep (A > R > C > I): [{szerep, szerepkor, nev}]."""
    betuk = {sz: "" for sz in adat["szerepkorok"]}  # a fejléc sorrendjében
    for _, _, sz, b in hosszu(adat):
        betuk[sz] += b
    return [{"szerep": next(SZEREP[x] for x in SZEREP if x in b), "szerepkor": sz, "nev": None}
            for sz, b in betuk.items() if b]


def szoveg(adat):
    """Megjelenítés (nem ebből dolgozunk): soronként egy lépés, a betűkkel."""
    return "\n".join(f"{i}. {l['lepes']}" + (" — " + "; ".join(f"{b}: {sz}" for sz, b in l["kiosztas"].items())
                                             if l["kiosztas"] else "")
                     for i, l in enumerate(adat["lepesek"], start=1))


# ---------- BIC Word export: a RACI lista alakban ----------
# „Responsibilities in the process”: soronként egy lépés, mellette a kiosztás „R - Change manager” alakban (egy
# cellában több is lehet, soronként / ';'-vel; a lépés nélküli sor az előző lépés folytatása).
BIC_RACI_FEJEZETEK = ["responsibilities in the process"]
BIC_RACI_FEJLEC = ["process step", "folyamatlépés", "lépés"]
_KIOSZTAS = re.compile(r"^\s*([RACI](?:\s*[,/]\s*[RACI])*)\s*[-–:]\s*(\S.*?)\s*$")


def _kiosztasok(cella):
    """Egy cella „R - X” kiosztásai: [(betűk, szerepkör)]; ha a cella nem ilyen: []."""
    reszek = [x for x in re.split(r"\s*(?:\n|;)\s*", cella or "") if x.strip()]
    talalt = [_KIOSZTAS.match(x) for x in reszek]
    if not reszek or not all(talalt):
        return []
    return [("".join(b for b in SORREND if b in m.group(1).upper()), m.group(2)) for m in talalt]


def bic_raci(doc):
    """A BIC Word export RACI-ja adatként: (hely, {"szerepkorok", "lepesek"}) vagy None (dokumentumonként egyszer)."""
    if hasattr(doc, "_bic_raci"):
        return doc._bic_raci
    doc._bic_raci = None
    fz = doc.szakasz(*BIC_RACI_FEJEZETEK)
    if fz.cim is None:
        return None
    lepesek = []
    for t in fz.tablazatok():
        for r in t.sorok:
            cellak = [c.strip() for c in r if c and c.strip()]
            if not cellak or norm(cellak[0]) in {norm(f) for f in BIC_RACI_FEJLEC}:
                continue
            kiosztas = [k for c in cellak for k in _kiosztasok(c)]
            szoveg = " ".join(c for c in cellak if not _kiosztasok(c))
            if szoveg:
                lepesek.append({"lepes": sorszam_nelkul(szoveg), "kiosztas": {}})
            if lepesek:  # lépés nélküli sor: az előző lépés további kiosztása
                for b, sz in kiosztas:
                    k = lepesek[-1]["kiosztas"]
                    k[sz] = "".join(x for x in SORREND if x in k.get(sz, "") + b)
    lepesek = [l for l in lepesek if l["lepes"]]
    if lepesek:
        szerepkorok = list(dict.fromkeys(sz for l in lepesek for sz in l["kiosztas"]))
        doc._bic_raci = (fz.hely, {"szerepkorok": szerepkorok, "lepesek": lepesek})
    return doc._bic_raci
