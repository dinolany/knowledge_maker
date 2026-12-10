"""Tudáselem-típusonkénti kinyerők.

Minden tudáselem-típusnak (tudaselemek.json "tipusok") itt van egy modulja, a típus kódjával azonos néven:
  tudaselemek.json: "folyamatfelelos"  ->  kinyerok/folyamatfelelos.py  ->  class ...(Kinyero), tipus = "folyamatfelelos"
A modul a típus TELJES leírása, mindegyikben ugyanabban a sorrendben: 1. DEFINICIO, 2. FORRASOK (sorrend, szorzó),
3. a forrásmetódusok, 4. azonos() és az ellenőrző szabályok, 5. HIBAK, ELLENORZESEK (lásd _sablon.py).
Közös részek: _targyak.py (a tárgyak), _szemelyek.py (szerepkör / személy egy cellából).

A közös eszközök (Dokumentum, Jelolt, Kinyero alaposztály) az extract.py-ban vannak.
Új típus: másold le a _sablon.py-t, nevezd át a típus kódjára, és írd meg a forrásonkénti metódusokat.
"""
