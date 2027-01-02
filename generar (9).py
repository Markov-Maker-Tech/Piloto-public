import csv, io, json, math, itertools, urllib.request
from datetime import datetime, timedelta, date
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

UK, CO = ZoneInfo("Europe/London"), ZoneInfo("America/Bogota")
BASE = "https://www.football-data.co.uk/"

def bajar_texto(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=60).read().decode("utf-8-sig", "replace")

def bajar(url):
    texto = bajar_texto(url)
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
        return (sum(v), len(v), texto, sum(v[-5:]), len(v[-5:]))
    lista = [
        cuenta("ambos anotaron", lambda r, y, o: int(r["FTHG"]) > 0 and int(r["FTAG"]) > 0),
        cuenta(f"{equipo} recibió 2 o más tarjetas amarillas", lambda r, y, o: int(r[y + "Y"]) >= 2),
        cuenta("hubo más de 2.5 goles", lambda r, y, o: int(r["FTHG"]) + int(r["FTAG"]) > 2),
        cuenta("hubo gol en el primer tiempo", lambda r, y, o: int(r["HTHG"]) + int(r["HTAG"]) > 0),
        cuenta(f"{equipo} sacó 5 o más córners", lambda r, y, o: int(r[y + "C"]) >= 5)]
    lista = [x for x in lista if x[1]]
    lista.sort(key=lambda x: -abs(x[0] / x[1] - 0.5))
    return [f"En los últimos {t} partidos de {equipo}, en {k}: {txt}. En los últimos {t5}: en {k5}." for k, t, txt, k5, t5 in lista[:3]]

def calcular(jugados, proximos, ahora, previos=()):
    jugados = [r for r in jugados if r.get("FTHG") not in (None, "")]
    todos = jugados + [dict(r, _w=0.5) for r in previos if r.get("FTHG") not in (None, "")]
    def liga(a, b, d):
        v = [(num(r.get(c)), r.get("_w", 1)) for r in todos for c in (a, b)]
        v = [(x, w) for x, w in v if x is not None]
        return sum(x * w for x, w in v) / sum(w for _, w in v) if v else d
    l_tar, l_cor, l_gol = liga("HY", "AY", 2.0), liga("HC", "AC", 5.0), liga("HTHG", "HTAG", 0.65)

    def equipo(nombre, propio_l, propio_v, liga_media):
        v = [(num(r.get(propio_l if r["HomeTeam"] == nombre else propio_v)), r.get("_w", 1))
             for r in todos if nombre in (r["HomeTeam"], r["AwayTeam"])]
        v = [(x, w) for x, w in v if x is not None]
        return (sum(x * w for x, w in v) + 4 * liga_media) / (sum(w for _, w in v) + 4)

    def arbitro(nombre):
        v = [(num(r.get("HY")) + num(r.get("AY")), r.get("_w", 1)) for r in todos
             if nombre and (r.get("Referee") or "").strip() == nombre
             and num(r.get("HY")) is not None and num(r.get("AY")) is not None]
        return ((sum(x * w for x, w in v) + 5 * 2 * l_tar) / (sum(w for _, w in v) + 5)) if v else None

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
        normal = [mas_de(x, l) for x, l in ((2 * l_tar, 2.5), (2 * l_tar, 3.5), (2 * l_cor, 8.5), (2 * l_gol, 0.5),
                  (2 * l_gol, 1.5), (l_tar, 1.5), (l_tar, 1.5), (2 * l_fin, 2.5))] + [(1 - math.exp(-l_fin)) ** 2]
        cand = [(n - o["p"], i) for i, (o, n) in enumerate(zip(lista, normal)) if o not in buenas and o["p"] < 0.6]
        if cand:
            i = max(cand)[1]
            trampa = dict(lista[i], porque=f'{lista[i]["porque"]} En un partido normal sale {round(normal[i] * 100)}%, aquí {round(lista[i]["p"] * 100)}%.')
        else:
            trampa = orden[-1]
        partidos.append({"extra": extra(todos, h, a, g_h, g_a), "fac": (g_h / l_fin, g_a / l_fin), "local": h, "visita": a, "nombre": f"{h} vs {a}", "iso": hora.isoformat(), "dia": hora.strftime("%d/%m"),
            "hora": hora.strftime("%I:%M %p"), "arbitro": ref or "por confirmar",
            "ops": lista, "buenas": buenas, "no": trampa, "rachas": rachas(jugados, h) + rachas(jugados, a)})
    return sorted(partidos, key=lambda p: p["iso"])

