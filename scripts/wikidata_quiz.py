#!/usr/bin/env python3
"""Reelpick · generador de quizzes a partir de Wikidata (datos CC0, uso comercial permitido).

Genera www/data/quiz_auto.json con:
  peliculas: {clave: [[nivel, pregunta, opciones|{n,u}, curiosidad], ...]}  (clave = título en minúsculas del catálogo)
  cinefilo:  [[nivel, pregunta, opciones|{n,u}, curiosidad, [etiquetas]], ...]
Las opciones tipo test llevan la correcta en primer lugar; la app las baraja.
Las numéricas ({n: valor, u: unidad}) se juegan a «quién se acerca más».
Solo se usan hechos que están en Wikidata; si falta un dato, no se inventa la pregunta.
"""
import json, os, re, sys, time, random, hashlib, datetime, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAT = os.path.join(ROOT, "www/data/catalogo.json")
OUT = os.path.join(ROOT, "www/data/quiz_auto.json")
CACHE = os.path.join(ROOT, "scripts/cache/wikidata_ids.json")
UA = "ReelpickQuiz/1.0 (https://github.com/Varelitaaaaa/Reelpick-app; generador de quizzes)"
API = "https://www.wikidata.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
LIGHT = "--light" in sys.argv  # pruebas rápidas


def http(url, params=None, post=None, tries=6):
    for i in range(tries):
        try:
            if post is not None:
                req = urllib.request.Request(url, data=urllib.parse.urlencode(post).encode(),
                    headers={"User-Agent": UA, "Accept": "application/sparql-results+json",
                             "Content-Type": "application/x-www-form-urlencoded"})
            else:
                req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                    headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except Exception as e:
            print("  reintento", i + 1, url[:40], type(e).__name__, str(e)[:160], flush=True)
            ra = getattr(e, "headers", None) and e.headers.get("Retry-After")
            time.sleep(int(ra) + 2 if ra and ra.isdigit() else (30 if "429" in str(e) else 5) * (i + 1))
    raise RuntimeError("Sin respuesta de " + url)


API_ERR = [0]
def api(**p):
    p.update(format="json")
    time.sleep(0.1)
    r = http(API, p)
    if "error" in r:
        API_ERR[0] += 1
        if API_ERR[0] <= 5: print("  error API:", json.dumps(r["error"])[:300], flush=True)
    return r


def sparql(q):
    time.sleep(0.6)
    return http(SPARQL, post={"query": q, "format": "json"})["results"]["bindings"]


QID = re.compile(r"^Q\d+$")
def qid(uri): return uri.rsplit("/", 1)[-1]
def ok_label(s): return bool(s) and not QID.match(s) and len(s) < 90
def year_of(s):
    m = re.match(r"^-?(\d{4})-", s or "")
    return int(m.group(1)) if m else None


def values(ids):
    return " ".join("wd:" + i for i in ids)


def batched(ids, n=120):
    ids = list(ids)
    for b in range(0, len(ids), n):
        yield ids[b:b + n]


# ---------- 1. Emparejar el catálogo con Wikidata ----------
FILMISH = {"Q11424", "Q202866", "Q24869", "Q506240", "Q5398426", "Q1259759", "Q526877", "Q581714",
           "Q117467246", "Q63952888", "Q20650540", "Q93204", "Q229390", "Q24862", "Q17517379",
           "Q3464665", "Q2431196", "Q431289", "Q13593818", "Q1261214", "Q15416", "Q336144"}


