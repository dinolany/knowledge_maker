"""A kategorizálás térképe (kategorizalas.py): minden fájl egy pont a síkon, a kimenet/kategoriak.html tetején.

Kiszámolt, sematikus elrendezés (nem vetület): a tengelyeknek nincs mértékegységük, a HELYZET jelent valamit.
  halmaz     egy kategória vagy egy besorolatlan csoport köre. A közepén a legtipikusabb fájl, a szélén a legkevésbé
             jellemző; a hasonló (vagy közös hibriddel összekötött) halmazok egymás közelébe kerülnek
  hibrid     a saját kategóriái között (a kategóriánként vett középpont közelében), vonallal hozzájuk kötve
  kilógó     a hozzá leghasonlóbb kategória körén kívül, annál messzebb, minél kevésbé hasonlít;
             ami egyikre sem hasonlít: a térkép peremén
Determinisztikus: ugyanabból az állományból mindig ugyanaz a kép.
"""
import math

from eszkoztar.klaszter import _cos

PONT = 0.62                  # a pontok sűrűsége egy körön belül
HEZAG = 4.5                  # ennyi hely marad két halmaz között (a hibrideknek, kilógóknak)
ARANY = math.pi * (3 - math.sqrt(5))


def _sugar(n):
    return PONT * math.sqrt(max(n, 1)) + 0.9


def _kupac(x, y, n):
    """n pont egy körben, belülről kifelé, egyenletesen (napraforgó-minta)."""
    return [(x + PONT * math.sqrt(i + 0.3) * math.cos(i * ARANY), y + PONT * math.sqrt(i + 0.3) * math.sin(i * ARANY))
            for i in range(n)]


def _szabad(x, y, r, korok, hezag):
    return all((x - a) ** 2 + (y - b) ** 2 >= (r + c + hezag) ** 2 for a, b, c in korok)


def _szabad_hely(x, y, r, korok, hezag):
    """Az (x, y)-hoz legközelebbi hely (kifelé haladó spirálon), ahol az r sugarú kör nem fed másikat."""
    i = 0
    while True:
        t = 0.45 * math.sqrt(i)
        px, py = x + t * math.cos(i * ARANY), y + t * math.sin(i * ARANY)
        if _szabad(px, py, r, korok, hezag):
            return px, py
        i += 1


def _kozep(vek, idx):
    """A halmaz átlagvektora, egységhosszra."""
    ossz = {}
    for i in idx:
        for k, v in vek[i].items():
            ossz[k] = ossz.get(k, 0) + v
    h = math.sqrt(sum(v * v for v in ossz.values())) or 1
    return {k: v / h for k, v in ossz.items()}


def _halmazok_helye(halmazok, kotes):
    """Egyenként, a legnagyobbtól: mindegyik oda, ahol a már lent lévő, hozzá hasonló halmazokhoz a legközelebb van,
    átfedés nélkül. kotes(a, b): a két halmaz összetartozása."""
    korok = []
    for n, h in enumerate(halmazok):
        if not korok:
            korok.append((0.0, 0.0, h["r"]))
            continue
        suly = [kotes(n, m) + 0.02 for m in range(len(korok))]
        legjobb = None
        for m in sorted(range(len(korok)), key=lambda m: -suly[m])[:8]:
            x, y, r = korok[m]
            t = r + h["r"] + HEZAG * 1.001
            for a in range(24):
                px, py = x + t * math.cos(a * math.pi / 12), y + t * math.sin(a * math.pi / 12)
                if _szabad(px, py, h["r"], korok, HEZAG):
                    ar = sum(s * math.hypot(px - c[0], py - c[1]) for s, c in zip(suly, korok))
                    if legjobb is None or ar < legjobb[0] - 1e-9:
                        legjobb = (ar, px, py)
        px, py = legjobb[1:] if legjobb else _szabad_hely(0, 0, h["r"], korok, HEZAG)
        korok.append((px, py, h["r"]))
    return korok


