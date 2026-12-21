# Handoff · de la conversación de diseño a Claude Code

Este documento recoge lo que se decidió antes de que existiera el código, por qué se decidió y en qué punto está la configuración. `docs/BRIEF.md` dice qué construir; este documento dice de dónde viene cada decisión, para no reabrir lo que ya está cerrado.

## Para qué existe

Seguir el sector de la IA de forma visual y compartirlo. No se trata solo de noticias: también herramientas nuevas, modelos, investigación aplicable, labs para probar cosas y fuentes de información nuevas. Lo usará el dueño del repo y cualquiera con el enlace, así que es open source y un sitio público.

## Decisiones tomadas

1. **Treemap como el mapa de criptomonedas de Coin360 o el de bolsa de Finviz.** El área es la relevancia, el color el horizonte (H1 aplicable ya, H2 emergente, H3 largo plazo) y los bloques el tipo. El horizonte es un eje de madurez: dice qué se puede usar ya y a qué conviene dejarle la puerta abierta en proyectos que aún se están diseñando.
2. **La relevancia sale de una rúbrica de cinco criterios menos penalizaciones** (`config/rubric.yaml`). Dos criterios se miden (cobertura cruzada y tracción) y tres los puntúa el LLM (desarrollo y arquitectura, aplicabilidad e impacto). Sin una rúbrica propia saldría un agregador genérico más. Agrupar duplicados es imprescindible: un lanzamiento que sale en 15 sitios es una sola casilla grande.
3. **El criterio `fit` es genérico a propósito.** El repo es público y el foco del lector cambiará con el tiempo, así que no puede describir a ninguna persona, empresa, cliente ni proyecto. La definición actual (opción B: desarrollo con IA y para IA y arquitectura de soluciones) es provisional. La alternativa A es «agentes, orquestación e integraciones enterprise».
4. **Una edición diaria a las 08:00 de Madrid.** Casi todos los grandes lanzamientos salen en horario de EE. UU., que es tarde-noche en España, así que a las 08:00 se recoge todo lo del día anterior. Una segunda edición a las 15:30 queda para más adelante.
5. **Todo estático: GitHub Actions genera los JSON y GitHub Pages los sirve.** Así el coste no crece con las visitas y nadie necesita una clave para ver el sitio.
6. **Claude Haiku 5.5 en lotes de menos de 100.000 tokens**, porque por encima cuesta cinco veces más. Hay un tope de gasto diario en el código y otro mensual en el workspace de la Console.
7. **La API key solo vive en los secrets de GitHub Actions.** Claude Code desarrolla con fixtures y respuestas simuladas, y la ejecución real ocurre solo en Actions. Las sesiones de Claude Code en la nube bloquean las claves de la Console, y las variables de entorno del entorno las puede leer cualquiera que lo use.
8. **Commit semanal de heartbeat**, porque GitHub desactiva los cron de un repo público tras 60 días sin actividad. El commit diario de cada edición ya lo evita; el heartbeat cubre las rachas en que falle el pipeline.
9. **Archivo y buscador con el mismo lenguaje visual que el mapa.** El detalle está en `docs/BRIEF.md`. Buscar «Claude» tiene que encontrar Opus, Haiku, Claude Code…, gracias a los alias de `config/entities.yaml`.
10. **Derechos de autor:** de cada novedad se guardan solo el título, el enlace y un resumen propio.
11. **La edición 0** se compiló a mano el 21 de diciembre de 2026 con búsqueda web. Su cobertura y su tracción son estimaciones. Sirve como referencia de diseño (`prototype/`) y como fixture (`data/editions/`).

## Estado de la configuración (21 dic 2026)

- [x] Repo público `rlucendo/heatmap-news-ai`, rama `main`.
- [x] Secret `ANTHROPIC_API_KEY` creado en Actions.
- [ ] Límite de gasto mensual en el workspace de la Console: por confirmar.
- [x] GitHub Pages con origen «GitHub Actions». Todavía no hay ningún despliegue.
- [x] GitHub conectado a Claude Code. La Claude GitHub App no está instalada: en un repo público no hace falta para clonar ni para subir ramas. Instálala si falla un push o si se quiere Auto-fix de PR.
- [x] Kit inicial subido (si estás leyendo esto en el repo).
- [ ] Ningún endpoint de `config/sources.csv` está probado.

## Riesgos conocidos

- Si GitHub rechaza desde la sesión el push de ficheros de `.github/workflows/` por permisos, deja el contenido en el PR y el dueño crea el fichero a mano desde la web de GitHub.
- Algunos feeds de `config/sources.csv` están marcados «verificar» y pueden no existir. Prueba cada uno en Actions y actualiza su columna `status`.

## Pendiente de decidir

- Definición final de `fit` (A o B).
- Nombre público del sitio.
- Si se añade la segunda edición diaria.

## Cómo trabajar con el dueño del repo

- Trabaja desde la app de Claude (Claude Code en la nube), en escritorio y en móvil: escribe resúmenes cortos que se lean bien en el móvil.
- Responde en español.
- Un hito por rama y por PR. Al terminar cada hito, para y explica qué has hecho y cómo probarlo.
- Las decisiones técnicas son tuyas. Las de producto (aspecto visual, rúbrica, fuentes, textos públicos) consúltalas antes.
- `config/sources.csv` es la fuente de verdad del catálogo de fuentes dentro del repo.
