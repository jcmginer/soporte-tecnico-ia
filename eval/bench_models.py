"""Benchmark de modelos: las mismas 10 preguntas con gpt-oss:20b en local y con Claude.

Uso (con docker compose levantado y el índice cargado):
    uv run python -m eval.bench_models

- Busca una sola vez por pregunta (rol soporte_n1) y da los MISMOS 5 fragmentos a los dos
  modelos: así se compara solo el LLM, no la búsqueda.
- Claude recibe lo que decide el router (mismas reglas y mismo enmascarado que /ask).
- Un intento por llamada, sin el reintento de /ask: se mide el modelo tal cual.
- Claude solo se ejecuta si hay ANTHROPIC_API_KEY y ALLOW_CLOUD=true. Si no, su fila queda
  como "desactivado" y el benchmark mide solo el modelo local.

Escribe la tabla en eval/bench_models.md.
"""

from __future__ import annotations

import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from app.config import get_settings
from guardrails.roles import Role
from llm.providers import Completion, LLMProvider, local_provider
from llm.router import route
from rag.answer import SYSTEM_PROMPT, LLMAnswer, build_user_prompt
from rag.search import Hit, search
from tests.test_retrieval import CASES  # las 10 preguntas de los tests de recuperación

OUT = Path(__file__).with_name("bench_models.md")

# $ por millón de tokens (entrada, salida). Si el modelo no está, el coste sale como "—".
PRICES = {"claude-sonnet-5-5": (2.00, 10.00), "claude-opus-5-5": (4.00, 20.00),
          "claude-haiku-5-5": (0.10, 0.50)}


@dataclass
class Result:
    question: str
    completion: Completion
    valid_json: bool
    cites_expected: bool


def _matches(hit_id: str, hits: list[Hit], expected: str) -> bool:
    """Mismo criterio que tests/test_retrieval.py: id exacto o, con "modelo CÓDIGO",
    el apartado del manual o una incidencia de ese código en ese modelo."""
    if " " not in expected:
        return hit_id == expected
    model, code = expected.split()
    h = next((h for h in hits if h.id == hit_id), None)
    return h is not None and h.model == model and (
        h.id == f"{model}:{code}" or f"Código de error: {code}." in h.content
    )


def _run(provider: LLMProvider, question: str, hits: list[Hit], expected: str) -> Result:
    messages = [{"role": "user", "content": build_user_prompt(question, hits)}]
    c = provider.complete_json(SYSTEM_PROMPT, messages, LLMAnswer)
    try:
        parsed = LLMAnswer.model_validate_json(c.text)
    except ValidationError:
        return Result(question, c, valid_json=False, cites_expected=False)
    ok = any(_matches(cid, hits, expected) for cid in parsed.citations)
    return Result(question, c, valid_json=True, cites_expected=ok)


def _cost(model: str, results: list[Result]) -> str:
    name = model.split(":", 1)[1]
    if model.startswith("local:"):
        return "0 € por llamada (hardware propio)"
    if name not in PRICES:
        return "—"
    pin, pout = PRICES[name]
    total = sum((r.completion.input_tokens or 0) * pin + (r.completion.output_tokens or 0) * pout
                for r in results) / 1e6
    return f"{total:.3f} $"