def terkep(e, vek, csoport_nev):
    """e: kategorizalas.kategorizal eredménye, vek: a fájlok vektorai. Visszatérés:
    {"halmazok": [{nev, fajta: kategoria | csoport, n, x, y, r}], "pontok": [{i, t: k | c | h | o, x, y}],
     "vonalak": [[x1, y1, x2, y2], ...]}   (t: kategóriában, csoportban, hibrid, kilógó)"""
    hibrid = {i for idx in e["hibridek"].values() for i in idx}
    kat_kod = {k: [i for i in idx if i not in hibrid] for k, idx in e["kat"].items()}
    erintett = {k for i in hibrid for k in [e["bes"][i]["kategoria"]] + [x for x, _ in e["bes"][i]["tovabbi"]]}
    halmazok = [{"kod": k, "nev": e["nev"][k].split(" (")[0], "fajta": "kategoria", "idx": idx}
                for k, idx in kat_kod.items() if idx or k in erintett]
    halmazok += [{"kod": None, "nev": csoport_nev(c), "fajta": "csoport", "idx": c["tagok"]} for c in e["csoportok"]]
    for h in halmazok:
        h["r"] = _sugar(len(h["idx"]))
        # a csak hibridekből álló kategória helyét is a tagjai adják
        h["kozep"] = _kozep(vek, h["idx"] or e["kat"][h["kod"]] or sorted(hibrid))
    halmazok.sort(key=lambda h: -len(h["idx"]))

    parok = {}  # két kategória közös hibridjeinek száma: ezek egymás mellé
    for i in hibrid:
        kodok = [e["bes"][i]["kategoria"]] + [k for k, _ in e["bes"][i]["tovabbi"]]
        for a in kodok:
            for b in kodok:
                if a != b:
                    parok[a, b] = parok.get((a, b), 0) + 1

    def kotes(a, b):
        a, b = halmazok[a], halmazok[b]
        return _cos(a["kozep"], b["kozep"]) + (2 + parok[a["kod"], b["kod"]] ** 0.5 if (a["kod"], b["kod"]) in parok else 0)
    korok = _halmazok_helye(halmazok, kotes)
    pontok, vonalak, hol = [], [], {}
    for h, (x, y, _) in zip(halmazok, korok):
        h["x"], h["y"] = x, y
        hol[h["kod"]] = h
        sorrend = sorted(h["idx"], key=lambda i: (-_cos(vek[i], h["kozep"]), i))  # a legtipikusabb középen
        pontok += [{"i": i, "t": "k" if h["fajta"] == "kategoria" else "c", "x": px, "y": py}
                   for i, (px, py) in zip(sorrend, _kupac(x, y, len(sorrend)))]
    for idx in e["hibridek"].values():
        b = e["bes"][idx[0]]
        felek = [hol[k] for k in [b["kategoria"]] + [k for k, _ in b["tovabbi"]]]
        r = _sugar(len(idx)) - 0.3
        # két halmaznál a körök közti hézag közepe, többnél a középpontok átlaga
        if len(felek) == 2:
            p, q = felek
            d = math.hypot(q["x"] - p["x"], q["y"] - p["y"])
            t = (p["r"] + (d - p["r"] - q["r"]) / 2) / d
            x, y = p["x"] + t * (q["x"] - p["x"]), p["y"] + t * (q["y"] - p["y"])
        else:
            x, y = sum(f["x"] for f in felek) / len(felek), sum(f["y"] for f in felek) / len(felek)
        x, y = _szabad_hely(x, y, r, korok, 0.2)
        korok.append((x, y, r))
        vonalak += [[x, y, f["x"], f["y"]] for f in felek]
        pontok += [{"i": i, "t": "h", "x": px, "y": py} for i, (px, py) in zip(idx, _kupac(x, y, len(idx)))]
    nev_kod = {v: k for k, v in e["nev"].items()}
    maganyos = []
    for n, c in enumerate(e["kilogok"]):
        i = c["tagok"][0]
        h = hol.get(nev_kod[c["kozel"][0]]) if c["kozel"] else None
        if h is None:
            maganyos.append(i)
            continue
        t, a = h["r"] + 1.5 + 9 * (1 - c["kozel"][1]), n * ARANY
        x, y = _szabad_hely(h["x"] + t * math.cos(a), h["y"] + t * math.sin(a), 0.5, korok, 0.3)
        korok.append((x, y, 0.5))
        pontok.append({"i": i, "t": "o", "x": x, "y": y})
    if maganyos:  # semmire sem hasonlít: a peremen, körben
        kx = (min(c[0] - c[2] for c in korok) + max(c[0] + c[2] for c in korok)) / 2 if korok else 0
        ky = (min(c[1] - c[2] for c in korok) + max(c[1] + c[2] for c in korok)) / 2 if korok else 0
        perem = max((math.hypot(c[0] - kx, c[1] - ky) + c[2] for c in korok), default=0) + 2.5
        perem = max(perem, len(maganyos) * 1.3 / (2 * math.pi))
        for n, i in enumerate(maganyos):
            a = 2 * math.pi * n / len(maganyos) - math.pi / 2
            pontok.append({"i": i, "t": "o", "x": kx + perem * math.cos(a), "y": ky + perem * math.sin(a)})
    for p in pontok:
        p["x"], p["y"] = round(p["x"], 2), round(p["y"], 2)
    return {"halmazok": [{"nev": h["nev"], "fajta": h["fajta"], "n": len(h["idx"]), "x": round(h["x"], 2),
                          "y": round(h["y"], 2), "r": round(h["r"], 2)} for h in halmazok],
            "pontok": pontok, "vonalak": [[round(v, 2) for v in s] for s in vonalak]}


