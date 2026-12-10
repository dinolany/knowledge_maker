"""BIC Word export: a kinyerők közös segédje."""
from eszkoztar.folyamatlista import szetvalaszt


def bic_folyamat(doc):
    """A BIC export folyamatneve: a dokumentum címe a Process Landscape sorszáma nélkül
    ("6.2.2.3.1 Change Management" -> "Change Management")."""
    return szetvalaszt(doc.cim or "")[1]