def match_catalog(items):
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    todo = [x for x in items if x["t"].lower() not in cache]
    if LIGHT: todo = todo[:40]
    print("Catálogo:", len(items), "títulos ·", len(todo), "por emparejar")
    cand = {}
    for x in todo:
        found = []
        variants = [x["t"]]
        if ":" in x["t"]: variants.append(x["t"].split(":")[0].strip())
        for v in variants:
            for lang in ("es", "en"):
                r = api(action="wbsearchentities", search=v, language=lang, uselang="es", type="item", limit=8)
                found += [s["id"] for s in r.get("search", [])]
            if found: break
        cand[x["t"].lower()] = list(dict.fromkeys(found))
        if len(cand) % 50 == 0: print("  buscados", len(cand), flush=True)
    allc = sorted({c for l in cand.values() for c in l})
    info = {}
    for b in batched(allc, 150):
        q = f"""SELECT ?c ?t ?d ?s ?dir WHERE {{ VALUES ?c {{ {values(b)} }}
          OPTIONAL {{ ?c wdt:P31 ?t }} OPTIONAL {{ ?c wdt:P577 ?d }} OPTIONAL {{ ?c wdt:P580 ?s }} OPTIONAL {{ ?c wdt:P57 ?dir }} }}"""
        for r in sparql(q):
            c = qid(r["c"]["value"]); e = info.setdefault(c, {"t": set(), "y": set(), "dir": False})
            if "t" in r: e["t"].add(qid(r["t"]["value"]))
            for k in ("d", "s"):
                if k in r:
                    y = year_of(r[k]["value"])
                    if y: e["y"].add(y)
            if "dir" in r: e["dir"] = True
    if todo:
        x0 = todo[0]; print("  ejemplo:", x0["t"], x0["y"], cand.get(x0["t"].lower()), [(c, info.get(c)) for c in cand.get(x0["t"].lower(), [])[:3]])
    for x in todo:
        k = x["t"].lower(); best = None
        for c in cand[k]:
            e = info.get(c)
            if not e: continue
            filmish = bool(e["t"] & FILMISH) or e["dir"]
            yok = any(abs(y - x["y"]) <= 1 for y in e["y"])
            if filmish and yok: best = c; break
        cache[k] = best
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(cache, open(CACHE, "w"), ensure_ascii=False, indent=0, sort_keys=True)
    hit = sum(1 for x in items if cache.get(x["t"].lower()))
    print("Emparejados:", hit, "de", len(items))
    return cache


# ---------- 2. Hechos de cada obra ----------
ITEM_PROPS = {"P57": "dir", "P170": "creador", "P86": "musica", "P58": "guion", "P344": "foto", "P1040": "montaje",
              "P915": "rodaje", "P840": "lugar", "P272": "productora", "P495": "pais", "P144": "basada",
              "P449": "cadena", "P136": "genero", "P31": "tipo"}


