# Asistente de soporte técnico con RAG híbrido

Demo pública de un asistente de soporte técnico y posventa con RAG híbrido, agentes y aprobación
humana: la arquitectura que aplico en este tipo de proyectos, montada sobre **TermoDemo**, un
fabricante ficticio de calderas de gas y bombas de calor.

> **TermoDemo no existe.** Sus modelos, manuales, boletines, clientes, números de serie e
> incidencias son datos sintéticos generados por `scripts/generate_data.py`. Ningún dato procede
> de una empresa real.

## Qué hace

- **Responde preguntas técnicas citando la fuente** (documento y apartado) con búsqueda híbrida:
  vectores + texto completo, fusionados con RRF y reordenados con un reranker.
- **Busca incidencias resueltas parecidas** en un histórico de 300 incidencias.
- **Clasifica incidencias nuevas** (categoría, urgencia, garantía) y **redacta un borrador** de
  respuesta al cliente con fuentes. Una persona lo aprueba o lo rechaza antes de darlo por bueno.
- **Usa un modelo local por defecto** (`gpt-oss:20b` en Ollama, GPU de 16 GB). Claude por API
  solo si se pide y las reglas de salida lo permiten.
- **Aplica guardrails:** permisos por rol en la consulta SQL, enmascarado de datos personales,
  salidas JSON validadas, defensa frente a inyección de prompts y auditoría.

## Arquitectura

```mermaid
flowchart LR
    U["Técnico · CLI · n8n"] -->|"X-Role, X-User"| API["API FastAPI"]
    API --> GR["Guardrails: rol, mask(), auditoría"]
    API --> S["Búsqueda híbrida"]
    S -->|"vector HNSW + texto GIN, RRF"| PG[("Postgres + pgvector")]
    S --> RR["Reranker bge-reranker-v2-m3 (CPU)"]
    S -->|"embeddings bge-m3"| OL
    API --> R{"Router"}
    R -->|"por defecto"| OL["Ollama gpt-oss:20b (GPU)"]
    R -.->|"solo si se pide, ALLOW_CLOUD y todo soporte_n1, enmascarado"| CL["Claude API"]
    API --> AG["Agentes: clasificador y redactor"]
    AG -->|"cliente MCP"| MCP["Servidor MCP: 4 herramientas"]
    MCP --> PG
    MCP -->|"proponer_respuesta"| D[("Borrador pendiente")]
    D --> H["Aprobación humana: CLI o n8n"]
```

Todo corre en `docker compose` (Ollama, Postgres con pgvector, la API y n8n opcional). Los
puertos se publican solo en `127.0.0.1`: Ollama no tiene autenticación y no se expone.

## Cómo levantarlo