def sonadora(partidos, meta, usados=frozenset(), margen=0.4):
    # Máximo una selección por partido, cada una entre cuota 1.20 y 2.00; gana el total más cercano a la meta.
    fechas = sorted({p["iso"][:10] for p in partidos})
    for dias in range(1, len(fechas) + 1):
        estados = {1.0: ()}
        for p in [p for p in partidos if p["iso"][:10] in fechas[:dias]][:12]:
            nuevos = dict(estados)
            for total, combo in estados.items():
                for o in p["ops"]:
                    if (p["nombre"], p["iso"], o["m"]) in usados: continue
                    if not 1.2 <= 1 / max(o["p"], 0.001) <= 2.0: continue
                    t = total / o["p"]
                    if t > meta + margen: continue
                    nuevos.setdefault(round(t, 2), combo + ({"partido": p["nombre"], "iso": p["iso"], "m": o["m"], "p": o["p"]},))
            estados = nuevos
        validos = [(abs(t - meta), len(c), c) for t, c in estados.items() if len(c) >= 2 and t >= meta - margen]
        if validos:
            return list(min(validos, key=lambda v: v[:2])[2])
    return []

PERFILES_FECHA = "30/12/2026"
# Resumen general del estilo de cada técnico. Es orientación, no un dato medido.
PERFILES = {
 "Arsenal": ("Mikel Arteta", "Control y orden. Presión alta, extremos abiertos, laterales que se meten al medio y mucho peligro a balón parado."),
 "Aston Villa": ("Unai Emery", "Estudioso del rival. Defensa adelantada que juega al fuera de lugar, salida corta y transiciones rápidas."),
 "Bournemouth": ("Marco Rose", "Escuela alemana: presión intensa, recuperar arriba y atacar vertical."),
 "Brentford": ("Keith Andrews", "Práctico y directo. Da mucho peso al balón parado y al juego de segundas pelotas."),
 "Brighton": ("Fabian Hürzeler", "Posesión desde atrás, atrae la presión para romper líneas y ajusta el dibujo según el rival."),
 "Chelsea": ("Xabi Alonso", "Control con balón, suele usar carrileros o línea de tres y presiona tras pérdida."),
 "Coventry": ("Frank Lampard", "Fútbol ofensivo con llegada de los volantes al área; puede quedar expuesto atrás."),
 "Crystal Palace": ("Thomas Frank", "Pragmático y flexible: cambia de sistema según el rival, explota el balón parado y el juego directo."),
 "Everton": ("David Moyes", "Bloque ordenado y físico, centros desde las bandas y balón parado. Poco dado a inventar."),
 "Fulham": ("Álvaro Arbeloa", "Técnico con poco recorrido en primera: todavía no hay un patrón claro que afirmar."),
 "Hull": ("Sergej Jakirović", "Pragmático, ajusta según el rival. Hay poco historial suyo en Premier."),
 "Ipswich": ("Sone Aluko (interino)", "Interino recién puesto: sin patrón conocido, esperar cambios."),
 "Leeds": ("Daniel Farke", "Gusta de tener el balón y atacar por fuera; en Premier suele ajustar para protegerse."),
 "Liverpool": ("Andoni Iraola", "Presión muy alta, ritmo y verticalidad, con mucho juego por las bandas."),
 "Man City": ("Enzo Maresca", "Juego de posición: posesión paciente, lateral que pasa al medio y extremos bien abiertos."),
 "Man United": ("Mauricio Pochettino", "Presión e intensidad, laterales largos y apuesta por jóvenes."),
 "Newcastle": ("Matthias Jaissle", "Presión agresiva y transiciones rápidas."),
 "Nott'm Forest": ("Oliver Glasner", "Suele usar tres centrales y carrileros; bloque compacto y contragolpe veloz."),
 "Sunderland": ("Régis Le Bris", "Organizado y flexible, cuida el equilibrio y sale rápido."),
 "Tottenham": ("Roberto De Zerbi", "Salida corta arriesgada para atraer la presión y atacar el espacio. Temperamental."),
}
SLUGS = {"Arsenal":("arsenal","arsenal"),"Aston Villa":("aston-villa","aston-villa"),"Bournemouth":("afc-bournemouth","bournemouth"),
 "Brentford":("brentford","brentford"),"Brighton":("brighton-and-hove-albion","brightonfootball"),"Chelsea":("chelsea","chelsea"),
 "Coventry":("coventry-city","coventry"),"Crystal Palace":("crystal-palace","crystalpalace"),"Everton":("everton","everton"),
 "Fulham":("fulham","fulham"),"Hull":("hull-city","hullcity"),"Ipswich":("ipswich-town","ipswichtown"),"Leeds":("leeds-united","leedsunited"),
 "Liverpool":("liverpool","liverpool"),"Man City":("manchester-city","manchestercity"),"Man United":("manchester-united","manchester-united"),
 "Newcastle":("newcastle-united","newcastleunited"),"Nott'm Forest":("nottingham-forest","nottinghamforest"),
 "Sunderland":("sunderland","sunderland"),"Tottenham":("tottenham-hotspur","tottenham-hotspur")}
