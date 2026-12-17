"""Forrásdokumentumok (DOCX, PDF, PPTX, kép) -> tudáselemek (SQLite), inkrementális frissítéssel.

ALAPELV: a tudásbázisba csak definiált tudáselem kerül (tudaselemek.json). Amiről nincs tudáselem-típus,
az nem kerül az adatbázisba. A tudásbázist forrásként kapja a Copilot (kimenet.py); hogy mikor
válaszol az LLM, azt a Copilotban állítjuk be, nem itt.

A teljes futás három lépése: 1. mappaszerkezet -> landscape-ek (folyamat, szabályzat, security),
2. minden dokumentum kategóriája (kategorizalas.py), 3. a kinyerők. Ki- és bekapcsolásuk: vezerlo.json.

Használat:
  py extract.py <mappa>                 szinkron: csak az új / módosult fájlokat dolgozza fel,
                                        a mappából eltűnt fájlok jelöltjeit törli
  py extract.py <mappa> --full          minden fájl újrafeldolgozása
  py extract.py --file <fájl> ...       egy fájl felvétele / frissítése   (Power Automate: fájl létrejött / módosult)
  py extract.py --remove <fájl> ...     egy fájl törlése                  (Power Automate: fájl törölve)
  közös kapcsolók: [--db szabalyzat.db] [--kimenet kimenet] [--json]
  minden frissítés után elkészül: kimenet/tudasbazis.html (embernek), kimenet/tudasgraf.html,
  kimenet/dataverse/*.csv|json (Copilot-forrás: Dataverse tábla)

Eszközök új tudáselem-típus / kinyerő írásához (az adatbázishoz nem nyúlnak):
  py extract.py --szerkezet <fájl>                     mit lát a program a dokumentumban: elemek, és melyik eszközzel érhetők el
  py extract.py --proba <fájl | mappa> [--tipus T]     a kinyerők próbafuttatása: milyen jelölteket találnak, hol,
                                                       milyen kulccsal, és mi a hiba (pl. hiányzó tárgymező)

Felépítés:
  extract.py              közös eszközök: Dokumentum (kereső metódusok),
                          a kinyerők betöltése, adatbázis, inkrementális frissítés
  kinyerok/_sablon.py     a sablon kinyerő: Jelolt, Kinyero alaposztály, egységes összehasonlítás és hibaesetek
  tudaselemek.json        a bekapcsolt típusok listája + a dokumentumforrások (melyik dokumentumtípus, melyik dátum)
  kinyerok/<típus>.py     egy típus teljes leírása: tárgy, források sorrendben és szorzóval, kinyerés, összehasonlítás, hibalista
  tudas.py                a jelöltekből a tudáselemek feloldása + hibalista

Táblák:
  TUDÁSBÁZIS (ebből készül a Copilot-forrás)
    tudaselem          kulcsonként egy sor: a választott érték, forrás, dátum, megbízhatóság, állapot
    tudaselem_jelolt   a bizonyítékok: minden forrásdokumentum minden talált értéke (vagy üres cellája)
    tudaselem_hiba     a tudáselemek hibalistája: hiány / pótlás / eltérés a jelöltek között (csak tények,
                       címzett és küldés nincs; ebből dolgozik az LLM és a Power Automate)
  TECHNIKAI (nem kerül a kimenetbe)
    forrasdokumentum   melyik fájlt dolgoztuk fel, milyen ujjlenyomattal (az inkrementális frissítéshez)
    valtozas           napló: mikor melyik fájl miatt mi változott
    meta               séma- és konfigurációverzió

Hogyan dönti el, mit kell újrafeldolgozni:
  1. fájl-ujjlenyomat változatlan                     -> kihagyja, meg sem nyitja
  2. a fájl változott, de a tudáselemekhez szükséges
     adat ugyanaz (pl. csak egy bekezdés szövege más) -> nincs változás a tudásbázisban
  3. a jelöltek változtak                             -> a fájl jelöltjeit lecseréli, majd újra feloldja a tudáselemeket
  Sérült fájlnál a korábbi jelöltek megmaradnak, a riport jelzi a hibát.
  Egy futás egyetlen tranzakció.
"""
import argparse
import contextlib
import datetime
import hashlib
import importlib
import json
import re
import sqlite3
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

from common import hosszu_ut, norm
from eszkoztar import Dokumentum, forras_fajlok, relativ_ut, tipus_fajlhoz
from eszkoztar.jellemzok import alap
from eszkoztar.kategoria import dokumentumtipus
from eszkoztar.folyamatlista import folyamatok, mappa_folyamata, nev_kulcs
from eszkoztar import forraszip
from eszkoztar import vezerlo
from eszkoztar.formatumok import allapot as formatum_allapot
from eszkoztar.elem import CIMKE  # noqa: F401  (a kinyerők innen is importálhatják)
import tudas

HERE = Path(__file__).parent

# Növeld, ha a séma változik (a régi adatbázis ilyenkor újraépül),
# illetve ha a kinyerő logika változik (ilyenkor minden fájl újrafeldolgozódik).
SCHEMA_VERSION = "13"
EXTRACTOR_VERSION = "6"
EXTRACT_CFG_KEYS = ("heading_styles", "numbered_heading_fallback", "metadata_labels", "matrix_columns",
                    "ocr", "pdf", "formatumok", "vsdx")

SCHEMA = """
CREATE TABLE meta (kulcs TEXT PRIMARY KEY, ertek TEXT);
CREATE TABLE forrasdokumentum (
  id INTEGER PRIMARY KEY, fajl TEXT UNIQUE, dokumentum_tipus TEXT, azonosito TEXT, cim TEXT, verzio TEXT,
  datum TEXT, datum_forras TEXT, gazda TEXT, fajl_hash TEXT, tartalom_hash TEXT, feldolgozva TEXT,
  figyelmeztetes TEXT, ujjlenyomat TEXT, olvashatosag INTEGER, duplikatum TEXT);
CREATE TABLE tudaselem_jelolt (
  id INTEGER PRIMARY KEY, dokumentum_id INTEGER REFERENCES forrasdokumentum(id), tipus TEXT, forras TEXT,
  targy TEXT, targy_megnevezes TEXT, tudaselem_kulcs TEXT, parositas TEXT,
  ertek_szoveg TEXT, ertek TEXT, datum TEXT, megbizhatosag REAL, hely TEXT, egyezes TEXT);
CREATE INDEX ix_jelolt_dok ON tudaselem_jelolt(dokumentum_id);
CREATE TABLE folyamat (
  id INTEGER PRIMARY KEY, azonosito TEXT, nev TEXT, terulet TEXT, mappa TEXT UNIQUE);
CREATE TABLE szabalyzat (
  id INTEGER PRIMARY KEY, kulcs TEXT UNIQUE, tipus TEXT, azonosito TEXT, nev TEXT, mappa TEXT UNIQUE, gyoker TEXT);
CREATE TABLE forrasfajl (fajl TEXT PRIMARY KEY);
CREATE TABLE tudaselem (
  id INTEGER PRIMARY KEY, kulcs TEXT UNIQUE, tipus TEXT, targy TEXT, targy_megnevezes TEXT,
  ertek TEXT, ertek_szoveg TEXT, forras TEXT, forras_fajl TEXT, forras_hely TEXT, forras_datum TEXT,
  megbizhatosag REAL, szint TEXT, allapot TEXT, jeloltek INTEGER);
CREATE TABLE entitas_kartya (
  id INTEGER PRIMARY KEY, kulcs TEXT UNIQUE, tipus TEXT, megnevezes TEXT, adatok TEXT);
CREATE TABLE valtozas (
  id INTEGER PRIMARY KEY, idopont TEXT, fajl TEXT, muvelet TEXT, reszletek TEXT);
CREATE TABLE tudaselem_hiba (
  id INTEGER PRIMARY KEY, kulcs TEXT UNIQUE, tudaselem_kulcs TEXT, tipus TEXT, eset TEXT,
  targy TEXT, targy_megnevezes TEXT, dokumentum TEXT, szoveg TEXT, jeloltek TEXT, eszlelve TEXT, sulyossag TEXT);
"""


