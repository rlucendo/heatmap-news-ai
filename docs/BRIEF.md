# Mapa de novedades IA · Brief de la fase 1

## Objetivo

Publicar cada mañana, sin intervención manual, un mapa visual de las novedades del sector de la IA (noticias, herramientas, modelos, investigación, labs de prueba y fuentes nuevas) y guardar un archivo histórico que se pueda navegar y buscar.

- **Público:** cualquiera con el enlace. Es un repo open source y un sitio estático en GitHub Pages.
- **Coste:** solo los tokens de la API de Claude del pipeline diario, que paga el dueño del repo. Los visitantes no gastan nada porque solo leen ficheros JSON.
- **Referencia visual:** `prototype/index.html`, la edición 0 hecha a mano. Respeta su lenguaje visual (treemap, colores por horizonte, panel de detalle, ranking) y llévalo al archivo y al buscador.

## Qué hay ya en el repo

| Ruta | Qué es |
| --- | --- |
| `prototype/index.html` | Edición 0: página autocontenida con treemap, filtros, detalle, ranking y rúbrica. Usa un esquema de datos antiguo con claves cortas; no la reutilices tal cual, tómala como diseño. |
| `data/editions/2026-12-21.json` | La edición 0 en el esquema v1 de este brief. Es el primer fixture. |
| `config/sources.csv` | 43 fuentes con categoría, peso, tipo de acceso y endpoint. **Ningún endpoint está probado**: los marcados «verificar» pueden no existir. |
| `config/rubric.yaml` | Pesos, criterios, penalizaciones, horizontes, tipos y perfil del lector para el LLM. |
| `config/entities.yaml` | Familias de entidades con alias para el buscador. |

## Arquitectura

```
GitHub Actions (cron diario, 08:00 Europe/Madrid)
  └─ pipeline (Python)
       1. fetch       RSS y APIs de config/sources.csv → items crudos
       2. normalize   URL canónica, fecha, fuente, título, extracto corto
       3. window      solo lo publicado desde la edición anterior
       4. dedupe      agrupar duplicados (URL + similitud de títulos + confirmación del LLM en casos dudosos)
       5. signals     coverage (nº de fuentes por grupo) y traction (percentiles por fuente)
       6. enrich      Claude: tipo, horizonte, entidades, resumen, por qué importa, fit, applicability, impact, penalización
       7. score       relevancia según config/rubric.yaml
       8. build       data/editions/AAAA-MM-DD.json, data/index.json, data/entities.json
  └─ commit de data/ en main
  └─ deploy de site/ + data/ a GitHub Pages
```

## Estructura del repo

```
pipeline/            fetch.py, normalize.py, dedupe.py, signals.py, enrich.py, score.py, build.py, cli.py
pipeline/sources/    un adaptador por tipo de acceso (rss.py, hn.py, hf_papers.py, github_search.py, …)
site/                index.html, app.js, styles.css, treemap.js, search.js
data/editions/       una edición por día
data/index.json      índice ligero de todas las novedades (para archivo y buscador)
data/entities.json   entidades vistas, con recuento y primera aparición
config/              sources.csv, rubric.yaml, entities.yaml
tests/               tests y tests/fixtures/ (respuestas grabadas de fuentes y del LLM)
schemas/             edition.schema.json, index.schema.json
.github/workflows/   daily.yml, heartbeat.yml, ci.yml
```

## Esquema de datos v1

Edición (`data/editions/AAAA-MM-DD.json`), como en el fixture:

```json
{
  "schema_version": 1,
  "edition_id": "2026-12-21",
  "published_at": "2026-12-21T08:00:00+01:00",
  "window": {"from": "2026-12-14", "to": "2026-12-21"},
  "weights": {"coverage": 0.25, "traction": 0.2, "fit": 0.25, "applicability": 0.15, "impact": 0.15},
  "items": [{
    "id": "perplexity-eng",
    "short_name": "Perplexity for Engineering",
    "title": "…", "org": "Perplexity",
    "date": "2026-12-17", "date_label": "17 dic",
    "type": "herramienta", "horizon": "H1",
    "tags": ["Mac y CLI"],
    "entities": ["Perplexity", "Claude Opus 5.5"],
    "summary": "2-3 frases propias", "why": "1 frase",
    "scores": {"coverage": 90, "traction": 80, "fit": 90, "applicability": 80, "impact": 70},
    "penalty": 0, "relevance": 83.5, "cluster_size": 1,
    "sources": [{"name": "9to5Mac", "url": "https://…"}]
  }]
}
```

