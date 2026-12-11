"""HTML olvasó (csak standard könyvtár), pl. folyamatmodellező (BIC) HTML-exportjához.

  <title>            dokumentumcím (0. szint)
  <h1>..<h6>         címsor 1..6. szint
  <p>, <div>, ...    bekezdés (minden blokkelem szövege külön bekezdés)
  <li>               listaelem (a beágyazás szintjével)
  <table>            táblázat (a <th> és <td> cellák; a beágyazott táblázat a cella szövegébe olvad)
  <header>/<footer>  élőfej / élőláb terület
  <area>, <img alt>  képtérkép-terület / kép felirata -> alakzat (exportált folyamatábráknál ez a kattintható elem)
  kihagyja: <script>, <style>, <nav>, <noscript>, <head> (a <title> kivételével)
Kódolás: a <meta charset> szerint, különben UTF-8, végül Windows-1250.
"""
import re
from html.parser import HTMLParser

from eszkoztar.elem import Elem

BLOKK = {"p", "div", "section", "article", "main", "aside", "blockquote", "pre", "dt", "dd", "caption", "figcaption",
         "address", "li", "h1", "h2", "h3", "h4", "h5", "h6", "form", "fieldset", "legend", "body", "text"}
KIHAGY = {"script", "style", "nav", "noscript", "template", "svg:style"}
URES = {"br", "hr", "img", "area", "meta", "link", "input", "col", "base", "wbr", "source"}


