"""A tesztek közös útvonalai és mintái. A tesztek a program kódját használják, de semmit nem írnak bele."""
import atexit
import shutil
import sys
import tempfile
from pathlib import Path

GYOKER = Path(__file__).resolve().parents[2]  # a program mappája
MINTAK = GYOKER / "fejlesztes" / "mintak"
FORMATUMOK = MINTAK / "formatumok"
for p in (GYOKER, MINTAK):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

_docs = None


def minta_docs():
    """A minta-szabályzatok és -folyamatleírások egy ideiglenes mappában (folyamatonként egyszer készül,
    a végén törlődik); a forrás/ mappát és a valódi adatbázist nem érinti."""
    global _docs
    if _docs is None:
        import make_samples
        tmp = Path(tempfile.mkdtemp(prefix="minta_docs_"))
        atexit.register(shutil.rmtree, tmp, ignore_errors=True)
        _docs = make_samples.main(tmp / "docs", csendes=True)
    return _docs


def formatum_mintak():
    """A formátumtesztek fájljai (fejlesztes/mintak/formatumok); ha hiányoznak, elkészülnek."""
    if not (FORMATUMOK / "BIC_Process_Matrix_minta.xlsx").exists():
        import make_formatumok
        make_formatumok.main()
    return FORMATUMOK