def _summary_row(model: str, results: list[Result]) -> str:
    n = len(results)
    lat = [r.completion.latency_ms for r in results]
    tps = [r.completion.output_tokens / (r.completion.latency_ms / 1000)
           for r in results if r.completion.output_tokens and r.completion.latency_ms]
    tin = statistics.mean(r.completion.input_tokens or 0 for r in results)
    tout = statistics.mean(r.completion.output_tokens or 0 for r in results)
    return (
        f"| {model} | {sum(r.valid_json for r in results)}/{n} "
        f"| {sum(r.cites_expected for r in results)}/{n} "
        f"| {statistics.mean(lat) / 1000:.2f} s | {statistics.median(lat) / 1000:.2f} s "
        f"| {statistics.mean(tps):.0f} | {tin:.0f} / {tout:.0f} | {_cost(model, results)} |"
    )


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # la consola de Windows no es UTF-8
    s = get_settings()
    local = local_provider()
    cloud_ready = s.allow_cloud and s.anthropic_api_key is not None
    cloud_name = f"cloud:{s.claude_model}"

    print("Calentando el modelo local...")
    local.complete_json(SYSTEM_PROMPT, [{"role": "user", "content": "Responde 'ok'."}], LLMAnswer)

    local_res: list[Result] = []
    cloud_res: list[Result] = []
    for i, (question, expected) in enumerate(CASES, 1):
        hits = search(question, role=Role.SOPORTE_N1).hits
        lr = _run(local, question, hits, expected)
        local_res.append(lr)
        line = f"{i:2}. {'✓' if lr.cites_expected else '✗'} local {lr.completion.latency_ms / 1000:.1f} s"
        if cloud_ready:
            r = route(question, hits, "cloud")
            if not r.is_cloud:  # p. ej. contenido interno: el benchmark respeta la regla
                print(f"    {question}: el router no permite la nube ({r.reason})")
            else:
                cr = _run(r.provider, r.question, r.hits, expected)
                cloud_res.append(cr)
                line += f" | {'✓' if cr.cites_expected else '✗'} Claude {cr.completion.latency_ms / 1000:.1f} s"
        print(f"{line}  {question}")

    header = (
        "| Modelo | JSON válido | Cita el documento correcto | Latencia media | Latencia p50 "
        "| Tokens de salida/s | Tokens entrada / salida (media) | Coste de las 10 |\n"
        "|---|---|---|---|---|---|---|---|"
    )
    rows = [_summary_row(local.name, local_res)]
    if cloud_res:
        rows.append(_summary_row(cloud_name, cloud_res))
    else:
        rows.append(f"| {cloud_name} | — | — | — | — | — | — | *desactivado (ALLOW_CLOUD=false)* |")

    detail = ["| # | Pregunta | Esperado | Local | Claude |", "|---|---|---|---|---|"]
    for i, (question, expected) in enumerate(CASES):
        lr = local_res[i]
        cr = cloud_res[i] if i < len(cloud_res) else None
        cell = lambda r: f"{'✓' if r.cites_expected else '✗'} {r.completion.latency_ms / 1000:.1f} s"  # noqa: E731
        detail.append(f"| {i + 1} | {question} | `{expected}` | {cell(lr)} | {cell(cr) if cr else '—'} |")

    notes = [
        "Notas:",
        "- Los dos modelos reciben los mismos 5 fragmentos por pregunta (búsqueda híbrida con "
        "reranking, rol `soporte_n1`). A Claude le llegan enmascarados por el router.",
        "- Un intento por llamada, sin el reintento de `/ask`.",
        "- Tokens de salida/s = tokens de salida / tiempo total de la llamada. Incluye el "
        "razonamiento del modelo y el procesado del prompt: no es la velocidad de generación pura.",
        f"- Local: `{local.name}` en Ollama (RTX 4080 SUPER, 16 GB), ya cargado en memoria.",
    ]
    if not cloud_res:
        notes.append(
            "- Claude está desactivado por defecto (`ALLOW_CLOUD=false`). Para "
            "compararlo, pon `ALLOW_CLOUD=true` y `ANTHROPIC_API_KEY` en `.env` y vuelve a "
            "ejecutar `uv run python -m eval.bench_models`."
        )

    md = "\n".join(["# Benchmark de modelos", "", header, *rows, "", *notes, "",
                    "## Por pregunta", "", *detail, ""])
    OUT.write_bytes(md.encode("utf-8"))
    print("\n" + "\n".join([header, *rows]) + f"\n\nGuardado en {OUT}")


if __name__ == "__main__":
    main()