- `id`: slug estable. Si una novedad reaparece en otra edición con algo nuevo, conserva el `id` y añade `"follow_up_of": "<id>"`.
- `type`: `herramienta`, `modelo`, `investigacion`, `fuente`, `noticia` o `lab`.
- `horizon`: `H1`, `H2` o `H3`.

Índice (`data/index.json`): un registro ligero por novedad y edición (`id`, `edition_id`, `date`, `short_name`, `title`, `org`, `type`, `horizon`, `entities`, `tags`, `relevance` y las primeras 160 letras de `summary`). Si pasa de 2 MB, pártelo por año (`index-2027.json`).

## Enriquecimiento con Claude

- **Modelo:** Claude Haiku 5.5 (`claude-haiku-5-5`) para clasificar y puntuar; opcionalmente Claude Sonnet 5.5 (`claude-sonnet-5-5`) solo para redactar `why` de las 10 primeras. Pon los nombres de modelo en configuración.
- **Salida estructurada:** usa tool use con un JSON schema para que cada respuesta valide contra el esquema.
- **Lotes:** cada petición por debajo de 100.000 tokens de entrada, porque por encima Haiku 5.5 cuesta cinco veces más.
- **Prompt:** el system prompt incluye la rúbrica, las definiciones de tipo y horizonte y `reader_profile` de `config/rubric.yaml`. Es genérico a propósito: no menciones personas, empresas ni proyectos concretos.
- **Control de gasto:** calcula los tokens antes de llamar y aborta si el coste previsto del día supera `MAX_DAILY_USD` (por defecto 0,50 $). Registra en el log los tokens y el coste reales, nunca la clave.
- **Penalización por cifras sin verificar:** se retira si Artificial Analysis, LMArena u otra fuente independiente confirma la cifra.

## Frontend

Mobile first y sin build: HTML, CSS y JavaScript con módulos ES. Las librerías se cargan desde cdnjs o jsDelivr con una versión exacta fijada. Tema claro y oscuro con la paleta de `config/rubric.yaml` (validada para daltonismo). Texto de las casillas en tinta oscura sobre verde agua y naranja, y en blanco sobre violeta en modo claro.

### Vistas

1. **Hoy:** la última edición. Treemap con bloques por tipo, área por relevancia y color por horizonte; filtros por horizonte y tipo; panel de detalle (hoja inferior en móvil, columna lateral en escritorio); ranking debajo.
2. **Semana:** los últimos 7 días en un solo treemap. Cada novedad aparece una vez, con su relevancia máxima y «vista N días».
3. **Archivo y buscador** (abajo).

### Navegación entre ediciones

- Flechas de anterior y siguiente, y teclas ← y →.
- Tira de calendario con las últimas ediciones: cada día es un cuadrado pequeño cuya intensidad es la relevancia total del día y cuyo color es el horizonte dominante. Al tocarlo se abre esa edición.
- URLs que se pueden compartir: `?d=2026-12-21` para una edición, `?q=claude&type=modelo` para una búsqueda y `?item=perplexity-eng` para una novedad.

### Buscador

Tiene que ser igual de visual que el mapa.

- **Caja de búsqueda** arriba, con sugerencias mientras se escribe: entidades con su recuento («Claude · 37», «Claude Opus 5.5 · 6»), organizaciones y etiquetas.
- **Búsqueda en todo el archivo** sobre `data/index.json` con MiniSearch (texto completo, prefijos y tolerancia a erratas). La consulta se expande con los alias de `config/entities.yaml`: «Claude» encuentra novedades etiquetadas como Claude Opus, Claude Haiku, Claude Code…
- **Resultados en tres capas:**
  1. Cabecera con el resumen: «Claude · 37 novedades desde el 21 dic».
  2. Una franja temporal tipo mapa de calor (una celda por semana, intensidad por relevancia acumulada) que, al tocar una semana, filtra los resultados por ese periodo.
  3. Un treemap de los resultados agrupados por entidad (Claude Opus 5.5, Claude Haiku 5.5, Claude Code…) o por tipo, con un conmutador. Debajo, la lista agrupada por mes con fecha, horizonte y relevancia.