class _Olvaso(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elemek, self.buf, self.kihagy, self.lista = [], [], 0, 0
        self.terulet, self.cimke, self.tabla, self.cella, self.cim, self.fejben = [], None, [], None, [], False
        self.felkover = 0
        self.a_href, self.a_szoveg, self.linkek, self.cella_linkek = None, [], [], []  # <a href>: Elem.linkek

    # ---------- segédek ----------
    def _ter(self):
        return self.terulet[-1] if self.terulet else "torzs"

    def _flush(self):
        szoveg = re.sub(r"\s+", " ", "".join(t for t, _ in self.buf)).strip()
        if szoveg:
            vastag = sum(len(t.strip()) for t, b in self.buf if b)
            felkover = vastag >= len(szoveg.replace(" ", "")) * 0.9
            if self.cimke and self.cimke[0] == "h":
                self.elemek.append(Elem("cimsor", szoveg, szint=int(self.cimke[1]), terulet=self._ter(),
                                        felkover=felkover, linkek=self.linkek or None))
            else:
                self.elemek.append(Elem("bekezdes", szoveg, terulet=self._ter(), felkover=felkover,
                                        lista=self.lista - 1 if self.cimke == "li" and self.lista else None,
                                        linkek=self.linkek or None))
            self.linkek = []
        self.buf = []

    # ---------- HTMLParser ----------
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in KIHAGY:
            self.kihagy += 1
            return
        if tag == "head":
            self.fejben = True
        if self.kihagy or (self.fejben and tag != "title"):
            return
        if tag == "title":
            self.cim, self.cimke = [], "title"
            return
        if tag == "a" and a.get("href"):
            self.a_href, self.a_szoveg, self.a_title = a["href"].strip(), [], (a.get("title") or "").strip() or None
        if self.cella is not None:  # cellán belül minden szöveg a cellába kerül
            if tag in ("br", "p", "div", "li"):
                self.cella.append(" ")
            if tag == "table":
                self.tabla.append(None)  # beágyazott táblázat: jelző
            if tag in ("img", "area") and (a.get("alt") or a.get("title")):
                self.cella.append(" " + (a.get("alt") or a.get("title")) + " ")
            return
        if tag == "table":
            self._flush()
            self.tabla.append([])
            return
        if tag == "tr" and self.tabla:
            self.tabla[-1].append([])
            return
        if tag in ("td", "th") and self.tabla and self.tabla[-1] is not None:
            self.cella = []
            return
        if tag in ("header", "footer"):
            self._flush()
            self.terulet.append("elofej" if tag == "header" else "elolab")
            return
        if tag in ("ul", "ol"):
            self._flush()
            self.lista += 1
            return
        if tag in ("b", "strong"):
            self.felkover += 1
            return
        if tag in ("area", "img"):
            felirat = a.get("title") or a.get("alt")
            if felirat and felirat.strip():
                self._flush()
                self.elemek.append(Elem("alakzat", felirat.strip(), terulet=self._ter(), azonosito=a.get("href") or a.get("src"),
                                        alakzat_tipus="kepterkep" if tag == "area" else "kep"))
            return
        if tag in BLOKK or tag == "br":
            self._flush()
            if tag in BLOKK:
                self.cimke = tag

    def handle_endtag(self, tag):
        if tag in KIHAGY:
            self.kihagy = max(0, self.kihagy - 1)
            return
        if tag == "head":
            self.fejben = False
            return
        if self.kihagy:
            return
        if tag == "title":
            cim = re.sub(r"\s+", " ", "".join(self.cim)).strip()
            if cim:
                self.elemek.append(Elem("cimsor", cim, szint=0))
            self.cimke = None
            return
        if self.fejben:
            return
        if tag == "a" and self.a_href:
            link = {"cim": self.a_href, "szoveg": re.sub(r"\s+", " ", "".join(self.a_szoveg)).strip(),
                    "tooltip": self.a_title}
            if self.cella is not None and self.tabla and self.tabla[-1] is not None:
                self.cella_linkek.append({**link, "sor": len(self.tabla[-1]) - 1, "oszlop": len(self.tabla[-1][-1])})
            else:
                self.linkek.append(link)
            self.a_href = None
            return
        if self.cella is not None:
            if tag == "table" and self.tabla and self.tabla[-1] is None:
                self.tabla.pop()
            elif tag in ("td", "th") and (not self.tabla or self.tabla[-1] is not None):
                self.tabla[-1][-1].append(re.sub(r"\s+", " ", "".join(self.cella)).strip())
                self.cella = None
            return
        if tag == "table" and self.tabla:
            nyers = self.tabla.pop()
            megmarad = [i for i, r in enumerate(nyers) if any(c for c in r)]
            rows = [nyers[i] for i in megmarad]
            linkek = [{**l, "sor": megmarad.index(l["sor"])} for l in self.cella_linkek if l["sor"] in megmarad]
            self.cella_linkek = []
            if rows:
                self.elemek.append(Elem("tablazat", "\n".join(" | ".join(r) for r in rows), terulet=self._ter(),
                                        sorok=rows, linkek=linkek or None))
            return
        if tag in ("header", "footer") and self.terulet:
            self._flush()
            self.terulet.pop()
            return
        if tag in ("ul", "ol"):
            self._flush()
            self.lista = max(0, self.lista - 1)
            return
        if tag in ("b", "strong"):
            self.felkover = max(0, self.felkover - 1)
            return
        if tag in BLOKK:
            self._flush()
            self.cimke = None

    def handle_data(self, data):
        if self.kihagy:
            return
        if self.a_href is not None:
            self.a_szoveg.append(data)
        if self.cimke == "title":
            self.cim.append(data)
        elif self.fejben:
            return
        elif self.cella is not None:
            self.cella.append(data)
        else:
            self.buf.append((data, self.felkover > 0))


def _dekodol(nyers):
    m = re.search(rb"""<meta[^>]+charset=["']?([\w-]+)""", nyers[:4096], re.I)
    for kod in ([m.group(1).decode()] if m else []) + ["utf-8", "cp1250"]:
        try:
            return nyers.decode(kod)
        except (LookupError, UnicodeDecodeError):
            continue
    return nyers.decode("utf-8", errors="replace")


def olvas(path, cfg):
    p = _Olvaso()
    p.feed(_dekodol(path.read_bytes()))
    p.close()
    p._flush()
    # a <title> legyen az első elem (a dokumentumcím)
    elemek = sorted(p.elemek, key=lambda e: 0 if (e.cimsor and e.szint == 0) else 1)
    return elemek, {"oldal_ismert": False, "oldal_nev": "oldal", "modositva": None}