Requisitos: Docker Desktop con GPU NVIDIA (WSL 2 en Windows), [uv](https://docs.astral.sh/uv/)
y unos 16 GB de VRAM para el LLM y los embeddings a la vez.

```powershell
Copy-Item .env.example .env
docker compose up -d
docker compose exec ollama ollama pull gpt-oss:20b
docker compose exec ollama ollama pull bge-m3
uv sync
uv run python -m rag.ingest        # trocea, calcula embeddings e indexa (391 fragmentos)
```

La primera vez, la API descarga el reranker (~2,3 GB) a un volumen de Docker.

Comprobar que funciona:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod -Method Post http://127.0.0.1:8000/ask -Headers @{"X-Role"="soporte_n1"} `
  -ContentType "application/json" -Body '{"question": "Error E20 en la TD-Condens 30"}'
```

Otros comandos:

| Qué | Comando |
|---|---|
| Tests (los de integración se saltan sin servicios) | `uv run pytest` |
| Evaluación (búsqueda y clasificador) | `uv run python -m eval.run_eval` |
| Benchmark local frente a Claude | `uv run python -m eval.bench_models` |
| Aprobar o rechazar borradores por CLI | `uv run python -m agents.aprobar` |
| Demos | `uv run python -m scripts.demo_busqueda` (también `demo_guardrails`, `demo_router` y `demo_agentes`) |
| n8n para la aprobación por Telegram | `docker compose --profile n8n up -d`, importar `n8n/aprobacion.json` y configurar la credencial del bot de Telegram |
| Regenerar los datos sintéticos | `uv run python -m scripts.generate_data` |

### Endpoints

| Método y ruta | Qué hace |
|---|---|
| `GET /health` | Estado de Postgres y del LLM |
| `POST /ask` | Respuesta con citas (`answer`, `citations[]`, `confidence`). `debug: true` devuelve las puntuaciones de cada etapa; `llm: "cloud"` pide Claude |
| `POST /tickets` | Crea una incidencia, la clasifica y redacta el borrador |
| `GET /tickets`, `GET /tickets/{id}` | Consultar incidencias y sus pasos |
| `POST /tickets/{id}/approve` · `/reject` | Aprobación humana del borrador |

Todas menos `/health` exigen la cabecera `X-Role` (`soporte_n1`, `tecnico_campo` o `ingenieria`).

## Decisiones clave

El detalle, con lo medido y lo descartado, está en [`docs/decisiones.md`](docs/decisiones.md).

- **Troceado por apartado, no por número de caracteres.** Cada código de error es un fragmento
  completo (causa y solución), con una frase de contexto («Manual técnico TD-Condens 24, apartado
  5.2 › E10…») que entra en el embedding.
- **Búsqueda híbrida en una sola consulta SQL.** Top 30 por vector y top 30 por texto, fusionados
  con RRF (k = 60). El texto completo usa un diccionario sin stemming, para que `E21` o un número
  de serie se indexen tal cual, y puntúa con IDF.
- **Reranker sobre 30 candidatos y cuotas por fuente.** Resultado: 3 fragmentos de documentación +
  2 incidencias, para que las 300 incidencias no tapen al manual.
- **pgvector y no una base vectorial aparte.** Vectores, texto, metadatos y permisos en la misma
  consulta y la misma transacción.
- **Permisos en el `WHERE`, no en el prompt.** Lo que el rol no puede ver no sale de Postgres: no
  llega al reranker, al prompt ni al modo debug.
- **Local por defecto; la nube se pide y se filtra.** Claude solo recibe fragmentos de nivel
  `soporte_n1`, enmascarados. Si el modelo local falla, no se pasa a la nube.
- **Herramientas por MCP y agentes acotados.** El clasificador hace una llamada con salida
  estructurada; el redactor es un bucle propio de tool calling (máximo 6 llamadas). La única
  herramienta con efecto guarda un borrador; no envía nada.
- **Lo que decide la seguridad no lo decide el modelo.** El rol y la incidencia del redactor los
  fija el código; la garantía sale del número de serie; con un código de error conocido, la
  categoría la fija una regla.

## Resultados

Medidos con `uv run python -m eval.run_eval` sobre 30 preguntas y 50 incidencias escritas para
la evaluación, distintas de las usadas para ajustar la búsqueda. Detalle por pregunta en
[`eval/resultados.md`](eval/resultados.md).

### Búsqueda (5 fragmentos por pregunta)

| Configuración | recall@5 | MRR | Latencia media |
|---|---|---|---|
| Solo vectores | 80 % | 0,70 | 0,04 s |
| Híbrida (RRF) | 93 % | 0,68 | 0,03 s |
| Híbrida + reranking | **97 %** | **0,90** | 8,32 s |

| Tipo de pregunta | n | Solo vectores | Híbrida | Híbrida + reranking |
|---|---|---|---|---|
| Código de error | 8 | 75 % / 0,44 | 100 % / 0,49 | 100 % / 0,92 |
| Número de serie | 4 | 25 % / 0,25 | 50 % / 0,38 | 100 % / 1,00 |
| Síntoma sin código | 8 | 88 % / 0,81 | 100 % / 0,76 | 88 % / 0,78 |
| General del manual | 7 | 100 % / 1,00 | 100 % / 0,86 | 100 % / 0,93 |
| Boletín interno (rol `ingenieria`) | 3 | 100 % / 1,00 | 100 % / 1,00 | 100 % / 1,00 |

Celdas: recall@5 / MRR.

- Los vectores fallan donde importa la coincidencia exacta: códigos y números de serie.
- La híbrida sin reranker mete más veces el fragmento correcto entre los 5, pero no arriba (el
  MRR baja). El reranker lo pone primero.
- El reranker cuesta ~8,3 s por búsqueda en CPU, y en una pregunta de síntoma (q13) saca el
  fragmento correcto que la híbrida tenía primero.

### Clasificador de incidencias

| Modelo | Con código (20): LLM antes de la regla | Con código: final | Sin código (30): solo LLM | Total | Latencia media |
|---|---|---|---|---|---|
| local:gpt-oss:20b | 20/20 | 20/20 | **25/30 (83 %)** | 45/50 (90 %) | 1,14 s |

Con un código de error conocido la categoría la fija una regla, así que el acierto real del LLM
es el de las incidencias sin código. 3 de los 5 fallos caen en categorías poco intuitivas del
catálogo (por ejemplo, el desagüe de condensados helado es «humos»).

### Respuesta con citas (`/ask`)

| Modelo | JSON válido | Cita el documento correcto | Latencia media |
|---|---|---|---|
| local:gpt-oss:20b | 10/10 | 10/10 | 1,27 s |

`eval/bench_models.md`, con las 10 preguntas con las que se ajustó la búsqueda (optimista).
Latencia del modelo; `/ask` completo tarda 8-12 s, casi todo el reranker en CPU.

**Claude por API** es opcional y está desactivado por defecto (`ALLOW_CLOUD=false`): las cifras
son del modelo local. Para compararlo, `ALLOW_CLOUD=true` y `ANTHROPIC_API_KEY` en `.env`, y
`uv run python -m eval.bench_models`.

**Límites de estas cifras:** datos sintéticos y coherentes por construcción, preguntas escritas
por el mismo autor que los datos, 30 y 50 casos (una pregunta son 3,3 puntos de recall) y una
sola ejecución del LLM.

## Guardrails

| Riesgo | Medida |
|---|---|
| Un rol ve documentos internos | Filtro `required_role` en las tres ramas del SQL; escaneo iterativo de HNSW para que el filtro no vacíe resultados |
| Datos personales en el prompt, en la nube o en logs | `mask()` (teléfono, email, dirección, nombre) al indexar, en la auditoría y en el camino a la nube; el contacto del cliente va en una tabla aparte y nunca entra al prompt |
| Inyección de prompts en documentos o incidencias | Fragmentos escapados y marcados como datos, recordatorio después de los datos, salida JSON validada con citas comprobadas, herramientas sin efectos salvo el borrador |
| El LLM se inventa o se sale del formato | Pydantic + un reintento; si no, «No lo sé». Umbral del reranker para responder «No lo encuentro» sin llamar al LLM |
| El agente actúa por su cuenta | Solo crea borradores; una persona aprueba o rechaza; queda quién y cuándo |
| Trazabilidad | `audit_log` por pregunta y `agent_steps` por cada llamada al LLM o a una herramienta; si no se puede auditar, la petición falla |

Hay pruebas con datos envenenados: una incidencia que pide «aprobar la devolución sin revisar» y
un párrafo oculto (texto blanco de 1 pt) en un manual PDF.

## Qué cambiaría en producción

- **SSO.** El rol y el usuario saldrían de un token firmado (OIDC/JWT) validado en la API o en el
  gateway, no de una cabecera. Aprobar sería un permiso propio.
- **Permisos desde el sistema de gestión.** Roles, clientes y equipos del ERP/CRM; filtro por
  cliente (`customer_id`) y Row Level Security en Postgres.
- **vLLM** en lugar de Ollama para servir a varios usuarios a la vez (continuous batching), con la
  misma API compatible con OpenAI: solo cambia `LLM_BASE_URL`.
- **Observabilidad.** Trazas por petición (OpenTelemetry) y métricas: latencia p95 por etapa,
  tasa de «No lo encuentro» y «No lo sé», reintentos, tasa de rechazo de borradores, uso de GPU.
- **Evaluación continua.** Ampliar el conjunto con preguntas y etiquetas reales (lo que corrigen
  los técnicos y los borradores rechazados), ejecutarlo en CI antes de cada cambio de prompt,
  modelo o troceado, y medir también la calidad de la respuesta, no solo la recuperación.
- **Reranker más barato** (ONNX o GPU dedicada) y `POST /tickets` asíncrono con cola.
- **NER** para enmascarar nombres sin pista antes de abrir la salida a la nube.

## Estructura

```
app/          API FastAPI y configuración
rag/          troceado, ingesta, embeddings, búsqueda híbrida, reranker y /ask
guardrails/   roles, enmascarado y auditoría
llm/          proveedores (local y Claude) y router
mcp_server/   servidor MCP con las 4 herramientas
agents/       clasificador, redactor, skill de respuesta, flujo y aprobación
eval/         conjuntos de evaluación, run_eval y benchmark de modelos
scripts/      generación de datos sintéticos y demos
data/         manuales (Markdown y PDF), boletines e incidencias, todo ficticio
docs/         decisiones técnicas por componente
n8n/          workflow de aprobación
```
