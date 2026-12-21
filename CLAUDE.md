# Mapa de novedades IA

Sitio estático que publica cada día un mapa (treemap) de novedades del sector de la IA: el área de cada casilla es su relevancia, el color su horizonte (H1, H2, H3) y los bloques su tipo. Tiene archivo histórico navegable y un buscador.

Antes de empezar cualquier tarea nueva, lee:

- `docs/HANDOFF.md`: por qué se tomó cada decisión, el estado de la configuración y cómo trabajar con el dueño del repo.
- `docs/BRIEF.md`: qué construir: arquitectura, esquema de datos, frontend, buscador, workflows, seguridad e hitos.

## Cómo está montado

- `pipeline/` (Python 3.12): recoge las fuentes de `config/sources.csv`, normaliza, agrupa duplicados, puntúa con la API de Claude según `config/rubric.yaml` y escribe JSON en `data/`.
- `site/`: frontend estático (HTML, CSS y JavaScript sin framework ni build). Lee los JSON de `data/`. Se publica en GitHub Pages.
- `.github/workflows/`: `daily.yml` genera y publica la edición; `heartbeat.yml` hace un commit semanal; `ci.yml` pasa los tests.
- `prototype/index.html`: la edición 0 hecha a mano. Es la referencia de diseño del frontend.
- `data/editions/2026-12-21.json`: la edición 0 en el esquema v1. Sirve como fixture.

## Reglas

- **Secretos.** La única clave es `ANTHROPIC_API_KEY` y vive solo en los secrets de GitHub Actions. No la pidas, no la escribas en ningún fichero, no la imprimas en logs y no la pongas en variables de entorno de la sesión.
- **Nada de llamadas reales a la API de Claude ni a las fuentes desde la sesión de Claude Code.** El entorno en la nube tiene la red limitada y las claves de la Console están bloqueadas allí. Todo se prueba con `--dry-run` y fixtures grabados en `tests/fixtures/`. Las ejecuciones reales ocurren solo en GitHub Actions.
- **Un hito, una rama, un PR.** Los hitos están en `docs/BRIEF.md`. No mezcles hitos en un PR.
- **Tests antes de cada push:** `make test` (pytest y la validación del esquema JSON).
- **No edites a mano** `data/editions/*`, `data/index.json` ni `data/entities.json`: los genera el pipeline. La excepción es la edición 0.
- **Esquema de datos versionado.** Si cambias el esquema, sube `schema_version` y mantén el frontend capaz de leer las ediciones antiguas.
- **Derechos de autor.** Guarda solo título, enlace y un resumen propio de 2 o 3 frases. Nunca el texto completo de un artículo.
- **Idiomas.** Código, nombres y comentarios en inglés. Textos de la interfaz y contenido generado en español.
- **Workflows.** Fija las actions de terceros por SHA de commit. Permisos mínimos por job. Nada de disparadores `pull_request_target`.

## Comandos

- `make test`: tests y validación de esquema.
- `python -m pipeline run --dry-run`: pipeline completo con fixtures y un cliente de Claude simulado; escribe en `out/`, no en `data/`.
- `python -m pipeline run`: ejecución real (solo en Actions; necesita `ANTHROPIC_API_KEY`).
- `python -m http.server -d site 8000`: sirve el frontend en local.