# ==================================================================================================
# KÖZÖS ESZKÖZÖK A KINYERÉSHEZ
#   Dokumentum  – egy beolvasott forrásdokumentum (DOCX, PDF, PPTX, kép), kereső metódusokkal: eszkoztar/
#   Jelolt      – egy kinyert állítás: tárgy + érték szövege + hely a dokumentumban
#   Kinyero     – alaposztály (kinyerok/_sablon.py, a közös hibakezeléssel); típusonként a
#                 kinyerok/<tipus_kod>.py szabja személyre
# ==================================================================================================

# Jelolt és Kinyero a sablon kinyerőben vannak (kinyerok/_sablon.py): ott a közös hibakezelés is.
# Itt csak továbbadjuk, hogy a régi "from extract import Jelolt, Kinyero" is működjön.
from kinyerok._sablon import SULYOSSAGOK, Jelolt, Kinyero  # noqa: E402,F401


KINYEROK_DIR = HERE / "kinyerok"


def load_kinyerok(reg):
    """{típuskód: Kinyero példány} a tudaselemek.json típusaihoz (kinyerok/<kód>.py, vagy a típus 'kinyero' mezője)."""
    out = {}
    for kod, t in reg["tipusok"].items():
        modname = t.get("kinyero", kod)
        try:
            mod = importlib.import_module(f"kinyerok.{modname}")
        except ModuleNotFoundError as e:
            raise RuntimeError(f"A(z) '{kod}' tudáselem-típushoz nincs kinyerő: kinyerok/{modname}.py ({e})") from e
        cls = next((c for c in vars(mod).values()
                    if isinstance(c, type) and issubclass(c, Kinyero) and c.tipus == kod), None)
        if cls is None:
            raise RuntimeError(f"kinyerok/{modname}.py: nincs Kinyero alosztály tipus = '{kod}' értékkel")
        felulirt = [m for m in Kinyero.ROGZITETT if getattr(cls, m) is not getattr(Kinyero, m)]
        if felulirt:
            raise RuntimeError(f"kinyerok/{modname}.py: a(z) {', '.join(felulirt)} a sablon kinyerő (kinyerok/_sablon.py) "
                               f"egységes menete, nem írható felül; az eltéréseket az elteresek() adja meg")
        k = cls(t, reg)
        missing = [f for f in t["forrasok"] if not callable(getattr(k, f, None))]
        if missing:
            raise RuntimeError(f"kinyerok/{modname}.py: hiányzó forrás metódus(ok): {', '.join(missing)}")
        for eset, ell in t.get("ellenorzesek", {}).items():
            if ell.get("osszevetve") not in reg["tipusok"]:
                raise RuntimeError(f"kinyerok/{modname}.py, ELLENORZESEK[{eset!r}]: ismeretlen 'osszevetve' típus: "
                                   f"{ell.get('osszevetve')}")
            if ell.get("vizsgalt") not in ("tudaselem", "jeloltek"):
                raise RuntimeError(f"kinyerok/{modname}.py, ELLENORZESEK[{eset!r}]: a 'vizsgalt' értéke "
                                   f"'tudaselem' vagy 'jeloltek' lehet, nem {ell.get('vizsgalt')!r}")
            if ell.get("sulyossag", "nagy") not in SULYOSSAGOK:
                raise RuntimeError(f"kinyerok/{modname}.py, ELLENORZESEK[{eset!r}]: ismeretlen súlyosság: "
                                   f"{ell.get('sulyossag')!r} (lehet: {', '.join(SULYOSSAGOK)})")
            if not callable(getattr(k, ell.get("szabaly", ""), None)):
                raise RuntimeError(f"kinyerok/{modname}.py: hiányzik az ellenőrzés metódusa: {ell.get('szabaly')} "
                                   f"(ELLENORZESEK[{eset!r}])")
        out[kod] = k
    return out


def kinyerok_hash():
    """A kinyerők (és a tárgykezelés, tudas.py) forráskódjának ujjlenyomata: ha átírod, a következő szinkron
    mindent újraolvas."""
    h = hashlib.sha256()
    for f in sorted(KINYEROK_DIR.glob("*.py")) + sorted((HERE / "eszkoztar").glob("*.py")) + [HERE / "tudas.py"]:
        h.update(f.name.encode() + f.read_bytes())
    return h.hexdigest()[:16]


def candidates(doc, reg, kinyerok, hibak=None, csak_gyujto=False):
    """A dokumentumból minden tudáselem-típus jelöltjei + a kinyerők figyelmeztetései.
    Egy forrás akkor fut, ha a dokumentum típusai között van a forrás dokumentum_tipus-a. Üres értékű jelölt nincs.
    Hibrid dokumentumnál a típusok forrásai a FORRASOK sorrendjében próbálkoznak, és az első eredményes típusé számít:
    így egy dokumentum ugyanabból a szövegből nem ad két, egymással versengő jelöltet.
    Hogy a jelölt melyik folyamathoz tartozik, azt a feloldás dönti el (tudas.resolve, a folyamatlista alapján).
    Ha egy jelölt tárgya nem felel meg a definíciónak, az a kinyerő hibája: alapból leáll (semmi sem módosul);
    ha 'hibak' lista van megadva (próbafuttatás), oda gyűjti és megy tovább.
    csak_gyujto: csak a gyűjtő típusok (kontakt, hivatkozás)."""
    out, warns = [], []
    for tipus_kod, t in reg["tipusok"].items():
        if csak_gyujto and not t.get("gyujto"):
            continue
        k, eredmenyes = kinyerok[tipus_kod], None
        for forras in t["forrasok"]:
            f = tudas.forras_def(reg, t, forras)
            if f["dokumentum_tipus"] not in doc.tipusok or eredmenyes not in (None, f["dokumentum_tipus"]):
                continue
            jeloltek = k.kinyer(doc, forras)
            if len(doc.tipusok) == 1:  # hibridnél nem hiba, ha az egyik típusa szerint nincs benne
                warns += k.ellenoriz(doc, forras, jeloltek)
            if any((j.ertek_szoveg or "").strip() for j in jeloltek):
                eredmenyes = f["dokumentum_tipus"]
            for j in jeloltek:
                text = (j.ertek_szoveg or "").strip()
                if not text:
                    continue
                err = tudas.targy_ellenoriz(tipus_kod, t, j.targy)
                if err:
                    msg = f"kinyerok/{t.get('kinyero', tipus_kod)}.py, {forras}() — {j.hely or '?'}: {err}"
                    if hibak is None:
                        raise RuntimeError(f"{doc.fajl}: {msg}")
                    hibak.append(msg)
                    continue
                targy = {m: v.strip() for m, v in j.targy.items() if v and v.strip()}
                out.append({
                    "tipus": tipus_kod, "forras": forras, "hely": j.hely,
                    "targy": json.dumps(targy, ensure_ascii=False, sort_keys=True),
                    "targy_megnevezes": tudas.targy_megnevezes(t, targy),
                    "parositas": nev_kulcs(targy.get("folyamat")) or None,
                    "ertek_szoveg": text,
                    "ertek": json.dumps(j.ertek if j.ertek is not None else k.ertelmez(text), ensure_ascii=False),
                    "datum": doc.datum, "megbizhatosag": round(f["megbizhatosag"] * (j.szorzo or 1.0), 3)})
    return out, warns


def validate_doc(doc):
    """Dokumentumszintű ellenőrzés (a típusonkénti ellenőrzés a kinyerőkben van). Csak a szabályzatra és a
    folyamatleírásra van szabály; a többi típusra (pl. one pager, BIC-ábra) még nincs, azokra nem jelez."""
    if "folyamatleiras" in doc.tipusok:
        if doc.datum_forras != "fejléc":
            return [f"nincs módosítás dátum a fejlécben; a fájl metaadatát használjuk ({doc.datum or 'az sincs'})"]
        return []
    if not {"sz", "ut", "ie"} & set(doc.tipusok):
        return []
    return [f"hiányzó fejléc mező: {label}" for val, label in
            ((doc.azonosito, "azonosító"),) if not val]  # a gazda és a hatály: kinyerok/birgazda.py, birhataly.py