def facts(ids):
    F = {i: {"y": None, "fin": None} for i in ids}
    ids = list(ids)
    for P, name in ITEM_PROPS.items():
        for b in batched(ids):
            q = f"""SELECT ?f ?v ?vLabel WHERE {{ VALUES ?f {{ {values(b)} }} ?f wdt:{P} ?v .
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en". }} }}"""
            for r in sparql(q):
                f = qid(r["f"]["value"]); v = qid(r["v"]["value"]); l = r.get("vLabel", {}).get("value", "")
                F[f].setdefault(name, [])
                if (v, l) not in F[f][name]: F[f][name].append((v, l))
        print("  ", name, "ok", flush=True)
    for b in batched(ids):  # reparto con popularidad para quedarnos con las caras conocidas
        q = f"""SELECT ?f ?v ?vLabel ?sl WHERE {{ VALUES ?f {{ {values(b)} }} ?f wdt:P161 ?v . ?v wikibase:sitelinks ?sl .
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en". }} }}"""
        for r in sparql(q):
            f = qid(r["f"]["value"])
            F[f].setdefault("reparto", []).append((qid(r["v"]["value"]), r.get("vLabel", {}).get("value", ""), int(r["sl"]["value"])))
    for f in F:
        if "reparto" in F[f]:
            seen = set(); rep = []
            for t in sorted(F[f]["reparto"], key=lambda t: -t[2]):
                if t[0] not in seen and ok_label(t[1]): seen.add(t[0]); rep.append(t)
            F[f]["reparto"] = rep
    for b in batched(ids):
        q = f"""SELECT ?f ?d ?s ?e ?dur ?tor ?temp ?eps ?sl ?fl WHERE {{ VALUES ?f {{ {values(b)} }}
          OPTIONAL {{ ?f wdt:P577 ?d }} OPTIONAL {{ ?f wdt:P580 ?s }} OPTIONAL {{ ?f wdt:P582 ?e }}
          OPTIONAL {{ ?f p:P2047 ?ds . ?ds psv:P2047 ?dn . ?dn wikibase:quantityAmount ?dur ; wikibase:quantityUnit wd:Q7727 }}
          OPTIONAL {{ ?f wdt:P1476 ?tor }} OPTIONAL {{ ?f wdt:P2437 ?temp }} OPTIONAL {{ ?f wdt:P1113 ?eps }}
          OPTIONAL {{ ?f wikibase:sitelinks ?sl }} OPTIONAL {{ ?f rdfs:label ?fl FILTER(lang(?fl)="es") }} }}"""
        for r in sparql(q):
            f = qid(r["f"]["value"]); e = F[f]
            for k in ("d", "s"):
                if k in r:
                    y = year_of(r[k]["value"])
                    if y and (e["y"] is None or y < e["y"]): e["y"] = y
            if "e" in r: e["fin"] = year_of(r["e"]["value"])
            if "dur" in r: e.setdefault("dur", set()).add(round(float(r["dur"]["value"])))
            if "tor" in r: e.setdefault("tor", set()).add(r["tor"]["value"])
            if "temp" in r: e.setdefault("temp", set()).add(int(float(r["temp"]["value"])))
            if "eps" in r: e.setdefault("eps", set()).add(int(float(r["eps"]["value"])))
            if "sl" in r: e["sl"] = int(r["sl"]["value"])
            if "fl" in r: e["es"] = r["fl"]["value"]
    for P, name in (("P2130", "coste"), ("P2142", "taquilla")):
        for b in batched(ids):
            q = f"""SELECT ?f ?amt ?unit ?place WHERE {{ VALUES ?f {{ {values(b)} }} ?f p:{P} ?st . ?st psv:{P} ?n .
              ?n wikibase:quantityAmount ?amt ; wikibase:quantityUnit ?unit . OPTIONAL {{ ?st pq:P3005 ?place }}
              FILTER NOT EXISTS {{ ?st wikibase:rank wikibase:DeprecatedRank }} }}"""
            for r in sparql(q):
                F[qid(r["f"]["value"])].setdefault(name, []).append(
                    (float(r["amt"]["value"]), qid(r["unit"]["value"]), qid(r["place"]["value"]) if "place" in r else None))
    for P, name in (("P166", "gano"), ("P1411", "nominada")):
        for b in batched(ids):
            q = f"""SELECT ?f ?a ?es WHERE {{ VALUES ?f {{ {values(b)} }} ?f wdt:{P} ?a .
              ?a rdfs:label ?en FILTER(lang(?en)="en" && STRSTARTS(?en, "Academy Award for"))
              OPTIONAL {{ ?a rdfs:label ?es FILTER(lang(?es)="es") }} }}"""
            for r in sparql(q):
                f = qid(r["f"]["value"]); a = qid(r["a"]["value"]); es = r.get("es", {}).get("value", "")
                F[f].setdefault(name, {})[a] = es
    for b in batched(ids):  # año de nacimiento del director (solo si dirige una persona)
        q = f"""SELECT ?f ?d ?b WHERE {{ VALUES ?f {{ {values(b)} }} ?f wdt:P57 ?d . ?d wdt:P569 ?b }}"""
        for r in sparql(q):
            F[qid(r["f"]["value"])].setdefault("nac", {})[qid(r["d"]["value"])] = year_of(r["b"]["value"])
    basadas = {v for e in F.values() for v, _ in e.get("basada", [])}
    autores = {}
    for b in batched(basadas):
        q = f"""SELECT ?w ?a ?aLabel WHERE {{ VALUES ?w {{ {values(b)} }} ?w wdt:P50 ?a .
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en". }} }}"""
        for r in sparql(q):
            autores.setdefault(qid(r["w"]["value"]), []).append(r.get("aLabel", {}).get("value", ""))
    for e in F.values():
        e["autor"] = [(w, a) for w, l in e.get("basada", []) for a in autores.get(w, []) if ok_label(a)]
    return F


WORLD = "Q13780930"  # «todo el mundo» como ámbito de la taquilla
USD = "Q4917"
def money(e, name):
    vals = [v for v in e.get(name, []) if v[1] == USD]
    if name == "taquilla": vals = [v for v in vals if v[2] == WORLD]
    else: vals = [v for v in vals if v[2] is None]
    amounts = sorted({round(v[0]) for v in vals})
    if len(amounts) != 1 or amounts[0] < 100000: return None
    m = amounts[0] / 1e6
    return round(m) if m >= 10 else round(m, 1)


