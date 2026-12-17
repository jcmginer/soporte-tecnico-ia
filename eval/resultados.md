# Resultados de la evaluación

Generado con `uv run python -m eval.run_eval`. Datos sintéticos y preguntas escritas a mano: ver los límites en `docs/decisiones.md` (apartado Evaluación).

## Búsqueda

30 preguntas nuevas (`eval/questions.jsonl`), 5 fragmentos por pregunta (3 de documentación + 2 incidencias), con el rol de cada pregunta.

| Configuración | recall@5 | MRR | Latencia media |
|---|---|---|---|
| Solo vectores | 80 % | 0,70 | 0,04 s |
| Híbrida (RRF) | 93 % | 0,68 | 0,03 s |
| Híbrida + reranking | 97 % | 0,90 | 8,32 s |

Por tipo de pregunta (recall@5 / MRR):

| Tipo | n | Solo vectores | Híbrida (RRF) | Híbrida + reranking |
|---|---|---|---|---|
| codigo | 8 | 75 % / 0,44 | 100 % / 0,49 | 100 % / 0,92 |
| serie | 4 | 25 % / 0,25 | 50 % / 0,38 | 100 % / 1,00 |
| sintoma | 8 | 88 % / 0,81 | 100 % / 0,76 | 88 % / 0,78 |
| general | 7 | 100 % / 1,00 | 100 % / 0,86 | 100 % / 0,93 |
| boletin | 3 | 100 % / 1,00 | 100 % / 1,00 | 100 % / 1,00 |

## Búsqueda: por pregunta

Puesto del primer fragmento correcto entre los 5 (✗ = no está).

| id | Tipo | Pregunta | Correcto | Solo vectores | Híbrida (RRF) | Híbrida + reranking |
|---|---|---|---|---|---|---|
| q01 | codigo | La TD-Condens 24 se ha bloqueado con E04, ¿puedo rearmarla? | `td-condens-24:E04` | ✗ | 5 | 1 |
| q02 | codigo | ¿Qué indica el error E14 en una TD-Condens 30 y qué hay que hacer? | `td-condens-30:E14` | 3 | 2 | 1 |
| q03 | codigo | La bomba de calor TD-Aero 9 marca A06, ¿qué reviso? | `td-aero-9:A06` | ✗ | 5 | 1 |
| q04 | codigo | Me sale E18 en la TD-Condens 24, ¿sigue funcionando la caldera? | `td-condens-24:E18` | 5 | 5 | 3 |
| q05 | codigo | Código A15 en la TD-Aero 9: ¿qué rango de tensión admite? | `td-aero-9:A15` | 2 | 3 | 1 |
| q06 | codigo | TD-Condens 30 con E07, ¿se puede seguir usando la calefacción? | `td-condens-30:E07` | 1 | 1 | 1 |
| q07 | codigo | La TD-Condens 24 muestra E15, ¿cómo se desbloquea? | `td-condens-24:E15` | 1 | 1 | 1 |
| q08 | codigo | ¿Qué resistencia debe dar la sonda del error A08 en la TD-Aero 9? | `td-aero-9:A08` | 2 | 2 | 1 |
| q09 | serie | ¿Qué le pasó al equipo C30-2301-02343? | `TK-00042` | ✗ | ✗ | 1 |
| q10 | serie | Incidencias registradas del número de serie C30-2211-03536 | `TK-00049` | ✗ | 2 | 1 |
| q11 | serie | ¿Qué avería tuvo la bomba de calor A09-2208-05757 y cómo se resolvió? | `TK-00051` | 1 | 1 | 1 |
| q12 | serie | Busca la incidencia de la caldera C24-2107-02963 | `TK-00052` | ✗ | ✗ | 1 |
| q13 | sintoma | Si funcionan a la vez la vitrocerámica y la lavadora, la TD-Condens 24 se apaga | `td-condens-24 E12` | 1 | 1 | ✗ |
| q14 | sintoma | En la TD-Condens 30, cuando alguien se ducha se ponen calientes los radiadores | `td-condens-30 E20` | ✗ | 4 | 1 |
| q15 | sintoma | Las aspas del ventilador exterior de la TD-Aero 9 están quietas aunque la máquina está encendida | `td-aero-9 A05` | 1 | 1 | 1 |
| q16 | sintoma | El depósito de la TD-Aero 9 no pasa de 60 grados en el ciclo semanal y el agua sale templada | `td-aero-9 A16` | 1 | 1 | 1 |
| q17 | sintoma | La tubería de salida de la TD-Condens 30 quema al tocarla y la caldera se bloquea por temperatura | `td-condens-30 E04` | 2 | 2 | 1 |
| q18 | sintoma | El manómetro de la TD-Condens 24 está por debajo de medio bar | `td-condens-24 E02` | 1 | 1 | 1 |
| q19 | sintoma | Desde el último apagón, el mando de la TD-Aero 9 no encuentra la unidad de fuera | `td-aero-9 A11` | 1 | 3 | 4 |
| q20 | sintoma | La TD-Condens 30 intenta encender, se oye el chispazo pero no prende la llama | `td-condens-30 E01` | 1 | 1 | 1 |
| q21 | general | ¿Qué presión de gas de alimentación necesita la TD-Condens 30 con propano? | `td-condens-30:3.3` | 1 | 2 | 1 |
| q22 | general | ¿Cuánto CO2 debe dar la TD-Condens 24 en gas natural al ponerla en marcha? | `td-condens-24:3.5` | 1 | 1 | 1 |
| q23 | general | ¿Qué refrigerante usa la TD-Aero 9 y qué COP tiene? | `td-aero-9:1` | 1 | 1 | 1 |
| q24 | general | ¿Cuánto dura la garantía de la TD-Condens 24 y qué no cubre? | `td-condens-24:6` | 1 | 1 | 1 |
| q25 | general | ¿Qué incluye la revisión anual de la bomba de calor TD-Aero 9? | `td-aero-9:4.2` | 1 | 2 | 2 |
| q26 | general | ¿Se puede instalar la TD-Condens 30 en un baño? | `td-condens-30:3.1` | 1 | 1 | 1 |
| q27 | general | ¿Qué caudal mínimo de agua hay que comprobar al poner en marcha la TD-Aero 9? | `td-aero-9:3.5` | 1 | 1 | 1 |
| q28 | boletin | ¿Hay algún problema conocido del firmware de la unidad exterior de la TD-Aero 9 con los desescarches? | `BT-2026-01` | 1 | 1 | 1 |
| q29 | boletin | Una TD-Condens 30 recién instalada da E10 y E02 una y otra vez, ¿hay un procedimiento de purga especial? | `BT-2025-02` | 1 | 1 | 1 |
| q30 | boletin | Una TD-Condens 24 fabricada en junio de 2024 tiene E09 intermitente, ¿se cambia la placa sin cargo? | `BT-2025-01` | 1 | 1 | 1 |

