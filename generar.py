import csv, io, json, math, itertools, urllib.request
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

UK, CO = ZoneInfo("Europe/London"), ZoneInfo("America/Bogota")
BASE = "https://www.football-data.co.uk/"

def bajar(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    texto = urllib.request.urlopen(req, timeout=60).read().decode("utf-8-sig", "replace")
    return list(csv.DictReader(io.StringIO(texto)))

def num(x):
    try: return float(x)
    except (TypeError, ValueError): return None

def media(v, defecto):
    v = [x for x in v if x is not None]
    return sum(v) / len(v) if v else defecto

def mas_de(lam, linea):
    return 1 - sum(math.exp(-lam) * lam**k / math.factorial(k) for k in range(int(linea) + 1))

def ultimos(jugados, equipo, n=10):
    r = [x for x in jugados if equipo in (x["HomeTeam"], x["AwayTeam"])]
    r.sort(key=lambda x: datetime.strptime(x["Date"], "%d/%m/%Y"))
    return r[-n:]

def rachas(jugados, equipo):
    u = ultimos(jugados, equipo)
    def cuenta(texto, cond):
        v = []
        for r in u:
            yo, otro = ("H", "A") if r["HomeTeam"] == equipo else ("A", "H")
            try: v.append(cond(r, yo, otro))
            except (TypeError, ValueError, KeyError): pass
        return (sum(v), len(v), texto)
    lista = [
        cuenta("ambos anotaron", lambda r, y, o: int(r["FTHG"]) > 0 and int(r["FTAG"]) > 0),
        cuenta(f"{equipo} recibió 2 o más tarjetas amarillas", lambda r, y, o: int(r[y + "Y"]) >= 2),
        cuenta("hubo más de 2.5 goles", lambda r, y, o: int(r["FTHG"]) + int(r["FTAG"]) > 2),
        cuenta("hubo gol en el primer tiempo", lambda r, y, o: int(r["HTHG"]) + int(r["HTAG"]) > 0),
        cuenta(f"{equipo} sacó 5 o más córners", lambda r, y, o: int(r[y + "C"]) >= 5)]
    lista = [x for x in lista if x[1]]
    lista.sort(key=lambda x: -abs(x[0] / x[1] - 0.5))
    return [f"En los últimos {t} partidos de {equipo}, en {k}: {txt}." for k, t, txt in lista[:3]]

def calcular(jugados, proximos, ahora):
    jugados = [r for r in jugados if r.get("FTHG") not in (None, "")]
    def liga(a, b, d):
        return media([num(r.get(c)) for r in jugados for c in (a, b)], d)
    l_tar, l_cor, l_gol = liga("HY", "AY", 2.0), liga("HC", "AC", 5.0), liga("HTHG", "HTAG", 0.65)

    def equipo(nombre, propio_l, propio_v, liga_media):
        v = [num(r.get(propio_l if r["HomeTeam"] == nombre else propio_v))
             for r in jugados if nombre in (r["HomeTeam"], r["AwayTeam"])]
        v = [x for x in v if x is not None]
        return (sum(v) + 4 * liga_media) / (len(v) + 4)   # suaviza muestras cortas

    def arbitro(nombre):
        v = [num(r.get("HY")) + num(r.get("AY")) for r in jugados
             if nombre and r.get("Referee", "").strip() == nombre
             and num(r.get("HY")) is not None and num(r.get("AY")) is not None]
        return ((sum(v) + 5 * 2 * l_tar) / (len(v) + 5)) if v else None

    partidos = []
    for f in proximos:
        if f.get("Div") != "E0": continue
        try:
            d = datetime.strptime(f["Date"] + " " + (f.get("Time") or "15:00"), "%d/%m/%Y %H:%M")
        except ValueError: continue
        hora = d.replace(tzinfo=UK).astimezone(CO)
        if hora < ahora or hora > ahora + timedelta(days=8): continue
        h, a, ref = f["HomeTeam"], f["AwayTeam"], (f.get("Referee") or "").strip()
        tar = equipo(h, "HY", "AY", l_tar) + equipo(a, "HY", "AY", l_tar)
        ref_media = arbitro(ref)
        if ref_media: tar *= ref_media / (2 * l_tar)
        cor = sum((equipo(x, "HC", "AC", l_cor) + equipo(y, "AC", "HC", l_cor)) / 2 for x, y in ((h, a), (a, h)))
        gol = sum((equipo(x, "HTHG", "HTAG", l_gol) + equipo(y, "HTAG", "HTHG", l_gol)) / 2 for x, y in ((h, a), (a, h)))
        fac = ref_media / (2 * l_tar) if ref_media else 1
        t_h, t_a = equipo(h, "HY", "AY", l_tar) * fac, equipo(a, "HY", "AY", l_tar) * fac
        l_fin = liga("FTHG", "FTAG", 1.4)
        g_h = (equipo(h, "FTHG", "FTAG", l_fin) + equipo(a, "FTAG", "FTHG", l_fin)) / 2
        g_a = (equipo(a, "FTHG", "FTAG", l_fin) + equipo(h, "FTAG", "FTHG", l_fin)) / 2
        ops = [("Más de 2.5 tarjetas", tar, 2.5), ("Más de 3.5 tarjetas", tar, 3.5),
               ("Más de 8.5 córners", cor, 8.5), ("Más de 0.5 goles 1er tiempo", gol, 0.5),
               ("Más de 1.5 goles 1er tiempo", gol, 1.5),
               (f"{h} 2 o más tarjetas", t_h, 1.5), (f"{a} 2 o más tarjetas", t_a, 1.5),
               ("Más de 2.5 goles", g_h + g_a, 2.5)]
        lista = [{"m": m, "p": round(mas_de(lam, l), 3),
                  "porque": f"El modelo espera {lam:.1f} en promedio y la línea es {l}."} for m, lam, l in ops]
        amb = (1 - math.exp(-g_h)) * (1 - math.exp(-g_a))
        lista.append({"m": "Ambos anotan", "p": round(amb, 3),
                      "porque": f"Goles esperados: {h} {g_h:.1f} y {a} {g_a:.1f}."})
        orden = sorted(lista, key=lambda o: -o["p"])
        buenas, temas = [], []
        for o in orden:   # máximo una por tema
            tema = next((t for t in ("tarjetas", "córners", "1er tiempo") if t in o["m"]), "goles")
            if 0.5 <= o["p"] <= 0.8 and tema not in temas:
                buenas.append(o); temas.append(tema)
            if len(buenas) == 3: break
        partidos.append({"nombre": f"{h} vs {a}", "iso": hora.isoformat(), "dia": hora.strftime("%d/%m"),
            "hora": hora.strftime("%I:%M %p"), "arbitro": ref or "por confirmar",
            "ops": lista, "buenas": buenas, "no": orden[-1], "rachas": rachas(jugados, h) + rachas(jugados, a)})
    return sorted(partidos, key=lambda p: p["iso"])

def sonadora(partidos):
    # Combina partidos distintos con cuota justa total entre 3 y 5; gana la más probable.
    for dias in range(1, 9):
        fechas = sorted({p["iso"][:10] for p in partidos})[:dias]
        cand = [[(p["nombre"], o["m"], o["p"]) for o in p["ops"] if 0.45 <= o["p"] <= 0.8]
                for p in partidos if p["iso"][:10] in fechas]
        cand = [c for c in cand if c][:10]
        mejor = None
        for n in (2, 3, 4):
            for grupo in itertools.combinations(cand, n):
                for combo in itertools.product(*grupo):
                    cuota = 1 / math.prod(x[2] for x in combo)
                    if 3 <= cuota <= 5 and (mejor is None or cuota < mejor[0]):
                        mejor = (cuota, combo)
        if mejor:
            return [{"partido": a, "m": b, "p": c} for a, b, c in mejor[1]]
    return []

PAGINA = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>La libreta del árbitro</title>
<style>
:root{color-scheme:light;--bg:#eef3ec;--hoja:#fff;--tx:#13251a;--sub:#526458;--am:#f4c81c;--v:#1b7a3d;--r:#b3261e}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#0f1d15;--hoja:#182b20;--tx:#eef5ef;--sub:#a3b8a9;--v:#62cf86;--r:#ff8a80}}
body{margin:0 auto;max-width:560px;padding:16px;font:16px/1.45 system-ui,sans-serif;background:var(--bg);color:var(--tx)}
h1{font-size:1.7rem;margin:.2em 0;border-left:18px solid var(--am);padding-left:10px}
section{background:var(--hoja);padding:14px;margin:14px 0;border-radius:6px}
.son{border-top:8px solid var(--am)} h2{font-size:1.1rem;margin:0} small{color:var(--sub)}
.f{display:flex;justify-content:space-between;gap:8px;padding:7px 0;border-bottom:1px solid #8884}
.g{color:var(--v)} .m{color:var(--sub)} .b{color:var(--r)}
input{font:inherit;width:100%;box-sizing:border-box;padding:9px;margin-top:8px}
button{font:inherit;font-weight:700;width:100%;padding:11px;margin-top:10px;background:var(--am);color:#13251a;border:0;border-radius:6px}
.no{border:2px solid var(--r);padding:0 10px 10px;margin-top:14px}.no h3{color:var(--r)}
</style></head><body><h1>La libreta del árbitro</h1><small id="act"></small><div id="app"></div>
<script>
const D=__DATOS__, app=document.getElementById('app');
document.getElementById('act').textContent='Premier League, actualizado '+D.act+' (hora Colombia)';
const el=(t,x,c)=>{const e=document.createElement(t);if(x)e.textContent=x;if(c)e.className=c;return e};
const pct=p=>Math.round(p*100)+'%';
const fila=(a,p)=>{const f=el('div','', 'f');f.append(el('span',a),el('b',pct(p)+(p>=.7?' ✅':p>=.55?' ⚠️':' ❌'),p>=.7?'g':p>=.55?'m':'b'));return f};
function cuota(caja,p){const i=el('input'),r=el('small');i.type='number';i.step='0.01';i.inputMode='decimal';
 i.placeholder='Cuota de BetPlay';i.oninput=()=>{const c=+i.value;r.textContent=c>1?('La cuota pide '+pct(1/c)+', el modelo da '+pct(p)+(p>1/c?'. Paga bien.':'. Paga poco.')):''};caja.append(i,r)}
function preguntar(caja,txt){const b=el('button','Preguntarle a Claude');b.onclick=async()=>{
 const m='Analiza esto con alineaciones, árbitro y noticias de hoy:\\n'+txt;
 try{await navigator.clipboard.writeText(m);b.textContent='Copiado, pégalo en el chat';}catch(e){prompt('Copia este texto',m)}
 window.open('https://claude.ai/new','_blank')};caja.append(b)}
const s=el('section','','son');s.append(el('h2','Soñadora de hoy'));
if(D.son.length){const p=D.son.reduce((t,x)=>t*x.p,1);
 D.son.forEach(x=>s.append(fila(x.partido+': '+x.m,x.p)));
 s.append(el('p','Cuota justa aproximada '+(1/p).toFixed(2)+'. Sale cerca de '+pct(p)+' de las veces.'));
 cuota(s,p);preguntar(s,'Soñadora:\\n'+D.son.map(x=>x.partido+' | '+x.m+' | '+pct(x.p)).join('\\n'))}
else s.append(el('p','Hoy no hay una combinación entre cuota 3 y 5.'));
app.append(s);
const vivos=D.partidos.filter(m=>new Date(m.iso)>Date.now());
vivos.forEach(m=>{const c=el('section');c.append(el('h2',m.nombre),el('small',m.dia+', '+m.hora+'. Árbitro: '+m.arbitro));
 m.rachas.forEach(t=>c.append(el('p',t)));
 c.append(el('h3',m.buenas.length+' opciones que miraría'));
 m.buenas.forEach(o=>c.append(fila(o.m,o.p),el('small',o.porque+' Entra solo si BetPlay paga '+(1/o.p).toFixed(2)+' o más.')));
 const n=m.no,x=el('div','','no');x.append(el('h3','No entres'),fila(n.m,n.p),el('small',n.porque+' Es la que menos sale: unas '+Math.round(n.p*10)+' de cada 10 veces.'));c.append(x);
 preguntar(c,m.nombre+' ('+m.dia+'), árbitro '+m.arbitro+'\\n'+m.ops.map(o=>o.m+': '+pct(o.p)).join('\\n'));app.append(c)});
if(!vivos.length)app.append(el('p','No hay partidos de Premier publicados por ahora. Vuelve mañana.'));
</script></body></html>"""

def main():
    ahora = datetime.now(CO)
    ini = ahora.year if ahora.month >= 8 else ahora.year - 1
    temporada = f"{ini % 100:02d}{(ini + 1) % 100:02d}"
    partidos = calcular(bajar(f"{BASE}mmz4281/{temporada}/E0.csv"), bajar(f"{BASE}fixtures.csv"), ahora)
    datos = {"act": ahora.strftime("%d/%m %I:%M %p"), "partidos": partidos, "son": sonadora(partidos)}
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(PAGINA.replace("__DATOS__", json.dumps(datos).replace("<", "\\u003c")))
    print(len(partidos), "partidos")

if __name__ == "__main__":
    main()