def one(s):
    return next(iter(s)) if s and len(s) == 1 else None


def lab(lst):
    return [l for _, l in lst if ok_label(l)]


def y_txt(n):
    return str(n)


# ---------- 3. Preguntas de cada peli del catálogo ----------
TV = {"Q5398426", "Q1259759", "Q526877", "Q581714", "Q117467246", "Q63952888", "Q15416"}


def film_questions(x, e, pools, rnd):
    T = x["t"]; serie = x["k"] == "s"
    C = []  # (nivel, clave, pregunta, opciones, curiosidad)

    def mc(lvl, key, q, correct, own, pool, dato):
        dist = [p for p in pools.get(pool, []) if p not in own and p != correct]
        if len(dist) < 3: return
        C.append((lvl, key, q, [correct] + rnd.sample(dist, 3), dato))

    if e["y"]:
        C.append((1, "año", f"¿En qué año se estrenó «{T}»?", {"n": e["y"], "u": "año"}, f"Se estrenó en {e['y']}."))
    d = lab(e.get("dir", [])); cr = lab(e.get("creador", []))
    if serie and cr:
        mc(2, "dir", f"¿Quién creó «{T}»?", cr[0], cr, "creador", f"La creó {', '.join(cr[:2])}.")
    elif d:
        mc(2, "dir", f"¿Quién dirigió «{T}»?", d[0], d, "dir", f"La dirigió {' y '.join(d[:2])}.")
    rep = [r[1] for r in e.get("reparto", []) if r[1] not in d and r[1] not in cr]
    if rep:
        mc(2, "rep1", f"¿Cuál de estos intérpretes sale en «{T}»?", rep[0], rep, "reparto",
           f"En el reparto está {rep[0]}.")
    if len(rep) >= 4:
        outsiders = [p for p in pools.get("reparto", []) if p not in rep]
        if outsiders:
            C.append((4, "rep2", f"Trampa: ¿cuál de estos intérpretes NO sale en «{T}»?",
                      [rnd.choice(outsiders)] + rep[1:4], f"Salen, entre otros, {rep[1]}, {rep[2]} y {rep[3]}."))
    pa = lab(e.get("pais", []))
    if pa:
        mc(3, "pais", f"¿Cuál de estos países participa en la producción de «{T}»?", pa[0], pa, "pais",
           f"Es una producción de {', '.join(pa[:3])}.")
    if serie:
        ca = lab(e.get("cadena", []))
        if ca: mc(3, "cadena", f"¿Dónde se estrenó originalmente «{T}»?", ca[0], ca, "cadena", f"Se estrenó en {ca[0]}.")
    tor = one(e.get("tor"))
    if tor and tor.lower() != T.lower() and pools.get("tor"):
        mc(4, "tor", f"¿Cuál es el título original de «{T}»?", tor, {tor}, "tor", f"Su título original es «{tor}».")
    lu = lab(e.get("lugar", []))
    if lu: mc(4, "lugar", f"¿Dónde transcurre «{T}»?", lu[0], lu, "lugar", f"La historia transcurre en {lu[0]}.")
    if not serie:
        dur = one(e.get("dur"))
        if dur and 40 <= dur <= 400:
            C.append((5, "dur", f"¿Cuánto dura «{T}», en minutos?", {"n": dur, "u": "minutos"}, f"Dura {dur} minutos."))
    elif e.get("fin"):
        t = one(e.get("temp")); ep = one(e.get("eps"))
        if t: C.append((5, "temp", f"¿Cuántas temporadas tiene «{T}»?", {"n": t, "u": "temporadas"}, f"Tiene {t} temporadas."))
        if ep: C.append((8, "eps", f"¿Cuántos episodios tiene «{T}» en total?", {"n": ep, "u": "episodios"}, f"Tiene {ep} episodios en total."))
    ba = [b for b in lab(e.get("basada", [])) if b.lower() != T.lower()]
    if ba:
        mc(5, "basada", f"«{T}» está basada en…", f"«{ba[0]}»", {f"«{b}»" for b in ba}, "basada",
           f"Está basada en «{ba[0]}».")
    au = [a for _, a in e.get("autor", [])]
    au = [a for a in au if a not in cr and a not in d]
    if au and ba:
        mc(7, "autor", f"¿Quién escribió la obra original en la que se basa «{T}»?", au[0], au, "autor",
           f"La obra original es de {au[0]}.")
    mu = lab(e.get("musica", []))
    if mu: mc(6, "musica", f"¿Quién compuso la música de «{T}»?", mu[0], mu, "musica", f"La música es de {' y '.join(mu[:2])}.")
    osc = {a: l for a, l in e.get("gano", {}).items() if ok_label(l)}
    if osc:
        own = set(osc.values()) | {l for l in e.get("nominada", {}).values()}
        first = sorted(osc.values())[0]
        mc(6, "oscar", f"¿Cuál de estos Óscar ganó «{T}»?", first, own, "oscar",
           f"Ganó, entre otros, el {first}." if len(osc) > 1 else f"Ganó el {first}.")
    gu = lab(e.get("guion", []))
    if gu and set(gu) != set(d): mc(7, "guion", f"¿Quién firma el guion de «{T}»?", gu[0], set(gu) | set(d), "guion",
                                    f"El guion es de {' y '.join(gu[:2])}.")
    ro = lab(e.get("rodaje", []))
    if ro: mc(7, "rodaje", f"¿Dónde se rodó parte de «{T}»?", ro[0], ro, "rodaje", f"Se rodó, entre otros sitios, en {ro[0]}.")
    pr = lab(e.get("productora", []))
    if pr: mc(8, "productora", f"¿Qué productora está detrás de «{T}»?", pr[0], pr, "productora", f"La produjo {pr[0]}.")
    co = money(e, "coste")
    if co: C.append((8, "coste", f"¿Cuánto costó hacer «{T}», en millones de dólares?", {"n": co, "u": "millones de $"},
                     f"Costó unos {co} millones de dólares."))
    fo = lab(e.get("foto", []))
    if fo: mc(9, "foto", f"¿Quién se encargó de la fotografía de «{T}»?", fo[0], fo, "foto", f"La fotografía es de {fo[0]}.")
    ta = money(e, "taquilla")
    if ta: C.append((9, "taquilla", f"¿Cuánto recaudó «{T}» en todo el mundo, en millones de dólares?",
                     {"n": ta, "u": "millones de $"}, f"Recaudó unos {ta} millones de dólares en todo el mundo."))
    mo = lab(e.get("montaje", []))
    if mo: mc(10, "montaje", f"¿Quién montó «{T}»?", mo[0], mo, "montaje", f"El montaje es de {mo[0]}.")
    nac = e.get("nac", {})
    if not serie and len(e.get("dir", [])) == 1 and len(nac) == 1 and d:
        by = next(iter(nac.values()))
        if by: C.append((10, "nac", f"¿En qué año nació {d[0]}, que dirigió «{T}»?", {"n": by, "u": "año"},
                         f"{d[0]} nació en {by}."))
    if len(C) < 6: return None
    # una por nivel en lo posible, luego relleno
    chosen = []; used = set()
    for L in range(1, 11):
        opts = [c for c in C if c[0] == L and c[1] not in used]
        if opts:
            c = rnd.choice(opts); chosen.append(c); used.add(c[1])
    rest = [c for c in C if c[1] not in used]
    rnd.shuffle(rest)
    for c in rest:
        if len(chosen) >= 10: break
        chosen.append(c); used.add(c[1])
    chosen.sort(key=lambda c: c[0])
    n = len(chosen); out = []
    later = [set(c[1] for c in chosen[i + 1:]) for i in range(n)]
    dichos = set()
    for i, (lvl, key, q, o, dato) in enumerate(chosen):
        # la curiosidad no puede chivar una respuesta que viene después
        cand = [c[4] for c in C if c[1] not in later[i] and c[1] != key]
        nuevos = [c for c in cand if c not in dichos]  # que la misma curiosidad no salga tres veces
        cur = rnd.choice(nuevos or cand) if cand else dato
        dichos.add(cur)
        level = i + 1 if n == 10 else max(1, round(1 + i * 9 / (n - 1)))
        out.append([level, q, o, cur])
    return out