# ---------- adatbázis ----------

def now_iso():
    return datetime.datetime.now().isoformat(timespec="seconds")


def cfg_hash(cfg, reg):
    relevant = {k: cfg.get(k) for k in EXTRACT_CFG_KEYS}
    relevant["_extractor"] = EXTRACTOR_VERSION
    relevant["_kategoriak"] = (HERE / "kategoriak.json").read_text(encoding="utf-8")  # a dokumentumtípusok szabályai
    relevant["_tudaselemek"] = reg  # új / módosított tudáselem-típus -> minden fájl újraolvasása
    relevant["_kinyerok"] = kinyerok_hash()  # átírt kinyerő -> minden fájl újraolvasása
    return hashlib.sha256(json.dumps(relevant, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def get_meta(con, key):
    r = con.execute("SELECT ertek FROM meta WHERE kulcs=?", (key,)).fetchone()
    return r[0] if r else None


def set_meta(con, key, value):
    con.execute("INSERT OR REPLACE INTO meta (kulcs, ertek) VALUES (?,?)", (key, value))


def open_db(db_path):
    """Megnyitja az adatbázist; ha nem létezik vagy régi a sémája, (újra)létrehozza."""
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA journal_mode=WAL")  # a futó szerver olvashat frissítés közben is
    has_meta = con.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone()
    if not has_meta or get_meta(con, "schema_version") != SCHEMA_VERSION:
        old = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                         "AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '%fts_%'")]
        for t in sorted(old, key=lambda n: not n.endswith("fts")):  # a virtuális tábla előbb
            con.execute(f"DROP TABLE IF EXISTS {t}")
        con.executescript(SCHEMA)
        set_meta(con, "schema_version", SCHEMA_VERSION)
        con.commit()
    return con


def olvasasra(db_path):
    """Az adatbázis a kimenetek (graf.py, kimenet.py) elkészítéséhez. Ha nincs meg (pl. törölték) vagy üres fájl: egy üres
    adatbázis a memóriában, így a kimenet is üres lesz, és nem a korábbi futásé marad ott. Fájlt nem hoz létre."""
    if Path(db_path).is_file():
        con = sqlite3.connect(db_path)
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='meta'").fetchone():
            return con
        con.close()
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    return con


def kimenet_kinyeres_nelkul(db, ki, reg=None):
    """Ha kinyerés nem futott: a gráf (és ha korábban készült, a tudasbazis.html is) az adatbázis MOSTANI állapotából."""
    import graf
    import kimenet
    if (Path(ki) / "tudasbazis.html").exists():
        kimenet.write_kimenet(db, ki, reg)
    print(f"Gráf:      {Path(ki) / 'tudasgraf.html'}  ({graf.write_graph(db, Path(ki) / 'tudasgraf.html', reg)})"
          + ("" if Path(db).is_file() else "; nincs adatbázis, ezért a folyamatok üresek"))


def _log(con, fajl, muvelet, reszletek=""):
    con.execute("INSERT INTO valtozas (idopont, fajl, muvelet, reszletek) VALUES (?,?,?,?)",
                (now_iso(), fajl, muvelet, reszletek))


def _diff_summary(con, did, new_cands):
    """Mi változott a dokumentum jelöltjeiben (emberi olvasásra)."""
    old = {(r[0], r[1]): r[2] for r in con.execute(
        "SELECT tipus, targy_megnevezes, ertek_szoveg FROM tudaselem_jelolt WHERE dokumentum_id=?", (did,))}
    new = {(c["tipus"], c["targy_megnevezes"]): c["ertek_szoveg"] for c in new_cands}
    out = [f"új: {f} ({t})" for (t, f) in new if (t, f) not in old]
    out += [f"törölt: {f} ({t})" for (t, f) in old if (t, f) not in new]
    out += [f"{f} ({t}): {old[(t, f)] or '—'} -> {new[(t, f)] or '—'}" for (t, f) in new
            if (t, f) in old and old[(t, f)] != new[(t, f)]]
    return "; ".join(out) or "a dokumentum adatai változtak (pl. dátum), a jelöltek értéke nem"


IDOKORLAT_MP = 120  # alapérték; config.json "idokorlat_mp" (0: nincs időkorlát, a feldolgozás a fő folyamatban fut)


def idokorlat(cfg):
    v = cfg.get("idokorlat_mp", IDOKORLAT_MP)
    return float(v) if v else None


def _kinyeres(doc, reg, kinyerok):
    """A beolvasott dokumentumból ami az adatbázisba kerül (a fő folyamatnak visszaküldhető, egyszerű adat)."""
    eleje = bool(doc.cfg.get("csak_eleje"))  # nagy fájl (_eleje_cfg)
    cands, kinyero_warns = candidates(doc, reg, kinyerok, csak_gyujto=eleje)
    from eszkoztar.duplikatum import olvashatosag, ujjlenyomat
    return {"azonositas": doc.azonositas(), "cands": cands,
            "ujj": None if eleje else json.dumps(ujjlenyomat(doc)), "rang": olvashatosag(doc),
            "warns": ["nagy fájl: csak az elejéből, csak kontakt és hivatkozás"] if eleje else
            validate_doc(doc) + doc.figyelmeztetesek + kinyero_warns,
            "vals": (doc.tipus, doc.azonosito, doc.cim, doc.verzio, doc.datum, doc.datum_forras, doc.gazda)}


def _feldolgoz(path, fname, cfg, reg, kinyerok, tipus=None):
    """("ok", eredmény) | ("doc_hiba", üzenet): a fájl nem olvasható be | ("kinyero_hiba", hibaszöveg)."""
    try:
        doc = Dokumentum(Path(path), cfg, relativ=fname, tipus=tipus)
    except Exception as e:  # sérült / nem támogatott fájl
        return "doc_hiba", str(e)
    try:
        return "ok", _kinyeres(doc, reg, kinyerok)
    except Exception:
        return "kinyero_hiba", traceback.format_exc()


def _munkas_fo(conn, cfg, reg):
    """A háttérfolyamat: fájlonként a beolvasás és a kinyerés (az adatbázisba a fő folyamat ír)."""
    kinyerok = load_kinyerok(reg)
    while True:
        try:
            path, fname, tipus = conn.recv()
        except (EOFError, OSError):
            return
        eredmeny = _feldolgoz(path, fname, cfg, reg, kinyerok, tipus)
        try:
            conn.send(eredmeny)
        except Exception:
            conn.send(("kinyero_hiba", traceback.format_exc()))


class Munkas:
    """Háttérfolyamat a fájlok feldolgozásához, időkorláttal: ha egy fájl nem készül el időben, a folyamatot
    leállítjuk (a fájl kimarad, hibaként jelezve), és a következő fájlhoz újat indítunk."""

    def __init__(self, cfg, reg, fo=None):  # fo: a háttérfolyamat függvénye (alapból _munkas_fo)
        self.cfg, self.reg, self.p, self.conn, self.fo = cfg, reg, None, None, fo or _munkas_fo

    def _indit(self):
        import multiprocessing as mp
        self.conn, gyerek = mp.Pipe()
        self.p = mp.Process(target=self.fo, args=(gyerek, self.cfg, self.reg), daemon=True)
        self.p.start()

    def feldolgoz(self, path, fname, mp_korlat, *tobbi):
        if self.p is None or not self.p.is_alive():
            self._indit()
        self.conn.send((str(path), fname, *tobbi))
        if not self.conn.poll(mp_korlat):
            self.leallit()
            return "idotullepes", None
        try:
            return self.conn.recv()
        except (EOFError, OSError):
            self.leallit()
            return "doc_hiba", "a feldolgozó folyamat váratlanul leállt"

    def leallit(self):
        if self.p is not None:
            self.p.terminate()
            self.p.join()
        self.p = None