# ---------- megjelenítés (a kategoriak.html része; önálló, külső könyvtár nélkül) ----------
STILUS = """#terkep{position:relative;margin:12px 0}#terkep canvas{display:block;width:100%;height:640px;border:1px solid #d9dde5;
border-radius:6px;touch-action:pan-y;cursor:grab}#terkep .sor{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0 0 10px}
#terkep button{font:inherit;font-size:14px;color:#1d2433;background:#fff;border:1px solid #b9c0cd;border-radius:6px;padding:5px 11px;cursor:pointer;
display:inline-flex;align-items:center;gap:7px}#terkep button[aria-pressed=false]{color:#5c667a;text-decoration:line-through}
#terkep button[aria-pressed=false] svg{opacity:.3}#terkep .jobb{margin-left:auto;display:flex;gap:8px}
#sugo{position:absolute;pointer-events:none;background:#fff;border:1px solid #b9c0cd;border-radius:6px;padding:8px 11px;font-size:13px;
line-height:1.4;max-width:340px;box-shadow:0 2px 8px rgba(20,30,50,.16);overflow-wrap:anywhere}"""

_JEL = {"k": ("Besorolt", '<circle cx="6" cy="6" r="4.5" fill="#8b93a3"/>'),
        "h": ("Hibrid", '<path d="M6 0L12 6L6 12L0 6Z" fill="#f47230"/>'),
        "c": ("Besorolatlan csoport", '<rect x="1.5" y="1.5" width="9" height="9" fill="#00b894"/>'),
        "o": ("Kilógó", '<path d="M6 0.5L12 11.5H0Z" fill="#257de0"/>')}


def html_resz(db):
    """A térkép HTML-je. db: {t: darabszám}."""
    gombok = "".join(f'<button type="button" data-t="{t}" aria-pressed="true"><svg width="12" height="12" aria-hidden="true">'
                     f"{jel}</svg>{nev}: {db.get(t, 0)}</button>" for t, (nev, jel) in _JEL.items())
    return (f'<div id="terkep"><div class="sor">{gombok}<span class="jobb"><button type="button" data-z="1.5" '
            'aria-label="Nagyítás">+</button><button type="button" data-z="0.667" aria-label="Kicsinyítés">−</button>'
            '<button type="button" data-z="0">Teljes térkép</button></span></div>'
            '<canvas role="img" aria-label="A fájlok térképe; ugyanezek a fájlok az alábbi listákban is benne vannak"></canvas>'
            '<div id="sugo" hidden></div></div>'
            '<p class="m">Egy pont egy fájl. A kör egy kategória vagy egy besorolatlan csoport: középen a legjellemzőbb fájlok, a '
            "szélén a kevésbé jellemzők. A hibrid a saját kategóriái között áll, a kilógó annál messzebb a hozzá leghasonlóbb "
            "kategóriától, minél kevésbé hasonlít rá; a külső gyűrűn az áll, ami egyikre sem. A tengelyeknek nincs mértékegységük. "
            "Kattints egy körre a nagyításhoz, húzással mozgatható.</p>")