def build_pools(F, keys=("dir", "creador", "musica", "guion", "foto", "montaje", "rodaje", "lugar", "productora", "pais", "cadena")):
    pools = {}
    for e in F.values():
        for k in keys:
            for l in lab(e.get(k, [])): pools.setdefault(k, set()).add(l)
        for r in e.get("reparto", [])[:6]: pools.setdefault("reparto", set()).add(r[1])
        for l in lab(e.get("basada", [])): pools.setdefault("basada", set()).add(f"«{l}»")
        for _, a in e.get("autor", []): pools.setdefault("autor", set()).add(a)
        for t in e.get("tor", []): pools.setdefault("tor", set()).add(t)
        for l in e.get("gano", {}).values():
            if ok_label(l): pools.setdefault("oscar", set()).add(l)
    cnt = {}
    for e in F.values():
        for l in set(lab(e.get("pais", []))): cnt[l] = cnt.get(l, 0) + 1
    if "pais" in pools: pools["pais"] = {p for p in pools["pais"] if cnt.get(p, 0) >= 5}
    return {k: sorted(v) for k, v in pools.items()}


# ---------- 4. Banco cinéfilo ----------
AWARD_IDS = {"Academy Award for Best Picture": "Q102427", "Palme d'Or": "Q179808", "Golden Lion": "Q209459",
             "Golden Bear": "Q154590"}
