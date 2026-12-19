#!/usr/bin/env python3
"""Reelpick · cines de toda España desde OpenStreetMap (Overpass). Datos © OpenStreetMap contributors, ODbL.

Regenera www/data/cines.json fusionando con los cines que ya había (no se pierde ninguno).
Formato: {"actualizado","fuente","provincias": {provincia: [{n, m, t, web?, lat?, lon?}]}}
  n=nombre, m=municipio, t=tipo (m multicine, a cine de autor/local, f filmoteca)
"""
import json, os, re, sys, time, datetime, unicodedata, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "www/data/cines.json")
URLS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
UA = "ReelpickCines/1.0 (https://github.com/Varelitaaaaa/reelpick-datos)"

QUERY = """[out:json][timeout:600];
area["ISO3166-1"="ES"][admin_level=2]->.es;
(rel(area.es)["boundary"="administrative"]["admin_level"="6"];
 rel(area.es)["boundary"="administrative"]["admin_level"="4"]["name"~"^(Ceuta|Melilla)$"];)->.r;
.r map_to_area->.prov;
foreach.prov->.p(
  .p out tags;
  nwr(area.p)["amenity"="cinema"];
  out center tags;
);"""

# Nombre OSM -> nombre que usa la app (donde difieren; el resto se conserva tal cual)
ALIAS = {"Alacant / Alicante": "Alicante", "Alacant": "Alicante", "Castelló / Castellón": "Castellón",
         "València / Valencia": "Valencia", "Valencia / València": "Valencia", "Castellón / Castelló": "Castellón",
         "Alicante / Alacant": "Alicante", "Asturias": "Asturias", "Principado de Asturias": "Asturias",
         "Islas Baleares": "Illes Balears", "Balears": "Illes Balears", "Illes Balears / Islas Baleares": "Illes Balears",
         "Comunidad de Madrid": "Madrid", "Región de Murcia": "Murcia", "Comunidad Foral de Navarra": "Navarra",
         "Nafarroa": "Navarra", "Navarra / Nafarroa": "Navarra", "Cantabria": "Cantabria",
         "Álava": "Araba/Álava", "Araba / Álava": "Araba/Álava", "Álava / Araba": "Araba/Álava", "Araba": "Araba/Álava",
         "Vizcaya": "Bizkaia", "Guipúzcoa": "Gipuzkoa", "Gerona": "Girona", "Lérida": "Lleida", "La Coruña": "A Coruña",
         "Orense": "Ourense", "Ceuta": "Ceuta", "Melilla": "Melilla", "Las Palmas": "Las Palmas",
         "Santa Cruz de Tenerife": "Santa Cruz de Tenerife", "La Rioja": "La Rioja"}
MULTI = re.compile(r"cinesa|yelmo|kin[eé]polis|ocine|mulaci[oó]n|cin[eé]polis|multicines|multicine|odeon|cinemark|cinepolis|mk2|artesiete|cines? (?:el|la|los|las)? ?(?:centro|plaza)|parquesur|abc ", re.I)
AUTOR = re.compile(r"filmoteca|filmot[eè]ca", re.I)


def norm(s): return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if c.isalnum())


def fetch():
    body = urllib.parse.urlencode({"data": QUERY}).encode()
    for i in range(6):
        for u in URLS:
            try:
                req = urllib.request.Request(u, data=body, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=700) as r:
                    return json.load(r)["elements"]
            except Exception as e:
                print("  reintento", i + 1, u[:30], type(e).__name__, str(e)[:120], flush=True)
                time.sleep(20 * (i + 1))
    raise RuntimeError("Overpass sin respuesta")


def parse(elements, known):
    """Secuencia: elemento 'area' (provincia) seguido de sus cines. known: nombres de provincia actuales."""
    kn = {norm(k): k for k in known}
    out, prov = {}, None
    for e in elements:
        t = e.get("tags", {})
        if e["type"] == "area":
            raw = t.get("name", "")
            prov = ALIAS.get(raw) or kn.get(norm(raw)) or kn.get(norm(re.split(r"\s*/\s*", raw)[0])) or raw
            out.setdefault(prov, [])
            continue
        n = t.get("name") or t.get("operator") or t.get("brand")
        if not n or prov is None: continue
        c = {"n": n, "m": t.get("addr:city") or t.get("addr:town") or t.get("addr:village") or "",
             "t": "f" if AUTOR.search(n) else ("m" if MULTI.search(n) else "a")}
        w = t.get("website") or t.get("contact:website")
        if w: c["web"] = w
        ce = e.get("center") or e
        if "lat" in ce: c["lat"], c["lon"] = round(ce["lat"], 5), round(ce["lon"], 5)
        out[prov].append(c)
    return out


def merge(old, new):
    """OSM manda en datos nuevos; el cine antiguo se conserva (con su tipo curado) si OSM no lo trae."""
    res = {}
    for p in sorted(set(old) | set(new), key=norm):
        lst = [dict(c) for c in new.get(p, [])]
        idx = {norm(c["n"]): c for c in lst}
        for o in old.get(p, []):
            c = idx.get(norm(o["n"]))
            if c is None: lst.append(o)
            else:
                c["t"] = o["t"]  # el tipo de la app es curado a mano
                if not c["m"]: c["m"] = o["m"]
        seen, uniq = set(), []
        for c in lst:  # OSM a veces repite el mismo cine como nodo y como edificio
            k = (norm(c["n"]), norm(c["m"]))
            if k not in seen: seen.add(k); uniq.append(c)
        res[p] = uniq
    return res


def main():
    old = json.load(open(OUT, encoding="utf8"))["provincias"] if os.path.exists(OUT) else {}
    new = parse(fetch(), old)
    res = merge(old, new)
    total = sum(len(v) for v in res.values())
    print("Provincias:", len(res), "· cines:", total, "· vacías:", [p for p, v in res.items() if not v])
    if total < 200 or len(res) < 50: sys.exit("Resultado sospechosamente pequeño; no se escribe")
    json.dump({"actualizado": datetime.date.today().isoformat(), "fuente": "© OpenStreetMap contributors, ODbL",
               "provincias": res}, open(OUT, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"))


def _test():
    els = [{"type": "area", "id": 1, "tags": {"name": "Vizcaya"}},
           {"type": "node", "id": 2, "lat": 43.2, "lon": -2.9, "tags": {"name": "Cines Foo", "addr:city": "Bilbao", "website": "http://x"}},
           {"type": "area", "id": 3, "tags": {"name": "Alacant / Alicante"}},
           {"type": "way", "id": 4, "center": {"lat": 38.3, "lon": -0.5}, "tags": {"name": "Cinesa X"}}]
    r = parse(els, {"Bizkaia": [], "Alicante": []})
    assert r["Bizkaia"][0]["web"] == "http://x" and r["Alicante"][0]["t"] == "m" and r["Alicante"][0]["lat"] == 38.3
    m = merge({"Bizkaia": [{"n": "Cines Foo", "m": "", "t": "a"}, {"n": "Viejo", "m": "Y", "t": "a"}]}, r)
    assert [c["n"] for c in m["Bizkaia"]] == ["Cines Foo", "Viejo"] and m["Bizkaia"][0]["m"] == "Bilbao"


if __name__ == "__main__":
    _test()
    main()
