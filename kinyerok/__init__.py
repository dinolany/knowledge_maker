"""Tudáselem-típusonkénti kinyerők.

Minden tudáselem-típusnak (tudaselemek.json "tipusok") itt van egy modulja, a típus kódjával azonos néven:
  tudaselemek.json: "folyamatfelelos"  ->  kinyerok/folyamatfelelos.py  ->  class ...(Kinyero), tipus = "folyamatfelelos"
A modul a típus TELJES leírása, mindegyikben ugyanabban a sorrendben: 1. DEFINICIO, 2. FORRASOK (sorrend, szorzó),
3. a forrásmetódusok, 4. elteresek() és az ellenőrző szabályok, 5. HIBAK (csak eltérő szövegek), ELLENORZESEK.

A SABLON KINYERŐ (_sablon.py): Jelolt, a Kinyero alaposztály, és a hibakezelés EGYSÉGES menete minden kinyerőre:
a jelöltek összehasonlítása (osszevet), a hibaesetek és súlyosságuk (ALAP_HIBAK), az ellenőrzések találata (talalat).
Közös részek még: _targyak.py (a tárgyak), _szemelyek.py (szerepkör / személy egy cellából, és az összevetésük).

Új típus: másold le a _minta.py-t, nevezd át a típus kódjára, és írd meg a forrásonkénti metódusokat.
"""