FPL = {"Man Utd": "Man United", "Spurs": "Tottenham", "Hull City": "Hull", "Coventry City": "Coventry", "Ipswich Town": "Ipswich"}

def plantillas():
    try:
        d = json.loads(bajar_texto("https://fantasy.premierleague.com/api/bootstrap-static/"))
    except Exception as e:
        print("Sin datos de bajas:", e); return {}
    nombres = {t["id"]: FPL.get(t["name"], t["name"]) for t in d["teams"]}
    res = {}
    motivo = {"i": "lesión", "d": "en duda", "s": "sanción", "n": "no disponible"}
    for t_id, equipo in nombres.items():
        js = [j for j in d["elements"] if j["team"] == t_id]
        bajas = [f'{j["web_name"]} ({motivo[j["status"]]}): {j.get("news") or "sin detalle"}' for j in js if j["status"] in motivo]
        aptos = [j for j in js if j["status"] == "a" or (j["status"] == "d" and (j.get("chance_of_playing_next_round") or 0) >= 75)]
        aptos.sort(key=lambda j: (-j.get("starts", 0), -j.get("minutes", 0)))
        once = [j for j in aptos if j["element_type"] == 1][:1] + [j for j in aptos if j["element_type"] != 1][:10]
        once.sort(key=lambda j: j["element_type"])
        jug = [{"id": j["id"], "n": j["web_name"], "xg": num(j.get("expected_goals_per_90")) or 0,
                "xa": num(j.get("expected_assists_per_90")) or 0, "min": min(90, j.get("minutes", 0) / max(j.get("starts", 0), 1))}
               for j in aptos if j["status"] == "a" and j.get("starts", 0) >= 5 and j.get("minutes", 0) >= 450]
        res[equipo] = {"jug": jug, "bajas": bajas, "once": [j["web_name"] for j in once]}
    return res

def jugadores(p, info):
    lista = []
    for equipo, fac in zip((p["local"], p["visita"]), p["fac"]):
        for j in info.get(equipo, {}).get("jug", []):
            g, a = j["xg"] * j["min"] / 90 * fac, j["xa"] * j["min"] / 90 * fac
            lista.append({"id": j["id"], "n": j["n"], "equipo": equipo, "marca": round(1 - math.exp(-g), 3),
                          "asiste": round(1 - math.exp(-a), 3), "ambas": round(1 - math.exp(-g - a), 3)})
    return sorted(lista, key=lambda j: -j["ambas"])

def calificar_jugador(x, ahora, cache={}):
    cuando = datetime.fromisoformat(x["iso"])
    if ahora - cuando < timedelta(hours=3): return "pend"
    try:
        if x["j"] not in cache:
            cache[x["j"]] = json.loads(bajar_texto(f'https://fantasy.premierleague.com/api/element-summary/{x["j"]}/'))["history"]
        for r in cache[x["j"]]:
            dia = datetime.fromisoformat(r["kickoff_time"].replace("Z", "+00:00"))
            if abs((dia - cuando).total_seconds()) > 86400: continue
            if not r["minutes"]: return "anulado"
            goles, asis = r["goals_scored"], r["assists"]
            n = goles if x["m"].endswith(" marca") else asis if x["m"].endswith(" asiste") else goles + asis
            return "si" if n else "no"
    except Exception as e:
        print("Sin resultado de jugador", x["j"], e)
        return "pend"
    return "anulado" if ahora - cuando > timedelta(days=7) else "pend"

def titulares(equipo, ahora):
    bbc, guardian = SLUGS.get(equipo, (None, None))
    if not bbc: return []
    evitar = ("gossip", "rumour", "quiz", "podcast", "how to watch", "shock", "slams", "fantasy", "women", "wsl", "under-")
    claves = ("injur", "suspen", "ban", "manager", "head coach", "sack", "rotat", "team news", "ruled out", "doubt", "return", "captain", "relegat")
    notas, vistos = [], set()
    for fuente, url in (("BBC", f"https://feeds.bbci.co.uk/sport/football/teams/{bbc}/rss.xml"),
                        ("The Guardian", f"https://www.theguardian.com/football/{guardian}/rss")):
        try:
            raiz = ET.fromstring(bajar_texto(url))
            for it in raiz.iter("item"):
                t, link = (it.findtext("title") or "").strip(), (it.findtext("link") or "").strip()
                try: fecha = parsedate_to_datetime(it.findtext("pubDate"))
                except Exception: continue
                bajo = t.lower()
                if not t or bajo in vistos or not link.startswith("https://") or ahora - fecha > timedelta(days=14): continue
                if any(x in bajo for x in evitar): continue
                vistos.add(bajo)
                notas.append((any(k in bajo for k in claves), fecha, {"t": t, "u": link, "f": fuente + " " + fecha.strftime("%d/%m")}))
        except Exception as e:
            print("Sin titulares", fuente, equipo, e)
    notas.sort(key=lambda n: (n[0], n[1]), reverse=True)
    return [n[2] for n in notas[:8]]

