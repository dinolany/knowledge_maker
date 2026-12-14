r"""ZIP mint forrás: a SharePoint webes felületéről letöltött mappa (Letöltés -> .zip).

A Windows saját ZIP-kezelője (Intéző, kibontás) a 260 karakternél hosszabb útvonalaknál elakad; a Python ZIP-olvasója
nem. A program a ZIP-et a kiterjesztett (\\?\) útvonallal bontja ki egy saját munkamappába (common.hosszu_ut), és onnan
dolgozik, mint egy forrásmappából: a dokumentum azonosítója a ZIP-en belüli útvonal, vagyis a SharePoint mappaszerkezete.

A munkamappa a ZIP mellett van (`<zip neve>.kibontva`), és csak akkor bontja ki újra, ha a ZIP változott (méret,
módosítás ideje); ilyenkor előbb törli, így a ZIP-ből eltűnt fájl a tudásbázisból is törlődik."""

import json
import os
import shutil
import time
import zipfile
from pathlib import Path, PurePosixPath

from common import hosszu_ut, sima_ut

JELZO = ".forraszip.json"  # a munkamappában: melyik ZIP-ből, mikor bontottuk ki (. kezdetű: a bejárás kihagyja)


def zip_e(ut):
    """A megadott forrás ZIP-fájl-e (és nem mappa)."""
    return bool(ut) and str(ut).lower().endswith(".zip") and hosszu_ut(ut).is_file()


def munkamappa(zip_ut):
    """A ZIP kibontott tartalmának helye: a ZIP mellett, `<név>.kibontva`."""
    z = Path(sima_ut(hosszu_ut(zip_ut)))
    return z.with_name(z.stem + ".kibontva")


def _nev(info):
    """A ZIP-bejegyzés neve. Ha nincs UTF-8 jelzője (0x800), a zipfile cp437-ként olvassa; a SharePoint / Windows
    ZIP-jei ilyenkor is gyakran UTF-8-at írnak: ha az ad értelmes szöveget, azt használjuk."""
    nev = info.filename
    if not info.flag_bits & 0x800:
        try:
            nev = nev.encode("cp437").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return nev.replace("\\", "/")


def _biztonsagos(nev):
    """A ZIP-en belüli útvonal részei; None, ha a munkamappán kívülre mutatna (abszolút, meghajtó, '..')."""
    p = PurePosixPath(nev)
    reszek = [r for r in p.parts if r not in ("", ".", "/")]
    if p.is_absolute() or not reszek or any(r == ".." or ":" in r for r in reszek):
        return None
    return reszek


def kibont(zip_ut, cel=None):
    """A ZIP kibontása a munkamappába (ha a ZIP azóta nem változott: nem bontja ki újra).
    Visszatérés: a munkamappa (előtag nélküli útvonal), ezt kell forrásmappaként használni."""
    z = hosszu_ut(zip_ut)
    cel = Path(cel) if cel else munkamappa(zip_ut)
    hc = hosszu_ut(cel)
    st = z.stat()
    jel = {"zip": sima_ut(z), "meret": st.st_size, "modositva": st.st_mtime_ns}
    try:
        if json.loads((hc / JELZO).read_text(encoding="utf-8")) == jel:
            return sima_ut(hc)
    except (OSError, ValueError):
        pass
    if hc.exists():
        shutil.rmtree(hc)
    hc.mkdir(parents=True)
    with zipfile.ZipFile(z) as zf:
        for info in zf.infolist():
            reszek = _biztonsagos(_nev(info))
            if reszek is None:
                continue
            ut = hc.joinpath(*reszek)
            if info.is_dir():
                ut.mkdir(parents=True, exist_ok=True)
                continue
            ut.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as be, open(ut, "wb") as ki:
                shutil.copyfileobj(be, ki)
            try:  # a fájl dátuma a ZIP-beli dátum (a SharePoint módosítási ideje), ne a kibontásé
                t = time.mktime(info.date_time + (0, 0, -1))
                os.utime(ut, (t, t))
            except (OverflowError, ValueError, OSError):
                pass
    (hc / JELZO).write_text(json.dumps(jel, ensure_ascii=False), encoding="utf-8")
    return sima_ut(hc)


def forras(ut):
    """A forrás feloldása: ha ZIP, kibontja (kibont) és a munkamappát adja; egyébként változatlanul."""
    return kibont(ut) if zip_e(ut) else ut
