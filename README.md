# Szabályzat-agent: tudáselem-alapú tudásbázis Copilot Studióhoz

Python 3.10+. A DOCX és a PPTX olvasása csak a standard könyvtárat használja. A PDF-hez és az OCR-hez (kép, szkennelt PDF) kell a `requirements.txt` és a Tesseract (lásd [Eszköztár](#eszköztár-elemi-eszközök-a-kinyerőkhöz-eszkoztar)).

## Alapelv

**Az adatbázisba csak definiált tudáselem kerül.** A bekapcsolt tudáselem-típusokat a [tudaselemek.json](tudaselemek.json) sorolja fel, és mindegyiket a saját kinyerője írja le teljesen ([kinyerok/](kinyerok/)). Amiről nincs tudáselem-típus, az nem kerül be.

**A kód nem válaszol kérdésekre, és nem dönt az LLM-ről.** A kinyert tudásbázist két formában adja ki (lásd [Kimenet](#kimenet)): embernek olvasható dokumentumként és Copilot-forrásként (Dataverse tábla). Hogy a Copilot mikor válaszol a forrásból és mikor kapcsol be az LLM, azt a Copilot Studióban, triggerrel állítjuk be.

A tudásbázist lépésenként, típusról típusra építjük. **Alfa: három típus van, mind egy folyamatról: folyamatfelelős, folyamatlépések, folyamatszereplők.** Mindhárom tárgya ugyanaz (szabályzat + folyamat), így egy folyamat tudáselemei összekapcsolhatók.

```
py extract.py                         # a forras.zip (config.json forras_mappa) -> tudáselemek (inkrementális) -> kimenet/
py extract.py <mappa>                 # ugyanez egy megadott mappával
py tudas.py                           # tudáselemek lefedettsége + hibalista (konzolon)
py tudas.py --matrix dokumentaltsag.csv  # dokumentáltsági mátrix: folyamatonként a kinyerők forrásdokumentumai (Excelben nyitható)
py kimenet.py                         # minden, ami az adatbázisból készül (a gráf is), kézi újragenerálása (az extract.py magától megcsinálja)
py graf.py                            # csak a tudásgráf: kimenet/tudasgraf.html
py extract.py --tipusok               # a forrásmappa fájljai és a felismert dokumentumtípusuk
py kategorizalas.py                   # a forrásállomány szétválogatása kategóriákba + klaszterezés (a DB-hez nem nyúl)
py extract.py --szerkezet <fájl>      # mit lát a program egy dokumentumban (kinyerő írásához)
```

**Mappák.**

| Mappa | Mi van benne | Élesbe kerül? |
|---|---|---|
| a program mappája | `extract.py`, `tudas.py`, `common.py`, `graf.py`, `kimenet.py`, `kategorizalas.py`, `eszkoztar/`, `kinyerok/`, `config.json`, `tudaselemek.json`, `egyezesek.json`, `kategoriak.json`, `vezerlo.json`, `tessdata/` | igen |
| `forras.zip` | a feldolgozandó dokumentumok: a SharePointról letöltött ZIP, ezen a néven a program mappájában; más hely vagy mappa: `config.json` `forras_mappa` | nem (te teszed oda) |
| `forras.kibontva/` | a program munkamappája, a `forras.zip`-ből magától készül és frissül | nem (helyben készül) |
| `szabalyzat.db`, `kimenet/` | a futás eredménye | nem (helyben készül) |
| `fejlesztes/` | minta-dokumentumok előállítói, tesztek, csomagoló | nem |

**Fejlesztés** (a `fejlesztes/` mappa, élesbe nem kerül):

```
py fejlesztes/mintak/make_samples.py  # kitalált minta-szabályzatok és folyamatleírások a forras/ mappába (--cel MAPPA: máshova)
py fejlesztes/tesztek/futtat.py       # az összes teszt (ideiglenes DB-vel; a forras/ mappához és a valódi DB-hez nem nyúl)
py fejlesztes/csomagol.py             # éles csomag: tesztek, majd fejlesztes/csomag/szabalyzat-agent_<dátum>.zip
```

A csomag csak a program futásához kellő fájlokat tartalmazza. Élesben: kicsomagolás, a letöltött ZIP `forras.zip` néven a program mappájába, `py -m pip install -r requirements.txt` (csak PDF-hez és OCR-hez kell), a Tesseract telepítése (csak OCR-hez), a `config.json` `forras_mappa` és `formatumok` beállítása, majd `py extract.py`.

## Mi a tudáselem?

**Tudáselem = típus + folyamat.** A típus megmondja, milyen tudásról van szó (felelős, lépések, szereplők), a folyamat azt, hogy mire vonatkozik. A kettőből áll az egyedi kulcs:

```
folyamatszereplok | 6.2.2.3
      típus          a folyamat sorszáma a Process Landscape-ben
```

### A horgony: a folyamatlista

**A folyamatokat nem a dokumentumok hozzák létre, hanem a Process Landscape mappaszerkezete** ([eszkoztar/folyamatlista.py](eszkoztar/folyamatlista.py), `config.json` → `folyamatlista`). Egy mappa akkor folyamat, ha van `…_Csatolmányok` (vagy `…_Csatolmány`) almappája:

```
01_EDTHU Process Landscape/
  6_Operate & Ensure/6.2_Assure/6.2.2_Business Continuity/
    6.2.2.3_Change Management/            <- folyamat: 6.2.2.3, „Change Management”
      6.2.2.3.1 Change Management.docx    <- a folyamat dokumentuma (BIC Word export)
      6.2.2.3_Csatolmányok/...            <- a folyamat dokumentumai (segédletek, RACI, részletes leírás)
  Oktató és segéd anyagok/                <- nincs Csatolmányok almappája: nem folyamat
```

A folyamat sorszáma és neve a mappanévből jön, a területe a fölötte lévő mappák. Ellenőrzés: `py extract.py --tipusok` (a végén a folyamatlista, fájlonként a „folyamat mappája”).

### A kinyerő folyamatonként keres

Minden tudáselem-típus minden folyamatra egy **hely**. A kinyerő a saját forrásaiban keres, és a találatai (**jelöltek**) a folyamatukhoz kerülnek:

| Talált jelölt a folyamatnál | Eredmény | Hibalista |
|---|---|---|
| **egy** | tudáselem, a forrás szorzójával | – |
| **több** | tudáselem a `FORRASOK` listában előrébb álló forrásból (azonos forrásnál a frissebből) | a kinyerő `elteresek()` szerint: `elter` (van nagy eltérés) · `kis_elteres` (csak kicsi) · `tobb_jelolt` (egyeznek) |
| **nincs** | **nincs tudáselem** | `hianyzik` (ha van forrásdokumentum) |
| a jelölt egyik folyamathoz sem köthető | – | `nem_parositott` |

**Melyik folyamathoz tartozik egy jelölt?**
1. Ha a dokumentum egy folyamat mappájában van (akár a Csatolmányok bármely almappájában), és egy folyamatról szól → **ahhoz a folyamathoz.** A neve ilyenkor nem számít (pl. „6.1.3.1 Problem Management (Non-Critical).docx” a 6.1.3.1_Problem Management mappában).
2. Különben a jelöltben megadott **folyamatnév** alapján (a sorszám, kis/nagybetű, ékezet nem számít). Így kapcsolódik a mappán kívüli dokumentum, ha megnevezi a folyamatot.
3. Ha egyik sem: `nem_parositott`.

| Fogalom | Tábla | Mit jelent |
|---|---|---|
| **Folyamat** | `folyamat` | a folyamatlista (sorszám, név, terület, mappa); minden szinkron újraépíti |
| **Jelölt** | `tudaselem_jelolt` | egy forrásdokumentum egy állítása egy folyamatról, például „a folyamatleírás szerint Fekete Lili”. Ez a bizonyíték. A `tudaselem_kulcs` mutatja, melyik folyamathoz került. |
| **Tudáselem** | `tudaselem` | folyamatonként és típusonként egy sor (ha van jelölt): a választott érték forrással, dátummal, megbízhatósággal |

A folyamatfelelős típus:

| | |
|---|---|
| Forma | egy vagy több `{szerepkor, nev}`, mellette az eredeti szöveg |
| Források | folyamatleírás fejlécének „Folyamatgazda:” sora, **70%** |
| Hibák | `hianyzik` · `elter` · `kis_elteres` · `tobb_jelolt` · `nem_parositott` (a sablon kinyerőből) |

A folyamatlépések típus:

| | |
|---|---|
| Mi ez | egy folyamat lépéseinek leírása **egyben**, egy tudáselemként. A kifejtett választ a Copilot LLM-je írja meg belőle. |
| Forma | `{lepesek: [...]}` sorrendben |
| Források | 1. **BIC Word export**, „Responsibilities in the process” táblázat, **100%**: ez a BIC RACI-ja lista alakban (lépés | „R - Change jóváhagyó”); a lépések egyszerű szövegként, folytonos sorszámmal („3. Change jóváhagyása”), a kiosztás a Folyamat RACI és a szereplők része · 2–4. a többi RACI-forrás, ugyanabban a sorrendben, mint a Folyamat RACI-nál (folyamatleírásba beszúrt RACI-mátrix 100% · RACI dokumentum 100% · egyéb dokumentum RACI-ja 90%). Így a lépések mindig a folyamat kiválasztott RACI-jának sorai · 5. RACI nélkül: a folyamatleírás „Lépések” fejezete, **50%**. Ezt a RACI-val összevetjük, az eltérés a hibalistára kerül. Két RACI egymás közti eltérése nem itt, hanem a Folyamat RACI hibalistáján van. |
| Hibák | `hianyzik` · `elter` · `kis_elteres` · `tobb_jelolt` · `nem_parositott` (a sablon kinyerőből) |

A folyamatszereplők típus:

| | |
|---|---|
| Mi ez | a folyamat összes szereplője: **szerepkörök** (a személy neve csak kiegészítő információ), mindegyik a szerepével |
| Forma | `[{szerep, szerepkor, nev}]`; szerep: `felelős` · `jóváhagyó` · `közreműködő` · `tájékoztatandó` · `résztvevő` |
| Források | **Elsődlegesen a folyamat RACI-jából**: ugyanazok a RACI-források, ugyanabban a sorrendben, mint a Folyamat RACI-nál (BIC export 100% · folyamatleírásba beszúrt RACI 100% · RACI dokumentum 100% · egyéb dokumentum RACI-ja 90%). A szereplők a kiválasztott RACI szerepkör-oszlopai, a szerep a betűkből (A jóváhagyó > R végrehajtó > C közreműködő > I tájékoztatandó). Ha a BIC exportban nincs RACI, a „Description of used resources” táblázat szerepkörei `résztvevő` szereppel · RACI nélkül: a folyamatleírás „Szereplők” fejezete, **50%**. Ezt a RACI-val összevetjük, az eltérés a hibalistára kerül. Két RACI egymás közti eltérése nem itt, hanem a Folyamat RACI hibalistáján van. |
| Összehasonlítás | a szerepkörök halmaza számít (a név nem); a szerep csak akkor, ha mindkét forrás konkrét szerepet ad (a `résztvevő` nem eltérés) |
| Hibák | `hianyzik` · `elter` · `kis_elteres` · `tobb_jelolt` · `nem_parositott` (a sablon kinyerőből) |

**A szabályzatok (BIR) a másik horgony.** Az SZ, UT és IE mappák ugyanúgy objektumok, mint a folyamatok (`eszkoztar/objektumlista.py`), és két típus tartozik hozzájuk:

- **BIR gazda** (SZ, UT, IE): a dokumentum elején lévő táblázat „BIR gazda” sora; ha ilyen nincs, az „Utasítás gazdája”, „BIR utasítás gazda”, „UT gazda”-féle felirat is az (magában a „Gazda” és a folyamatgazda nem). Lehet a név a felirattal egy cellában, vagy sima szövegben is. A cellában lévő felirat („Név, munkakör”) nem adat: kimarad, és ha a cellában csak az van, az alatta lévő cella számít. Ha nem ismerhető fel benne személynév, a cella teljes szövege a gazda. Az eredmény **kontaktkártya**, „BIR gazda” szerepkörrel. A gazdának nincs e-mail-címe, ezért a **pontosan egyező név** ugyanaz a kontakt (csak a szóköz és a kis/nagybetű nem számít): egy kártya, a folyamatok azonos nevű kontaktjával is, ha pontosan egy ilyen van.
- **Hatály** (SZ, UT, IE): a dokumentum elején lévő táblázat „Hatályba lépés” sora. Az érték dátum vagy üres; ami nem dátum („-”, „n/a”), az üres, és az üres nem hiba. Hiba csak az, ha ilyen sor sincs. A „Hatályon kívül helyezi” sort szándékosan nem gyűjtjük: a szabályzat saját korábbi változatára mutat (SZ-008 v6 → SZ-008 v5).
- **Kontaktok és hivatkozások** (SZ, UT, IE): e-mail-címek és URL-ek a dokumentumból, ugyanúgy, mint a folyamatoknál, és ugyanabba a kártyába kerülnek. A mellékletek fájljaiban nem keressük őket.
- **Szabályzat mellékletei** (SZ, UT, IE): a „Mellékletek” fejezet táblázatának (vagy felsorolásának) sorai. A szabványos táblázatból („Azonosító | Megnevezés | Melléklet önálló / nem önálló”) mindhárom oszlop bekerül, és ilyenkor a fejezet többi szövege (pl. lábléc) nem számít. **Fajtája** az azonosítója szerint: *melléklet* („1. számú melléklet”: a szabályzat mappájában lévő, azonos nevű, azonos sorszámú dokumentumhoz kötjük; ha több ilyen van, a nem régi mappában lévőhöz, a szabályzatéval egyező vagy a legújabb változathoz, az aláírt PDF helyett a Wordhöz; ha nem dönthető el vagy nincs ilyen, a kártyán ott van, miért), *szabályzat* (SZ-…, UT-…, IE-…: a kódja alapján a másik szabályzat objektumához kötjük; ha nincs a források között, a kódja akkor is látszik), *belső űrlap* („…_EB”: jellemzően nincs az állományban, ez nem feltűnő), *egyéb*: bármi más, ehhez nem keresünk fájlt. **Más alapján (megnevezés, link, részleges fájlnév) szándékosan nem keresünk semmit**, és csak az egyértelmű találatot kötjük össze.
- **Szabályzat kapcsolatai** (SZ, UT, IE): a „Hivatkozások és kapcsolatok” fejezet felsorolásai, **pontonként egy tudáselem**, mellette annak a felsorolásnak a címe, amelyikben áll. Itt vannak a más szabályzatokra való hivatkozások (a „Mellékletek” fejezet a szabályzat saját mellékleteiről szól). Megfeleltetés: az *SZ / UT / IE kód* alapján a szabályzat objektuma és dokumentuma (egy pontban több is lehet; ha nincs a források között, a kódja akkor is látszik), „SZ-012 1. számú melléklet” esetén a melléklet fájlja, `…_EB` kódnál a belső űrlap; kód nélkül csak akkor, ha a pont szövege **pontosan** egy szabályzat vagy dokumentum neve. A jogszabály (a száma alapján) és a kollektív szerződés egy közös pont, bárhány szabályzat hivatkozik rá. Minden más szövegként marad meg.

Egy dokumentum azé a szabályzaté, amelynek a kódja a nevében van (ha több kód van benne, a saját mappájáé); kód nélkül azé, amelynek a mappájában van. Ha egy szabályzatnak több változata van, a legkésőbb hatályba lépő számít (ha egyikben sincs ilyen dátum, a legutóbb módosított). Ami abban nincs benne, azt a régi változat nem pótolja. Az eltérő BIR gazda a hibalistára kerül. A szabályzatok felelősségi mátrixa egyelőre nem forrás.

A tudáselem `allapot` mezője: `megbizhato` (az első forrásból jön) vagy `potolt` (egy későbbi forrásból). Ez tájékoztató adat; hibalistára csak akkor kerül (`potolt` eset, info), ha a kinyerő `HIBAK` része bekapcsolja: `"potolt": {}`.

### Sorrend és megbízhatóság: két külön dolog

- **A sorrend** (a kinyerő `FORRASOK` listája) dönti el, **melyik jelölt lesz a tudáselem**. Egy gyengébb forrás akkor sem nyer, ha több forrás egybehangzóan mást mond; ilyenkor a választott marad, a szám esik, és az eltérés a hibalistára kerül.
- **A megbízhatóság** (0–1) azt mondja meg, **mennyire hihető** a tudáselem értéke. Ebből tudja majd az LLM, hogy biztosként állíthatja-e, vagy jeleznie kell, hogy nem biztos.

**Egy jelölt megbízhatósága:** a forrás szorzója (`FORRASOK`) × a kinyerés szorzója (`Jelolt(..., szorzo=…)`, pl. a PDF-be rajzolt ábra 0.8).

**A tudáselem megbízhatósága** (`tudas.py`, `megbizhatosag_szamitas`): a választott jelöltéből indul, és a többi jelölt a választotthoz mérve módosítja (a jelölt `egyezes` mezője):

| `egyezes` | Mit jelent | Hatás |
|---|---|---|
| `valasztott` | ebből lett a tudáselem | kiindulás |
| `egyezik` | pontosan ugyanazt mondja | **erősít**, független bizonyítékként: `1 − (1 − m)(1 − b)` (két egyező 50%-os forrás: 75%) |
| `kis_elteres` | csak kicsit tér el | nem változtat (hibalistára kerül) |
| `elter` | lényegesen ellentmond | **gyengít**: `m − b·(1 − m)`; a 100%-os forrás nem gyengül, a bizonytalanabb annál inkább, minél erősebb az ellentmondó forrás (két ellentmondó 60%-os forrás: 36%) |
| `nincs_osszevetes` | a típusnál nincs összevetés | nem változtat |

Előbb a megerősítések, aztán az ellentmondások számítanak. Az erősítés csak független forrásra érvényes: ugyanannak a dokumentumnak a másolata vagy PDF-exportja nem két bizonyíték, ezeket a duplikátumkezelés előbb kiszűri.

**Szint** (`szint` mező; a küszöbök a `tudaselemek.json` `megbizhatosagi_szintek` részében állíthatók): legalább 0.8 `biztos` · legalább 0.5 `valoszinu` · alatta `bizonytalan`. A `bizonytalan` tudáselemet később az LLM nem állíthatja biztosra: meg kell mondania, hogy nem elsődleges forrásból van, és hol ellenőrizhető (a forrás fájl és hely a tudáselemben van).

A gyűjtő típusoknál (kontakt, hivatkozás) a megbízhatóság marad a találat módja szerinti (lásd lent); ezek összefésülése (ugyanaz a kontakt e-maillel, telefonnal, pozícióval több folyamatban) későbbi lépés.

### Függőségek a tudáselemek között: `ellenorzesek`

A kinyerő `ELLENORZESEK` részében mondod meg, hogy a tudáselemet vagy a jelöltjeit **melyik másik tudáselemmel** kell összevetni, és **pontosan mi kerüljön a hibalistára**. A kulcs a hibaeset neve, ez lesz az `eset` a hibalistán:

```python
ELLENORZESEK = {
    "lepes_szereplo_nem_szereplo": {
        "leiras":     "A lépésekben említett szereplő nem szerepel a folyamat szereplői között.",
        "vizsgalt":   "jeloltek",               # "tudaselem" = a választott érték · "jeloltek" = minden jelölt külön
        "osszevetve": "folyamatszereplok",      # a másik tudáselem típusa, ugyanarra a tárgyra
        "szabaly":    "szereplok_a_lepesekben", # a kinyerő metódusa: HOGYAN találjuk meg a hibát
        "szoveg":     "A(z) „{folyamat}” folyamat lépéseiben ({fajl}, {lepesek}. lépés) szerepel: „{szereplo}”, ...",
    },
}
```

- **A definíció dönti el,** mit mivel vetünk össze, és mi a hiba szövege.
- **A kinyerő metódusa csak azt mondja meg, hogyan találjuk meg a hibát:** `szabaly(vizsgalt, masik, kornyezet)`. A talált hibák listáját adja vissza, és minden hiba helyőrzőket ad a szöveghez.
- **Ha a másik tudáselem hiányzik, az ellenőrzés kimarad.** Ezt a másik típus saját `hianyzik` hibája már jelzi.
- **A hibalistán a hiba mellett** ott van a vizsgált jelölt (fájl, hely) és az összevetett tudáselem is.

A mostani ellenőrzések:

| Típus | Eset | Mit mivel | Hiba |
|---|---|---|---|
| folyamatlépések | `lepes_szereplo_nem_szereplo` | minden lépésleírás (jelölt) ↔ a folyamat szereplői | a lépésben említett szereplő nincs a szereplők között. Szereplőnek az számít, aki bármely folyamat szereplője; a ragozott alakot felismeri, az összetett szót nem („jogi osztálynak” = Jogi osztály, de „jogi osztályvezető” ≠ Jogi osztály). |
| folyamatfelelős | `felelos_nem_szereplo` | a felelős (tudáselem) ↔ a folyamat szereplői | szerepkör alapján: a felelős szerepköre nincs a szereplők között, vagy a szereplőknél megadott felelős más szerepkör |

A forrás szorzója (megbízhatósága) típusonként más lehet: a kinyerő `FORRASOK` listájában forrásonként áll (`{"forras": ..., "szorzo": ...}`). Egyetlen további, választható beállítás: `"kotelezo": False`. Ez azt jelenti, hogy abban a dokumentumban az adat nem kötelező (pl. RACI-mátrix a folyamatleírásban). Ha nincs benne, az nem `hianyzik` hiba, a dokumentum hiánya nem dokumentációs hiány, és a forrás nem oszlop a dokumentáltsági mátrixban. Más beállítást a program érthető hibával jelez.

## Kinyerés: közös keret + típusonkénti kinyerők

| Fájl | Szerep |
|---|---|
| [eszkoztar/](eszkoztar/) | A dokumentumok beolvasása (DOCX, PDF, PPTX, kép) és az elemi keresőeszközök, lásd lent. |
| [extract.py](extract.py) | A keret: a kinyerők betöltése és futtatása, adatbázis, frissítés, `--szerkezet`, `--proba`. |
| [kinyerok/_sablon.py](kinyerok/_sablon.py) | **A sablon kinyerő**: `Jelolt`, a `Kinyero` alaposztály, és a hibakezelés egységes menete minden kinyerőre (összehasonlítás, hibaesetek, súlyosság). |
| [kinyerok/folyamatfelelos.py](kinyerok/folyamatfelelos.py) | Folyamatfelelős (folyamatleírás fejléce). |
| [kinyerok/folyamatlepesek.py](kinyerok/folyamatlepesek.py) | Folyamatlépések, **elsődlegesen a folyamat RACI-jából** (ugyanazok a RACI-források és ugyanaz a sorrend, mint a Folyamat RACI-nál: BIC export 1.0 · folyamatleírásba beszúrt RACI 1.0 · RACI dokumentum 1.0 · egyéb dokumentum RACI-ja 0.9). Struktúraként: a sorok a lépések, egyszerű szövegként, folytonos sorszámmal. Utána a „Lépések” fejezet 0.5, a RACI-val összevetve. |
| [kinyerok/folyamatszereplok.py](kinyerok/folyamatszereplok.py) | Folyamatszereplők, **elsődlegesen a folyamat RACI-jából** (a RACI-források, mint a Folyamat RACI-nál: BIC export 1.0 · folyamatleírásba beszúrt RACI 1.0 · RACI dokumentum 1.0 · egyéb dokumentum RACI-ja 0.9). Struktúraként: a szerepkör-oszlopok a fejléc sorrendjében, a szerep a betűkből (A jóváhagyó > R végrehajtó > C közreműködő > I tájékoztatandó), `"forras": "raci"` jelzővel. BIC export RACI nélkül: az erőforrás-tábla, `résztvevő`. Utána a „Szereplők” fejezet 0.5, a RACI-val összevetve. |
| [kinyerok/folyamatkontakt.py](kinyerok/folyamatkontakt.py) | Folyamatkontakt, **gyűjtő** típus: a folyamat **minden** dokumentumából (one pager, folyamatleírás, BIC export, kézikönyvek, útmutatók, RACI). Horgony az **e-mail-cím** (a szövegben vagy a mailto-hivatkozás mögött; a link címe az érvényes). A megnevezés ugyanabból a sorból / a link szövegéből, a link tooltipjéből, vagy a fölötte lévő sorból ugyanabban a szövegdobozban / hasábban, táblázatban a sor többi cellájából. Egy kontakt = egy tudáselem: fajta (személy / csoport), megnevezés vagy név + szerepkör, e-mail, telefon, dokumentumok. Hibakeresés nincs. Ha nincs e-mail-cím, a „Kontakt” címke alatti sorok. |
| [kinyerok/folyamathivatkozas.py](kinyerok/folyamathivatkozas.py) | Kapcsolódó hivatkozások, **gyűjtő** típus, ugyanazzal a módszerrel: horgony az **URL** (http, www., SharePoint, `\\szerver\...`, `file:`), a szövegben vagy a link mögött. Egy hivatkozás = egy tudáselem, a kontakttal azonos módszerrel (megnevezés: a sor felirata, a link szövege, a **tooltip**, vagy a fölötte lévő sor): megnevezés, URL, fajta (SharePoint / fájl / weboldal), dokumentumok. Hibakeresés nincs. Ugyanaz a cím egyszer szerepel (kis-nagybetű, `http://`, `www.`, záró `/`, `?…` és `#…` nem számít). |
| [kinyerok/birgazda.py](kinyerok/birgazda.py) | BIR gazda, **gyűjtő** típus, a szabályzathoz (SZ, UT, IE) tartozik: a „BIR gazda” táblázatsor. A folyamatkontakt kártyáiba kerül. |
| [kinyerok/birhataly.py](kinyerok/birhataly.py) | Hatályba lépés, a szabályzathoz (SZ, UT, IE) tartozik; a táblázat olvasása: [eszkoztar/hataly.py](eszkoztar/hataly.py). |
| [kinyerok/birkapcsolat.py](kinyerok/birkapcsolat.py) | Szabályzat kapcsolatai, **gyűjtő** típus (SZ, UT, IE): a „Hivatkozások és kapcsolatok” fejezet pontjai, a hivatkozott szabályzattal és dokumentummal összekötve. |
| [kinyerok/birkontakt.py](kinyerok/birkontakt.py), [kinyerok/birhivatkozas.py](kinyerok/birhivatkozas.py) | A szabályzatok (SZ, UT, IE) kontaktjai és hivatkozásai: a folyamatos megfelelőjük kinyerése és kártyái, más forrásból. |
| [kinyerok/birmelleklet.py](kinyerok/birmelleklet.py) | Szabályzat mellékletei, **gyűjtő** típus (SZ, UT, IE): a „Mellékletek” fejezet, mindegyik a fájljával összekötve, ha egyértelmű. |
| [kinyerok/folyamatraci.py](kinyerok/folyamatraci.py) | **Folyamat RACI**: a folyamat RACI-mátrixa egyben, **adatként** (`{szerepkorok, lepesek: [{lepes, kiosztas: {szerepkör: betűk}}]}`), elsőbbségi sorrendben: 1. BIC Word export „Responsibilities in the process” táblázata (a BIC RACI-ja lista alakban, „R - szerepkör” cellákkal), 1.0 · 2. a folyamatleírásba beszúrt RACI-mátrix (forrás: `folyamatleiras_raci`, „Folyamatleírás (RACI-mátrix)”), 1.0 · 3. a RACI dokumentum, 1.0 · 4. egyéb dokumentum (one pager, felhasználói kézikönyv, beállítási útmutató) RACI-mátrixa, 0.9. A folyamatleírásban és az egyéb dokumentumban a RACI nem kötelező (`kotelezo: False`). Ha egy folyamatnak több RACI-ja van, a tudáselem az elsőbbségi sorrendben elsőé. Ha eltérnek, hibalista: más betű, vagy a betű csak az egyikben van → `kis_elteres`; egy lépés vagy szerepkör csak az egyikben van → `elter`. A RACI nem szöveg, hanem a dokumentumba csomagolt „adatbázis”: a kinyerő a kész struktúrát adja (`Jelolt.ertek`), nincs szöveggé lapítás és újraértelmezés. Opcionális: ahol nincs RACI, az nem dokumentációs hiány. A szereplők és a lépések ugyanebből a struktúrából is jönnek (1.0). |
| [kinyerok/folyamatabra.py](kinyerok/folyamatabra.py) | **Folyamat ábra**: a folyamat menete a folyamatábrából. A RACI a történéseket és a felelősségeket adja (ki mit csinál), az ábra a menetet: sorrend, elágazás, hurok. Adatként: `{lepesek: [{sorszam, szoveg, fajta: start / lepes / dontes / vege, sav}], kapcsolatok: [{honnan, hova, felirat}], elagazasok: [{lepes, agak}], hurkok: [{honnan, hova}]}`. A számok a lépések sorszámai a menet sorrendjében. A hurok a visszatérő nyíl (mélységi bejárásból). Források, elsőbbségi sorrendben, mind nem kötelező: **BIC Word export 1.0** · BIC-ábra (Visio, „Folyamatábra” nevű fájl) 1.0 · folyamatleírásba rajzolt ábra 0.9 · egyéb dokumentum 0.8. Wordben, PowerPointban és Excelben a beillesztett Visio-objektum is ábra: a fájlon belül ott van a teljes .vsdx, ugyanúgy olvassuk ([eszkoztar/beagyazott.py](eszkoztar/beagyazott.py)). Ha az ábra csak kép (PNG, EMF, SVG), abból nincs szerkezet: a BIC exportnál ezt a futási riport jelzi, a `py extract.py --szerkezet <fájl>` pedig kiírja a fájl képeit és beágyazásait. A Visio a fájlban tárolt szerkezet; a PDF-be rajzolt ábra a rajzból következtetett, ezért még ×0.8 (`Jelolt.szorzo`). Azonos forrásnál a megbízhatóbb jelölt nyer, utána a frissebb. Több ábránál: lépés vagy hurok csak az egyiken → `elter`; nyíl, nyílfelirat, sáv eltér → `kis_elteres`. Opcionális: ahol nincs ábra, az nem dokumentációs hiány. |
| [kinyerok/_raci.py](kinyerok/_raci.py) | Közös rész: RACI-mátrix felismerése (Excel, Word, PDF, HTML): a fejléc a szerepkörök (több soros is), a sorok a tevékenységek, a cellákban R / A / C / I (akár „A/R”, „(c)”). A jelmagyarázat nem mátrix (legalább 2 szerepkör-oszlop kell); a fejléc nélküli, azonos oszlopszámú táblázat (új oldal, üres sor utáni blokk) folytatás; több mátrixból a legnagyobb. Rácsvonal nélküli PDF-ben az oszlopok a különálló betűk helyéből. Elforgatott oszlopfejléc (PDF-ben a keskeny szerepkör-oszlopok fejléce gyakran 90°-ban áll): nem kell tudni előre, melyik van elforgatva. Minden betű a saját irányában olvasódik (lásd lent: PDF, elforgatott szöveg), rácsos táblázatban cellánként, rácsvonal nélkül oszloponként a betűs sorok fölött; a két sorba tördelt forgatott fejléc is egyben. A RACI dokumentum: a fájlnévben „RACI” a Process Landscape alatt. |
| [kinyerok/_horgonyok.py](kinyerok/_horgonyok.py) | Közös rész a kontakthoz és a hivatkozáshoz: horgony (e-mail / URL) keresése szövegben és link mögött, megnevezés a környezetből. |
| [kinyerok/_targyak.py](kinyerok/_targyak.py) · [kinyerok/_szemelyek.py](kinyerok/_szemelyek.py) · [kinyerok/_bic.py](kinyerok/_bic.py) | Közös részek: a folyamat (tárgy) leírása; szerepkör és személy egy cellából; a BIC export folyamatneve. |
| [kinyerok/_minta.py](kinyerok/_minta.py) | Kidolgozott példa: ezt kell lemásolni új típushoz. |

**Egy kinyerő fájl a típus teljes leírása**, mindegyikben ugyanabban a sorrendben, felülről lefelé:

| | Rész | Mi van benne |
|---|---|---|
| 1. | `DEFINICIO` | megnevezés, tárgy (mire vonatkozik), forma |
| 2. | `FORRASOK` | a források **prioritási sorrendben**, mindegyik **szorzóval**. Folyamatonként: egy jelölt → tudáselem; több → az előrébb álló forrásé + hibalista; nincs → nincs tudáselem, csak hibalista. |
| 3. | forrásmetódusok | forrásonként egy, a `FORRASOK` neveivel és sorrendjében: **hogyan** olvassuk ki. Mindegyik `Jelolt(targy={...}, ertek_szoveg, hely)` listát ad vissza. Itt van az `ertelmez(szoveg)` (szöveg → strukturált érték) és az `ellenoriz(...)` (figyelmeztetés a futási riportba) is. |
| 4. | `elteresek(a, b)` + ellenőrző szabályok | **mi** nem egyezik két jelölt értéke között: `nagy("...")` / `kicsi("...")` lista (vagy `OSSZEHASONLITAS = False`); és a más tudáselemmel való összevetés metódusai, amelyek `self.talalat(...)` listát adnak |
| 5. | `HIBAK`, `ELLENORZESEK` | nem kötelező: csak a típusra jellemző szövegek (`leiras`, `szoveg`); kikapcsolás: `"eset": None` |

**A hibakezelés minden kinyerőnél ugyanaz**, a sablon kinyerőben ([kinyerok/_sablon.py](kinyerok/_sablon.py)) van definiálva; a kinyerő csak az `elteresek()`-t és a szövegeket adja:

| Helyzet | Eset | Súlyosság |
|---|---|---|
| van forrásdokumentum, de nincs jelölt | `hianyzik` | nagy |
| több jelölt, van nagy eltérés | `elter` | nagy |
| több jelölt, csak kis eltérés | `kis_elteres` | kicsi |
| több jelölt, nincs eltérés (vagy `OSSZEHASONLITAS = False`) | `tobb_jelolt` | info |
| a jelölt egyik folyamathoz sem köthető | `nem_parositott` | nagy |
| (választható) nem az elsődleges forrásból jön | `potolt` | info |
| ellenőrzés (`ELLENORZESEK`) | az ellenőrzés neve | a `talalat()` szerint, alapból az ellenőrzés `sulyossag`-a |

**Gyűjtő típus** (`GYUJTO = True`, pl. kontakt, hivatkozás): nem egy értéket keresünk több forrásban, hanem mindent összegyűjtünk, és **egy elem = egy tudáselem** (egy kontakt, egy hivatkozás). Kulcsa `<típus>|<folyamat>|<elem_kulcs>`; hogy két találat ugyanaz-e, az `elem_kulcs()` dönti el (kontaktnál az e-mail, hivatkozásnál az URL, pontos egyezéssel: lásd a hivatkozáskártyát). Ugyanaz az elem egyszer szerepel, a `dokumentumok` listájában az összes fájllal, ahol előfordult; az üres mezőit a többi dokumentum tölti ki (pl. a telefonszámot a one pagerről). **Megbízhatóság elemenként** (`elem_megbizhatosag()`, a kinyerő `MEGBIZHATOSAG` táblája): kontaktnál és hivatkozásnál **nem a forrástól függ**, hanem a találat módjától: a cím **link mögött** van (mailto: / hiperhivatkozás, bármelyik dokumentumban) **100%**; e-mail- / URL-szerű szöveg link nélkül **80%**; kontaktnál e-mail-cím nélkül, csak felsorolva (pl. „Kontakt: team leader”) **50%**. Az elem `link` mezője mutatja, volt-e link. **A gyűjtő típusoknál nincs hibakeresés**: a `HIBAK`-ban minden eset ki van kapcsolva (`None`), és a forrásaik nem oszlopok a dokumentáltsági mátrixban. Az elem `elofordulasok` listája dokumentumonként megmondja, **hol** (hely) és **milyen címkével / felirattal** szerepelt, linkként vagy szövegként (`ELOFORDULAS_MEZOK`). A gráfban típusonként egy doboz (pl. a folyamat kontaktjai), élekkel minden dokumentumhoz; a kontakt és a hivatkozás **saját entitás-kártya**: adatok, megbízhatóság, és folyamatonként az előfordulások.

Rögzített (a betöltő leállít, ha egy kinyerő mégis megpróbálja): az `osszevet()`, `azonos()`, `talalat()` és `egyesit()` nem írható felül, a `HIBAK`-ban nem adható meg súlyosság, és csak ismert eset szerepelhet.

A forrásnevek a [tudaselemek.json](tudaselemek.json) `forrasok` részéből jönnek: ott áll, hogy egy forrás melyik dokumentumtípuson fut, és melyik dátuma számít. Ha a jelölt tárgyában ismeretlen mező van (elgépelés), a szinkron érthető hibával leáll, és semmi sem kerül a DB-be. A tárgy lehet üres (`{}`): akkor a dokumentum mappája dönti el a folyamatot.

Ha egy kinyerőt vagy az eszköztárat átírod, a következő szinkron minden fájlt újraolvas, mert a kódjuk ujjlenyomata is része a konfigurációnak.

## Eszköztár: elemi eszközök a kinyerőkhöz ([eszkoztar/](eszkoztar/))

Minden formátumot **ugyanolyan elemlistává** olvas be, ezért egy kinyerő ugyanazokkal az eszközökkel keres DOCX-ben, PDF-ben, PPTX-ben és képen. Az elemi eszközökből rakod össze, pontosan hol van az információ. Például: „a hatály az első oldalon van, *Hatály: …* formában; ha nincs ott, a Hatály fejezet első bekezdése”:

```python
t = doc.oldal(1).cimkes_ertek("Hatály", "Hatálya")
e = doc.szakasz("Hatály").bekezdesek().elso()
```

**Formátumok és olvasók:**

| Formátum | Olvasó | Címsor | Oldal | Külön terület |
|---|---|---|---|---|
| `.docx` | [olvaso_docx.py](eszkoztar/olvaso_docx.py) (standard könyvtár) | stílus: `heading_styles`, vagy a stílus / bekezdés vázlatszintje (magyar és angol Word is, saját stílus is, ha Címsorból öröklődik) | a Word által mentett oldaltörésekből; ha nincs, a kézi oldaltörésekből; ha egyik sincs: nem ismert | élőfej, élőláb |
| `.pdf` | [olvaso_pdf.py](eszkoztar/olvaso_pdf.py) (pdfplumber) | betűméret és félkövérség (`pdf.cimsor_meretkulonbseg`) | pontos | élőfej / élőláb: az oldal felső / alsó sávja (`pdf.elofej_sav`, `pdf.elolab_sav`) |
| szkennelt `.pdf` | OCR oldalanként (ha az oldalon nincs szöveg) | sormagasság | pontos | — |
| `.pptx` | [olvaso_pptx.py](eszkoztar/olvaso_pptx.py) (standard könyvtár) | a dia címe (a nyitódiáé a dokumentumcím) | dia | diajegyzet |
| `.png .jpg .tif .bmp` | [olvaso_kep.py](eszkoztar/olvaso_kep.py) (Tesseract OCR, magyar + angol) | sormagasság | TIFF-nél lapok | — |
| `.vsdx` | [olvaso_vsdx.py](eszkoztar/olvaso_vsdx.py) (standard könyvtár) | a lap neve | lap (a háttérlap kimarad) | — |
| `.xlsx .xlsm` | [olvaso_xlsx.py](eszkoztar/olvaso_xlsx.py) (standard könyvtár) | a munkalap neve | munkalap (a rejtett munkalap kimarad) | — |
| `.html .htm` | [olvaso_html.py](eszkoztar/olvaso_html.py) (standard könyvtár) | `<title>` = dokumentumcím, `<h1>`–`<h6>` | nincs | `<header>`, `<footer>`; a menü (`<nav>`) és a szkript kimarad |

A régi bináris `.doc` / `.ppt` / `.xls` / `.vsd` fájlokat nem olvassa (érthető hibával jelzi): ezeket `.docx` / `.pptx` / `.xlsx` / `.vsdx` formátumba kell menteni.

**Ábrák (Visio).** Az alakzat (`alakzat`) és az összekötő (`kapcsolat`) is elem. Az alakzat szövege mellett megvan a sablonja (`alakzat_tipus`: `Process`, `Decision`, …; a magyar név a `stilus`-ban), és a sáv (swimlane), amelyben áll (`sav`, pl. a szerepkör). A kapcsolatnak megvan a két végpontja és a felirata (pl. *igen* / *nem*). HTML-nél a képtérkép kattintható területei (`<area title=…>`) is alakzatként jönnek.

**Word-táblázat egyesített cellákkal.** A cellák a táblázat rácsára kerülnek: a vízszintesen egyesített cella (`gridSpan`) annyi oszlopot foglal, amennyit átfog (a szöveg az elsőben), a sor eleji kihagyás (`gridBefore`) eltolja a sort, a függőlegesen egyesített cella (`vMerge`) folytatása üres. Így a sokszorosan felosztott („atomtagolt”) táblázatban is minden sorban ugyanaz az oszlop ugyanazt jelenti; az `Elem.racs` megmondja, melyik rácsoszlopot melyik (egyesített) cella fedi le.

**Mátrix (Excel, pl. BIC-export).** A munkalap kitöltött területe táblázat (az üres sorok tagolják külön táblázatokra); az egyesített cellák értéke minden érintett cellába bekerül, így a több soros fejléc (pl. objektumtípus az entitások fölött) oszloponként megvan. A dátumformátumú cella `ÉÉÉÉ.HH.NN.` alakban jön, a képletnek az utoljára mentett értéke. A hely cellacím: *„Mátrix” munkalap, D8 cella*. A `t.matrix(fejlec_sorok=2, cimke_oszlopok=2)` minden kitöltött belső cellát egy kapcsolatként ad vissza: `sor` (a sor címkéi, pl. objektumtípus + tevékenység), `oszlop` (a fejléc szintjei, pl. objektumtípus + entitás), `ertek` (a cella, pl. *végrehajtja*), `hely`.

**BIC-exportok** (a [gyártói leírás](https://docs.gbtec.com/help/portal/en/Design/exports.html#excel-exports) szerint):
- *Matrix Report / Process Matrix*: öt kiértékelő munkalap és a „Matrix” munkalap kimutatás (pivot tábla). Ezek értékeit az Excel megnyitáskor számolja, a fájlban jellemzően nincsenek benne. Az olvasó ezt figyelmeztetésben jelzi, a forrás-munkalap nevével együtt. Az adat a **„Data”** munkalapon van: lapos táblázat, soronként egy tevékenység és egy hozzá közvetlenül kapcsolt objektum (Entity ID, Occurrence ID). Ezt `t.sorok_szotar(...)` / `t.oszlop(...)` olvassa.
- *Process Warehouse*: „Diagram” munkalap (a diagramok attribútumai, ID, kategória) és „Object” munkalap (objektumtípus, szimbólumtípus, attribútumok, ID-k, melyik diagramban van).
- Az oszlopnevek a böngésző nyelvén jönnek (magyar vagy angol), a tartalom a tartalomnyelven, ezért a kinyerőben érdemes mindkét nevet megadni: `oszlop("Object type", "Objektumtípus")`.

**Az elem** ([elem.py](eszkoztar/elem.py)): `tipus` (`cimsor` · `bekezdes` · `tablazat`), `szoveg`, `szint` (0 = dokumentumcím), `oldal`, `terulet` (`torzs` · `elofej` · `elolab` · `jegyzet`), `lista` (felsorolásszint), `stilus`, `betumeret`, `felkover`, `bizonyossag` (OCR), `fejezet`, valamint `hely` (pl. *2. oldal, „3. Hatály” fejezet*), ez kerül a jelöltbe.

**Az eszközök** (mind láncolható; kisbetű, ékezet és a címek sorszáma nem számít):

| Csoport | Eszköz | Mire jó |
|---|---|---|
| honnan indulsz | `doc.elemek()` · `doc.oldal(1)` · `doc.szakasz("Hatály")` · `doc.cimsorok(szint=1)` · `doc.elofej()` · `doc.elolab()` · `doc.jegyzetek()` | a törzs, egy oldal/dia, egy fejezet tartalma, a címsorok, a külön területek |
| milyen elem | `.cimsorok(szint=, legfeljebb=)` · `.bekezdesek()` · `.tablazatok()` · `.listaelemek(szint=)` · `.felkoverek()` · `.stilus(...)` | címsor-e, bekezdés-e, táblázat-e, listaelem-e, félkövér-e |
| mi van benne | `.tartalmaz("...")` · `.egyezik("...")` · `.illeszkedik(r"...")` · `.szur(lambda e: ...)` | szöveg benne van / pontosan ez / regex / bármilyen feltétel |
| hol | `.oldalon(1)` · `.teruleten("elolab")` · `.elso_n(5)` | oldal, terület, a dokumentum eleje |
| ábra | `.alakzatok("Process", "folyamat")` · `.kapcsolatok()` · `.savban("Pénzügy")` · `.folyamat_sorrend()` · `e.kovetkezok()` · `e.elozok()` · `e.kimeno()` · `e.bejovo()` | alakzatok sablon szerint, sávban (szerepkörnél), a folyamat sorrendjében, a döntés ágai a kapcsolat feliratával |
| mátrix | `t.matrix(fejlec_sorok=2, cimke_oszlopok=2)` | kereszttábla: minden kitöltött cella egy kapcsolat (tevékenység × entitás = cella), cellacímmel |
| egy elem | `.elso()` · `.utolso()` · `.n(2)` | |
| elemtől | `e.kovetkezo()` · `e.utana()` · `e.elotte()` · `e.tartalma()` · `e.fejezet` | a következő elem, utána / előtte, címsornál a fejezete |
| kinyerés | `.cimkes_ertek("Hatályba lépés")` | „Címke: érték” bekezdésben, két külön sorban, vagy táblázatban (érték a címke melletti / alatti cellában) |
| | `.minta(r"(\d+) munkanap")` | regex minden találata, csoporttal |
| | `.datum()` · `.datumok()` | dátum egységes `ÉÉÉÉ.HH.NN.` alakban (`2025-03-01`, `2025. március 1.` is) |
| | `.szoveg()` · `.sorok()` | a kijelölés szövege egyben / soronként |
| táblázat | `t.oszlop("Felelős")` · `t.cella("Sor", "Oszlop")` · `t.sorok_szotar({...})` · `t.fejlec` · `t.sorok` | oszlop a fejléc neve szerint, kereszttábla, sorok szótárként |
| configból | `doc.fejlec("azonosito")` · `doc.tablazat_sorok(["folyamat", "felelos"])` | a `metadata_labels` és a `matrix_columns` szinonimái szerint |

Több soros címkés rész (pl. „Kontakt” + név, e-mail, telefon soronként): `.cimkes_blokkok("Kontakt", belso=["E-mail", "Tel"])`. A sorokat ugyanabból a szövegdobozból (PPTX) vagy hasábból (PDF) veszi; ha a címke külön dobozban áll, a következő dobozból. Megáll a következő címsornál vagy idegen „Címke:” sornál. A PPT-ből generált PDF egymás melletti szövegdobozai külön hasábként olvasódnak (`Elem.csoport`), így nem keverednek. A hivatkozások az `Elem.linkek`-ben vannak: `[{cim, szoveg}]`, táblázatnál cellánként (`sor`, `oszlop`). Forrásuk: PPTX szöveghez kötött link, PDF link-annotáció, DOCX hiperhivatkozás és `HYPERLINK` mezőkód (a látható szöveggel), HTML `<a href>`. Excelben a cellára tett hivatkozás (a látható szöveggel és a tooltippel) és a `HYPERLINK()` képlet; a munkafüzeten belüli hivatkozás nem. Táblázatban a link megnevezése elsősorban a saját cellája. A link **tooltipje** (elemleírás, képernyőtipp) is megvan: `tooltip` (DOCX `w:tooltip` / mezőkód `\o`, PPTX `hlinkClick tooltip`, HTML `title`, PDF az annotáció szövege).

**PDF, elforgatott szöveg:** a pdfplumber szóépítése csak vízszintes szövegre jó, a 90°-ban álló fejlécből „ylátzso igoJ” lenne. Ezért minden betűnél a saját iránya számít (a betű mátrixa), és a forgatott betűket a saját irányukba vetítve olvassuk: a soron belül az irány mentén, a sorokat a rá merőleges tengely szerint. Bármilyen szögre jó (90°, 270°, 180°, ferde), több sorban is. Táblázatban cellánként, táblázaton kívül soronként külön bekezdésként. Korlát: ha az egész lap oldalra fordítva látszik (pl. oldalra szkennelve), azt nem forgatjuk vissza.

**PDF-be rajzolt folyamatábra** ([eszkoztar/olvaso_pdf_abra.py](eszkoztar/olvaso_pdf_abra.py)): a Visio / BIC ábrából exportált PDF-ben a rajz vektorként megmarad. Ebből ugyanazt rakjuk vissza, amit a Visio-olvasó ad (`alakzat` és `kapcsolat` elemek), így a kinyerőnek mindegy, honnan jön az ábra:
- **doboz:** zárt alakzat, benne szöveg. A fajtája az alakjából jön: téglalap → Process, rombusz → Decision, lekerekített / ovális → Start/End.
- **sáv:** nagy keret, amelyben dobozok állnak. A felirata a bal vagy a felső szélén álló fejlécdoboz, gyakran 90°-os szöveggel.
- **nyíl:** a vonal és a megtört vonal darabjai összefűzve, a két vége egy-egy dobozhoz ér. Az iránya a nyílhegyből (kis kitöltött háromszög) jön; ha nincs nyílhegy, fentről lefelé és balról jobbra. A felirata a vonal mellett álló szövegsor (pl. „igen”).

Csak akkor ábra, ha legalább két doboz van, és legalább egy nyíl összeköti őket, így egy keretes szövegdoboz vagy egy vonalas táblázat nem ábra. Az elemek az `abra` területre kerülnek, a szöveges kinyerőket nem zavarják; a doboz szövege a bekezdések között is megmarad. Korlát: kereszteződő vonalaknál, a két végén nyílhegyes vonalnál és a nem a dobozba futó nyílnál bizonytalan.

A kinyerési érték `Talalat` (`.ertek`, `.hely`, `.elem`), a `hely` közvetlenül a `Jelolt`-be tehető. A teljes leírás és egy kidolgozott példa a [kinyerok/_minta.py](kinyerok/_minta.py) elején van.

**Formátumok ki/bekapcsolása** (`config.json` → `formatumok`, pl. `"kep": false`):
- A kikapcsolt formátum fájljait a szinkron nem látja, a korábban feldolgozottak kikerülnek a tudásbázisból. A többi formátum olvasása ettől függetlenül működik.
- A `kep` az OCR kapcsolója: a képeké és a szkennelt PDF-oldalaké. Ha ki van kapcsolva (vagy a gépen nincs Tesseract), a szöveges PDF ugyanúgy olvasható, a szkennelt oldal pedig kimarad, és a riport jelzi.
- Ha egy formátum be van kapcsolva, de hiányzik hozzá csomag vagy program, a fájl feldolgozása érthető hibával áll le (megmondja, mit kell telepíteni), és a fájl korábbi adata megmarad.
- `py extract.py --formatumok` megmutatja, melyik formátum be van-e kapcsolva, és működik-e ezen a gépen.

Csomagigény: DOCX, PPTX, VSDX, HTML: semmi (standard könyvtár) · PDF: `pdfplumber` · kép és szkennelt PDF: `pytesseract`, `Pillow` és a Tesseract program.

**Telepítés:** `py -m pip install -r requirements.txt`, és az OCR-hez a Tesseract program (`winget install UB-Mannheim.TesseractOCR`). A magyar nyelvi adat a projekt [tessdata/](tessdata/) mappájában van, ezért rendszergazdai jog nem kell hozzá. Beállítás: `config.json` → `ocr` (program útvonala, nyelv, tessdata mappa) és `pdf`.

**Eszközök kinyerő írásához** (az adatbázishoz nem nyúlnak):

| Parancs | Mit mutat |
|---|---|
| `py extract.py --szerkezet <fájl>` | mit lát a program a dokumentumban (bármely formátumban): minden elem típussal, szinttel, hellyel, betűmérettel, OCR-bizonyossággal, és mellette, **melyik eszközzel érhető el** (pl. `-> doc.szakasz("Hatály")`, `-> .cimkes_ertek("Azonosító")`); a fejléc sorai; a táblázatok a felismert oszlopokkal |
| `py extract.py --proba <fájl vagy mappa> [--tipus T]` | a kinyerők próbafuttatása: forrásonként a jelöltek tárggyal, kulccsal, párosítással, értelmezett értékkel és hellyel; melyik forrás miért nem fut; figyelmeztetések; és ha a kinyerő hibás, melyik metódus, hol és mi a baj |

Mindkettő tud `--json` kimenetet is.

**Új típus felvétele:**
1. A `kinyerok/_minta.py` lemásolása `<típuskód>.py` néven, és az 1–5. rész kitöltése.
2. A típuskód felvétele a `tudaselemek.json` `tipusok` listájába.
3. `--szerkezet` egy mintadokumentumon: hol van a keresett adat.
4. A forrásmetódusok megírása, és közben `--proba --tipus <típuskód>`, amíg a jelöltek jók nem lesznek.
5. Éles szinkron.

## Tudásgráf

`py graf.py` a tudásbázisból egyetlen önálló HTML fájlt készít ([kimenet/tudasgraf.html](kimenet/tudasgraf.html)). Csak olvas a DB-ből, külső könyvtárat és internetet nem használ. **Minden frissítés (`py extract.py`) után magától újra elkészül.**

**Folyamatközpontú tudásgráf** (tulajdonsággráf eredetkövetéssel):

```
FOLYAMAT ──dokumentuma──► DOKUMENTUM        (a folyamat mappájában van)
   │                          ▲
   └──tudáselem──► TUDÁSELEM ─┘ forrása     (melyik dokumentumból nyertük ki; a többi jelölt is)
                      │
                      └──eleme──► ENTITÁS   (pl. szerepkör: több folyamat közös eleme)
```

Felül három nagy fül: **Folyamatok**, **Szabályzatok** (SZ, UT, IE) és **Security** (ISS, CSD). **Mindhárom ugyanúgy néz ki és ugyanúgy kezelhető.** Közvetlen link: `tudasgraf.html#ful=szabalyzatok`, `#ful=security`.

- **Áttekintés:** nagy kör = egy folyamat / szabályzat / irányelv, benne a kódja; a színe a területe vagy a típusa. A körülötte lévő kis sárga pontok a hozzá tartozó elemek (szerepkör, kontakt, hivatkozás, melléklet). **Ami több nagy körhöz is tartozik, az köztük áll, és vonallal összeköti őket.** Ha egy szabályzat egy másikra hivatkozik (a kapcsolatai vagy a mellékletei között szerepel), közvetlen nyíl köti össze a kettőt; ha a másik nincs a források között, kis sárga pont a kódjával. Méret: hány tudáselem van meg; szaggatott, üres kör: egy sincs (a Securitynél: nincs dokumentuma); piros keret és szám: hibák; szürke vonal: az egyik mappája a másikban van (SZ > UT > IE). A neveknek annyi része látszik, amennyi elfér; nagyítva egyre több. Szűrés csoportra, a kapcsolódó elemekre, a hibásakra és az üresekre (a maradék kitölti a képet); keresés névre, kapcsolódó elemre és fájlnévre. Kattintás: részletek a panelen, és kiemelve, mivel van összekötve; dupla kattintás vagy **választás a legördülő listából: részletes nézet**.
- **Részletes nézet:** egy folyamat / szabályzat / irányelv oszlopokban: **Dokumentumok → Tudáselemek → Kapcsolódó elemek**, kártyákkal. A kapcsolódó elemek közül **kék**, ami egy másik szabályzat (dupla kattintásra megnyílik; szaggatott, ha nincs a források között), sárga minden más. A legördülő listából innen is át lehet lépni egy másikra. A teli vonal mutatja, melyik dokumentumból lett a tudáselem; a szaggatott a további jelölt, a piros az eltérő jelölt. A hiányzó tudáselem is látszik az okával („nincs forrásdokumentum” vagy „nincs benne”). Közvetlen link: `tudasgraf.html#f=6.2.2.3`. A **Folyamat RACI** tudáselemre kattintva a panel a RACI-t mátrixként rajzolja ki: sorok a lépések, oszlopok a szerepkörök, a betűk színezve. A további jelöltek (pl. a folyamatleírás RACI-ja) is mátrixként jelennek meg, és narancs keret jelöli a választott RACI-tól eltérő cellákat.

A folyamatok és a tudáselemek az adatbázisból jönnek, a szabályzatok, az irányelvek és a dokumentumaik a kategorizálás eredményéből (`kimenet/objektumok.json`). A Securityhez még nincs tudáselem, ezért ott csak a nagy körök látszanak. A fájlokra mutató link relatív, ezért csak ott működik, ahol a forrásmappa a kimenethez képest ugyanott van. A gráf pillanatkép: a jobb felső sarokban látszik, mikor készült. Minden futás újra elkészíti, kinyerés nélkül is; ha nincs adatbázis, a Folyamatok fül üres. Ha két futás között törlöd az adatbázist, a `py kimenet.py` frissíti a gráfot, a `tudasbazis.html`-t és a táblákat. A `kategoriak.html` nem az adatbázisból, hanem a forrásfájlokból készül, minden kategorizálásnál.

**Miből épül a gráf:** a dokumentumok neve és színe a `kategoriak.json` kategóriáiból, a tudáselemek a bekapcsolt típusokból (`tudaselemek.json`, `kinyerok/`) jön. Új kategória vagy új típus a következő futás után magától megjelenik. Egy folyamatnál a mappájának minden fájlja látszik, akkor is, ha a kinyerés nem nyitotta meg: „nincs benne adat” = a kinyerők megnézték, de nem találtak semmit; „nem keresünk benne” = a kategóriájához nincs bekapcsolt kinyerő. Amire egyik kategória sem igaz, az „Besorolatlan”.

**Automatikus, típusfüggetlen:** a gráf a tudáselemek szerkezetéből rajzol, egy új tudáselem-típus beállítás nélkül megjelenik rajta. Ha a tudáselem értéke elemek listája, minden elem egy entitás; az entitást a `szerepkor` mező azonosítja (ha nincs, a `nev`), **nem a személy**: a név csak kiegészítő adat (`ELEM_AZONOSITO`, `EL_MINOSITO` a graf.py elején).

### Kontakt- és hivatkozáskártya: egy entitás folyamatokon át

A kontakt és a hivatkozás folyamatonként külön tudáselem (a folyamat a horgony). A **kártya** ezeket fésüli össze folyamatokon át (a kinyerő 6. része, `kartyak()`; tábla: `entitas_kartya`; a gráf ezt rajzolja).

**Kontaktkártya:**

| | Szabály |
|---|---|
| **Azonosság** | **ugyanaz az e-mail-cím = ugyanaz a kontakt** (kis- és nagybetű nem számít). Más nem von össze: a **telefonszám önmagában nem** (egy központi szám több kontaktnál is lehet), és az **e-mail nélküli** kontakt (pl. „Kontakt: team leader”) a saját folyamatánál marad. |
| **Fő sor** | az egységes megnevezés: személynél a **név** (a legtöbb folyamatban szereplő alak), különben az egységes **pozíció** |
| **Pozíció** | az előfordulások szerepkör-megnevezéseiből: a biztosan egyező megnevezések egy csoport (lent); az a csoport, amelyik **a legtöbb folyamatban** szerepel (egyenlőnél a megbízhatóbb), annak **legteljesebb alakja** („gov. leader” helyett „Governance leader”). A változatok a kártyán: „így is írják”. |
| **Folyamatonként** | az **ott betöltött szerepkör**, ahogy az adott folyamat dokumentumai írják (pl. Change Management: szabályzat elfogadó · Audit követés: folyamatgazda) |
| **Hibalista** | `kontakt_nev_elter` (kicsi): ugyanazon az e-mailen más név · `kontakt_megnevezes_javaslat` (info): két megnevezés valószínűleg ugyanaz · `kontakt_lehet_ugyanaz` (info): egy e-mail nélküli kontakt lehet egy kártyáé (egyező név, megnevezés vagy telefonszám). Ezeket nem vonjuk össze automatikusan. |

**Hivatkozáskártya:**

| | Szabály |
|---|---|
| **Azonosság** | **pontosan ugyanaz az URL** (`url_kulcs`) = ugyanaz a hivatkozás, **mindig** összevonjuk. A lekérdezés (`?…`) is számít, mert SharePointon gyakran az azonosítja a dokumentumot (`AllItems.aspx?id=…`). Csak a formai különbség nem: http / https, `www.`, kis- és nagybetű, záró `/`, `#horgony`, `%20` = szóköz, a lekérdezés tagjainak sorrendje, `utm_*`, és SharePointon a megosztási kiegészítők (`web=1`, `e=…`, `csf=1`). **Ha a SharePoint-link egy fájlra mutat, csak az számít, melyikre:** a sima, a megosztási (`/:w:/r/…`, `?d=…`) és a mappanézetes (`AllItems.aspx?id=…`) link ugyanarra a fájlra egy kártya. (A `Doc.aspx?sourcedoc=…` és a `/:w:/s/…` linkből nem derül ki a fájl útvonala, az csak a sajátjával egyezik.) |
| **Név** | **mindig a linkből képezve**, akkor is, ha a forrásban van felirat: a link melletti szöveg sokszor nem név (pl. „0-24 elérhető”), a link viszont egyértelmű. A hely (SharePoint / domain / szerver) › az útvonal utolsó két beszédes része, pl. „SharePoint › penzugy › szamlarogzites.docx”, „portal.pelda.hu › szallitok”, „szerver › mappa › Utmutato.pdf” (a `sites`, `Shared Documents`, `Forms`, `AllItems.aspx` kimarad; SharePointon az `?id=` útvonala számít). |
| **Folyamatonként** | **mindenhol a linkből képzett név** látszik (a kártya címe, a folyamat hivatkozáslistája, a gráf, a kimenet: a tudáselem `kartya_nev` mezője és szövege). A **lebontásban** folyamatonként és dokumentumonként az, **minek nevezte a forrás** (a link szövege, a tooltip vagy a mellette álló szöveg; a semmitmondók, pl. „itt”, nélkül; „felirat nélkül”, ha csak a link volt). |
| **Hibalista** | **nincs**: ami egyezik, az biztosan ugyanoda mutat, mindig összevonjuk; ami nem egyezik (akár csak a lekérdezésben), az másik hivatkozás. A felirat csak megjelenítés. |

**Jogszabály, kollektív szerződés** ([kinyerok/_egyezes.py](kinyerok/_egyezes.py) `kulso_dokumentumok()`): egy kártya, bárhány szabályzat hivatkozik rá. Azonosság: törvénynél az év és a szám („2013. évi L. törvény” = „2013. évi L. tv.”), rendeletnél, határozatnál a szám, az év és a kibocsátó („41/2015. (VII. 15.) BM rendelet” = „41/2015 BM rendelet”), uniósnál a szám; a kollektív szerződésnek nincs száma, ott a neve elég. Ha csak a címe vagy a rövidítése áll ott („GDPR”, „Ibtv.”), nem vonjuk össze.

**Szabályzatkártya** ([kinyerok/_szabalyzatkartya.py](kinyerok/_szabalyzatkartya.py)): egy hivatkozott SZ, UT vagy IE egy kártya, bárhány szabályzat hivatkozik rá. **Azonosság: ugyanaz a kód** („UT-034” = „UT_34”); más nem számít. Ha van ilyen kódú mappa, a kártya ahhoz az objektumhoz van kötve; ha nincs, az nem hiba.

**Mikor ugyanaz két megnevezés?** ([kinyerok/_egyezes.py](kinyerok/_egyezes.py), közös modul; később a szereplők is használhatják)

| Sáv | Szabály | Példa |
|---|---|---|
| **biztos** (összevonja) | azonos: kis- és nagybetű, ékezet, írásjel nem számít | „Governance Leader” = „governance leader” |
| | kötőjel: kötőjel, egybe- és különírás | „change-manager” = „changemanager” = „change manager” |
| | szórend | „leader governance” = „governance leader” |
| | rövidítés: a **ponttal** rövidített szó (legalább 2 betű) a másik szó eleje, a többi szó egyezik | „gov. leader” = „governance leader”; „ig. helyettes” = „igazgató helyettes” |
| | szótár: az [egyezesek.json](egyezesek.json) rövidítései és szinonimái | „mgr” = „manager”; „folyamatgazda” = „process owner” |
| **javaslat** (csak hibalista) | betűszó: csupa nagybetű, 2–5 betű = a szavak kezdőbetűi | „GL” ~ „governance leader” |
| | hasonló írásmód (elírás), 85% felett | „governance leadr” ~ „governance leader” |

**A szótárat a hibalistából bővíted:** ha egy javaslat tényleg ugyanaz, vedd fel az `egyezesek.json`-ba (rövidítésként vagy szinonimacsoportként), és a következő futástól biztosan egynek számít. A fájl a tiéd, mint a `config.json`: frissítéskor ne írd felül a sajátodat.

## Táblák

| | Tábla | Szerep |
|---|---|---|
| Tudásbázis | `folyamat` | a folyamatlista a Process Landscape mappaszerkezetéből: a tudáselemek horgonya |
| | `szabalyzat` | az SZ, UT, IE mappák: a BIR gazda és a mellékletek horgonya |
| | `forrasfajl` | a forrás összes fájljának útvonala (ebből keressük a mellékletek fájlját) |
| | `tudaselem`, `tudaselem_jelolt` | ebből készül a kimenet |
| | `entitas_kartya` | folyamatokon átívelő kártya (pl. kontaktkártya), csak a tudáselemekből összefésülve: kulcs (`folyamatkontakt\|email:…`), egységes megnevezés, adatok (pozíció, változatok, e-mail, telefonok, folyamatonként a szerepkör) |
| | `tudaselem_hiba` | a tudáselemek hibalistája: eset, leírás, az érintett jelöltek (forrás, fájl, hely, dátum, érték), első észlelés. Csak tényeket rögzít, senkinek nem küld semmit: ebből dolgozik az LLM és a Power Automate. A pillanatnyi állapotot mutatja: ami megszűnt, lekerül; ami megmaradt, megtartja az azonosítóját és az `eszlelve` dátumát. |
| Technikai | `forrasdokumentum` | melyik fájlt milyen ujjlenyomattal dolgoztuk fel (inkrementális frissítés) |
| | `valtozas` | napló: melyik fájl miatt mi változott |
| | `meta` | séma- és konfigurációverzió |

A fejezetek szövegét, a jóváhagyót, a hatálybalépést és a többi adatot **nem tároljuk**, amíg nincs rájuk tudáselem-típus.

## Frissítés (inkrementális)

| Parancs | Power Automate esemény |
|---|---|
| `py extract.py --file <x.docx>` | Fájl létrehozva / módosítva |
| `py extract.py --remove <x.docx>` | Fájl törölve |
| `py extract.py <mappa>` | ütemezett biztonsági szinkron |
| `py extract.py <mappa> --full` | kézzel, ha minden fájlt újra kell olvasni |

A frissítés szabályai:
- Ha egy fájl nem változott, a program meg sem nyitja.
- Ha a fájl változott, de a tudáselemekhez szükséges adat nem (például csak egy bekezdés szövege más), a tudásbázis nem változik.
- Sérült fájl esetén a korábbi adat megmarad.
- Egy futás egyetlen tranzakció.
- Ha a `tudaselemek.json`, egy kinyerő vagy a kinyerési beállítások változnak, a következő szinkron minden fájlt újraolvas.
- Minden frissítés után újra elkészül a teljes `kimenet/` mappa (`--kimenet <mappa>`: máshová, `--kimenet ""`: ne készüljön). A `-wal` és `-shm` fájlok a `szabalyzat.db` mellett a WAL mód részei.

### Duplikátumok: ugyanaz a tartalom több fájlban

A forrásmappába mindenki mindent betesz, ezért ugyanaz a dokumentum gyakran több formátumban (Word + PDF-export) vagy több helyen (másolat) is ott van. Ilyenkor csak egyet dolgozunk fel, azt, amelyiket a legkönnyebb olvasni ([eszkoztar/duplikatum.py](eszkoztar/duplikatum.py)):

1. Beolvasáskor minden dokumentum szövegéből tartalmi ujjlenyomat készül (MinHash a szópárokból). A sortörés, az oldaltörés, az ismétlődő élőfej és a formátum nem számít.
2. A tudásbázis építésekor a legalább 90%-ban azonos szövegű dokumentumok egy csoportba kerülnek, mindegy, hol vannak és mi a nevük. Csoportonként az marad meg, amelyik:
   - **a legkönnyebben olvasható**: Excel > Word > HTML > PowerPoint, Visio > PDF > szkennelt PDF és kép;
   - azonos formátumnál **a frissebb**;
   - utána **a folyamat mappájában lévő**;
   - végül a rövidebb útvonalú.
3. A többi **duplikátum**: az adatbázisban megmarad (`forrasdokumentum.duplikatum` = a megtartott fájl), de a jelöltjei nem számítanak. Nem lesz belőlük tudáselem, eltérés és hiba sem. A futás végén a program kiírja a duplikátumokat, a gráf dokumentumpanelje is jelzi.

**Külön változat, nem duplikátum:** ha mindkét dokumentum magában hordozza a dátumát (a fejlécben, nem a fájl metaadatában) vagy a verziószámát, és ezek eltérnek. Egy régi változat szövege lehet 90% felett azonos (például csak egy név más), de az eltérését jelezni kell. A Word és a PDF-exportja viszont ugyanazt a fejlécdátumot hordozza. A rövid szöveg (30 szó alatt, például egy üres sablon) nem duplikátum.

## Vezérlés (`vezerlo.json`)

A `py extract.py` teljes futásának kapcsolói, `"Y"` vagy `"N"`:

| Kapcsoló | Mit tesz | Alap |
|---|---|---|
| `kategorizalas` | 2. lépés: `kategoriak.html` és `.csv`. `N` esetén csak a nagy fájlokba néz bele, hogy a kinyerők ne dolgozzák fel őket végig; a többi fájl típusát a korábbi kategorizálásból veszi, ha van | Y |
| `kinyeres` | 3. lépés. `N`: az adatbázis és a tudásbázis kimenete változatlan | Y |
| `adatbazis_torlese` | a 3. lépés előtt törli a `szabalyzat.db`-t, és üresről indul. Futás után vissza kell állítani `N`-re | N |
| `minden_ujra` | minden fájl újraolvasása (mint a `--full`), a kategorizálásnál is | N |
| `kimenet` | `tudasbazis.html`, `tudasgraf.html`, `dataverse/` | Y |
| `kihagyott_mappak` | ezekből a mappákból semmit nem olvasunk: `"Régi*"` ilyen nevű mappa bárhol; `"/*Archív*"` csak a főszinten, a landscape-ek mellett; `"02_BIR/SZ/Régi"` pontosan ez a mappa. A `*` bármi; a név eleji sorszám, az ékezet, a kis- és nagybetű nem számít. Az 1. lépés kiírja, mi maradt ki | `"/*Archív*"` |
| `kinyerok` | kinyerőnként; a kikapcsolt kinyerő tudáselemei kikerülnek az adatbázisból | mind Y |

Elírt kapcsolónál vagy értéknél a program nem indul el, és megmondja, mi a baj. A `--file` / `--remove` módra csak a `kinyerok` rész hat. Más vezérlőfájl: `--vezerlo <fájl>`.

## Beállítás (`config.json`)

- A dokumentumtípusok szabályai nem itt vannak, hanem a [kategoriak.json](kategoriak.json)-ban (lásd: Dokumentumkategóriák).
- `folyamatlista`: honnan jön a folyamatlista. `gyoker`: a Process Landscape mappa neve (minta: `"*Process Landscape"` = „01_EDTHU Process Landscape” is); `csatolmany_mappa`: erről az almappáról ismerjük fel a folyamat mappáját (`"*_Csatolmány*"`).
  ```json
  "folyamatlista": { "gyoker": "*Process Landscape", "csatolmany_mappa": "*_Csatolmány*" }
  ```
- `forras_mappa`: a feldolgozandó dokumentumok mappája. A program az **almappákat is** bejárja (a `.` kezdetű rejtett mappák és a `~$` Office-zárolási fájlok kivételével). A dokumentumot a mappán belüli útvonala azonosítja (pl. `Szabályzatok/Pénzügy/SZ-PU-001.pdf`), így azonos nevű fájl két mappában két dokumentum, az áthelyezett fájl pedig a régi helyén törlődik, az újon új dokumentumként kerül be. **Hosszú útvonalak:** a 260 karakternél hosszabb útvonalú fájlokat is olvassa, akkor is, ha a Windows `LongPathsEnabled` beállítása ki van kapcsolva: belül a kiterjesztett (`\\?\` előtagú) útvonallal nyit meg mindent (`common.hosszu_ut`), az azonosító és a kijelzés előtag nélküli marad. Így egy szinkronizált SharePoint-tár közvetlenül megadható `forras_mappa`-ként (a OneDrive 400 karakterig szinkronizál; a mappán állítsd be: „Mindig maradjon ezen az eszközön”); a fájlokat ne kelljen az Intézőben átmásolni, mert az a hosszú útvonalaknál elakad. **ZIP mint forrás:** ha a szinkron nem engedélyezett, a mappát a SharePoint webes felületéről **Letöltés**sel ZIP-ként le lehet tölteni, és a `forras_mappa` (vagy a parancssori forrás) lehet maga a `.zip` fájl, pl. `"forras_mappa": "C:/Users/.../Letoltesek/Process Landscape.zip"`. A ZIP-et **ne bontsd ki** (a Windows ZIP-kezelője a hosszú útvonalaknál hibával leáll): a program bontja ki a hosszú útvonallal a ZIP melletti `<név>.kibontva` munkamappába (`eszkoztar/forraszip.py`), és onnan dolgozik. A dokumentum azonosítója a ZIP-en belüli útvonal, vagyis a SharePoint mappaszerkezete; a folyamatlista is abból készül. Frissítéskor töltsd le újra a ZIP-et ugyanarra a helyre, ugyanazzal a névvel: a program a változott ZIP-et újra kibontja (a ZIP-ből eltűnt fájl a tudásbázisból is törlődik), a feldolgozás pedig a szokásos módon csak a megváltozott fájlokat olvassa újra.
- `idokorlat_mp`: egy fájl feldolgozására szánt idő másodpercben (alapból 120). Ha letelik, a fájl kimarad, a futás végén a **HIBALISTA** és a riport jelzi, és amíg a fájl nem változik, a program nem próbálja újra (`--full`: mindent újra). `0`: nincs időkorlát.
- `metadata_labels`: a fejléc „Címke: érték” sorainak címkéi (azonosító, hatálybalépés, gazda, illetve a folyamatleírásnál folyamat, folyamatgazda, utolsó módosítás).
- `matrix_columns`: a felelősségi mátrix fejléceinek változatai (a `doc.tablazat_sorok()` eszközhöz; a kinyerők most nem használják).
- `heading_styles`: a Word címsorstílusai (magyar Wordben `Cmsor1` stb.). Ebből tudja a program, hol ér véget a fejléc.

## Dokumentumkategóriák (`kategorizalas.py`)

Az `extract.py` teljes futása három lépés:

1. **Mappaszerkezet:** létrejön a három landscape (folyamat, szabályzat, security) és az objektumaik.
2. **Kategorizálás:** minden fájlba belenéz egy kicsit, és megmondja a típusát. A `kategoriak.html` már itt elkészül.
3. **Kinyerők.** Csak azokat a fájlokat nyitja meg, amelyeknek a típusában legalább egy bekapcsolt kinyerő keres. Egy fájlt egyszer olvas be, és amíg a memóriában van, minden hozzá tartozó kinyerő lefut rajta. A többi (pl. SZ, ISS, jegyzőkönyv) csak a kategóriák között látszik, az adatbázisba nem kerül.

Az első két lépés önállóan is futtatható (`kategorizalas.py`): a forrás **minden** fájlját kategóriába sorolja, és kiírja, miért. Nem nyer ki tudáselemet, az adatbázishoz és a forrásfájlokhoz nem nyúl. A 3. lépés ugyanezt a típust használja. Két független kérdés:

- **Milyen típusú a dokumentum?** A kategóriája. Ettől függ, melyik kinyerő keres benne (`tudaselemek.json` `forrasok`, a kinyerők `FORRASOK` listája). Amelyik típus nem forrás (jegyzőkönyv, űrlap, szabályzat melléklet, utasítás melléklet, CIS, SZ, UT, IE, ISS, CSD), abból egyelőre nem nyerünk ki semmit.
- **Kihez tartozik?** A mappája mondja meg. A tudáselemek egyelőre csak folyamathoz köthetők.

**Besorolatlan fájl, átmeneti szabály:** ha egy kategória a neve szerint „majdnem” igaz rá, a kinyerők annak tekintik; különben a helye szerint (`kategoriak.json` `besorolatlan_tipusa`): a `Process Landscape` alatt az Excel, Visio és HTML folyamatábra, a többi folyamatleírás. Máshol nem keresünk benne. Az oldalon és a CSV-ben látszik, mi lett a típusa. Ellenőrzés: `py extract.py --tipusok`.

```
py kategorizalas.py                   # a config.json forras_mappa (mappa vagy .zip)
py kategorizalas.py <mappa vagy zip>
py kategorizalas.py --ujra            # minden fájl újraolvasása
```

- **Kimenet:** `kimenet/kategoriak.html` (térkép a halmazokkal, hibridekkel, kilógókkal, [eszkoztar/terkep.py](eszkoztar/terkep.py); alatta a listák, szűrővel) és `kimenet/kategoriak.csv` (Excelhez, fájlonként egy sor).
- **Feltételek:** [kategoriak.json](kategoriak.json), igaz/hamis szabályok: `kell` (mind igaz), `jelek` (legalább egy igaz), `kizarja` (egyik sem igaz), `kizarja_kategoria` (ha az már igaz, ez nem). A lehetséges feltételek: [eszkoztar/kategoria.py](eszkoztar/kategoria.py). Ha több kategória is igaz, a fájl mindegyiket megkapja, egyik sem erősebb a másiknál. Átírása után a futás gyors, mert a beolvasott jellemzők gyorsítótárban vannak (`kimenet/kategoriak_gyorsitotar.json`).
- **Objektumok** ([eszkoztar/objektumlista.py](eszkoztar/objektumlista.py), `config.json` `objektumlista`): a mappaszerkezetből a folyamatok mellett a velük egyenrangú szabályzatok (`*BIR` alatt az `SZ-…`, `UT-…`, `IE-…` mappák; SZ > UT > IE) és security irányelvek (`*CSLC*` alatt az `ISS`, illetve `CSD` mappa számozott mappái). Minden fájl a legközelebbi befoglaló objektumé. Az oldalon **mátrixban** böngészhetők ([eszkoztar/matrix.py](eszkoztar/matrix.py)): a terület (Folyamat / Szabályzat / Security landscape) választható, sorokban az objektumok, oszlopokban a dokumentumkategóriák, a számra kattintva a fájlok. Az objektumok egyelőre csak itt látszanak, az adatbázisba nem kerülnek. A szabályzatok egymás közti kapcsolata a szövegükben van, azt még nem nyerjük ki.
- **Szabályzat vagy melléklet:** egy SZ, UT vagy IE mappában (a BIR alatt) minden fájl a szabályzat, ami nem melléklet: `SZ123- Iratkezelés.docx` szabályzat, `SZ123- Iratkezelés 1. melléklet.docx` melléklet. Melléklet az, aminek a nevében ott van (melléklet, mell., függelék, csatolmány), vagy ilyen nevű mappában van. A fajtát a legközelebbi mappa adja; ha a névben más kód áll (UT-034 az SZ mappájában), az számít.
- **Hibrid:** több kategória is igaz a fájlra. Mindegyiknél szerepel a listában, a mátrixban és a darabszámokban, és mindegyik típusának kinyerői futnak rajta (egy tudáselemből dokumentumonként egy jelölt: az első eredményes forrásé). Kivétel, ahol az egyik a másik része: a BIC export és a CIS csak az; a szabályzat vagy utasítás melléklete nem maga a szabályzat; az UT melléklete utasítás melléklet, nem szabályzat melléklet; az 5 MB feletti user guide a nagy segédletek között van; az UT, IE, ISS, CSD nem SZ. **Majdnem:** a neve szerint az, de egy feltétel hiányzik. **Csak a név alapján:** a tartalma nem olvasható (pl. régi `.doc`).
- **Klaszterezés** ([eszkoztar/klaszter.py](eszkoztar/klaszter.py)): a besorolatlan fájlokat a fajtájuk szerint csoportosítja (név, fejezetcímek, címkék, szerkezet; a folyamat neve nélkül). Ami semmire sem hasonlít: **kilógó**. A csoportok finomsága: `klaszter.hasonlosag` (nagyobb érték: kisebb, egyformább csoportok).
- **Nagy fájl (5 MB felett) a kinyerésnél:** a 2. lépésben ugyanúgy kategóriát kap, mint a többi. Amelyik kategóriánál a [kategoriak.json](kategoriak.json) szerint `nagyban_eleje` (jegyzőkönyv, űrlap, admin útmutató, nagy segédlet, user guide), és a besorolatlan nagy fájlnál a 3. lépés **csak az elejét** nézi (PDF: az első 5 oldal; Word, PowerPoint: a szövege), és csak **kontaktot és hivatkozást** keres benne. Amit már a 2. lépés sem tudott elolvasni, kimarad (`KIHAGYVA (nagy)`). A nagy szabályzat, folyamatleírás, BIC export stb. teljesen feldolgozódik. Egyszeri teljes feldolgozás: `py extract.py --file <fájl>` (a következő teljes futás újra csak az elejét nézi); tartósan: a kategória `nagyban_eleje` jelzőjét kell törölni.
- **Nagy fájl a kategorizálásnál:** PDF-nél csak az első 10 oldalt olvassa, 5 MB felett az első 5-öt; szkennelt PDF-ből egyetlen oldalt olvas OCR-rel (`olvasas`).

## Kimenet

A [kimenet.py](kimenet.py) minden frissítés végén elkészíti a `kimenet/` mappát. Csak olvas a DB-ből, és típusfüggetlen: a neveket és a hibaesetek leírását a kinyerőkből veszi, így egy új tudáselem-típus magától megjelenik benne.

| Fájl | Kinek | Mi van benne |
|---|---|---|
| `tudasbazis.html` | **embernek** | áttekintés (típusonként: van / elsődleges forrásból / más forrásból / nincs, hibák esetenként), tartalomjegyzék, majd folyamatonként a tudáselemek (a hiányzók is, „Nincs tudáselem”): érték, forrás (fájl, hely, dátum), állapot és a hibáik. Böngészőben megnyitható, nyomtatható. |
| `tudasgraf.html` | embernek | a tudásgráf (lásd fent) |
| `objektumok.json` | a gráfnak | a szabályzatok és security irányelvek a dokumentumaikkal |
| `dataverse/tudaselem.csv` + `.json` | **Copilotnak** | Dataverse tábla, tudáselemenként egy sor |
| `dataverse/tudaselem_hiba.csv` + `.json` | Power Automate | a hibalista, hibánként egy sor |

A CSV és a JSON ugyanaz a tábla: a CSV a Dataverse-importhoz és a dataflow-hoz, a JSON a Power Automate-hez kényelmesebb.

**`tudaselem` tábla oszlopai:**

| Oszlop | Dataverse típus | Mi ez |
|---|---|---|
| `kulcs` | szöveg, **alternatív kulcs** | `típus\|folyamat sorszáma`, ez alapján frissül a sor (upsert) |
| `tipus`, `tipus_megnevezes` | szöveg | pl. `folyamatfelelos`, „Folyamatfelelős” |
| `targy_megnevezes` | szöveg | pl. „Change Management” folyamat (6.2.2.3) |
| `targy` | szöveg | a tárgy mezői JSON-ként |
| `ertek` | többsoros szöveg | a kinyert érték |
| `allapot` | választék / szöveg | `megbizhato` (elsődleges forrásból) · `potolt` (más forrásból) |
| `megbizhatosag` | tizedes | 0–1: a választott jelölt forrás- és kinyerési szorzója, az egyező források erősítik, az ellentmondók gyengítik |
| `szint` | választék / szöveg | `biztos` · `valoszinu` · `bizonytalan` (küszöbök: `tudaselemek.json`, `megbizhatosagi_szintek`) |
| `forras_fajl`, `forras_hely`, `forras_datum` | szöveg | honnan jön az érték |
| `hibak_szama`, `hibak` | egész, többsoros szöveg | a tudáselem hibái |
| `leiras` | **többsoros szöveg** | önmagában érthető szöveg: típus, tárgy, érték, forrás, állapot, ismert problémák. **Ezt keresi és ebből idéz a Copilot.** |

**`tudaselem_hiba` tábla oszlopai:** `kulcs` (alternatív kulcs, futásról futásra ugyanaz marad), `tudaselem_kulcs`, `tipus`, `tipus_megnevezes`, `eset`, `eset_leiras` (a definícióból), `targy_megnevezes`, `dokumentum`, `szoveg`, `eszlelve`.

## Copilot Studio bekötés

1. **A `kimenet/` mappa SharePointba kerül** (Power Automate másolja a frissítés után).
2. **Betöltés a Dataverse-be:** a legegyszerűbb egy Dataverse **dataflow** (Power Query), amely a SharePointból olvassa a két CSV-t, és ütemezve frissít.
   - Az alternatív kulcs a `kulcs` oszlop.
   - Kapcsold be a „Delete rows that no longer exist in the query output” opciót: ami a tudásbázisból kikerül (pl. megszűnt hiba vagy törölt dokumentum tudáseleme), a Dataverse-ből is kikerül.
   - Ugyanez Power Automate-tel is megoldható: a JSON-on soronként „Upsert a row” a `kulcs` alapján.
3. **A `tudaselem` tábla a Copilot tudásforrása** (Knowledge → Dataverse). A Copilot a `leiras` oszlopban keres. A tábla és az oszlopok leírását érdemes kitölteni, ebből tudja a Copilot, mire jó a tábla.
4. **Mikor válaszol a forrásból és mikor az LLM,** azt a Copilotban állítod be, triggerrel. A kód ebbe nem szól bele.
5. **Az emberi forrás** (`tudasbazis.html`, `tudasgraf.html`) a SharePointból közvetlenül megnyitható, illetve megosztható.

## Dokumentáltság és hibalista: mi a különbség

A tudáselemet csak ott keressük, ahol van miben: a kinyerő `FORRASOK` listája megmondja, milyen dokumentumtípusból olvas
(pl. a szereplők: BIC Word export, folyamatleírás). Folyamatonként és típusonként:

| Helyzet | Eredmény |
|---|---|
| a folyamat mappájában egyik forrásdokumentum sincs meg | nincs tudáselem, **nem hiba**: a dokumentáltsági mátrixban „nem kereshető”, a hiányzó dokumentum nevével |
| van forrásdokumentum, de nincs benne az adat | nincs tudáselem, a hibalistán `hianyzik`, a dokumentum nevével |
| a jobb forrás dokumentuma hiányzik, a gyengébbé megvan | tudáselem a gyengébb forrásból; a mátrixban „csak gyengébb forrásból” |

**Súlyosság a hibalistán** (`sulyossag`: nagy / kicsi / info; a lista eszerint rendezett, a Dataverse-táblában külön oszlop). Az eset és a súlyosság a sablon kinyerő egységes menetéből jön (lásd fent), a hibaszöveg a kinyerő `elteresek()` szerint pontosan megmondja, mi nem egyezik. Személyeknél (felelős, szereplők):

| Eltérés | Súlyosság | Eset |
|---|---|---|
| ugyanaz a szerepkör, más személy; vagy ugyanaz a személy, más szerepkör (pozíció) | kicsi | `kis_elteres` |
| egy szereplő a másik forrásban se a szerepkörével, se a nevével nincs meg | nagy | `elter` |
| ugyanaz a szereplő, más szerep (felelős / jóváhagyó …; a „résztvevő” nem számít) | kicsi | `kis_elteres` |
| az egyik forrásban nincs név, a szerepkör egyezik | nem eltérés | — |

Lépéseknél: átfogalmazott lépés (legalább 80%-ban egyező szöveg) vagy más sorrend → kicsi; csak az egyik forrásban lévő lépés → nagy. A sorszám és az ékezet nem számít.

A mátrix azt is megmutatja, hogy egy hiányzó dokumentum hány tudáselemet tesz nem kereshetővé. Hol látszik:

- `kimenet/dokumentaltsag.csv`: Excelben nyitható mátrix (sor: folyamat, oszlop: forrásdokumentum, „NINCS”, ha hiányzik)
- `kimenet/tudasbazis.html`: „Dokumentáltság” fejezet, és a tudáselem helyén: „nincs forrásdokumentum hozzá”
- `kimenet/dataverse/dokumentaltsag.csv / .json`: folyamatonként egy sor önmagában érthető leírással, így a Copilot
  meg tudja mondani, miért nincs adat egy folyamatról
- `py tudas.py` (konzol), adatbázis: `dokumentaltsag` tábla (minden futás újraszámolja)
