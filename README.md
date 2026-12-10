# Szabályzat-agent: tudáselem-alapú tudásbázis Copilot Studióhoz

Python 3.10+. A DOCX és a PPTX olvasása csak a standard könyvtárat használja. A PDF-hez és az OCR-hez (kép, szkennelt PDF) kell a `requirements.txt` és a Tesseract (lásd [Eszköztár](#eszköztár-elemi-eszközök-a-kinyerőkhöz-eszkoztar)).

## Alapelv

**Az adatbázisba csak definiált tudáselem kerül.** A bekapcsolt tudáselem-típusokat a [tudaselemek.json](tudaselemek.json) sorolja fel, és mindegyiket a saját kinyerője írja le teljesen ([kinyerok/](kinyerok/)). Amiről nincs tudáselem-típus, az nem kerül be.

**A kód nem válaszol kérdésekre, és nem dönt az LLM-ről.** A kinyert tudásbázist két formában adja ki (lásd [Kimenet](#kimenet)): embernek olvasható dokumentumként és Copilot-forrásként (Dataverse tábla). Hogy a Copilot mikor válaszol a forrásból és mikor kapcsol be az LLM, azt a Copilot Studióban, triggerrel állítjuk be.

A tudásbázist lépésenként, típusról típusra építjük. **Alfa: három típus van, mind egy folyamatról: folyamatfelelős, folyamatlépések, folyamatszereplők.** Mindhárom tárgya ugyanaz (szabályzat + folyamat), így egy folyamat tudáselemei összekapcsolhatók.

```
py extract.py                         # a forras/ mappa (config.json forras_mappa) -> tudáselemek (inkrementális) -> kimenet/
py extract.py <mappa>                 # ugyanez egy megadott mappával
py tudas.py                           # tudáselemek lefedettsége + hibalista (konzolon)
py kimenet.py                         # a kimenet kézi újragenerálása (az extract.py magától megcsinálja)
py graf.py                            # csak a tudásgráf: kimenet/tudasgraf.html
py extract.py --tipusok               # a forrásmappa fájljai és a felismert dokumentumtípusuk
py extract.py --szerkezet <fájl>      # mit lát a program egy dokumentumban (kinyerő írásához)
```

**Mappák.**

| Mappa | Mi van benne | Élesbe kerül? |
|---|---|---|
| a program mappája | `extract.py`, `tudas.py`, `common.py`, `graf.py`, `kimenet.py`, `eszkoztar/`, `kinyerok/`, `config.json`, `tudaselemek.json`, `tessdata/` | igen |
| `forras/` | a feldolgozandó dokumentumok; helye a `config.json` `forras_mappa` értéke (relatív vagy abszolút útvonal, pl. egy szinkronizált SharePoint-mappa) | üresen |
| `szabalyzat.db`, `kimenet/` | a futás eredménye | nem (helyben készül) |
| `fejlesztes/` | minta-dokumentumok előállítói, tesztek, csomagoló | nem |

**Fejlesztés** (a `fejlesztes/` mappa, élesbe nem kerül):

```
py fejlesztes/mintak/make_samples.py  # kitalált minta-szabályzatok és folyamatleírások a forras/ mappába (--cel MAPPA: máshova)
py fejlesztes/tesztek/futtat.py       # az összes teszt (ideiglenes DB-vel; a forras/ mappához és a valódi DB-hez nem nyúl)
py fejlesztes/csomagol.py             # éles csomag: tesztek, majd fejlesztes/csomag/szabalyzat-agent_<dátum>.zip
```

A csomag csak a program futásához kellő fájlokat tartalmazza, és egy üres `forras/` mappát. Élesben: kicsomagolás, `py -m pip install -r requirements.txt` (csak PDF-hez és OCR-hez kell), a Tesseract telepítése (csak OCR-hez), a `config.json` `forras_mappa` és `formatumok` beállítása, majd `py extract.py`.

## Mi a tudáselem?

**Tudáselem = típus + tárgy.** A típus megmondja, milyen tudásról van szó, a tárgy azt, hogy mire vonatkozik. A kettőből áll össze az egyedi kulcs. Hogy a tárgy milyen mezőkből áll, a típus definíciójának `targy` része mondja meg:

| `targy` mező | Jelentése | A folyamatfelelősnél |
|---|---|---|
| `mezok` | a tárgy mezői; a kinyerő ezeket adja meg a `Jelolt.targy`-ban | `szabalyzat`, `szabalyzat_cim`, `folyamat` |
| `kulcs` | ezekből áll a tudáselem kulcsa; a tárgyat létrehozó forrásnak mindet meg kell adnia | `szabalyzat`, `folyamat` |
| `egyeztetes` (mezőnként) | `pontos`: változatlanul kerül a kulcsba · `normalizalt`: kisbetű, ékezet és írásjel nélkül | a szabályzat pontos, a folyamat normalizált |
| `parositas` | a többi forrás jelöltjei ezen mezők egyezése alapján kapcsolódnak a tudáselemhez | `folyamat` (a folyamatleírás nem tudja, melyik szabályzathoz tartozik) |
| `megnevezes` | emberi olvasásra | „{folyamat}” folyamat ({szabalyzat_cim}, {szabalyzat}) |

Egy szabályzatszintű tudáselemnél (például a szabályzat jóváhagyója) a tárgy csak a `szabalyzat` lenne, a kulcs pedig `<típus>|SZ-PU-001`.

```
folyamatfelelos | SZ-PU-001 | szamlabefogadas
     típus        szabályzat   folyamat neve (kisbetű, ékezet nélkül)
```

| Fogalom | Tábla | Mit jelent |
|---|---|---|
| **Jelölt** | `tudaselem_jelolt` | Egy forrásdokumentum egy állítása egy kulcsról, például „a folyamatleírás szerint Fekete Lili”. Ez a bizonyíték. |
| **Tudáselem** | `tudaselem` | Kulcsonként egy sor: a jelöltekből a típus kinyerőjében ([kinyerok/](kinyerok/)) leírt szabályok szerint választott érték, a forrással, dátummal, megbízhatósággal és állapottal. |

A folyamatfelelős típus szabályai:

| | |
|---|---|
| Forma | egy vagy több `{szerepkor, nev}`, mellette az eredeti szöveg |
| 1. forrás | szabályzat, felelősségi mátrix, **100%**. Ez hozza létre a tárgyat: a mátrix minden sora egy tudáselem, akkor is, ha a cella üres. |
| 2. forrás | folyamatleírás, **70%** + az utolsó módosítás dátuma. Csak már létező tárgyhoz kapcsolódhat, a folyamat neve alapján. |
| Állapot | `megbizhato` (1. forrás) · `potolt` (2. forrás) · `hianyzik` (NaN) |
| Hibák | a jelöltek és a tudáselem összehasonlításakor listázott esetek: `hianyzik` (NaN) · `potolt` (nem a szabályzatból jön) · `elter` (van eltérő jelölt) · `nem_parositott` (a jelölt egyik tudáselemhez sem kapcsolható). A definíció `hibak` része sorolja fel őket; egy eset törlésével kikapcsolható. |

A folyamatlépések típus szabályai:

| | |
|---|---|
| Mi ez | egy folyamat lépéseinek leírása **egyben**, egy tudáselemként, nem lépésenként. A kifejtett választ a Copilot LLM-je írja meg belőle. |
| Tárgy | ugyanaz, mint a folyamatfelelősnél (szabályzat + folyamat), így a két tudáselem ugyanarra a folyamatra összekapcsolható |
| Forma | `{lepesek: [...]}` a „Lépések” fejezet bekezdései és táblázatsorai, sorrendben |
| Források | szabályzat mátrixa: **csak tárgy** (a folyamat létezik, lépést nem ad) · folyamatleírás „Lépések” fejezete: **100%** ennél a típusnál |
| Hibák | `hianyzik`: a szabályzatban szereplő folyamatnak nincs leírt lépése · `elter`: több folyamatleírás eltérő lépéseket ír |

A folyamatszereplők típus szabályai:

| | |
|---|---|
| Mi ez | a folyamat összes szereplője: **szerepkörök** (a személy neve csak kiegészítő információ), mindegyik a szerepével |
| Forma | `[{szerep, szerepkor, nev}]`; szerep: `felelős` · `jóváhagyó` · `közreműködő` · `tájékoztatandó` · `résztvevő` |
| 1. forrás | **BIC Word export**, „Description of used resources” tábla, **100%**: minden sor egy szerepkör, `résztvevő` szereppel. A folyamat neve a dokumentum címe a Process Landscape sorszáma nélkül. |
| 2. forrás | szabályzat, felelősségi mátrix (Felelős / Jóváhagyó / Közreműködő oszlop), **100%**, ez hozza létre a tárgyat |
| 3. forrás | a folyamatleírás „Szereplők” fejezete (táblázat: Szereplő / Szerep), **70%** |
| Összehasonlítás | a szerepkörök halmaza számít (a név nem); a szerep csak akkor, ha mindkét forrás konkrét szerepet ad (a `résztvevő` nem eltérés) |
| Hibák | `hianyzik` · `potolt` (nincs BIC export) · `elter` (más szerepkör, vagy ugyanannak más a konkrét szerepe) |

**Teljes példa a mintában:** a *Szerződéskötés* folyamat (`FL-PU-03`). Felelős, lépések és szereplők is definiálva vannak, a folyamatleírás egyezik a szabályzattal, ezért mindhárom tudáselem megbízható és hibamentes. Ellenpélda: a *Számlabefogadás* (`FL-PU-02`). Itt a folyamatleírás más felelőst és más szereplőket ír, mint a szabályzat, és ez `elter` hibaként jelenik meg.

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

A forrás szorzója (megbízhatósága) típusonként más lehet: a kinyerő `FORRASOK` listájában forrásonként áll (`szorzo`, `targyat_letrehoz`, `csak_targy`).

## Kinyerés: közös keret + típusonkénti kinyerők

| Fájl | Szerep |
|---|---|
| [eszkoztar/](eszkoztar/) | A dokumentumok beolvasása (DOCX, PDF, PPTX, kép) és az elemi keresőeszközök, lásd lent. |
| [extract.py](extract.py) | A keret: `Jelolt`, a `Kinyero` alaposztály, a kinyerők betöltése és futtatása, adatbázis, frissítés, `--szerkezet`, `--proba`. |
| [kinyerok/folyamatfelelos.py](kinyerok/folyamatfelelos.py) | Folyamatfelelős (mátrix + fejléc). |
| [kinyerok/folyamatlepesek.py](kinyerok/folyamatlepesek.py) | Folyamatlépések (fejezet cím szerint). |
| [kinyerok/folyamatszereplok.py](kinyerok/folyamatszereplok.py) | Folyamatszereplők (BIC export erőforrás-tábla + mátrix + „Szereplők” fejezet). |
| [kinyerok/_targyak.py](kinyerok/_targyak.py) · [kinyerok/_szemelyek.py](kinyerok/_szemelyek.py) | Közös részek: a tárgyak leírása; szerepkör és személy egy cellából. |
| [kinyerok/_sablon.py](kinyerok/_sablon.py) | Kiindulópont új típushoz. |

**Egy kinyerő fájl a típus teljes leírása**, mindegyikben ugyanabban a sorrendben, felülről lefelé:

| | Rész | Mi van benne |
|---|---|---|
| 1. | `DEFINICIO` | megnevezés, tárgy (mire vonatkozik), forma |
| 2. | `FORRASOK` | a források **prioritási sorrendben**, mindegyik **szorzóval**; az érték az első forrásé, amelyik megadja. `targyat_letrehoz`: ennek a forrásnak minden sora egy tudáselem. `csak_targy`: értéket nem ad. |
| 3. | forrásmetódusok | forrásonként egy, a `FORRASOK` neveivel és sorrendjében: **hogyan** olvassuk ki. Mindegyik `Jelolt(targy={...}, ertek_szoveg, hely)` listát ad vissza. Itt van az `ertelmez(szoveg)` (szöveg → strukturált érték) és az `ellenoriz(...)` (figyelmeztetés a futási riportba) is. |
| 4. | `azonos(a, b)` + ellenőrző szabályok | a tudáselem értékét ezzel vetjük össze a többi jelölttel (ha nem azonos → `elter`); és a más tudáselemmel való összevetés metódusai |
| 5. | `HIBAK`, `ELLENORZESEK` | mi kerül a hibalistára, milyen szöveggel; egy eset törlésével kikapcsolható |

A forrásnevek a [tudaselemek.json](tudaselemek.json) `forrasok` részéből jönnek: ott áll, hogy egy forrás melyik dokumentumtípuson fut, és melyik dátuma számít. Ha a tárgy nem felel meg a definíciónak (elgépelt mező, hiányzó kulcsmező), a szinkron érthető hibával leáll, és semmi sem kerül a DB-be.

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

A kinyerési érték `Talalat` (`.ertek`, `.hely`, `.elem`), a `hely` közvetlenül a `Jelolt`-be tehető. A teljes leírás és egy kidolgozott példa a [kinyerok/_sablon.py](kinyerok/_sablon.py) elején van.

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
1. A `kinyerok/_sablon.py` lemásolása `<típuskód>.py` néven, és az 1–5. rész kitöltése.
2. A típuskód felvétele a `tudaselemek.json` `tipusok` listájába.
3. `--szerkezet` egy mintadokumentumon: hol van a keresett adat.
4. A forrásmetódusok megírása, és közben `--proba --tipus <típuskód>`, amíg a jelöltek jók nem lesznek.
5. Éles szinkron.

## Tudásgráf

`py graf.py` a tudásbázisból egyetlen önálló HTML fájlt készít ([kimenet/tudasgraf.html](kimenet/tudasgraf.html)). Csak olvas a DB-ből, külső könyvtárat nem használ. **Minden frissítés (`py extract.py ...`) után magától újra elkészül** a kimenet többi részével együtt.

**Automatikus, típusfüggetlen:** a graf.py nem ismeri a tudáselem-típusokat. A gráfot nem tároljuk, minden futáskor a tudásbázis szerkezetéből rajzolódik ki, így **egy új tudáselem-típus külön beállítás nélkül megjelenik rajta**. A nevek (típusok megnevezése, a tárgy kulcsmezői) a kinyerők `DEFINICIO` részéből jönnek.

| Gráfelem | Honnan |
|---|---|
| dokumentum-csomópont (dokumentumtípusonként külön szín) | `forrasdokumentum` |
| **tárgy-csomópont**: az azonos tárgyú tudáselemek ide futnak be | a tudáselem kulcsa (`típus \| tárgy`), a tárgyrész |
| **listaelem-csomópont**, ha az érték elemek listája (pl. személyek) | a tudáselem értéke; az azonos elemek (más tudáselemben, más tárgynál is) egy csomópontba vonódnak össze |
| **érték-csomópont** minden más értékhez (pl. lépésleírás) | a tudáselem értéke; a tartalma a részletekben látszik |
| dokumentum → tárgy él | `tudaselem_jelolt` (melyik dokumentum adott jelöltet melyik tárgyhoz) |
| piros keret + szám, hibalista | `tudaselem_hiba` (párosítatlan jelöltnél a dokumentumon) |

- Az él színe a tudáselem típusa, a felirata a típus megnevezése. Ha a listaelemnek van `szerep` mezője, az is az élre kerül (pl. „Folyamatszereplők: Jóváhagyó”). A szaggatott él pótolt adat.
- Listaelemnél a `nev` mező az azonosító, ha van; ha nincs, az elem összes mezője. Ez a két általános megállapodás (`ELEM_AZONOSITO`, `EL_MINOSITO` a graf.py elején) nem típushoz kötött.
- A gráf a tárgyat létrehozó forrás dokumentumai köré rendeződik (`targyat_letrehoz` a definícióban).
- **Használat:**
  - kattintásra jobb oldalt megjelennek a tudáselemek (érték, állapot, forrás, hely) és a hibalista;
  - szűrni lehet csomópontcsoportra (a szűrők is az adatból jönnek) és arra, hogy csak a hibás tárgyak látsszanak;
  - van keresés;
  - görgővel lehet nagyítani, egérrel mozgatni.

## Táblák

| | Tábla | Szerep |
|---|---|---|
| Tudásbázis | `tudaselem`, `tudaselem_jelolt` | ebből készül a kimenet |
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

## Beállítás (`config.json`)

- `dokumentum_tipusok`: melyik dokumentum milyen típusú, a **helye** (mappa) vagy a **neve** alapján. Az első illeszkedő minta nyer; ami egyikre sem illeszkedik, az szabályzat. Kis-nagybetű és ékezet nem számít.
  - mappa szerint (a mintában van `/`): `"Folyamatleírások/*"` = minden, ami a `forras/Folyamatleírások` mappában vagy annak almappáiban van; `"*/BIC/*"` = bármilyen mélységű `BIC` nevű mappában;
  - fájlnév szerint (nincs `/`): `"FL-*"`.

  ```json
  "dokumentum_tipusok": {
    "one_pager": ["Process Landscape/*one*pager*"],
    "bic_abra": ["Process Landscape/*.xlsx", "Process Landscape/*.vsdx", "Process Landscape/*.html"],
    "folyamatleiras": ["Process Landscape/*", "FL-*"]
  }
  ```
  A sorrend számít: a Process Landscape mappában előbb a one pager (a nevében „one pager”), aztán a BIC-ábra (a formátuma szerint), és ami ezután marad, az folyamatleírás. Ellenőrzés: `py extract.py --tipusok`. Új dokumentumtípusból (pl. `one_pager`) addig nem nyer ki semmit, amíg a `tudaselemek.json` `forrasok` részében nincs hozzá forrás.
- `tartalom_szerinti_tipusok`: típus a dokumentum **tartalma** alapján, bármilyen formátumban (a dokumentumcím: Word címe vagy első sora, PDF legnagyobb betűs sora, a nyitódia címe, HTML `<title>`). Felülírja a hely szerinti típust. Egy típushoz egy szabály vagy szabályok listája tartozik. Egy szabályon belül **minden** megadott feltételnek teljesülnie kell:

  | Feltétel | Mikor teljesül |
  |---|---|
  | `formatumok` | a fájl formátuma ezek egyike (ha nincs megadva: bármilyen) |
  | `cim` | a dokumentum címe tartalmazza valamelyik kifejezést (szó elejétől: `beállítás` ~ „beállítása”) |
  | `eleje` | a dokumentum első 25 eleme (borító, bevezető) tartalmazza valamelyiket |
  | `cimsorok` | **minden** felsorolt címsor megvan (pontos egyezés) |
  | `cimsorok_barmelyik` + `legalabb` | legalább ennyi címsor tartalmazza valamelyik kifejezést |
  | `nem` | kizáró: ha a cím tartalmazza valamelyiket, a szabály nem illeszkedik (pl. „szabályzat”) |

  **Fordulókban** dől el: előbb minden típus 1. szabálya, aztán minden típus 2. szabálya, … Ezért érdemes a listát a legerősebb jellel kezdeni (cím → eleje → címsorok): így egy beállítási útmutató, amelynek a bevezetője megemlíti a felhasználói kézikönyvet, a címe szerint dől el. A típus okát a `--tipusok` („miért: …”) és a `--szerkezet` („a típus oka: …”) mutatja; ebből hangolhatók a kifejezések.
  ```json
  "tartalom_szerinti_tipusok": {
    "bic_word": { "formatumok": ["docx"], "cimsorok": ["Process graphic", "Description of used resources"] },
    "felhasznaloi_kezikonyv": [
      { "cim": ["felhasználói kézikönyv", "user manual", "..."], "nem": ["szabályzat", "..."] },
      { "eleje": ["felhasználói kézikönyv", "user guide", "..."], "nem": ["..."] },
      { "cimsorok_barmelyik": ["bejelentkezés", "getting started", "..."], "legalabb": 2, "nem": ["..."] }
    ],
    "beallitasi_utmutato": [ "... ugyanígy ..." ]
  }
  ```
  A `--tipusok` azokat a fájlokat, amelyek formátumára van tartalmi szabály, megnyitja (szabály `formatumok` nélkül: mindet), ezért lassabb; szkennelt PDF-nél és képnél OCR-rel.
- `forras_mappa`: a feldolgozandó dokumentumok mappája. A program az **almappákat is** bejárja (a `.` kezdetű rejtett mappák és a `~$` Office-zárolási fájlok kivételével). A dokumentumot a mappán belüli útvonala azonosítja (pl. `Szabályzatok/Pénzügy/SZ-PU-001.pdf`), így azonos nevű fájl két mappában két dokumentum, az áthelyezett fájl pedig a régi helyén törlődik, az újon új dokumentumként kerül be.
- `metadata_labels`: a fejléc „Címke: érték” sorainak címkéi (azonosító, hatálybalépés, gazda, illetve a folyamatleírásnál folyamat, folyamatgazda, utolsó módosítás).
- `matrix_columns`: a felelősségi mátrix fejléceinek változatai.
- `heading_styles`: a Word címsorstílusai (magyar Wordben `Cmsor1` stb.). Ebből tudja a program, hol ér véget a fejléc.

## Kimenet

A [kimenet.py](kimenet.py) minden frissítés végén elkészíti a `kimenet/` mappát. Csak olvas a DB-ből, és típusfüggetlen: a neveket és a hibaesetek leírását a kinyerőkből veszi, így egy új tudáselem-típus magától megjelenik benne.

| Fájl | Kinek | Mi van benne |
|---|---|---|
| `tudasbazis.html` | **embernek** | áttekintés (típusonként megbízható / pótolt / hiányzik, hibák esetenként), tartalomjegyzék, majd tárgyanként a tudáselemek: érték, forrás (fájl, hely, dátum), állapot és a hibáik. Böngészőben megnyitható, nyomtatható. |
| `tudasgraf.html` | embernek | a tudásgráf (lásd fent) |
| `dataverse/tudaselem.csv` + `.json` | **Copilotnak** | Dataverse tábla, tudáselemenként egy sor |
| `dataverse/tudaselem_hiba.csv` + `.json` | Power Automate | a hibalista, hibánként egy sor |

A CSV és a JSON ugyanaz a tábla: a CSV a Dataverse-importhoz és a dataflow-hoz, a JSON a Power Automate-hez kényelmesebb.

**`tudaselem` tábla oszlopai:**

| Oszlop | Dataverse típus | Mi ez |
|---|---|---|
| `kulcs` | szöveg, **alternatív kulcs** | `típus\|tárgy`, ez alapján frissül a sor (upsert) |
| `tipus`, `tipus_megnevezes` | szöveg | pl. `folyamatfelelos`, „Folyamatfelelős” |
| `targy_megnevezes` | szöveg | pl. „Számlabefogadás” folyamat (Beszerzési szabályzat, SZ-PU-001) |
| `targy` | szöveg | a tárgy mezői JSON-ként |
| `ertek` | többsoros szöveg | a kinyert érték; üres, ha hiányzik |
| `allapot` | választék / szöveg | `megbizhato` · `potolt` · `hianyzik` |
| `megbizhatosag` | tizedes | 0–1; üres, ha hiányzik |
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
