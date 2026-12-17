"""Objektummátrix (kategorizalas.py, a kimenet/kategoriak.html része): területenként választható nézet.

  sorok      a terület objektumai (folyamatok; SZ, UT, IE; ISS, CSD), csoportosítva, a mappák sorrendjében; a végén a
             terület azon fájljai, amelyek egyik objektum mappájában sincsenek
  oszlopok   a dokumentumkategóriák (csak amelyikből a területen van), utolsóként a besorolatlan
  cellák     hány ilyen fájl tartozik az objektumhoz; kattintásra a fájlok
A területek: Folyamat landscape, majd a config.json objektumlista "terulet" nevei; ami egyikben sincs: „Egyéb mappák”.
"""
from eszkoztar.objektumlista import EGYEB, FOLYAMAT_TERULET, fajl_terulete, objektum_nev, teruletek


def matrix(e, cfg):
    """[{"nev", "oszlopok": [kategória], "sorok": [{"cs": csoport, "nev", "ebben": befoglaló objektum | None,
    "f": [[fájlnév, almappa, [oszlopok indexei: hibridnél több], indok]]}], "db": az objektumok száma}], az üres területek nélkül."""
    terulet_of = [fajl_terulete(j["fajl"], cfg) for j in e["jell"]]
    ismert = {o["mappa"]: o for o in e["objektumok"]}
    kat_sorrend = list(e["nev"]) + [None]
    out = []
    for terulet in [t for t, _ in teruletek(cfg)] + [EGYEB]:
        obj = [o for o in e["objektumok"] if o["terulet"] == terulet]
        idx = [i for i, t in enumerate(terulet_of) if t == terulet]
        if not obj and not idx:
            continue
        kodok = {i: [k for k, _ in e["bes"][i]["kategoriak"]] or [None] for i in idx}
        van = {k for ks in kodok.values() for k in ks}
        oszlopok = [k for k in kat_sorrend if k in van]
        fajlok = {o["mappa"]: [] for o in obj}
        kivul = []
        for i in idx:
            j, b, o = e["jell"][i], e["bes"][i], e["obj"][i]
            alap = o["mappa"] if o else ""
            mappa, _, nev = j["fajl"].rpartition("/")
            (fajlok[alap] if alap in fajlok else kivul).append(
                [nev, mappa[len(alap):].strip("/"), [oszlopok.index(k) for k in kodok[i]],
                 "; ".join(dict.fromkeys(m for _, m in b["kategoriak"]))])
        sorok = [{"cs": o["csoport"], "nev": objektum_nev(o), "f": fajlok[o["mappa"]],
                  "ebben": objektum_nev(ismert[o["szulo"]]) if o["szulo"] else None} for o in obj]
        if kivul:
            sorok.append({"cs": "", "nev": "Objektumon kívüli fájlok" if obj else "Fájlok", "f": kivul, "ebben": None})
        out.append({"nev": terulet, "oszlopok": [e["nev"].get(k, "Besorolatlan").split(" (")[0] for k in oszlopok],
                    "sorok": sorok, "db": len(obj)})
    return out


def grafadat(e, cfg):
    """A tudásgráf Szabályzatok és Security füle (graf.py): [{"nev": terület, "objektumok": [{"id": mappa, "tipus", "nev",
    "szulo": a befoglaló objektum mappája | None, "dok": [[fájl, [kategóriák]]]}], "kivul": [[fájl, [kategóriák]]]}].
    A folyamatok nincsenek benne: azokat a gráf az adatbázisból rajzolja."""
    out = []
    for terulet in [t for t, _ in teruletek(cfg) if t != FOLYAMAT_TERULET]:
        obj = {o["mappa"]: {"id": o["mappa"], "tipus": o["tipus"], "nev": objektum_nev(o), "szulo": o["szulo"], "dok": []}
               for o in e["objektumok"] if o["terulet"] == terulet}
        kivul = []
        for j, b, o in zip(e["jell"], e["bes"], e["obj"]):
            if fajl_terulete(j["fajl"], cfg) == terulet:
                (obj[o["mappa"]]["dok"] if o and o["mappa"] in obj else kivul).append(
                    [j["fajl"], [e["nev"][k].split(" (")[0] for k, _ in b["kategoriak"]]])
        out.append({"nev": terulet, "objektumok": list(obj.values()), "kivul": kivul})
    return out