def upsert_file(con, path, cfg, reg, force=False, kinyerok=None, fajl=None, munkas=None, tipus=None):
    """Egy forrásfájl felvétele vagy frissítése. fajl: az azonosítója (a forrásmappán belüli útvonal; alapból
    fajl_azonosito). munkas: Munkas (háttérfolyamat időkorláttal); ha nincs, a fő folyamatban fut.
    tipus: (dokumentumtípus, indok) a kategorizálásból; ha nincs, a tartalma alapján (Dokumentum).
    Visszatérés: (művelet, részletek). művelet: uj | modositott | valtozatlan | hiba"""
    path = hosszu_ut(path)  # a 260 karakternél hosszabb útvonal is (common.hosszu_ut)
    fname = fajl or fajl_azonosito(path, cfg)
    row = con.execute("SELECT id, fajl_hash, tartalom_hash FROM forrasdokumentum WHERE fajl=?", (fname,)).fetchone()
    try:
        fh = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError as e:  # nyitva van egy programban, a OneDrive még nem töltötte le, nincs hozzá jog: a többi fájl megy tovább
        msg = (f"HIBA, a fájl nem olvasható ({e.strerror or e}): nyitva van (pl. PowerPoint/Word), vagy a OneDrive még "
               f"nem töltötte le, vagy nincs hozzá jogosultság; "
               + ("a korábbi verzió adatai maradnak" if row else "kihagyva") + ". A következő futás újra megpróbálja.")
        _log(con, fname, "hiba", str(e))
        return "hiba", msg
    # (a korábbi adatokhoz és az ujjlenyomathoz nem nyúlunk, így a következő futás újra megpróbálja)
    if row and row[1] == fh and not force:
        return "valtozatlan", ""
    if munkas is not None:
        korlat = idokorlat(cfg)
        allapot, eredmeny = munkas.feldolgoz(path, fname, korlat, tipus)
    else:
        allapot, eredmeny = _feldolgoz(path, fname, cfg, reg, kinyerok or load_kinyerok(reg), tipus)
    if allapot == "kinyero_hiba":  # a kinyerő hibája: leáll, semmi sem módosul
        raise RuntimeError(f"{fname}: hiba a kinyerésben:\n{eredmeny}")
    if allapot == "idotullepes":  # pl. több száz egyesített cellás űrlap-Excel: kihagyjuk, a többi fájl megy tovább
        msg = (f"HIBA, időtúllépés: {korlat:.0f} mp alatt sem készült el a feldolgozása, kihagyva"
               + ("; a korábbi verzió adatai maradnak" if row else "")
               + ". Amíg a fájl nem változik, nem próbálja újra (mindent újra: py extract.py --full).")
        figy = json.dumps([msg], ensure_ascii=False)
        if row:
            con.execute("UPDATE forrasdokumentum SET fajl_hash=?, figyelmeztetes=? WHERE id=?", (fh, figy, row[0]))
        else:  # jelölt nélkül vesszük fel: a riportban látszik, és a következő futás nem akad el rajta újra
            con.execute("INSERT INTO forrasdokumentum (dokumentum_tipus, fajl, fajl_hash, feldolgozva, figyelmeztetes) "
                        "VALUES (?,?,?,?,?)", ((tipus or dokumentumtipus(alap(path, fname)))[0], fname, fh, now_iso(), figy))
        _log(con, fname, "hiba", f"időtúllépés ({korlat:.0f} mp)")
        return "hiba", msg
    if allapot == "doc_hiba":  # sérült / nem támogatott fájl: a korábbi jelöltek maradnak
        msg = f"HIBA, nem sikerült feldolgozni ({eredmeny}); " + ("a korábbi verzió adatai maradnak" if row else "kihagyva")
        if row:  # a hibás verzió ujjlenyomatát eltároljuk: nem próbáljuk újra, amíg ki nem cserélik
            con.execute("UPDATE forrasdokumentum SET fajl_hash=?, figyelmeztetes=? WHERE id=?",
                        (fh, json.dumps([msg], ensure_ascii=False), row[0]))
        _log(con, fname, "hiba", str(eredmeny))
        return "hiba", msg
    cands = eredmeny["cands"]
    # tartalom = ami a tudásbázisba kerül; ha ez nem változik, a tudásbázis sem változik
    th = hashlib.sha256(json.dumps([eredmeny["azonositas"], cands], sort_keys=True,
                                   ensure_ascii=False).encode()).hexdigest()[:16]
    warns = json.dumps(eredmeny["warns"], ensure_ascii=False)
    vals = tuple(eredmeny["vals"])
    ujj, rang = eredmeny["ujj"], eredmeny["rang"]  # a duplikátumkereséshez (eszkoztar/duplikatum.py)
    if row and row[2] == th:
        con.execute("UPDATE forrasdokumentum SET fajl_hash=?, figyelmeztetes=?, ujjlenyomat=?, olvashatosag=? WHERE id=?",
                    (fh, warns, ujj, rang, row[0]))
        return "valtozatlan", ""
    if row:
        did = row[0]
        details = _diff_summary(con, did, cands)
        con.execute("UPDATE forrasdokumentum SET dokumentum_tipus=?, azonosito=?, cim=?, verzio=?, datum=?, "
                    "datum_forras=?, gazda=?, fajl_hash=?, tartalom_hash=?, feldolgozva=?, figyelmeztetes=?, "
                    "ujjlenyomat=?, olvashatosag=? WHERE id=?",
                    (*vals, fh, th, now_iso(), warns, ujj, rang, did))
        con.execute("DELETE FROM tudaselem_jelolt WHERE dokumentum_id=?", (did,))
        action = "modositott"
    else:
        did = con.execute("INSERT INTO forrasdokumentum (dokumentum_tipus, azonosito, cim, verzio, datum, datum_forras, "
                          "gazda, fajl, fajl_hash, tartalom_hash, feldolgozva, figyelmeztetes, ujjlenyomat, olvashatosag) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (*vals, fname, fh, th, now_iso(), warns, ujj, rang)).lastrowid
        details = f"{len(cands)} jelölt"
        action = "uj"
    for c in cands:
        con.execute("INSERT INTO tudaselem_jelolt (dokumentum_id, tipus, forras, targy, targy_megnevezes, "
                    "parositas, ertek_szoveg, ertek, datum, megbizhatosag, hely) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (did, c["tipus"], c["forras"], c["targy"], c["targy_megnevezes"],
                     c["parositas"], c["ertek_szoveg"], c["ertek"], c["datum"], c["megbizhatosag"], c["hely"]))
    _log(con, fname, action, details)
    return action, details


def remove_file(con, fname):
    """fname: a dokumentum azonosítója (a forrásmappán belüli útvonal, ahogy az adatbázisban van)."""
    fname = str(fname).replace("\\", "/")
    row = con.execute("SELECT id, cim FROM forrasdokumentum WHERE fajl=?", (fname,)).fetchone()
    if not row:
        return "nem_volt", ""
    con.execute("DELETE FROM tudaselem_jelolt WHERE dokumentum_id=?", (row[0],))
    con.execute("DELETE FROM forrasdokumentum WHERE id=?", (row[0],))
    _log(con, fname, "torolt", row[1])
    return "torolt", row[1]


def forras_mappa(cfg):
    """A config.json forras_mappa értéke abszolút útvonalként (a relatív a program mappájához képest), vagy None."""
    m = cfg.get("forras_mappa")
    return str((HERE / m).resolve()) if m else None


def fajl_azonosito(path, cfg):
    """Egy fájl azonosítója: az útvonala a config.json forras_mappa mappáján belül; ha azon kívül van: a neve."""
    m = forras_mappa(cfg)
    if m and forraszip.zip_e(m):  # ZIP-nél a kibontott munkamappán belüli útvonal
        m = forraszip.munkamappa(m)
    return relativ_ut(path, m) if m else Path(path).name


def docx_files(src_dir, cfg=None):
    """A mappa (és almappái) feldolgozható fájljai: a támogatott és a config.json formatumok szerint bekapcsolt
    formátumok."""
    return forras_fajlok(src_dir, cfg)


