# reelpick-datos

Datos públicos de la app Reelpick (qué peli o serie ver en grupo, España). La app descarga los JSON de
`https://raw.githubusercontent.com/Varelitaaaaa/reelpick-datos/main/www/data/<archivo>`.

## Qué hay (`www/data/`)

| Archivo | Contenido | Origen | Se actualiza |
|---|---|---|---|
| `catalogo.json` | Películas y series con plataformas de España | Items curados a mano + Streaming Availability API (`scripts/plataformas.py`) | Diario |
| `cines.json` | Cines por provincia (52) | OpenStreetMap (`scripts/cines_osm.py`) fusionado con los cines ya existentes | Lunes |
| `quiz_auto.json` | Quizzes por película y banco cinéfilo | Wikidata (`scripts/wikidata_quiz.py`) | Diario |
| `quiz.json`, `sesiones.json`, `votos.json` | Datos propios de la app | Reelpick | A mano |
| `cines_a_revisar.json` | Cines marcados por los jugadores | Supabase de Reelpick | Diario |

Los workflows están en `.github/workflows/` y también se pueden lanzar a mano (Actions > Run workflow).
Los items del catálogo con id `cN` son curados y nunca se borran; los demás llevan el id de la API.

## Licencias

- **Wikidata**: CC0, sin restricciones.
- **OpenStreetMap**: ODbL. Hay que mostrar la atribución «© OpenStreetMap contributors» donde se usen los cines
  (el campo `fuente` de `cines.json` ya la lleva).
- **Streaming Availability API**: sujeta a sus condiciones de uso y a las de RapidAPI; revisa que tu plan permita
  republicar los datos antes de un uso comercial.

## Poner el secreto SA_KEY

1. Consigue una clave de [Streaming Availability en RapidAPI](https://rapidapi.com/movie-of-the-night-movie-of-the-night-default/api/streaming-availability).
2. En GitHub: repositorio > **Settings > Secrets and variables > Actions > New repository secret**.
3. Nombre `SA_KEY`, valor la clave. Sin el secreto, `plataformas.yml` no hace nada.

El primer recorrido completo se hace por tandas (`SA_MAX_REQ`, por defecto 900 peticiones por ejecución) y se
reanuda solo al día siguiente (`scripts/cache/sa_estado.json`); después solo procesa altas y bajas.
