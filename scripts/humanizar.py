"""Reelpick · da voz a las preguntas automáticas de Wikidata.
Cada plantilla tiene varias formas de decirse; la elección depende del texto (estable entre ejecuciones),
así no se repite la misma frase en todas las pelis. Uso suelto: python scripts/humanizar.py www/data/quiz_auto.json
"""
import hashlib, json, re, sys

T = r"(«[^»]+»(?: \(\d+\))?)"   # título, con año opcional
X = r"(.+?)"

PREG = [
    (rf"^¿En qué año se estrenó {T}\?$", ["¿En qué año se estrenó \\1?", "¿De qué año es \\1?", "¿Cuándo se estrenó \\1?"]),
    (rf"^¿En qué año se estrenó {T}, de {X}\?$", ["¿En qué año se estrenó \\1, de \\2?", "¿En qué año estrenó \\2 \\1?"]),
    (rf"^¿Cuál de estos países participa en la producción de {T}\?$", ["¿Qué país aparece entre los productores de \\1?", "¿De qué país es, al menos en parte, \\1?"]),
    (rf"^¿De qué país es {T}\?$", ["¿De qué país es \\1?", "¿De dónde es \\1?"]),
    (rf"^¿Quién compuso la música de {T}\?$", ["¿Quién compuso la música de \\1?", "¿De quién es la banda sonora de \\1?"]),
    (rf"^¿Cuál de estos intérpretes sale en {T}\?$", ["¿Quién sale en \\1?", "¿A quién de estos vemos en \\1?"]),
    (rf"^Trampa: ¿cuál de estos intérpretes NO sale en {T}\?$", ["Pregunta trampa: ¿quién NO sale en \\1?", "Tres de estos salen en \\1. ¿Cuál no?"]),
    (rf"^¿Cuánto dura {T}, en minutos\?$", ["¿Cuántos minutos dura \\1?", "Reloj en mano: ¿cuánto dura \\1, en minutos?"]),
    (rf"^¿Quién se encargó de la fotografía de {T}\?$", ["¿Quién hizo la fotografía de \\1?", "¿De quién es la fotografía de \\1?"]),
    (rf"^¿Qué productora está detrás de {T}\?$", ["¿Qué productora está detrás de \\1?", "¿Qué productora hizo \\1?"]),
    (rf"^¿Quién dirigió {T}\?$", ["¿Quién dirigió \\1?", "¿Quién se puso detrás de la cámara en \\1?"]),
    (rf"^¿Quién firma el guion de {T}\?$", ["¿Quién escribió el guion de \\1?", "¿De quién es el guion de \\1?"]),
    (rf"^¿Dónde transcurre {T}\?$", ["¿Dónde transcurre \\1?", "¿Dónde pasa la historia de \\1?"]),
    (rf"^¿Quién montó {T}\?$", ["¿Quién hizo el montaje de \\1?", "¿Quién montó \\1?"]),
    (rf"^¿Dónde se rodó parte de {T}\?$", ["¿Dónde se rodaron escenas de \\1?", "¿En qué sitio se rodó parte de \\1?"]),
    (rf"^¿Cuánto costó hacer {T}, en millones de dólares\?$", ["¿Cuántos millones de dólares costó hacer \\1?", "¿Cuánto costó \\1, en millones de dólares?"]),
    (rf"^¿Cuánto recaudó {T} en todo el mundo, en millones de dólares\?$", ["¿Cuántos millones de dólares recaudó \\1 en todo el mundo?", "¿Cuánto hizo \\1 en taquilla en todo el mundo, en millones de dólares?"]),
    (rf"^¿Dónde se estrenó originalmente {T}\?$", ["¿En qué cadena o plataforma se estrenó \\1?"]),
    (rf"^¿Cuál es el título original de {T}\?$", ["¿Cómo se llama \\1 en versión original?", "¿Cuál es el título original de \\1?"]),
    (rf"^¿Quién creó {T}\?$", ["¿Quién creó \\1?", "¿A quién se le ocurrió \\1?"]),
    (rf"^{T} está basada en…$", ["\\1 está basada en…", "¿En qué se basa \\1?"]),
    (rf"^¿Cuántos episodios tiene {T} en total\?$", ["¿Cuántos episodios tiene \\1, sumando todas las temporadas?"]),
    (rf"^¿Cuál de estos Óscar ganó {T}\?$", ["¿Qué Óscar se llevó \\1?", "¿Cuál de estos Óscar ganó \\1?"]),
    (rf"^¿Quién escribió la obra (?:original )?en la que se basa {T}\?$", ["¿Quién escribió la obra en la que se basa \\1?", "\\1 sale de una obra anterior. ¿Quién la escribió?"]),
    (rf"^¿En qué año nació {X}, que dirigió {T}\?$", ["\\1 dirigió \\2. ¿En qué año nació?"]),
]