def contexto(jugados, equipos):
    tabla = {}
    for r in jugados:
        gl, gv = int(r["FTHG"]), int(r["FTAG"])
        for e, f, c in ((r["HomeTeam"], gl, gv), (r["AwayTeam"], gv, gl)):
            t = tabla.setdefault(e, [0, 0, 0])
            t[0] += 3 if f > c else 1 if f == c else 0; t[1] += f - c; t[2] += f
    orden = sorted(tabla, key=lambda e: tabla[e], reverse=True)
    frases = []
    for e in equipos:
        if e not in tabla: continue
        pos = orden.index(e) + 1
        que = "pelea arriba" if pos <= 4 else "busca puestos europeos" if pos <= 7 else "pelea por no descender" if pos >= 16 else "está en media tabla"
        frases.append(f"{e}: puesto {pos} con {tabla[e][0]} puntos, {que}.")
    return frases

def extra(partidos_previos, h, a, g_h, g_a):
    # Lectura especulativa: favorito según goles esperados y cómo cambia cada equipo según el marcador al descanso.
    def dist(l): return [math.exp(-l) * l**k / math.factorial(k) for k in range(11)]
    m = [(i, j, x * y) for i, x in enumerate(dist(g_h)) for j, y in enumerate(dist(g_a))]
    total = sum(p for _, _, p in m)
    gana_h = sum(p for i, j, p in m if i > j) / total
    gana_a = sum(p for i, j, p in m if i < j) / total
    frases = [f"Según el modelo: gana {h} {gana_h:.0%}, empate {1 - gana_h - gana_a:.0%}, gana {a} {gana_a:.0%}."]
    if abs(gana_h - gana_a) >= 0.15:
        fav, otro = (h, a) if gana_h > gana_a else (a, h)
        frases.append(f"{fav} llega como favorito. Se puede especular que lleve la iniciativa y que {otro} pase más tiempo defendiendo.")
    else:
        frases.append("Se ve parejo: el primer gol puede cambiar mucho el partido.")
    equipos = []
    for e in (h, a):
        todos, abajo, arriba = [], [], []
        for r in partidos_previos:
            if e not in (r.get("HomeTeam"), r.get("AwayTeam")): continue
            yo, ot = ("H", "A") if r["HomeTeam"] == e else ("A", "H")
            v = [num(r.get(c)) for c in ("HT" + yo + "G", "HT" + ot + "G", yo + "C", ot + "C", yo + "Y")]
            if None in v: continue
            gf, gc = v[0], v[1]
            todos.append(v[2:])
            if gf < gc: abajo.append(v[2:])
            elif gf > gc: arriba.append(v[2:])
        t = []
        for titulo, grupo in (("Si va perdiendo al descanso", abajo), ("Si va ganando al descanso", arriba)):
            if len(grupo) < 4:
                t.append(f"{titulo}: hay muy pocos partidos para decir algo.")
                continue
            partes = []
            for i, que in enumerate(("sus córners", "los córners del rival", "sus amarillas")):
                x, base = sum(g[i] for g in grupo) / len(grupo), sum(g[i] for g in todos) / len(todos)
                cambio = "suben" if x - base >= 0.4 else "bajan" if base - x >= 0.4 else "casi no cambian"
                partes.append(f"{que} {cambio} ({x:.1f} frente a {base:.1f})")
            t.append(f"{titulo} ({len(grupo)} partidos): " + ", ".join(partes) + ".")
        equipos.append({"n": e, "t": t})
    return {"frases": frases, "equipos": equipos}

