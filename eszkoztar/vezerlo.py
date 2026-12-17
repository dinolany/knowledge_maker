"""A vezerlo.json: mit csináljon az extract.py teljes futása (Y / N kapcsolók). Ami hiányzik belőle, az ALAP szerinti."""
import json
from pathlib import Path

FAJL = Path(__file__).resolve().parent.parent / "vezerlo.json"
ALAP = {"kategorizalas": True, "kinyeres": True, "adatbazis_torlese": False, "minden_ujra": False, "kimenet": True}
IGEN, NEM = {"y", "yes", "i", "igen", "true"}, {"n", "no", "nem", "false"}


def _ertek(kulcs, v):
    s = str(v).strip().lower()
    if s not in IGEN | NEM:
        raise ValueError(f'vezerlo.json, {kulcs}: "{v}" nem érthető, "Y" vagy "N" lehet')
    return s in IGEN


def betolt(path=None):
    """{kapcsoló: bool, "kinyerok": {típuskód: bool}, "kihagyott_mappak": [minták]}. Elírt kapcsoló vagy érték: ValueError (ne fusson le rosszul)."""
    p = Path(path) if path else FAJL
    try:
        d = json.loads(p.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        if path:
            raise ValueError(f"nincs ilyen vezérlőfájl: {p}") from None
        d = {}
    except json.JSONDecodeError as e:
        raise ValueError(f"vezerlo.json: hibás JSON a(z) {e.lineno}. sor körül (hiányzó vessző vagy idézőjel?)") from None
    d = {k: v for k, v in d.items() if not k.startswith("_")}
    kinyerok, mappak = d.pop("kinyerok", {}), d.pop("kihagyott_mappak", [])
    if not isinstance(mappak, list) or not all(isinstance(m, str) and m.strip("/\\ *") for m in mappak):
        raise ValueError('vezerlo.json, kihagyott_mappak: mappanevek listája legyen, pl. ["/Archív*", "Régi"]')
    ismeretlen = set(d) - set(ALAP)
    if ismeretlen:
        raise ValueError(f"vezerlo.json: ismeretlen kapcsoló: {', '.join(sorted(ismeretlen))} (lehet: {', '.join(ALAP)}, kinyerok, kihagyott_mappak)")
    return {**ALAP, **{k: _ertek(k, v) for k, v in d.items()},
            "kihagyott_mappak": [m.strip() for m in mappak],
            "kinyerok": {k: _ertek(f"kinyerok, {k}", v) for k, v in kinyerok.items()}}