DATO = [
    (r"^Se estrenó en (\d+)\.$", ["Se estrenó en \\1.", "Es de \\1.", "Salió en \\1."]),
    (r"^En el reparto está (.+)\.$", ["En el reparto está \\1.", "Sale \\1."]),
    (r"^Salen, entre otros, (.+)\.$", ["Salen, entre otros, \\1.", "En el reparto hay nombres como \\1."]),
    (r"^La historia transcurre en (.+)\.$", ["La historia transcurre en \\1.", "La historia pasa en \\1."]),
    (r"^Es una producción de (.+)\.$", ["Es una producción de \\1.", "Se produjo en \\1."]),
    (r"^Dura (\d+) minutos\.$", ["Dura \\1 minutos.", "Son \\1 minutos."]),
    (r"^Se rodó, entre otros sitios, en (.+)\.$", ["Una parte se rodó en \\1.", "Se rodó, entre otros sitios, en \\1."]),
    (r"^La produjo (.+)\.$", ["La produjo \\1.", "Es de la productora \\1."]),
    (r"^Su título original es (.+)\.$", ["Su título original es \\1.", "En versión original se llama \\1."]),
    (r"^El montaje es de (.+)\.$", ["El montaje es de \\1.", "La montó \\1."]),
    (r"^La música es de (.+)\.$", ["La música es de \\1.", "La banda sonora es de \\1."]),
    (r"^La fotografía es de (.+)\.$", ["La fotografía es de \\1.", "La fotografía la firma \\1."]),
]
PREG = [(re.compile(a), b) for a, b in PREG]
DATO = [(re.compile(a), b) for a, b in DATO]


def voz(s, reglas):
    if not isinstance(s, str): return s
    for rx, alts in reglas:
        m = rx.match(s)
        if m:
            i = int(hashlib.md5(s.encode()).hexdigest(), 16) % len(alts)
            return m.expand(alts[i])
    return s


def mayus(o):
    # Wikidata da algunos sitios en minúscula («canal de la Mancha»); en un botón queda raro
    if isinstance(o, list): return [x[0].upper() + x[1:] if isinstance(x, str) and x[:2].islower() else x for x in o]
    return o


def humanizar(data):
    listas = list(data.get("peliculas", {}).values()) + [data.get("cinefilo", [])]
    for qs in listas:
        for q in qs:
            q[1] = voz(q[1], PREG); q[2] = mayus(q[2]); q[3] = voz(q[3], DATO)
    return data


if __name__ == "__main__":
    # autocomprobación mínima
    assert voz("¿Quién montó «Up» (2009)?", PREG) in ("¿Quién hizo el montaje de «Up» (2009)?", "¿Quién montó «Up» (2009)?")
    assert voz("Dura 96 minutos.", DATO) in ("Dura 96 minutos.", "Son 96 minutos.")
    assert mayus(["canal de la Mancha", "iPhone", "Tokio"]) == ["Canal de la Mancha", "iPhone", "Tokio"]
    for p in sys.argv[1:]:
        d = humanizar(json.load(open(p, encoding="utf-8")))
        json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print("Humanizado", p)