def forrastipusok(reg, csak_gyujto=False):
    """A dokumentumtípusok, amelyekben legalább egy bekapcsolt kinyerő keres."""
    return {tudas.forras_def(reg, t, f)["dokumentum_tipus"] for t in reg["tipusok"].values()
            if t.get("gyujto") or not csak_gyujto for f in t["forrasok"]}


def _eleje_cfg(cfg):
    """A nagy fájlok olvasása a 3. lépésben: ugyanannyit, mint a kategorizálás (kategoriak.json "olvasas")."""
    o = json.loads((HERE / "kategoriak.json").read_text(encoding="utf-8")).get("olvasas", {})
    return {**cfg, "csak_eleje": True, "idokorlat_mp": o.get("idokorlat_mp", 60),
            "pdf": {**cfg.get("pdf", {}), "max_oldal": o.get("pdf_oldal_nagy", 5), "max_ocr": o.get("ocr_oldal", 1)}}


def sync_folder(con, src_dir, cfg, reg=None, full=False, nagyok=None, tipusok=None):
    """A mappa és az adatbázis összehangolása + a tudáselemek feloldása.
    A dokumentumot a mappán belüli útvonala azonosítja (pl. 'Szabályzatok/Pénzügy/x.pdf'): az áthelyezett fájl
    a régi helyén törlődik, az újon új dokumentum lesz. Visszatérés: {útvonal: (művelet, részletek)}.
    nagyok: {útvonal: ("eleje" | "kihagy", ok)} a kategorizálásból (elokeszites);
    tipusok: {útvonal: (dokumentumtípus, indok)} ugyanonnan. Amelyik típusban egyik bekapcsolt kinyerő sem keres, azt
    a fájlt meg sem nyitjuk ("nincs_kinyero")."""
    reg = reg or tudas.load_registry()
    force = full or get_meta(con, "config_hash") != cfg_hash(cfg, reg)
    files = {relativ_ut(f, src_dir): f for f in docx_files(src_dir, cfg)}
    nagyok = {rel: m for rel, m in (nagyok or {}).items() if rel in files}
    kihagy = {rel: ok for rel, (mod, ok) in nagyok.items() if mod == "kihagy"}
    eleje = {rel: ok for rel, (mod, ok) in nagyok.items() if mod == "eleje"}
    elozo = set(json.loads(get_meta(con, "csak_eleje") or "[]"))  # ha egy fájl módja változott: újra kell olvasni
    files = {rel: f for rel, f in files.items() if rel not in kihagy}
    kell, kell_eleje = forrastipusok(reg), forrastipusok(reg, csak_gyujto=True)
    nem_kell = {rel: tipusok[rel][0] for rel in files if rel in (tipusok or {})
                and not set(tipusok[rel][0].split("+")) & (kell_eleje if rel in eleje else kell)}
    files = {rel: f for rel, f in files.items() if rel not in nem_kell}
    eleje = {rel: ok for rel, ok in eleje.items() if rel not in nem_kell}
    names = set(files)
    kinyerok = load_kinyerok(reg)
    changes = {}
    munkas = Munkas(cfg, reg) if idokorlat(cfg) else None  # fájlonkénti időkorlát (config.json idokorlat_mp)
    cfg_e = _eleje_cfg(cfg) if eleje else None
    munkas_e = Munkas(cfg_e, reg) if eleje else None
    try:
        for i, (rel, f) in enumerate(files.items(), 1):  # haladás a hibakimenetre: látszik, melyik fájlnál tart
            print(f"[{i}/{len(files)}] {rel} ...", end=" ", file=sys.stderr, flush=True)
            t0 = time.monotonic()
            e = rel in eleje
            m, r = upsert_file(con, f, cfg_e if e else cfg, reg, force=force or e != (rel in elozo), kinyerok=kinyerok,
                               fajl=rel, munkas=munkas_e if e else munkas, tipus=(tipusok or {}).get(rel))
            changes[rel] = m, r + (f" (NAGY, csak az eleje: {eleje[rel]})" if e and m != "valtozatlan" else "")
            print(f"{changes[rel][0]} ({time.monotonic() - t0:.1f} mp)", file=sys.stderr, flush=True)
    finally:
        for mu in (munkas, munkas_e):
            if mu is not None:
                mu.leallit()
    print("Tudáselemek feloldása ...", file=sys.stderr, flush=True)
    for (fname,) in con.execute("SELECT fajl FROM forrasdokumentum").fetchall():
        if fname not in names:
            changes[fname] = remove_file(con, fname)
    changes.update({rel: ("nincs_kinyero", t) for rel, t in nem_kell.items()})
    changes.update({rel: ("kihagyva", ok) for rel, ok in kihagy.items()})
    set_meta(con, "config_hash", cfg_hash(cfg, reg))
    set_meta(con, "utolso_szinkron", now_iso())
    set_meta(con, "csak_eleje", json.dumps(sorted(eleje), ensure_ascii=False))
    mentes_folyamatlista(con, folyamatok(src_dir, cfg))
    mentes_szabalyzatok(con, src_dir, cfg)
    tudas.resolve(con, reg)
    return changes


def mentes_folyamatlista(con, lista):
    """A folyamatlista (a Process Landscape mappaszerkezetéből) az adatbázisba: ehhez igazodik a feloldás."""
    con.execute("DELETE FROM folyamat")
    con.executemany("INSERT INTO folyamat (azonosito, nev, terulet, mappa) VALUES (?,?,?,?)",
                    [(f["azonosito"], f["nev"], f["terulet"], f["mappa"]) for f in lista])


def mentes_szabalyzatok(con, src_dir, cfg):
    """A másik horgony: a szabályzatok (SZ, UT, IE) a mappaszerkezetből; és a forrás összes fájlja (csak az útvonaluk),
    hogy a szabályzat mellékletéhez a fájlja akkor is megtalálható legyen, ha azt egyik kinyerő sem nyitja meg."""
    from eszkoztar.objektumlista import SZABALYZAT_TIPUSOK, objektumok
    from kategorizalas import fajlok
    con.execute("DELETE FROM szabalyzat")
    volt = set()
    for o in objektumok(src_dir, cfg):
        if o["tipus"] not in SZABALYZAT_TIPUSOK:
            continue
        kulcs = o["azonosito"] or o["nev"]
        if kulcs.lower() in volt:  # ugyanaz a kód két mappában: a második a mappájával együtt egyedi
            kulcs = f"{kulcs} ({o['mappa']})"
        volt.add(kulcs.lower())
        con.execute("INSERT INTO szabalyzat (kulcs, tipus, azonosito, nev, mappa, gyoker) VALUES (?,?,?,?,?,?)",
                    (kulcs, o["tipus"], o["azonosito"], o["nev"], o["mappa"], o["gyoker"]))
    con.execute("DELETE FROM forrasfajl")
    con.executemany("INSERT INTO forrasfajl (fajl) VALUES (?)", [(rel,) for rel, _ in fajlok(src_dir, cfg)])
    set_meta(con, "forras_mappa", str(Path(src_dir).resolve()))  # a gráf ebből képez relatív linket a fájlokra


def build_report(con):
    """Ellenőrzési riport a forrásdokumentumokról: {fájlnév: [figyelmeztetések] vagy ["OK"]}."""
    report = {fname: json.loads(w or "[]") for fname, w in
              con.execute("SELECT fajl, figyelmeztetes FROM forrasdokumentum ORDER BY fajl")}
    for az, fajlok in con.execute("SELECT azonosito, group_concat(fajl, ', ') FROM forrasdokumentum "
                                  "WHERE azonosito IS NOT NULL GROUP BY azonosito HAVING count(*) > 1"):
        for fname in fajlok.split(", "):
            report[fname].append(f"duplikált azonosító ({az}): {fajlok} — régi verzió a mappában?")
    return {k: v or ["OK"] for k, v in report.items()}


# ==================================================================================================
# ESZKÖZÖK KINYERŐ ÍRÁSÁHOZ (az adatbázishoz nem nyúlnak)
# ==================================================================================================

