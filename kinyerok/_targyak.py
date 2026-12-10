"""Közös tárgyak: amire a tudáselemek vonatkoznak. Egy tudáselem = típus + tárgy (ebből áll a kulcsa).

Egy tárgy leírása:
  leiras      emberi olvasásra
  mezok       a tárgy mezői; a kinyerő ezeket adja meg a Jelolt.targy-ban
              egyeztetes: 'pontos' = változatlanul kerül a kulcsba, 'normalizalt' = kisbetű, ékezet és írásjel nélkül
  kulcs       ezekből a mezőkből áll a kulcs; a tárgyat létrehozó forrásnak mindet meg kell adnia
  parositas   a többi forrás jelöltjei ezen mezők (normalizált) egyezése alapján kapcsolódnak a tudáselemhez
  megnevezes  a tárgy neve a kimenetben és a hibalistán
"""

# A szabályzat egy folyamata. Kulcs pl.: folyamatszereplok | SZ-PU-001 | szerzodeskotes
# A szabályzat mátrixa a teljes kulcsot megadja; a folyamatleírás és a BIC export nem tudja, melyik szabályzathoz
# tartozik, ezért ezek a folyamat nevén párosulnak.
FOLYAMAT = {
    "leiras": "A szabályzat egy folyamata.",
    "mezok": {
        "szabalyzat": {"leiras": "a szabályzat azonosítója", "egyeztetes": "pontos"},
        "szabalyzat_cim": {"leiras": "a szabályzat címe (csak megjelenítéshez, nem része a kulcsnak)"},
        "folyamat": {"leiras": "a folyamat neve", "egyeztetes": "normalizalt"},
    },
    "kulcs": ["szabalyzat", "folyamat"],
    "parositas": ["folyamat"],
    "megnevezes": "„{folyamat}” folyamat ({szabalyzat_cim}, {szabalyzat})",
}
