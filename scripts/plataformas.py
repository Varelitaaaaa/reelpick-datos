#!/usr/bin/env python3
"""Reelpick · catálogo de plataformas de España con la Streaming Availability API v4 (RapidAPI).

Necesita SA_KEY (sin ella avisa y sale sin tocar nada). SA_MAX_REQ limita las peticiones por ejecución (900).
Fase 1: recorrido completo (películas y series) por tandas, reanudable con scripts/cache/sa_estado.json.
Fase 2: solo altas y bajas desde la última ejecución (/changes).
Genera scripts/cache/sa_catalogo.json (id -> show reducido) y fusiona en www/data/catalogo.json
(los items curados se conservan siempre; los de la API llevan "id" de la API, los curados "cN").
"""
import json, os, re, sys, time, unicodedata, urllib.request, urllib.parse, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAT = os.path.join(ROOT, "www/data/catalogo.json")
SA_CAT = os.path.join(ROOT, "scripts/cache/sa_catalogo.json")
ESTADO = os.path.join(ROOT, "scripts/cache/sa_estado.json")
HOST = "streaming-availability.p.rapidapi.com"
BASE = "https://" + HOST
CURADO = re.compile(r"c\d+$")  # ids de los items curados a mano; los de la API son imdb (tt...) o tmdb

# id de servicio de la API -> clave de la app (rent/buy van siempre a "alquiler")
SERV = {"netflix": "netflix", "prime": "prime", "disney": "disney", "hbo": "max", "max": "max", "apple": "apple",
        "mubi": "mubi", "movistar": "movistar", "filmin": "filmin", "skyshowtime": "skyshowtime",
        "atresplayer": "atresplayer", "rtve": "rtve"}
GEN = {"action": "accion", "adventure": "aventura", "animation": "animacion", "biography": "biografia",
       "comedy": "comedia", "crime": "crimen", "documentary": "documental", "drama": "drama", "fantasy": "fantasia",
       "history": "historica", "horror": "terror", "music": "musical", "musical": "musical", "mystery": "misterio",
       "romance": "romantica", "scifi": "cifi", "sport": "deportes", "thriller": "thriller", "war": "belico",
       "western": "western"}
TONO = {"terror": "m", "comedia": "r", "drama": "ll", "romantica": "a", "accion": "e", "aventura": "e",
        "thriller": "t", "crimen": "t", "misterio": "t", "documental": "p", "biografia": "p", "historica": "p",
        "cifi": "p", "fantasia": "e", "belico": "t", "musical": "r", "animacion": "r", "deportes": "e",
        "western": "e", "supervivencia": "t"}


class Cupo(Exception):
    pass


def norm(s): return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if c.isalnum())


def plataformas(show):
    out = set()
    for o in (show.get("streamingOptions") or {}).get("es", []):
        if o.get("type") in ("rent", "buy"): out.add("alquiler")
        elif (o.get("service") or {}).get("id") in SERV: out.add(SERV[o["service"]["id"]])
    return out


def convertir(show):
    """show v4 -> item reducido en formato de la app (+ id de la API)."""
    peli = show.get("showType") == "movie"
    g = [GEN[x["id"]] for x in show.get("genres", []) if x.get("id") in GEN]
    g = list(dict.fromkeys(g))[:3]
    tn = list(dict.fromkeys(TONO[x] for x in g if x in TONO))[:3] or ["p"]
    r = show.get("rating") or 0
    # shortcut: la API v4 no da idioma original fiable; sin originalLanguage todo es "ot". Mejorar si la API lo añade.
    lg = show.get("originalLanguage") or ""
    return {"id": show["id"], "t": show.get("title") or show.get("originalTitle") or "", "k": "p" if peli else "s",
            "y": show.get("releaseYear") if peli else show.get("firstAirYear"),
            "d": show.get("runtime") if peli else show.get("seasonCount"), "g": g, "tn": tn,
            "l": lg if lg in ("es", "en") else "ot", "pop": 3 if r >= 75 else 2 if r >= 60 else 1,
            "s": (show.get("overview") or "")[:220], "p": sorted(plataformas(show))}


def fusionar(curados, sa):
    """Curados intactos (p actualizado si coincide título+año con la API; 'cine' se conserva) + resto de la API."""
    idx = {(norm(v["t"]), v["k"], v["y"]): v for v in sa.values()}
    usados, items = set(), []
    for x in curados:
        x = dict(x)
        v = idx.get((norm(x["t"]), x["k"], x["y"]))
        if v:
            usados.add(v["id"])
            x["p"] = sorted(set(v["p"]) | ({"cine"} & set(x["p"])))
        items.append(x)
    return items + [v for k, v in sa.items() if k not in usados and v["p"] and v["t"] and v["y"]]