def _utmutato(e):
    """Melyik elemi eszközzel érhető el ez az elem (a --szerkezet kiírásához)."""
    if e.terulet != "torzs":
        return {"elofej": "doc.elofej()", "elolab": "doc.elolab()", "jegyzet": "doc.jegyzetek()"}[e.terulet]
    if e.cimsor:
        return f'doc.szakasz("{e.cim}")' if (e.szint or 0) > 0 else "doc.cimsorok(szint=0).elso()"
    if e.tipus == "alakzat":
        return f'.alakzatok("{e.alakzat_tipus or e.stilus}")' + (f'.savban("{e.sav}")' if e.sav else "")
    if e.tipus == "kapcsolat":
        return "e.kovetkezok() / e.kimeno() / .folyamat_sorrend()"
    if e.tipus == "tablazat":
        return f'.tablazatok() -> .oszlop("{e.fejlec[1] if len(e.fejlec) > 1 else e.fejlec[0]}") / .cimkes_ertek(...) / .matrix(...)'
    if e.lista is not None:
        return f".listaelemek(szint={e.lista})"
    if CIMKE.match(e.szoveg):
        return f'.cimkes_ertek("{e.szoveg.split(":", 1)[0].strip()}")'
    return ""


def szerkezet(path, cfg):
    """Mit lát a program a dokumentumban: az elemek (címsor, bekezdés, táblázat) oldallal, szinttel, stílussal,
    hellyel, és hogy melyik eszközzel érhetők el. Ebből írható meg a kinyerő."""
    doc = Dokumentum(path, cfg, relativ=fajl_azonosito(path, cfg))
    return {"fajl": doc.fajl, "dokumentum_tipus": doc.tipus, "formatum": doc.formatum, "oldal_ismert": doc.oldal_ismert, "oldalszam": doc.oldalszam,
            "azonositas": doc.azonositas(),
            "fejlec_sorok": [{"cimke": c, "ertek": v,
                              "config_kulcs": next((k for k, labels in cfg["metadata_labels"].items()
                                                    if norm(c) in (norm(x) for x in labels)), None)}
                             for c, v in doc.fejlec_sorok],
            "elemek": [{"index": e.index, "hely": e.hely, "tipus": e.tipus, "szint": e.szint, "oldal": e.oldal,
                        "terulet": e.terulet, "lista": e.lista, "stilus": e.stilus, "betumeret": e.betumeret,
                        "felkover": e.felkover, "bizonyossag": e.bizonyossag, "szoveg": e.szoveg,
                        "alakzat_tipus": e.alakzat_tipus, "sav": e.sav,
                        "utmutato": _utmutato(e)} for e in doc.mind()],
            "figyelmeztetesek": doc.figyelmeztetesek,
            "beagyazasok": doc.beagyazasok,
            "tablak": [{"hely": t.hely, "fejlec": t.fejlec, "sorok": len(t.sorok) - 1,
                        "felismert_oszlopok": {k: t.fejlec[i] for k, i in doc.oszlopok(t.fejlec).items()}}
                       for t in doc.elemek().tablazatok()]}


def proba(paths, cfg, reg, tipus=None):
    """A kinyerők próbafuttatása adatbázis nélkül. Dokumentumonként: mely források futnak rajta,
    milyen jelölteket adnak (tárgy, kulcs, érték, hely), és mi a hiba."""
    kinyerok = load_kinyerok(reg)  # a teljes definícióval: az ellenőrzések más típusokra is hivatkoznak
    if tipus:
        if tipus not in reg["tipusok"]:
            raise SystemExit(f"nincs ilyen tudáselem-típus a tudaselemek.json-ban: {tipus}")
        reg = {**reg, "tipusok": {tipus: reg["tipusok"][tipus]}}
    files = []
    for p in map(Path, paths):
        files += docx_files(p, cfg) if p.is_dir() else [p]
    out = []
    for f in files:
        rel = fajl_azonosito(f, cfg)
        res = {"fajl": rel, "hibak": [], "figyelmeztetesek": [], "forrasok": []}
        try:
            doc = Dokumentum(f, cfg, relativ=rel)
        except Exception as e:
            res["hibak"].append(f"nem olvasható: {e}")
            out.append(res)
            continue
        res["dokumentum_tipus"] = doc.tipus
        try:
            cands, res["figyelmeztetesek"] = candidates(doc, reg, kinyerok, hibak=res["hibak"])
        except Exception as e:  # a kinyerő kódjának hibája
            import traceback
            res["hibak"].append("a kinyerő hibával leállt: " + "".join(
                traceback.format_exception_only(type(e), e)).strip()
                + f" | {Path(traceback.extract_tb(e.__traceback__)[-1].filename).name}"
                + f":{traceback.extract_tb(e.__traceback__)[-1].lineno}")
            cands = []
        for tk, t in reg["tipusok"].items():
            for forras in t["forrasok"]:
                f_def = tudas.forras_def(reg, t, forras)
                fut = f_def["dokumentum_tipus"] in doc.tipusok
                res["forrasok"].append({
                    "tipus": tk, "forras": forras, "fut": fut,
                    "miert_nem": None if fut else f"a forrás {f_def['dokumentum_tipus']} dokumentumon fut, ez {doc.tipus}",
                    "jeloltek": [{"targy": c["targy_megnevezes"], "parositas": c["parositas"],
                                  "ertek_szoveg": c["ertek_szoveg"], "ertek": json.loads(c["ertek"]) if c["ertek"] else None,
                                  "hely": c["hely"]}
                                 for c in cands if c["tipus"] == tk and c["forras"] == forras]})
        out.append(res)
    return out


def print_szerkezet(sz):
    a = sz["azonositas"]
    print(f"{sz['fajl']}  —  formátum: {sz['formatum']}, dokumentumtípus: {a['tipus']}, cím: {a['cim']}, "
          f"azonosító: {a['azonosito'] or '—'}, dátum: {a['datum'] or '—'} ({a['datum_forras']})")
    print(f"a típus oka: {a['tipus_indok']}")
    print("oldalak: " + (f"{sz['oldalszam']}" if sz["oldal_ismert"] else
                         "nem ismert (a fájlban nincs oldaltörés-információ; doc.oldal(...) üres lesz)"))
    print()
    print("Elemek (ezekben keres a kinyerő; jobb oldalt: melyik eszközzel érhető el):")
    for e in sz["elemek"]:
        jel = {"cimsor": f"CÍM{e['szint']}", "bekezdes": "bek", "tablazat": "TÁBLA", "alakzat": "ALAKZAT",
               "kapcsolat": "KAPCS"}[e["tipus"]]
        if e["lista"] is not None:
            jel = f"lista{e['lista']}"
        extra = " ".join(x for x in (f"{e['betumeret']:g}pt" if e["betumeret"] else "", "félkövér" if e["felkover"] else "",
                                     f"OCR {e['bizonyossag']:.0%}" if e["bizonyossag"] is not None else "",
                                     e["stilus"][:18] if e["stilus"] else "",
                                     f"sáv: {e['sav']}" if e["sav"] else "") if x)
        szoveg = e["szoveg"].split("\n")[0][:60] + (" …" if len(e["szoveg"]) > 60 or "\n" in e["szoveg"] else "")
        print(f"  {e['index']:>3} {jel:<7} {e['hely'][:38]:<38} {szoveg}")
        if extra or e["utmutato"]:
            print(f"      {'':<7} {extra:<38} {'-> ' + e['utmutato'] if e['utmutato'] else ''}")
    if sz.get("beagyazasok"):
        print()
        print("Beágyazott objektumok és képek (a beágyazott Visio-rajz ábraként olvasható; a képből szerkezet nem jön):")
        for b in sz["beagyazasok"]:
            print(f"  {b['tipus']:<45} {b['nev']}")
    if sz["fejlec_sorok"]:
        print()
        print("Fejléc 'Címke: érték' sorai (doc.fejlec / doc.fejlec_cimkevel, vagy doc.elemek().cimkes_ertek(...)):")
        for r in sz["fejlec_sorok"]:
            print(f"  {r['cimke']}: {r['ertek']}" + (f"    -> doc.fejlec(\"{r['config_kulcs']}\")" if r["config_kulcs"]
                                                     else ""))
    for w in sz["figyelmeztetesek"]:
        print()
        print(f"FIGYELEM: {w}")
    for tb in sz["tablak"]:
        print()
        print(f"{tb['hely']}: {tb['sorok']} sor; fejléc: {' | '.join(tb['fejlec'])}")
        print("   felismert oszlopok (config.json matrix_columns, doc.tablazat_sorok): "
              + (", ".join(f"{k} = „{v}”" for k, v in tb["felismert_oszlopok"].items()) or "—"))


