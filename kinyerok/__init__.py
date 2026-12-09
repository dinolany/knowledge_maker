"""Tudáselem-típusonkénti kinyerők.

Minden tudáselem-típusnak (tudaselemek.json "tipusok") itt van egy modulja, a típus kódjával azonos néven:
  tudaselemek.json: "folyamatfelelos"  ->  kinyerok/folyamatfelelos.py  ->  class ...(Kinyero), tipus = "folyamatfelelos"

A közös eszközök (Dokumentum, Jelolt, Kinyero alaposztály) az extract.py-ban vannak.
Új típus: másold le a _sablon.py-t, nevezd át a típus kódjára, és írd meg a forrásonkénti metódusokat.
"""