SZKRIPT = r"""(function(){
var D=TERKEP,doboz=document.getElementById('terkep'),c=doboz.querySelector('canvas'),g=c.getContext('2d'),sugo=document.getElementById('sugo');
var SZIN={k:'#8b93a3',h:'#f47230',c:'#00b894',o:'#257de0'},be={k:1,h:1,c:1,o:1},k=1,kx=0,ky=0,W=0,H=0,rajta=null,keres='';
D.pontok.forEach(function(p){p.s=p.f.concat(p.m).join(' ').toLowerCase()});
function teljes(){var a=1e9,b=1e9,x=-1e9,y=-1e9;
 D.pontok.forEach(function(p){a=Math.min(a,p.x-1);b=Math.min(b,p.y-1);x=Math.max(x,p.x+1);y=Math.max(y,p.y+1)});
 D.halmazok.forEach(function(h){a=Math.min(a,h.x-h.r);b=Math.min(b,h.y-h.r);x=Math.max(x,h.x+h.r);y=Math.max(y,h.y+h.r)});
 if(a>x){a=b=-1;x=y=1}k=Math.min((W-60)/(x-a),(H-70)/(y-b),60);kx=(a+x)/2;ky=(b+y)/2}
function X(x){return (x-kx)*k+W/2}function Y(y){return (y-ky)*k+H/2}
function lat(p){return be[p.t]&&(!keres||p.s.indexOf(keres)>=0)}
function jel(p,r){var x=X(p.x),y=Y(p.y);g.beginPath();
 if(p.t=='k')g.arc(x,y,r,0,7);
 else if(p.t=='h'){r*=1.35;g.moveTo(x,y-r);g.lineTo(x+r,y);g.lineTo(x,y+r);g.lineTo(x-r,y);g.closePath()}
 else if(p.t=='c')g.rect(x-r*.9,y-r*.9,r*1.8,r*1.8);
 else{r*=1.25;g.moveTo(x,y-r);g.lineTo(x+r,y+r*.85);g.lineTo(x-r,y+r*.85);g.closePath()}}
function rajz(){var d=window.devicePixelRatio||1;W=c.clientWidth;H=c.clientHeight;
 if(c.width!=Math.round(W*d)||c.height!=Math.round(H*d)){c.width=Math.round(W*d);c.height=Math.round(H*d)}
 g.setTransform(d,0,0,d,0,0);g.fillStyle='#fff';g.fillRect(0,0,W,H);
 var l=5;while(l*k<50)l*=2;g.strokeStyle='#eef0f4';g.lineWidth=1;g.beginPath();
 for(var i=Math.ceil((kx-W/2/k)/l)*l;X(i)<W;i+=l){g.moveTo(X(i),0);g.lineTo(X(i),H)}
 for(i=Math.ceil((ky-H/2/k)/l)*l;Y(i)<H;i+=l){g.moveTo(0,Y(i));g.lineTo(W,Y(i))}g.stroke();
 if(be.h){g.strokeStyle='#f9c3a3';g.lineWidth=1.5;g.beginPath();D.vonalak.forEach(function(v){g.moveTo(X(v[0]),Y(v[1]));g.lineTo(X(v[2]),Y(v[3]))});g.stroke()}
 D.halmazok.forEach(function(h){if(!be[h.fajta=='csoport'?'c':'k'])return;g.beginPath();g.arc(X(h.x),Y(h.y),h.r*k,0,7);
  g.fillStyle=h.fajta=='csoport'?'#e9f8f4':'#f4f5f8';g.strokeStyle=h.fajta=='csoport'?'#8fdcc9':'#c9ced8';g.lineWidth=1;g.fill();g.stroke()});
 var r=Math.max(2.2,Math.min(9,k*.42));
 [0,1].forEach(function(kor){D.pontok.forEach(function(p){if(!be[p.t]||(lat(p)?1:0)!=kor)return;jel(p,p.t=='k'||p.t=='c'?r:Math.max(r,4));
  g.globalAlpha=kor?1:.12;g.fillStyle=SZIN[p.t];g.fill();if(r>3.5){g.strokeStyle='#fff';g.lineWidth=1.2;g.stroke()}g.globalAlpha=1})});
 if(rajta){jel(rajta,Math.max(r,4)+2);g.strokeStyle='#1d2433';g.lineWidth=2;g.stroke()}
 // a felirat ne takarjon hibridet, kilógót: azok helye is foglalt (x, alapvonal, szélesség)
 var foglalt=D.pontok.filter(function(p){return be[p.t]&&(p.t=='h'||p.t=='o')}).map(function(p){return [X(p.x),Y(p.y)+5,10]});g.font='600 13px system-ui,sans-serif';g.textAlign='center';g.textBaseline='alphabetic';
 D.halmazok.forEach(function(h){if(!be[h.fajta=='csoport'?'c':'k'])return;var s=h.nev+' ('+h.n+')',w=g.measureText(s).width,x=X(h.x),y;
  if(X(h.x+h.r)<0||X(h.x-h.r)>W||Y(h.y+h.r)<0||Y(h.y-h.r)>H)return;x=Math.max(w/2+4,Math.min(W-w/2-4,x));
  y=[Math.max(Y(h.y-h.r)-7,14),Y(h.y)+5].filter(function(y){return !foglalt.some(function(f){
   return Math.abs(f[0]-x)<(f[2]+w)/2+4&&Math.abs(f[1]-y)<16})})[0];if(y===undefined)return;foglalt.push([x,y,w]);
  g.lineWidth=4;g.strokeStyle='#fff';g.lineJoin='round';g.strokeText(s,x,y);g.fillStyle='#1d2433';g.fillText(s,x,y)})}
function hely(e){var b=c.getBoundingClientRect();return [e.clientX-b.left,e.clientY-b.top]}
function kozeli(q){var j=null,m=18*18;D.pontok.forEach(function(p){if(!lat(p))return;var a=X(p.x)-q[0],b=Y(p.y)-q[1],t=a*a+b*b;if(t<m){m=t;j=p}});return j}
function mutat(q){rajta=kozeli(q);if(!rajta){sugo.hidden=true;return}
 sugo.textContent='';var n=document.createElement('strong');n.textContent=rajta.f[0];sugo.appendChild(n);
 rajta.f.slice(1).concat(rajta.m).forEach(function(s,i){if(!s)return;var d=document.createElement('div');d.textContent=s;if(!i)d.className='m';sugo.appendChild(d)});
 sugo.hidden=false;var x=X(rajta.x)+14,y=c.offsetTop+Y(rajta.y)+14;
 if(x+sugo.offsetWidth>W)x=Math.max(0,X(rajta.x)-sugo.offsetWidth-14);
 if(y+sugo.offsetHeight>c.offsetTop+H)y=Math.max(c.offsetTop,y-sugo.offsetHeight-28);sugo.style.left=x+'px';sugo.style.top=y+'px'}
var fog=null;
c.onpointerdown=function(e){fog={q:hely(e),x:kx,y:ky,m:false};try{c.setPointerCapture(e.pointerId)}catch(_){}};
c.onpointermove=function(e){var q=hely(e);if(fog){var a=q[0]-fog.q[0],b=q[1]-fog.q[1];if(Math.abs(a)+Math.abs(b)>5)fog.m=true;
 if(fog.m){kx=fog.x-a/k;ky=fog.y-b/k;sugo.hidden=true;rajta=null}}else mutat(q);rajz()};
c.onpointerup=function(e){var f=fog;fog=null;if(!f||f.m)return;var q=hely(e);mutat(q);
 var h=D.halmazok.filter(function(h){var a=X(h.x)-q[0],b=Y(h.y)-q[1];return a*a+b*b<h.r*h.r*k*k})[0];
 if(h&&h.r*k<Math.min(W,H)*.3){k=Math.min(60,Math.min(W,H)*.36/h.r);kx=h.x;ky=h.y;sugo.hidden=true;rajta=null}rajz()};
c.onpointercancel=function(){fog=null};
c.onpointerleave=function(){if(!fog){rajta=null;sugo.hidden=true;rajz()}};
doboz.querySelectorAll('button').forEach(function(b){b.onclick=function(){if(b.dataset.t){be[b.dataset.t]=be[b.dataset.t]?0:1;
 b.setAttribute('aria-pressed',be[b.dataset.t]?'true':'false')}else if(+b.dataset.z)k=Math.max(.2,Math.min(60,k*b.dataset.z));else teljes();
 rajta=null;sugo.hidden=true;rajz()}});
document.getElementById('sz').addEventListener('input',function(){keres=this.value.toLowerCase();rajz()});
window.addEventListener('resize',rajz);rajz();teljes();rajz()})();"""