def find_award(en):
    q = AWARD_IDS.get(en)
    if q:
        rows = sparql(f"""SELECT ?l WHERE {{ wd:{q} rdfs:label ?l FILTER(lang(?l)="en") }}""")
        if rows and rows[0]["l"]["value"].lower() == en.lower(): return q
        print("  el id de", en, "no coincide:", rows[:1], flush=True)
    r = api(action="wbsearchentities", search=en, language="en", type="item", limit=5)
    for s in r.get("search", []):
        lab = s.get("label") or s.get("display", {}).get("label", {}).get("value", "")
        if lab.lower() == en.lower(): return s["id"]
    print("  búsqueda de premio sin resultado:", en, [x.get("label") for x in r.get("search", [])][:5], flush=True)
    return None


GEN = {"Q200092": "terror", "Q471839": "cifi", "Q157443": "comedia", "Q202866": "animacion", "Q581714": "animacion",
       "Q1054574": "romantica", "Q130232": "drama", "Q188473": "accion", "Q842256": "musical", "Q959790": "crimen",
       "Q2484376": "thriller", "Q172980": "western", "Q369747": "belico", "Q52162262": "documental", "Q93204": "documental"}


def base_level(sl):
    for i, t in enumerate((150, 115, 90, 70, 55, 44, 34, 24, 15)):
        if sl >= t: return i + 1
    return 10