- **Filtros** en una fila: horizonte, tipo y periodo (7 días, 30 días, 90 días, todo).
- **Detalle** con «Antes en el mapa»: otras novedades con las mismas entidades, ordenadas por fecha.
- **Carga:** el índice se carga solo al abrir el buscador, y las ediciones completas solo al abrir su detalle.

## GitHub Actions

### `daily.yml`

- Disparadores: `schedule` diario a las 08:00 con `timezone: "Europe/Madrid"` (comprueba la sintaxis en la documentación de GitHub; si no la acepta, usa la hora en UTC) y `workflow_dispatch` con un input booleano `dry_run` que por defecto vale `true`.
- Permisos: `contents: write`, `pages: write`, `id-token: write`. Usa `concurrency` para que no se solapen dos ejecuciones.
- Pasos: checkout, Python 3.12 con caché de pip, `python -m pipeline run` con `ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}`, commit de `data/` con el mensaje `edition: AAAA-MM-DD` y deploy de Pages con `actions/upload-pages-artifact` y `actions/deploy-pages`.
- Si un día no hay novedades, publica una edición vacía con un aviso en lugar de fallar.

### `heartbeat.yml`

Commit semanal (lunes) que actualiza `data/heartbeat.txt` con la fecha. El commit diario ya mantiene vivo el repo; esto cubre las rachas en que el pipeline falle varios días. GitHub desactiva los cron de un repo público tras 60 días sin actividad.

### `ci.yml`

Tests en cada push y PR. Sin secretos.

## Seguridad

- La clave de la API está solo en `Settings → Secrets and variables → Actions` y la usa solo el paso del pipeline de `daily.yml`.
- Ningún workflow que se dispare por PR tiene acceso a secretos.
- Las actions de terceros se fijan por SHA.
- El frontend escapa todo el texto que viene de los JSON (usa `textContent`; nunca `innerHTML` con datos sin escapar), porque los títulos vienen de webs externas.
- No se guarda ningún dato personal.

## Pruebas

- Adaptadores de fuente probados con respuestas grabadas en `tests/fixtures/`.
- Cliente de Claude simulado en `--dry-run`, que devuelve respuestas grabadas que validan contra el esquema.
- Validación con JSON Schema de cada edición y del índice.
- Una prueba del frontend que carga la edición 0 y comprueba que el treemap pinta 23 casillas.
- La sesión de Claude Code tiene la red limitada: nada de llamadas reales desde allí. La prueba real es una ejecución manual de `daily.yml` en Actions, primero con `dry_run: true` y después con `false`.

## Hitos

Cada hito es una rama y un PR. Al terminar uno, para y resume qué hay y cómo probarlo.

0. **Andamiaje:** `pyproject.toml`, `Makefile`, `ci.yml`, JSON Schemas y validación del fixture de la edición 0.
1. **Frontend v1:** vista Hoy a partir del fixture, con el diseño del prototipo, y deploy de Pages con un workflow manual que solo publica `site/` + `data/`.
2. **Fuentes núcleo:** adaptadores para RSS genérico, Hacker News (Algolia), Hugging Face Daily Papers y GitHub Search; normalización y ventana temporal; fixtures grabados.
3. **Agrupación y señales:** dedupe, coverage y traction.
4. **Enriquecimiento:** cliente de Claude con tool use, lotes, control de gasto y `--dry-run` con respuestas simuladas.
5. **Automatización:** `daily.yml` de punta a punta, `heartbeat.yml` y edición vacía.
6. **Archivo y buscador:** `index.json`, `entities.json`, vista Semana, navegación por calendario y buscador con alias.
7. **Resto de fuentes** de `config/sources.csv`, empezando por las de mayor peso, y actualización de su columna `status`.

## Fuera del alcance de la fase 1

- X (Twitter), por el coste y las limitaciones de su API.
- Una segunda edición diaria a las 15:30. Déjalo preparado para que sea solo añadir otro cron.
- Cuentas de usuario, comentarios o cualquier backend.

## Decisiones abiertas

- Definición final del criterio `fit` en `config/rubric.yaml` (ahora lleva la opción B).
- Nombre público del sitio.
