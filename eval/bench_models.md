# Benchmark de modelos

| Modelo | JSON válido | Cita el documento correcto | Latencia media | Latencia p50 | Tokens de salida/s | Tokens entrada / salida (media) | Coste de las 10 |
|---|---|---|---|---|---|---|---|
| local:gpt-oss:20b | 10/10 | 10/10 | 1.27 s | 1.19 s | 106 | 1140 / 136 | 0 € por llamada (hardware propio) |
| cloud:claude-sonnet-5-5 | — | — | — | — | — | — | *desactivado (ALLOW_CLOUD=false)* |

Notas:
- Los dos modelos reciben los mismos 5 fragmentos por pregunta (búsqueda híbrida con reranking, rol `soporte_n1`). A Claude le llegan enmascarados por el router.
- Un intento por llamada, sin el reintento de `/ask`.
- Tokens de salida/s = tokens de salida / tiempo total de la llamada. Incluye el razonamiento del modelo y el procesado del prompt: no es la velocidad de generación pura.
- Local: `local:gpt-oss:20b` en Ollama (RTX 4080 SUPER, 16 GB), ya cargado en memoria.
- Claude está desactivado por defecto (`ALLOW_CLOUD=false`). Para compararlo, pon `ALLOW_CLOUD=true` y `ANTHROPIC_API_KEY` en `.env` y vuelve a ejecutar `uv run python -m eval.bench_models`.

## Por pregunta

| # | Pregunta | Esperado | Local | Claude |
|---|---|---|---|---|
| 1 | Mi caldera TD-Condens 30 marca E13, ¿qué hago? | `td-condens-30:E13` | ✓ 1.1 s | — |
| 2 | La TD-Condens 24 muestra el error E02 | `td-condens-24:E02` | ✓ 1.6 s | — |
| 3 | ¿Qué significa el código A07 en la bomba de calor TD-Aero 9? | `td-aero-9:A07` | ✓ 1.1 s | — |
| 4 | Error E20 en la TD-Condens 30 | `td-condens-30:E20` | ✓ 1.2 s | — |
| 5 | ¿Qué incidencias ha tenido el equipo C24-2206-03223? | `TK-00001` | ✓ 0.8 s | — |
| 6 | Historial de la bomba de calor con número de serie A09-2204-06677 | `TK-00016` | ✓ 1.7 s | — |
| 7 | Gotea agua por debajo de la caldera TD-Condens 30 y se bloquea | `td-condens-30 E13` | ✓ 2.3 s | — |
| 8 | ¿Qué presión debe tener el circuito de la TD-Condens 24? | `td-condens-24:1` | ✓ 0.8 s | — |
| 9 | ¿Cómo se llena y se purga el circuito de la TD-Condens 30? | `td-condens-30:4.3` | ✓ 1.3 s | — |
| 10 | ¿Dónde se instala la unidad exterior de la TD-Aero 9? | `td-aero-9:3.1` | ✓ 0.8 s | — |