def resultado(m, r):
    try:
        if m == "Ambos anotan": return "si" if int(r["FTHG"]) > 0 and int(r["FTAG"]) > 0 else "no"
        if m.endswith(" 2 o más tarjetas"):
            col = "HY" if m.startswith(r["HomeTeam"] + " ") else "AY"
            return "si" if int(r[col]) >= 2 else "no"
        linea = float(m.split()[2])
        a, b = ("HY", "AY") if "tarjetas" in m else ("HC", "AC") if "córners" in m else ("HTHG", "HTAG") if "1er tiempo" in m else ("FTHG", "FTAG")
        return "si" if int(r[a]) + int(r[b]) > linea else "no"
    except (ValueError, KeyError, TypeError):
        return "pend"

def calificar(x, jugados, ahora):
    cuando = datetime.fromisoformat(x["iso"])
    for r in jugados:
        if f'{r["HomeTeam"]} vs {r["AwayTeam"]}' != x["partido"]: continue
        dia = datetime.strptime(r["Date"], "%d/%m/%Y").date()
        if abs((dia - cuando.date()).days) <= 2: return resultado(x["m"], r)
    return "anulado" if ahora - cuando > timedelta(days=7) else "pend"

def historial(partidos, sonadoras, jugados, ahora):
    try:
        with open("historial.json", encoding="utf-8") as f: h = json.load(f)
    except FileNotFoundError:
        h = []
    if partidos:   # lo que aún no empieza se reemplaza por la versión más nueva
        h = [x for x in h if datetime.fromisoformat(x["iso"]) <= ahora]
    ids = {x["id"] for x in h}
    nuevos = []
    for p in partidos:
        for tipo, o in [("Opción", o) for o in p["buenas"]] + [("No entres", p["no"])]:
            nuevos.append({"id": f'{p["iso"][:10]}|{p["nombre"]}|{o["m"]}|{tipo}', "tipo": tipo, "iso": p["iso"],
                           "partido": p["nombre"], "m": o["m"], "p": o["p"], "res": "pend"})
    for s in sonadoras:
        if s["picks"]:
            iso = min(x["iso"] for x in s["picks"])
            nuevos.append({"id": f'{iso[:10]}|{s["nombre"]}', "tipo": s["nombre"], "iso": iso, "res": "pend",
                           "legs": [dict(x, res="pend") for x in s["picks"]]})
    for p in partidos:
        for clave, texto in (("marca", "marca"), ("asiste", "asiste"), ("ambas", "marca o asiste")):
            if p.get("jugadores"):
                j = max(p["jugadores"], key=lambda j: j[clave])
                nuevos.append({"id": f'{p["iso"][:10]}|{p["nombre"]}|{j["id"]}|{clave}', "tipo": "Jugador", "iso": p["iso"],
                               "partido": p["nombre"], "m": f'{j["n"]} {texto}', "j": j["id"], "p": j[clave], "res": "pend"})
    h += [x for x in nuevos if x["id"] not in ids]
    for x in h:
        for y in x.get("legs", [x]):
            if y["res"] in ("pend", "anulado"): y["res"] = calificar_jugador(y, ahora) if "j" in y else calificar(y, jugados, ahora)
        if "legs" in x:
            r = [y["res"] for y in x["legs"]]
            x["res"] = "no" if "no" in r else "pend" if "pend" in r else "anulado" if "anulado" in r else "si"
    h = sorted(h, key=lambda x: x["iso"])
    with open("historial.json", "w", encoding="utf-8") as f: json.dump(h, f, ensure_ascii=False)
    return h