class Api:
    def __init__(self, key, maxreq):
        self.key, self.left = key, maxreq

    def get(self, path, **params):
        if self.left <= 0: raise Cupo("límite SA_MAX_REQ")
        self.left -= 1
        q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        req = urllib.request.Request(f"{BASE}{path}?{q}", headers={
            "X-RapidAPI-Key": self.key, "X-RapidAPI-Host": HOST, "User-Agent": "ReelpickPlataformas/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429: raise Cupo("HTTP 429, cupo agotado")
            raise


def cargar(f, defecto):
    return json.load(open(f, encoding="utf8")) if os.path.exists(f) else defecto


def guardar(f, d):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    json.dump(d, open(f, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"))


def recorrer(api, path, st, params):
    """Pagina con cursor guardado en st['cursor'] (reanudable)."""
    while True:
        r = api.get(path, cursor=st.get("cursor"), **params)
        yield r
        st["cursor"] = r.get("nextCursor") if r.get("hasMore") else None
        guardar(ESTADO, st)
        if not st["cursor"]: return


def trabajar(api, st, sa):
    pais = api.get("/countries/es")
    libres = [s["id"] for s in pais.get("services", []) if s["id"] not in SERV]
    print("Servicios en ES sin mapear (se ignoran salvo alquiler):", libres)
    cats = ",".join(s["id"] for s in pais.get("services", []) if s["id"] in SERV)
    base = {"country": "es", "catalogs": cats, "output_language": "es"}
    if st["fase"] in ("movie", "series"):
        st.setdefault("inicio", int(time.time()))
        for tipo in ("movie", "series"):
            if st["fase"] != tipo: continue
            for r in recorrer(api, "/shows/search/filters", st, dict(base, show_type=tipo, order_by="popularity_1year")):
                for s in r.get("shows", []): sa[s["id"]] = convertir(s)
            st["fase"] = "series" if tipo == "movie" else "cambios"
            if tipo == "series": st["desde"] = st["inicio"]
            guardar(ESTADO, st)
            print("Recorrido", tipo, "completo:", len(sa), "shows")
        if st["fase"] != "cambios": return
    st.setdefault("hasta", int(time.time()))
    for tipo in ("new", "removed"):
        if st.get("tipo", "new") != tipo: continue
        st["tipo"] = tipo
        for r in recorrer(api, "/changes", st, dict(base, change_type=tipo, item_type="show", **{"from": st["desde"]})):
            for c in r.get("changes", []):
                sid = c.get("showId")
                if tipo == "new" and sid in r.get("shows", {}):
                    nuevo = convertir(r["shows"][sid])
                    nuevo["p"] = sorted(set(nuevo["p"]) | set(sa.get(sid, {}).get("p", [])))
                    sa[sid] = nuevo
                elif tipo == "removed" and sid in sa:
                    sv = c.get("service")
                    sv = sv.get("id") if isinstance(sv, dict) else sv
                    # shortcut: si la baja no indica tipo (rent/buy) se quita la plataforma; revisar con datos reales
                    clave = "alquiler" if c.get("streamingType") in ("rent", "buy") else SERV.get(sv)
                    sa[sid]["p"] = [p for p in sa[sid]["p"] if p != clave]
                    if not sa[sid]["p"]: del sa[sid]
        st["tipo"] = "removed" if tipo == "new" else "new"
        st["cursor"] = None
    st["desde"], st["tipo"] = st.pop("hasta"), "new"
    guardar(ESTADO, st)


def main():
    key = os.environ.get("SA_KEY")
    if not key:
        print("SA_KEY no definida: no se hace nada."); return
    maxreq = int(os.environ.get("SA_MAX_REQ") or 900)
    api = Api(key, maxreq)
    st = cargar(ESTADO, {"fase": "movie", "cursor": None})
    sa = cargar(SA_CAT, {})
    try:
        trabajar(api, st, sa)
    except Cupo as e:
        print("Parada limpia:", e, "· estado guardado para reanudar")
    guardar(SA_CAT, sa)
    cat = json.load(open(CAT, encoding="utf8"))
    cat["items"] = fusionar([x for x in cat["items"] if CURADO.match(str(x.get("id", "c0")))], sa)
    guardar(CAT, cat)
    print("Catálogo:", len(cat["items"]), "items ·", len(sa), "de la API ·", maxreq - api.left, "peticiones")


def _test():
    show = {"itemType": "show", "showType": "movie", "id": "tt0111161", "title": "Cadena perpetua", "overview": "x" * 300,
            "releaseYear": 1994, "runtime": 142, "rating": 93, "genres": [{"id": "drama", "name": "Drama"}, {"id": "crime", "name": "Crimen"}],
            "streamingOptions": {"es": [{"service": {"id": "netflix"}, "type": "subscription"},
                                         {"service": {"id": "hbo"}, "type": "addon"},
                                         {"service": {"id": "apple"}, "type": "rent"},
                                         {"service": {"id": "plex"}, "type": "free"}], "fr": [{"service": {"id": "mubi"}, "type": "subscription"}]}}
    v = convertir(show)
    assert v["p"] == ["alquiler", "max", "netflix"] and v["pop"] == 3 and len(v["s"]) == 220 and v["g"] == ["drama", "crimen"]
    assert v["tn"] == ["ll", "t"] and v["k"] == "p" and v["d"] == 142 and v["l"] == "ot"
    cur = [{"id": "c0", "t": "Cadena Perpetua", "y": 1994, "k": "p", "p": ["cine"]}, {"id": "c1", "t": "Otra", "y": 2000, "k": "p", "p": ["disney"]}]
    items = fusionar(cur, {v["id"]: v, "tt2": dict(v, id="tt2", t="Nueva", p=["mubi"])})
    assert [x["id"] for x in items] == ["c0", "c1", "tt2"] and items[0]["p"] == ["alquiler", "cine", "max", "netflix"] and items[1]["p"] == ["disney"]


if __name__ == "__main__":
    _test()
    main()