STILUS = """#matrix .valto{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 10px}
#matrix button{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer}
#matrix .valto button{border:1px solid #b9c0cd;border-radius:6px;padding:7px 14px;background:#fff}
#matrix .valto button[aria-pressed=true]{background:#1d2433;border-color:#1d2433;color:#fff}
#matrix .gorget{overflow:auto;max-height:75vh;border:1px solid #d9dde5;border-radius:6px}
#matrix table{width:auto;min-width:100%;border-collapse:separate;border-spacing:0}
#matrix th,#matrix td{border-bottom:1px solid #e3e6ec;padding:5px 8px}
#matrix thead th{position:sticky;top:0;z-index:2;background:#fff;vertical-align:bottom;height:150px}
#matrix thead th span{writing-mode:vertical-rl;transform:rotate(180deg);white-space:nowrap;font-size:13px}
#matrix th.o{position:sticky;left:0;z-index:1;background:#fff;min-width:260px;max-width:380px;font-weight:400}
#matrix thead th.o{z-index:3;font-weight:600}#matrix th.o button{text-align:left}
#matrix tr.cs th{background:#f4f5f8;font-weight:600;font-size:13px;position:sticky;left:0}
#matrix td.c{text-align:center;min-width:34px;border-left:1px solid #f0f2f6;font-variant-numeric:tabular-nums}
#matrix td.c button{width:100%;min-height:26px;background:#dbe8fa;border-radius:4px}
#matrix td.c button.b{background:#fde3d3}#matrix td.c button:hover,#matrix th.o button:hover{text-decoration:underline}
#matrix button:focus-visible{outline:2px solid #257de0;outline-offset:1px}
#matrix tr.ures th.o{color:#5c667a}#matrix tr.fl td{background:#fafbfc;padding:8px 14px}#matrix tr.fl ul{margin:0;padding-left:18px}"""

HTML = ('<div id="matrix"><div class="valto" role="group" aria-label="Terület"></div><p class="m" id="mx-osszeg"></p>'
        '<div class="gorget"><table></table></div></div>')

SZKRIPT = r"""(function(){
var d=document.getElementById('matrix'),v=d.querySelector('.valto'),t=d.querySelector('table'),o=document.getElementById('mx-osszeg');
var sz=document.getElementById('sz'),most=0,nyitva={};
function el(n,s,c){var x=document.createElement(n);if(s!=null)x.textContent=s;if(c)x.className=c;return x}
function gomb(s,f,c){var b=el('button',s,c);b.type='button';b.onclick=f;return b}
function egyezik(s,q){return !q||(s.nev+' '+s.cs+' '+s.f.map(function(f){return f[0]+' '+f[1]}).join(' ')).toLowerCase().indexOf(q)>=0}
function rajz(){var M=MATRIX[most],q=sz.value.toLowerCase(),n=M.oszlopok.length;t.textContent='';
 var fej=t.createTHead().insertRow(),h=el('th','Objektum','o');h.scope='col';fej.appendChild(h);
 M.oszlopok.concat('Összesen').forEach(function(k){var h=el('th');h.scope='col';h.appendChild(el('span',k));fej.appendChild(h)});
 var b=t.createTBody(),cs=null,db=0,ures=0;
 M.sorok.forEach(function(s,i){if(!egyezik(s,q))return;db++;if(!s.f.length)ures++;
  if(s.cs!==cs){cs=s.cs;if(cs){var c=b.insertRow();c.className='cs';var ch=el('th',cs);ch.colSpan=n+2;c.appendChild(ch)}}
  var r=b.insertRow();r.className=s.f.length?'':'ures';var nev=el('th',null,'o');nev.scope='row';
  function nyit(k){return function(){var a=most+':'+i;nyitva[a]=nyitva[a]===k?undefined:k;rajz()}}
  nev.appendChild(s.f.length?gomb(s.nev,nyit(-1)):document.createTextNode(s.nev));
  var m=[s.ebben?'ebben van: '+s.ebben:'',s.f.length?'':'nincs benne fájl'].filter(Boolean).join(' · ');if(m)nev.appendChild(el('div',m,'m'));r.appendChild(nev);
  for(var k=0;k<n;k++){var x=s.f.filter(function(f){return f[2].indexOf(k)>=0}).length,c=r.insertCell();c.className='c';
   if(x){var g=gomb(x,nyit(k),M.oszlopok[k]=='Besorolatlan'?'b':'');g.setAttribute('aria-label',s.nev+', '+M.oszlopok[k]+': '+x+' fájl');c.appendChild(g)}}
  var ossz=r.insertCell();ossz.className='c';ossz.textContent=s.f.length||'';
  var ny=nyitva[most+':'+i];if(ny===undefined)return;
  var fr=b.insertRow();fr.className='fl';var fc=fr.insertCell();fc.colSpan=n+2;var ul=el('ul');
  s.f.forEach(function(f){if(ny>=0&&f[2].indexOf(ny)<0)return;var li=el('li',f[0]);li.appendChild(el('div',[f[1],f[2].map(function(k){return M.oszlopok[k]}).join(' + '),f[3]].filter(Boolean).join(' · '),'m'));ul.appendChild(li)});fc.appendChild(ul)});
 if(!db){var c=b.insertRow().insertCell();c.colSpan=n+2;c.textContent='Nincs a szűrésnek megfelelő objektum.'}
 o.textContent=M.db+' objektum'+(q?', a szűrésnek '+db+' sor felel meg':'')+(ures?', ebből '+ures+' üres':'')+'. Kattints egy számra vagy névre a fájlokhoz.';
 v.querySelectorAll('button').forEach(function(b,i){b.setAttribute('aria-pressed',i==most?'true':'false')})}
MATRIX.forEach(function(M,i){v.appendChild(gomb(M.nev+(M.db?' ('+M.db+')':''),function(){most=i;rajz();d.querySelector('.gorget').scrollTop=0}))});
sz.addEventListener('input',rajz);if(MATRIX.length)rajz()})();"""