def print_proba(res):
    for d in res:
        print(f"\n=== {d['fajl']}  ({d.get('dokumentum_tipus', '?')})")
        for fr in d["forrasok"]:
            head = f"  {fr['tipus']} / {fr['forras']}()"
            if not fr["fut"]:
                print(f"{head}: nem fut — {fr['miert_nem']}")
                continue
            print(f"{head}: {len(fr['jeloltek'])} jelölt")
            for j in fr["jeloltek"]:
                ertek = (j["ertek_szoveg"] or "— (üres)").replace("\n", "\n" + " " * 8)
                print(f"     {j['targy']}  =  {ertek}")
                print(f"        hely: {j['hely'] or '?'} | folyamatnév: {j['parositas'] or '— (a mappája dönt)'} | "
                      f"érték: {json.dumps(j['ertek'], ensure_ascii=False)}")
        for w in d["figyelmeztetesek"]:
            print(f"  figyelmeztetés: {w}")
        for h in d["hibak"]:
            print(f"  HIBA: {h}")


LABELS = {"uj": "ÚJ", "modositott": "MÓDOSÍTOTT", "torolt": "TÖRÖLT", "hiba": "HIBA", "kihagyva": "KIHAGYVA (nagy)",
          "valtozatlan": "változatlan", "nem_volt": "nem volt az adatbázisban",
          "nincs_kinyero": "nincs hozzá kinyerő"}


def elokeszites(mappa, cfg, kimenet=None, forras=None, kategorizal=True, ujra=False):
    """A teljes futás 1. és 2. lépése: a landscape-ek a mappaszerkezetből, majd minden fájl kategóriája.
    Visszatérés a 3. lépésnek (sync_folder): ({nagy fájl: (mód, ok)}, {fájl: (dokumentumtípus, indok)}).
    Ha a kategorizálás hibázik, minden 5 MB feletti fájl kimarad: inkább az, mint hogy a gép percekig rágja őket."""
    import kategorizalas
    try:
        print("1. Mappaszerkezet: landscape-ek")
        lista = kategorizalas.landscapek(mappa, cfg)
        szabalyok = kategorizalas.betolt(HERE / "kategoriak.json")
        if not kategorizal:
            print("\n2. Dokumentumok kategorizálása: kikapcsolva, csak a nagy fájlokba nézünk bele", flush=True)
            return kategorizalas.csak_nagyok(mappa, cfg, szabalyok, kimenet, ujra)
        print("\n2. Dokumentumok kategorizálása", flush=True)
        return kategorizalas.futas(mappa, cfg, szabalyok, kimenet, forras, ujra, lista)
    except Exception as e:
        print(f"A kategorizálás nem sikerült ({type(e).__name__}: {e}): minden 5 MB feletti fájl kimarad a kinyerésből",
              file=sys.stderr)
        return {rel: ("kihagy", "5 MB felett, a kategóriája nem ismert") for rel, f in kategorizalas.fajlok(mappa, cfg)
                if f.stat().st_size > 5 * 1024 * 1024}, {}


