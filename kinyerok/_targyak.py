"""Közös tárgyak: amire a tudáselemek vonatkoznak. Egy tudáselem = típus + tárgy (ebből áll a kulcsa).

Egy tárgy leírása:
  leiras      emberi olvasásra
  mezok       a tárgy mezői; a kinyerő ezek közül adhat meg a Jelolt.targy-ban (más mező: hiba)
  megnevezes  a tárgy neve a kimenetben és a hibalistán
"""

# A FOLYAMAT a tudásbázis horgonya. A folyamatokat NEM a dokumentumok hozzák létre, hanem a folyamatlista
# (a Process Landscape mappaszerkezete, eszkoztar/folyamatlista.py): minden folyamat minden tudáselem-típusnak
# egy helye. Kulcs: típus | a folyamat sorszáma, pl. folyamatszereplok|6.2.2.3
#
# A kinyerő a jelöltben a folyamat NEVÉT adja meg (ha a dokumentum megmondja). Hogy a jelölt melyik folyamathoz
# tartozik, azt a tudas.py dönti el:
#   1. a dokumentum egy folyamat mappájában van, és egy folyamatról szól  -> ahhoz a folyamathoz
#   2. különben (pl. több folyamatról szóló dokumentum, vagy a mappán kívüli dokumentum) -> a folyamat neve alapján
#   3. egyik sem -> párosítatlan jelölt (nem_parositott a hibalistán)
FOLYAMAT = {
    "leiras": "Egy folyamat a Process Landscape-ből.",
    "mezok": {
        "folyamat": {"leiras": "a folyamat neve, ahogy a dokumentum írja (sorszámmal is lehet)"},
        "folyamat_azonosito": {"leiras": "a folyamat sorszáma a Process Landscape-ben (a folyamatlistából)"},
        "terulet": {"leiras": "a Process Landscape-ben a folyamat fölötti mappák (a folyamatlistából)"},
    },
    "megnevezes": "„{folyamat}” folyamat ({folyamat_azonosito})",
}