## Clasificador

50 incidencias (`eval/tickets_eval.csv`). Con un código conocido, `enforce_rules()` fija la categoría del manual: el acierto del LLM se ve en «antes de la regla» y en las incidencias sin código.

| Modelo | Con código (20): LLM antes de la regla | Con código: final | Sin código (30): solo LLM | Total final | Latencia media |
|---|---|---|---|---|---|
| local:gpt-oss:20b | 20/20 (100 %) | 20/20 (100 %) | 25/30 (83 %) | 45/50 (90 %) | 1,14 s |

## Clasificador: fallos

Incidencias donde el LLM o el resultado final no coinciden con la categoría correcta.

| id | Código | Descripción | Correcta | LLM | Final |
|---|---|---|---|---|---|
| EV-23 | — | He pulsado el botón de reset tantas veces que ya no responde. | encendido | electronica | electronica |
| EV-33 | — | Cada lunes el panel avisa de que el ciclo de desinfección del depósito no ha terminado. | sensores | refrigeracion | refrigeracion |
| EV-35 | — | Ha helado y el tubo de plástico que sale a la fachada está congelado; la caldera no arranca. | humos | hidraulica | hidraulica |
| EV-44 | — | Subo el termostato del salón y la caldera ni se entera. | comunicaciones | encendido | encendido |
| EV-50 | — | Al arrancar la bomba de calor salta el diferencial de la casa. | compresor | electronica | electronica |

Confusiones sin código (correcta → final): encendido → electronica (1); sensores → refrigeracion (1); humos → hidraulica (1); comunicaciones → encendido (1); compresor → electronica (1)

- Local: `local:gpt-oss:20b` en Ollama, temperatura 0. Una ejecución: con un LLM, otra ejecución puede cambiar alguna clasificación.