def adatbazis_torles(db):
    """A régi adatbázis (és a WAL-fájljai) törlése; a következő megnyitás üreset hoz létre."""
    p = Path(db)
    try:
        for f in (p, Path(f"{p}-wal"), Path(f"{p}-shm"), p.with_suffix(".report.json")):
            f.unlink(missing_ok=True)
    except PermissionError:
        raise SystemExit(f"A régi adatbázis nem törölhető, mert egy program nyitva tartja: {f.name}. Zárd be, és futtasd újra.") from None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Tudásbázis frissítése a forrásdokumentumokból (inkrementális).")
    ap.add_argument("src", nargs="?", help="a forrásdokumentumok mappája, vagy a SharePointról letöltött .zip; ha nincs megadva: config.json forras_mappa")
    ap.add_argument("--full", action="store_true", help="minden fájl újrafeldolgozása")
    ap.add_argument("--file", action="append", default=[], help="egy fájl felvétele / frissítése")
    ap.add_argument("--remove", action="append", default=[], help="egy fájl törlése (fájlnév)")
    ap.add_argument("--db", default=str(HERE / "szabalyzat.db"))
    ap.add_argument("--config", default=str(HERE / "config.json"))
    ap.add_argument("--kimenet", default=str(HERE / "kimenet"),
                    help='kimeneti mappa: emberi HTML + gráf + Dataverse CSV/JSON (--kimenet "" = ne készüljön)')
    ap.add_argument("--vezerlo", help="a teljes futás Y / N kapcsolói; alapból a program mappájában lévő vezerlo.json")
    ap.add_argument("--json", action="store_true", help="gépi kimenet (pl. Power Automate-nek)")
    ap.add_argument("--formatumok", action="store_true",
                    help="melyik formátum be van-e kapcsolva és olvasható-e ezen a gépen (config.json formatumok)")
    ap.add_argument("--tipusok", action="store_true",
                    help="a forrásmappa fájljai és a felismert dokumentumtípusuk (kategoriak.json); "
                         "nem ír az adatbázisba")
    ap.add_argument("--szerkezet", metavar="FAJL", help="eszköz: mit lát a program a dokumentumban (DB nélkül)")
    ap.add_argument("--proba", nargs="+", metavar="FAJL_VAGY_MAPPA", help="eszköz: kinyerők próbafuttatása (DB nélkül)")
    ap.add_argument("--tipus", help="--proba mellé: csak ez a tudáselem-típus")
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding="utf-8"))
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        v = vezerlo.betolt(a.vezerlo)
        cfg["kihagyott_mappak"] = v["kihagyott_mappak"]
        reg = tudas.load_registry(kapcsolok=v["kinyerok"])
    except ValueError as e:
        ap.error(str(e))
    if a.formatumok:
        res = formatum_allapot(cfg)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            for f in res:
                allapot = "működik" if f["hasznalhato"] else ("KIKAPCSOLVA" if not f["be"] else "NEM MŰKÖDIK")
                print(f"  {f['formatum']:<5} {f['nev']:<28} {' '.join(f['kiterjesztes']):<32} {allapot}")
                for h in (f["hianyzik"] if f["be"] else []):
                    print(f"        hiányzik: {h}")
        return
    if a.tipusok:
        mappa = forraszip.forras(a.src or forras_mappa(cfg))  # .zip: kibontva (eszkoztar/forraszip.py)
        if not mappa or not Path(mappa).is_dir():
            ap.error(f"a forrásmappa nem létezik: {mappa}")
        res = []
        lista = folyamatok(mappa, cfg)
        for f in forras_fajlok(mappa, cfg):
            rel = relativ_ut(f, mappa)
            try:
                tipus, indok = tipus_fajlhoz(f, rel, cfg)
            except Exception as e:  # olvashatatlan fájl: a lista ettől még elkészül
                tipus, indok = "?", f"nem olvasható: {e}"
            fo = mappa_folyamata(rel, lista)
            res.append({"fajl": rel, "dokumentum_tipus": tipus, "indok": indok,
                        "folyamat": f"{fo['azonosito'] or ''} {fo['nev']}".strip() if fo else None})
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"{mappa}\n")
            for r in res:
                print(f"  {r['dokumentum_tipus']:<24} {r['fajl']}")
                print(f"  {'':<24}   miért: {r['indok']}")
                if r["folyamat"]:
                    print(f"  {'':<24}   folyamat mappája: {r['folyamat']}")
            db = {}
            for r in res:
                db[r["dokumentum_tipus"]] = db.get(r["dokumentum_tipus"], 0) + 1
            print("\nÖsszesen: " + ", ".join(f"{t}: {n}" for t, n in db.items()) + f"  ({len(res)} fájl)")
            print("A dokumentumtípusok forrásai a tudaselemek.json 'forrasok' részében vannak; amelyik típushoz "
                  "nincs forrás, abból még nem nyer ki semmit.")
            print(f"\nFolyamatlista (Process Landscape, „…_Csatolmányok” almappás mappák): {len(lista)} folyamat")
            for fo in lista:
                print(f"  {fo['azonosito'] or '—':<10} {fo['nev']}")
        return
    if a.szerkezet or a.proba:
        res = szerkezet(a.szerkezet, cfg) if a.szerkezet else proba(a.proba, cfg, reg, a.tipus)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            (print_szerkezet if a.szerkezet else print_proba)(res)
        return
    if not (a.src or a.file or a.remove):
        a.src = forras_mappa(cfg)
        if not a.src:
            ap.error("nincs forrásmappa: adj meg egyet, vagy állítsd be a config.json forras_mappa értékét")
    forras = a.src
    if a.src:
        a.src = forraszip.forras(a.src)  # .zip: kibontva (eszkoztar/forraszip.py)
    if a.src and not Path(a.src).is_dir():
        ap.error(f"a forrásmappa nem létezik: {a.src}")

    nagyok, tipusok = {}, {}
    a.full = a.full or bool(a.src and v["minden_ujra"])
    kimenet_ki = a.kimenet if v["kimenet"] or not a.src else ""
    if a.src:  # --json: a szabványos kimenet tiszta JSON marad, a lépések a hibakimenetre mennek
        with contextlib.redirect_stdout(sys.stderr if a.json else sys.stdout):
            if v["kategorizalas"] or v["kinyeres"]:
                nagyok, tipusok = elokeszites(a.src, cfg, a.kimenet, forras, v["kategorizalas"], a.full)
            if v["adatbazis_torlese"]:
                adatbazis_torles(a.db)
                print("\nA régi adatbázis törölve (vezerlo.json: adatbazis_torlese). Ha nem akarsz minden futásnál "
                      "elölről kezdeni, állítsd vissza N-re.")
            if v["kinyeres"]:
                ki = [k for k, be in v["kinyerok"].items() if not be]
                print("\n3. Kinyerők futtatása" + (f" (kikapcsolva: {', '.join(ki)})" if ki else ""), flush=True)
            else:
                print("\n3. Kinyerők futtatása: kikapcsolva")
                if kimenet_ki:
                    kimenet_kinyeres_nelkul(a.db, kimenet_ki, reg)
        if not v["kinyeres"]:
            if a.json:
                print(json.dumps({"kinyeres": False}))
            return
    con = open_db(a.db)
    with con:  # egy tranzakció: hiba esetén semmi sem módosul
        changes = sync_folder(con, a.src, cfg, reg, full=a.full, nagyok=nagyok, tipusok=tipusok) if a.src else {}
        stale_cfg = get_meta(con, "config_hash") != cfg_hash(cfg, reg)
        for f in a.file:
            rel, eleje = fajl_azonosito(f, cfg), json.loads(get_meta(con, "csak_eleje") or "[]")
            changes[rel] = upsert_file(con, f, cfg, reg, force=stale_cfg or rel in eleje)  # itt a nagy is teljes
            set_meta(con, "csak_eleje", json.dumps([x for x in eleje if x != rel], ensure_ascii=False))
        for f in a.remove:
            changes[str(f).replace("\\", "/")] = remove_file(con, f)
        if not get_meta(con, "config_hash"):  # első futás egyfájlos módban
            set_meta(con, "config_hash", cfg_hash(cfg, reg))
        if a.file or a.remove:
            tudas.resolve(con, reg)
    report = build_report(con)
    for fname, (action, details) in changes.items():
        if action == "hiba" and fname not in report:  # új, de sérült fájl
            report[fname] = [details]
    counts = {
        "forrasdokumentum": con.execute("SELECT count(*) FROM forrasdokumentum").fetchone()[0],
        "tudaselem": con.execute("SELECT count(*) FROM tudaselem").fetchone()[0],
        "jelolt": con.execute("SELECT count(*) FROM tudaselem_jelolt").fetchone()[0]}
    stale_cfg = get_meta(con, "config_hash") != cfg_hash(cfg, reg)
    con.close()
    with open(Path(a.db).with_suffix(".report.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    kimenet_info = graf_info = None
    if kimenet_ki:  # a frissített tudásbázisból (csak olvasnak belőle)
        import graf
        import kimenet
        kimenet_info = kimenet.write_kimenet(a.db, a.kimenet, reg)
        graf_info = graf.write_graph(a.db, Path(a.kimenet) / "tudasgraf.html", reg)

    summary = {k: sum(1 for v in changes.values() if v[0] == k) for k in LABELS}
    if a.json:
        print(json.dumps({"osszesites": summary, "valtozasok": {k: {"muvelet": v[0], "reszletek": v[1]}
                          for k, v in changes.items()}, "adatbazis": counts, "riport": report,
                          "kimenet": kimenet_ki or None},
                         ensure_ascii=False, indent=2))
        return
    print(f"Adatbázis: {a.db}  — {counts['tudaselem']} tudáselem, {counts['jelolt']} jelölt, "
          f"{counts['forrasdokumentum']} forrásdokumentum")
    print("Változások: " + (", ".join(f"{LABELS[k]}: {n}" for k, n in summary.items() if n) or "nincs") + "\n")
    with sqlite3.connect(a.db) as dcon:
        dup = dcon.execute("SELECT fajl, duplikatum FROM forrasdokumentum WHERE duplikatum IS NOT NULL ORDER BY fajl").fetchall()
    if dup:
        print(f"Duplikátumok ({len(dup)}): ugyanaz a tartalom, csak a könnyebben olvasható fájlt dolgozzuk fel")
        for fajl, megtartott in dup:
            print(f"  {fajl}\n       = {megtartott}")
        print()
    for fname, (action, details) in changes.items():
        if action not in ("valtozatlan", "nincs_kinyero"):
            print(f"  [{LABELS[action]}] {fname}" + (f"\n       {details}" if details else ""))
    nincs = Counter(tudas.dokumentumtipus_nev(reg, r) for m, r in changes.values() if m == "nincs_kinyero")
    if nincs:
        print(f"\nNem nyitottuk meg, mert egyik kinyerő sem keres bennük: {sum(nincs.values())} fájl ("
              + ", ".join(f"{t}: {n}" for t, n in nincs.most_common()) + ")")
    problems = {k: v for k, v in report.items() if v != ["OK"]}
    if problems:
        print("\nEllenőrzés (forrásdokumentumok):")
        for fname, warns in problems.items():
            print(f"  {fname}")
            for w in warns:
                print(f"     - {w}")
    if stale_cfg:
        print("\nFIGYELEM: a config.json vagy a tudaselemek.json változott — futtass teljes szinkront a mappára.")
    if kimenet_ki:
        print(f"\nKimenet: {a.kimenet}")
        print(f"  tudasbazis.html, dokumentaltsag.csv, dataverse/  ({kimenet_info})")
        print(f"  tudasgraf.html  ({graf_info})")
    hibas = {f: d for f, (m, d) in changes.items() if m == "hiba"}
    if hibas:  # a végén egyben: ezek a fájlok ebből a futásból kimaradtak
        print(f"\nHIBALISTA: {len(hibas)} fájl kimaradt ebből a futásból")
        for fname, details in hibas.items():
            print(f"  {fname}\n     {details}")
    print("\nTudáselemek áttekintése: py tudas.py")


if __name__ == "__main__":
    # A kinyerők "from extract import ..." módon importálnak; így a program egyetlen "extract" modulpéldányban fut.
    import extract
    extract.main()
