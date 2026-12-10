"""Elemi eszközök a kinyerőkhöz: bármely forrásformátum (DOCX, PDF, PPTX, kép OCR-rel) egységes elemlistaként,
és láncolható keresők, amelyekkel pontosan megmondható, hol van az információ.

  from eszkoztar import Dokumentum
  doc = Dokumentum("SZ-PU-001.pdf", cfg)
  doc.oldal(1).cimkes_ertek("Hatályba lépés")      # az első oldalon 'Hatályba lépés: ...' (bekezdés vagy táblázat)
  doc.szakasz("Hatály").bekezdesek().elso()        # a „Hatály” fejezet első bekezdése
  doc.cimsorok(szint=1).tartalmaz("mátrix")        # az 1. szintű címsorok, amelyekben szerepel a 'mátrix'

Részletek: eszkoztar/elem.py (Elem, Kijeloles, Talalat), eszkoztar/dokumentum.py (Dokumentum).
"""
from eszkoztar.dokumentum import TAMOGATOTT, Dokumentum, doc_type, folyamat_utvonalbol, forras_fajlok, relativ_ut, tipus_fajlhoz
from eszkoztar.elem import Elem, Kijeloles, MatrixCella, Talalat, cim_szoveg, datum_normal

__all__ = ["Dokumentum", "Elem", "Kijeloles", "MatrixCella", "Talalat", "TAMOGATOTT", "cim_szoveg", "datum_normal", "doc_type",
           "forras_fajlok", "relativ_ut", "tipus_fajlhoz"]