def relevel(Q):
    """Reparte los niveles 1-10 por percentil de dificultad para que haya preguntas de todos los niveles."""
    order = sorted(range(len(Q)), key=lambda i: (Q[i][0], i))
    n = len(Q)
    for rank, i in enumerate(order):
        Q[i][0] = 1 + min(9, rank * 10 // max(1, n))
    return Q


def cinefilo(seed):
    rnd = random.Random(seed)
    lim = 300 if LIGHT else 1
    sets = {
        "pop": f"SELECT ?f ?sl WHERE {{ ?f wdt:P31 wd:Q11424 ; wikibase:sitelinks ?sl . FILTER(?sl >= 40) }} ORDER BY DESC(?sl) LIMIT {120 if LIGHT else 1800}",
        "es": f"SELECT ?f ?sl WHERE {{ ?f wdt:P31 wd:Q11424 ; wdt:P495 wd:Q29 ; wikibase:sitelinks ?sl . FILTER(?sl >= 10) }} ORDER BY DESC(?sl) LIMIT {40 if LIGHT else 500}",
        "anim": f"SELECT ?f ?sl WHERE {{ ?f wdt:P31 wd:Q202866 ; wikibase:sitelinks ?sl . FILTER(?sl >= 25) }} ORDER BY DESC(?sl) LIMIT {30 if LIGHT else 250}",
    }
    ids = {}
    for name, q in sets.items():
        for r in sparql(q):
            ids[qid(r["f"]["value"])] = int(r["sl"]["value"])
        print("Cinéfilo:", name, len(ids))
    awards = {}
    for key, en, es in (("oscar", "Academy Award for Best Picture", "el Óscar a la mejor película"),
                        ("palma", "Palme d'Or", "la Palma de Oro de Cannes"),
                        ("leon", "Golden Lion", "el León de Oro de Venecia"),
                        ("oso", "Golden Bear", "el Oso de Oro de Berlín"),
                        ("goya", "Goya Award for Best Film", "el Goya a la mejor película")):
        a = find_award(en)
        if not a: print("  sin premio", en); continue
        win = {}
        for r in sparql(f"""SELECT ?f ?sl WHERE {{ ?f wdt:P166 wd:{a} ; wikibase:sitelinks ?sl . }}"""):
            win[qid(r["f"]["value"])] = int(r["sl"]["value"])
        awards[key] = (es, win)
        for f, sl in win.items(): ids.setdefault(f, sl)
        print("  premio", key, len(win))
    F = facts(list(ids))
    for f, sl in ids.items(): F[f]["sl"] = F[f].get("sl") or sl
    films = {f: e for f, e in F.items() if ok_label(e.get("es", "")) and e.get("y")}
    pools = build_pools(films)
    title_pool = {}
    for f, e in films.items(): title_pool.setdefault(e["y"] // 10, []).append(f)
    Q = []

    def add(lvl, q, o, dato, tags):
        Q.append([max(1, min(10, lvl)), q, o, dato, sorted(set(tags))])

    def T(e): return f"«{e['es']}» ({e['y']})"
    for f, e in films.items():
        sl = e.get("sl", 10); b = base_level(sl); y = e["y"]
        tags = {f"d{y // 10 * 10}"}
        if y < 1970: tags.add("clasicos")
        if "Q29" in [v for v, _ in e.get("pais", [])]: tags.add("espana")
        for v, _ in e.get("genero", []) + e.get("tipo", []):
            if v in GEN: tags.add(GEN[v])
        d = lab(e.get("dir", []))
        extra = []
        if d: extra.append(f"La dirigió {' y '.join(d[:2])}.")
        mu = lab(e.get("musica", []))
        if mu: extra.append(f"La música es de {mu[0]}.")
        osc = [l for l in e.get("gano", {}).values() if ok_label(l)]
        if osc: extra.append(f"Ganó el {sorted(osc)[0]}." if len(osc) == 1 else f"Ganó, entre otros, el {sorted(osc)[0]}.")

        def cur(skip):
            c = [s for s in extra if skip not in s]
            return rnd.choice(c) if c else f"Se estrenó en {y}."
        if d:
            dist = [p for p in pools.get("dir", []) if p not in d]
            if len(dist) >= 3:
                add(b, f"¿Quién dirigió {T(e)}?", [d[0]] + rnd.sample(dist, 3), cur("dirigió"), tags | {"directores"})
        add(b + 1, f"¿En qué año se estrenó «{e['es']}»" + (f", de {d[0]}?" if d else "?"), {"n": y, "u": "año"},
            cur("Se estrenó"), tags)
        rep = [r[1] for r in e.get("reparto", [])[:3]]
        if rep and y // 10 in title_pool:
            others = [films[g]["es"] for g in title_pool[y // 10] if g != f and rep[0] not in [r[1] for r in films[g].get("reparto", [])]]
            if len(others) >= 3:
                add(b + 1, f"¿En cuál de estas películas actúa {rep[0]}?", [f"«{e['es']}»"] + [f"«{o}»" for o in rnd.sample(others, 3)],
                    cur("@@"), tags | {"actores"})
        if mu:
            dist = [p for p in pools.get("musica", []) if p not in mu]
            if len(dist) >= 3:
                add(b + 3, f"¿Quién compuso la música de {T(e)}?", [mu[0]] + rnd.sample(dist, 3), cur("música"), tags | {"musica"})
        au = [a for _, a in e.get("autor", [])]
        if au:
            dist = [p for p in pools.get("autor", []) if p not in au]
            if len(dist) >= 3:
                add(b + 3, f"¿Quién escribió la obra en la que se basa {T(e)}?", [au[0]] + rnd.sample(dist, 3), cur("@@"), tags | {"libros"})
        if osc:
            own = set(osc) | set(e.get("nominada", {}).values())
            dist = [p for p in pools.get("oscar", []) if p not in own]
            if len(dist) >= 3:
                add(b + 3, f"¿Cuál de estos Óscar ganó {T(e)}?", [sorted(osc)[0]] + rnd.sample(dist, 3), cur("Ganó"), tags | {"oscar"})
        pa = lab(e.get("pais", []))
        if pa and pa[0] not in ("Estados Unidos", "Estados Unidos de América"):
            dist = [p for p in pools.get("pais", []) if p not in pa]
            if len(dist) >= 3:
                add(b, f"¿De qué país es {T(e)}?", [pa[0]] + rnd.sample(dist, 3), cur("@@"), tags)
        nac = e.get("nac", {})
        if d and len(nac) == 1 and len(e.get("dir", [])) == 1:
            by = next(iter(nac.values()))
            if by and by > 1850: add(b + 4, f"¿En qué año nació {d[0]}?", {"n": by, "u": "año"}, f"Dirigió {T(e)}.", tags | {"directores"})
    for key, (es, win) in awards.items():
        wins = [f for f in win if f in films]
        for f in wins:
            e = films[f]; y = e["y"]
            near = [g for g in title_pool.get(y // 10, []) + title_pool.get(y // 10 + 1, []) + title_pool.get(y // 10 - 1, [])
                    if g not in win and g != f and abs(films[g]["y"] - y) <= 6]
            if len(near) < 3: continue
            tags = {"festivales" if key != "oscar" else "oscar", f"d{y // 10 * 10}"}
            if key == "goya": tags.add("espana")
            add(base_level(e.get("sl", 10)) + 2, f"¿Cuál de estas películas ganó {es}?",
                [f"«{e['es']}»"] + [f"«{films[g]['es']}»" for g in rnd.sample(near, 3)],
                f"«{e['es']}» es de {y}.", tags)
    # quitar duplicados exactos y mezclar respuestas iguales
    seen = set(); out = []
    for q in Q:
        if isinstance(q[2], list) and len(set(q[2])) < 4: continue
        k = q[1]
        if k in seen: continue
        seen.add(k); out.append(q)
    out = relevel(out)
    rnd.shuffle(out)
    print("Banco cinéfilo:", len(out), "preguntas")
    return out


from humanizar import humanizar


def main():
    items = json.load(open(CAT))["items"]
    # shortcut: con el catálogo grande de la API solo se hacen quizzes de los curados (id "cN") y los 600 de la API
    # con más pop (el orden del catálogo ya es por popularidad); subir el tope si el tiempo del workflow lo permite.
    es_cur = lambda x: re.fullmatch(r"c\d+", x.get("id", "c0"))
    items = [x for x in items if es_cur(x)] + sorted((x for x in items if not es_cur(x)), key=lambda x: -x["pop"])[:600]
    ids = match_catalog(items)
    have = {k: v for k, v in ids.items() if v}
    F = facts(sorted(set(have.values())))
    pools = build_pools(F)
    pel = {}
    for x in items:
        k = x["t"].lower(); w = have.get(k)
        if not w: continue
        rnd = random.Random(hashlib.md5((k + w).encode()).hexdigest())
        qs = film_questions(x, F[w], pools, rnd)
        if qs: pel[k] = qs
    print("Quizzes de catálogo:", len(pel), "de", len(items))
    prev = json.load(open(OUT)) if os.path.exists(OUT) else {}
    json.dump({"actualizado": datetime.date.today().isoformat(), "fuente": "Wikidata (CC0)", "peliculas": pel,
               "cinefilo": prev.get("cinefilo", [])}, open(OUT, "w"), ensure_ascii=False, separators=(",", ":"))
    cin = cinefilo(datetime.date.today().isoformat())
    data = humanizar({"actualizado": datetime.date.today().isoformat(), "fuente": "Wikidata (CC0)",
                      "peliculas": pel, "cinefilo": cin})
    json.dump(data, open(OUT, "w"), ensure_ascii=False, separators=(",", ":"))
    print("Escrito", OUT, os.path.getsize(OUT) // 1024, "KB")


if __name__ == "__main__":
    main()