PAGINA = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>El caldero de Markov</title>
<style>
:root{color-scheme:light;--bg:#f3eefa;--hoja:#fff;--tx:#241536;--sub:#5f4f73;--am:#6b2fa8;--v:#176b41;--r:#c01c28;--y:#8a6500}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--bg:#190f28;--hoja:#271a3d;--tx:#f1eafb;--sub:#bcacd4;--am:#a870e0;--v:#6fd39b;--r:#ff6b6b;--y:#ffd43b}}
body{margin:0 auto;max-width:560px;padding:16px;font:16px/1.45 system-ui,sans-serif;background:var(--bg);color:var(--tx)}
h1{font-size:1.7rem;margin:.2em 0;border-left:18px solid var(--am);padding-left:10px}
section{background:var(--hoja);padding:14px;margin:14px 0;border-radius:6px}
.son{border-top:8px solid var(--am)} h2{font-size:1.1rem;margin:0} small{color:var(--sub)}
.f{display:flex;justify-content:space-between;gap:8px;padding:7px 0;border-bottom:1px solid #8884}
.y{color:var(--y)} .g{color:var(--v)} .m{color:var(--sub)} .b{color:var(--r)}
input{font:inherit;width:100%;box-sizing:border-box;padding:9px;margin-top:8px}
button{font:inherit;font-weight:700;width:100%;padding:11px;margin-top:10px;background:var(--am);color:#fff;border:0;border-radius:6px}
.no{border:2px solid var(--r);padding:0 10px 10px;margin-top:14px}.no h3{color:var(--r)}
details{background:var(--hoja);padding:0 14px;margin:10px 0;border-radius:10px}
details[open]{padding-bottom:14px} summary{cursor:pointer;padding:13px 0;font-weight:700}
summary small{display:block;font-weight:400} .son{border-left:8px solid var(--am);border-top:0}
textarea{font:inherit;width:100%;box-sizing:border-box;padding:9px}
details.in{border:1px solid #8886} a{color:var(--am)} h3{font-size:1rem}
</style></head><body><h1>El caldero de Markov</h1><small id="act"></small><div id="app"></div>
<script>
const D=__DATOS__, app=document.getElementById('app');
document.getElementById('act').textContent='Versión 1.6. Datos hasta: '+D.hasta+'. Actualizado '+D.act+' (hora Colombia)';
const el=(t,x,c)=>{const e=document.createElement(t);if(x)e.textContent=x;if(c)e.className=c;return e};
const pct=p=>Math.round(p*100)+'%';
const plegable=(titulo,nota,clase)=>{const d=el('details','',clase),s=el('summary',titulo);if(nota)s.append(el('small',nota));d.append(s);return d};
const cq=p=>(1/Math.max(p,0.001)).toFixed(2);
const conCuota=(t,x)=>t+(x.p?' (cuota '+cq(x.p)+')':'');
const fila=(a,p)=>{const f=el('div','', 'f');const n=Math.round(p*100);f.append(el('span',a+' (cuota '+cq(p)+')'),el('b',n+'%',n>=70?'g':n>=55?'y':'b'));return f};
function cuota(caja,p){const i=el('input'),r=el('small');i.type='number';i.step='0.01';i.inputMode='decimal';
 i.placeholder='Cuota de BetPlay';i.oninput=()=>{const c=+i.value;r.textContent=c>1?('La cuota pide '+pct(1/c)+', el modelo da '+pct(p)+(p>1/c?'. Paga bien.':'. Paga poco.')):''};caja.append(i,r)}
app.append(el('h2','Soñadoras'));
D.son.forEach(z=>{const p=z.picks.reduce((t,x)=>t*x.p,1),hay=z.picks.length>0;
 const d=plegable(z.nombre,hay?'Cuota calculada '+(1/p).toFixed(2):'Sin combinación por ahora','son');
 if(hay){d.append(el('p','Probabilidad de salir: '+pct(p)+'. Cuota de todo junto: '+(1/p).toFixed(2)+'.'));
  if(z.picks.some(x=>new Date(x.iso)<=Date.now()))d.append(el('p','Ojo: ya empezó al menos un partido de este sueño.','b'));
  z.picks.forEach(x=>d.append(fila(x.partido+': '+x.m,x.p)));
  cuota(d,p)}
 else d.append(el('p','Con los partidos publicados no sale una combinación cercana a cuota '+z.meta+'.'));
 app.append(d)});
app.append(el('h2','Partidos'));
const vivos=D.partidos.filter(m=>new Date(m.iso)>Date.now());
vivos.forEach(m=>{const c=plegable(m.nombre,m.dia+', '+m.hora+'. Árbitro: '+m.arbitro);
 m.rachas.forEach(t=>c.append(el('p',t)));
 c.append(el('h3',m.buenas.length+' opciones que miraría'));
 m.buenas.forEach(o=>c.append(fila(o.m,o.p),el('small',o.porque+' Entra solo si BetPlay paga '+(1/o.p).toFixed(2)+' o más.')));
 const n=m.no,x=el('div','','no');x.append(el('h3','No entres'),fila(n.m,n.p),el('small',n.porque));c.append(x);
 if(m.jugadores.length){const d=plegable('Jugadores','Marca, asiste, marca o asiste','in');
  m.jugadores.slice(0,4).forEach(j=>d.append(el('h3',j.n+' ('+j.equipo+')'),fila('Marca',j.marca),fila('Asiste',j.asiste),fila('Marca o asiste',j.ambas)));
  d.append(el('small','Estimado con goles y asistencias esperadas de la temporada. Confirma que sea titular.'));c.append(d)}
 m.contexto.forEach(t=>c.append(el('p',t)));
 m.equipos.forEach(q=>{const d=plegable(q.n,'Bajas, once probable, técnico y titulares','in');
  d.append(el('h3','Bajas y dudas'));
  if(!q.bajas)d.append(el('p','No se pudo consultar esta vez.'));else if(!q.bajas.length)d.append(el('p','Sin bajas reportadas.'));else q.bajas.forEach(b=>d.append(el('p',b)));
  if(q.once&&q.once.length)d.append(el('h3','Once probable (estimado)'),el('p',q.once.join(', ')),el('small','Los más titulares de la temporada que están disponibles. No es la alineación oficial.'));
  if(q.dt)d.append(el('h3','DT: '+q.dt[0]),el('p',q.dt[1]),el('small','Resumen general al '+D.perfiles+', no es un dato medido.'));
  d.append(el('h3','Titulares'));const l=el('div'),b=el('button','Generar más titulares');let i=0;
  const otro=()=>{const n=q.news[i++];if(n){const p=el('p'),a=el('a',n.t);a.href=n.u;a.target='_blank';a.rel='noopener';p.append(a,el('small',' '+n.f));l.append(p)}
   if(i>=q.news.length){b.disabled=true;b.textContent=q.news.length?'No hay más por hoy':'Sin titulares por ahora'}};
  b.onclick=otro;d.append(l,b);otro();c.append(d)});
 if(m.extra){const d=plegable('Extra','Análisis especulativo y puntos de inflexión','in');
  m.extra.frases.forEach(t=>d.append(el('p',t)));
  m.extra.equipos.forEach(q=>{d.append(el('h3',q.n));q.t.forEach(t=>d.append(el('p',t)))});
  d.append(el('small','Especulación con promedios de esta temporada y la anterior. Las cifras son del partido completo, y no se sabe quién marcó primero.'));c.append(d)}
 app.append(c)});
if(!vivos.length)app.append(el('p','No hay partidos de Premier publicados por ahora. Vuelve mañana.'));
const hi=plegable('📜 Historial','Cómo nos ha ido','son');
let anul=[];try{anul=JSON.parse(localStorage.getItem('anulados'))||[]}catch(e){}
const est={si:'🟢',no:'🔴',anulado:'🟡',pend:'⚪'},cuerpo=el('div'),abiertas=new Set();
const R=x=>anul.includes(x.id)?'anulado':x.res;
function cuenta(v){const n={si:0,no:0,anulado:0,pend:0};v.forEach(x=>n[R(x)]++);return n}
const marcas=n=>'🟢 '+n.si+'  🔴 '+n.no+'  🟡 '+n.anulado+(n.pend?'  ⚪ '+n.pend:'');
const acierto=n=>n.si+n.no?pct(n.si/(n.si+n.no))+' ('+n.si+' de '+(n.si+n.no)+')':'sin resultados aún';
function resumen(caja,v){const picks=v.filter(x=>x.tipo!='No entres'),n=cuenta(picks),no=cuenta(v.filter(x=>x.tipo=='No entres'));
 caja.append(el('p',marcas(n)),el('p','Acierto: '+acierto(n)),el('small','No entres (aparte): '+marcas(no)))}
function desplegar(clave,titulo,nota){const d=plegable(titulo,nota,'in');d.open=abiertas.has(clave);
 d.ontoggle=()=>d.open?abiertas.add(clave):abiertas.delete(clave);return d}
const sector=x=>x.j?'Jugadores':x.m.includes('tarjetas')?'Tarjetas':x.m.includes('córners')?'Córners':'Goles';
function porSector(){const s=desplegar('sector','🎯 Aciertos por sector','Opciones y jugadores');
 ['Tarjetas','Goles','Córners','Jugadores'].forEach(k=>{const v=D.hist.filter(x=>!x.legs&&x.tipo!='No entres'&&sector(x)==k),n=cuenta(v),
  d=desplegar('s'+k,k,marcas(n)+' · '+acierto(n));
  [...v].reverse().filter(x=>R(x)!='pend').forEach(x=>{const f=el('div','','f');f.append(el('span',conCuota(x.iso.slice(8,10)+'/'+x.iso.slice(5,7)+' '+x.partido+', '+x.m,x)),el('span',est[R(x)]));d.append(f)});
  s.append(d)});return s}
function verHist(){cuerpo.replaceChildren();
 const g=desplegar('global','📊 Acierto global','Opciones, jugadores y sueños: '+acierto(cuenta(D.hist.filter(x=>x.tipo!='No entres'))));
 resumen(g,D.hist);cuerpo.append(g,porSector());
 const dias={};D.hist.forEach(x=>(dias[x.iso.slice(0,10)]||=[]).push(x));
 Object.keys(dias).sort().reverse().forEach(k=>{const v=dias[k],n=cuenta(v.filter(x=>x.tipo!='No entres'));
  const d=desplegar(k,k,marcas(n)+' · '+(n.si+n.no?pct(n.si/(n.si+n.no)):'pendiente'));
  v.forEach(x=>{const f=el('div','','f'),t=x.legs?x.tipo+' (cuota total '+cq(x.legs.reduce((a,y)=>a*y.p,1))+'): '+x.legs.map(y=>est[y.res]+' '+conCuota(y.partido+', '+y.m,y)).join(' | '):conCuota(x.tipo+': '+x.partido+', '+x.m,x);
   const b=el('a',est[R(x)]);b.href='#';b.title='Marcar o quitar anulado';
   b.onclick=e=>{e.preventDefault();anul=anul.includes(x.id)?anul.filter(i=>i!=x.id):[...anul,x.id];try{localStorage.setItem('anulados',JSON.stringify(anul))}catch(e){}verHist()};
   f.append(el('span',t),b);d.append(f)});
  d.append(el('h3','Resumen del día'));resumen(d,v);cuerpo.append(d)})}
verHist();hi.append(el('small','🟢 salió, 🔴 no salió, 🟡 anulado, ⚪ pendiente. Toca el círculo para marcar un anulado.'),cuerpo);app.append(hi);
const sug=plegable('Sugerencias para Markov','Se guardan en este teléfono','son');
const txt=el('textarea'),ok=el('button','Guardar sugerencia'),lista=el('div'),copiar=el('button','Copiar todas'),aviso=el('small');
txt.rows=3;txt.placeholder='Escribe tu idea';
let ideas=[];try{ideas=JSON.parse(localStorage.getItem('sugerencias'))||[]}catch(e){}
const guardar=()=>{try{localStorage.setItem('sugerencias',JSON.stringify(ideas));aviso.textContent=''}catch(e){aviso.textContent='Este navegador no dejó guardar. Copia tus ideas antes de salir.'}};
function pintar(){lista.replaceChildren();ideas.forEach((t,i)=>{const f=el('div','','f'),x=el('a','Borrar','b');x.href='#';
 x.onclick=e=>{e.preventDefault();ideas.splice(i,1);guardar();pintar()};f.append(el('span',t),x);lista.append(f)})}
ok.onclick=()=>{const t=txt.value.trim();if(!t)return;ideas.push(t);txt.value='';guardar();pintar()};
copiar.onclick=async()=>{const m='Sugerencias para El caldero de Markov:\\n- '+ideas.join('\\n- ');
 try{await navigator.clipboard.writeText(m);copiar.textContent='Copiadas, pégalas en el chat'}catch(e){prompt('Copia este texto',m)}};
pintar();sug.append(txt,ok,aviso,lista,copiar);app.append(sug);
</script></body></html>"""

def main():
    ahora = datetime.now(CO)
    ini = ahora.year if ahora.month >= 8 else ahora.year - 1
    temporada = f"{ini % 100:02d}{(ini + 1) % 100:02d}"
    jugados = [r for r in bajar(f"{BASE}mmz4281/{temporada}/E0.csv") if r.get("FTHG") not in (None, "")]
    try: previos = bajar(f"{BASE}mmz4281/{(ini - 1) % 100:02d}{ini % 100:02d}/E0.csv")
    except Exception as e: print("Sin temporada anterior:", e); previos = []
    partidos = calcular(jugados, bajar(f"{BASE}fixtures.csv"), ahora, previos)
    info = plantillas()
    for p in partidos:
        p["contexto"] = contexto(jugados, (p["local"], p["visita"]))
        p["jugadores"] = jugadores(p, info)
        p["equipos"] = [{"n": e, "bajas": info.get(e, {}).get("bajas"), "once": info.get(e, {}).get("once"),
                         "dt": PERFILES.get(e), "news": titulares(e, ahora)} for e in (p["local"], p["visita"])]
    soñadoras, usados = [], set()
    for nombre, meta in (("Sueño ligero", 3), ("Sueño medio", 4), ("Sueño pesado", 5)):
        picks = sonadora(partidos, meta, usados)
        usados.update((x["partido"], x["iso"], x["m"]) for x in picks)
        soñadoras.append({"nombre": nombre, "meta": meta, "picks": picks})
    hasta = max((datetime.strptime(r["Date"], "%d/%m/%Y") for r in jugados), default=None)
    datos = {"act": ahora.strftime("%d/%m %I:%M %p"), "hasta": hasta.strftime("%d/%m/%Y") if hasta else "sin datos",
             "perfiles": PERFILES_FECHA, "partidos": partidos, "son": soñadoras,
             "hist": historial(partidos, soñadoras, jugados, ahora)}
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(PAGINA.replace("__DATOS__", json.dumps(datos).replace("<", "\\u003c")))
    print(len(partidos), "partidos")

if __name__ == "__main__":
    main()
