"""Evaluación: búsqueda (recall@5 y MRR) y clasificador (acierto).

Uso (con docker compose levantado y el índice cargado):
    uv run python -m eval.run_eval

- Búsqueda: las 30 preguntas de eval/questions.jsonl, nuevas (no son las 10 con las que se
  ajustó la búsqueda, las de tests/test_retrieval.py), con tres configuraciones de search(): solo vectores,
  híbrida (vectores + texto con RRF) e híbrida con reranking. Las tres devuelven 5
  fragmentos con las mismas cuotas (3 de documentación + 2 incidencias).
- Clasificador: las 50 incidencias de eval/tickets_eval.csv con el modelo local. Con un
  código conocido, enforce_rules() corrige la categoría, así que se mide por separado: el
  acierto del LLM antes de la regla, el final, y el de las incidencias sin código, donde
  solo decide el LLM.
- Solo el modelo local: los agentes no usan la nube (los datos de las incidencias no salen).

Escribe las tablas en eval/resultados.md.
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from agents.classifier import LLMClassification, classify
from guardrails.roles import Role
from llm.providers import Completion, LLMProvider, local_provider
from rag.search import Hit, search

HERE = Path(__file__).parent
QUESTIONS = HERE / "questions.jsonl"
TICKETS = HERE / "tickets_eval.csv"
OUT = HERE / "resultados.md"
K = 5

# (nombre en la tabla, argumentos de search())
CONFIGS: list[tuple[str, dict[str, Any]]] = [
    ("Solo vectores", {"mode": "vector", "use_rerank": False}),
    ("Híbrida (RRF)", {"mode": "hybrid", "use_rerank": False}),
    ("Híbrida + reranking", {"mode": "hybrid", "use_rerank": True}),
]


# ---------- Datos ----------

def load_questions(path: Path = QUESTIONS) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_tickets(path: Path = TICKETS) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


# ---------- Métricas (funciones puras, con tests en tests/test_eval.py) ----------

def is_relevant(hit: Hit, fuente: str) -> bool:
    """Un id exacto, o "modelo CÓDIGO": el apartado del manual de ese código o una
    incidencia de ese código en ese modelo (el criterio de tests/test_retrieval.py)."""
    if " " not in fuente:
        return hit.id == fuente
    model, code = fuente.split()
    return hit.model == model and (
        hit.id == f"{model}:{code}" or f"Código de error: {code}." in hit.content
    )


def first_relevant_rank(hits: list[Hit], fuentes: list[str]) -> int | None:
    """Puesto (1..K) del primer fragmento relevante, o None si no hay ninguno en los K."""
    for rank, h in enumerate(hits[:K], 1):
        if any(is_relevant(h, f) for f in fuentes):
            return rank
    return None


def recall_mrr(ranks: list[int | None]) -> tuple[float, float]:
    """recall@K: fracción de preguntas con algo relevante en los K.
    MRR: media de 1/puesto del primer relevante (0 si no aparece)."""
    n = len(ranks)
    return sum(r is not None for r in ranks) / n, sum(1 / r for r in ranks if r) / n


# ---------- Búsqueda ----------

@dataclass
class QResult:
    q: dict[str, Any]
    ranks: dict[str, int | None]  # por configuración
    ms: dict[str, int]


def eval_search(questions: list[dict[str, Any]]) -> list[QResult]:
    out = []
    for i, q in enumerate(questions, 1):
        ranks, ms = {}, {}
        for name, kw in CONFIGS:
            t0 = time.perf_counter()
            hits = search(q["pregunta"], role=Role(q["rol"]), **kw).hits
            ms[name] = _ms(t0)
            ranks[name] = first_relevant_rank(hits, q["fuentes"])
        out.append(QResult(q, ranks, ms))
        print(f"{i:2}. " + " ".join(f"{_rank(ranks[n]):>3}" for n, _ in CONFIGS) + f"  {q['pregunta']}")
    return out


def search_tables(results: list[QResult]) -> list[str]:
    lines = ["| Configuración | recall@5 | MRR | Latencia media |", "|---|---|---|---|"]
    for name, _ in CONFIGS:
        r, m = recall_mrr([x.ranks[name] for x in results])
        lat = statistics.mean(x.ms[name] for x in results) / 1000
        lines.append(f"| {name} | {_pct(r)} | {_dec(m)} | {_dec(lat)} s |")

    lines += ["", "Por tipo de pregunta (recall@5 / MRR):", "",
              "| Tipo | n | " + " | ".join(n for n, _ in CONFIGS) + " |",
              "|---|---|" + "---|" * len(CONFIGS)]
    for tipo in dict.fromkeys(x.q["tipo"] for x in results):  # en orden de aparición
        group = [x for x in results if x.q["tipo"] == tipo]
        cells = []
        for name, _ in CONFIGS:
            r, m = recall_mrr([x.ranks[name] for x in group])
            cells.append(f"{_pct(r)} / {_dec(m)}")
        lines.append(f"| {tipo} | {len(group)} | " + " | ".join(cells) + " |")

    lines += ["", "## Búsqueda: por pregunta", "",
              "Puesto del primer fragmento correcto entre los 5 (✗ = no está).", "",
              "| id | Tipo | Pregunta | Correcto | " + " | ".join(n for n, _ in CONFIGS) + " |",
              "|---|---|---|---|" + "---|" * len(CONFIGS)]
    for x in results:
        fuentes = ", ".join(f"`{f}`" for f in x.q["fuentes"])
        lines.append(f"| {x.q['id']} | {x.q['tipo']} | {x.q['pregunta']} | {fuentes} | "
                     + " | ".join(_rank(x.ranks[n]) for n, _ in CONFIGS) + " |")
    return lines


# ---------- Clasificador ----------

class CapturingProvider:
    """Envuelve al proveedor y guarda su última respuesta, para ver qué categoría dio el
    LLM ANTES de enforce_rules() (≈ un spy de Jest: delega y apunta)."""

    def __init__(self, inner: LLMProvider) -> None:
        self.inner, self.name = inner, inner.name
        self.last: Completion | None = None

    def complete_json(self, system: str, messages: list[dict[str, str]],
                      schema: type[BaseModel]) -> Completion:
        self.last = self.inner.complete_json(system, messages, schema)
        return self.last


@dataclass
class TResult:
    t: dict[str, str]
    llm: str | None  # categoría del LLM antes de la regla (None: sin JSON válido)
    final: str | None  # la que devuelve classify()
    ms: int


def llm_category(c: Completion | None) -> str | None:
    if c is None:
        return None
    try:
        return LLMClassification.model_validate_json(c.text).categoria
    except ValidationError:
        return None


def eval_classifier(tickets: list[dict[str, str]], provider: LLMProvider) -> list[TResult]:
    spy = CapturingProvider(provider)
    out = []
    for i, t in enumerate(tickets, 1):
        ticket = {"id": t["id"], "descripcion": t["descripcion"],
                  "codigo_error": t["codigo_error"] or None, "numero_serie": t["numero_serie"]}
        spy.last = None
        t0 = time.perf_counter()
        res = classify(ticket, provider=spy, log=False)
        r = TResult(t, llm_category(spy.last), res.categoria if res else None, _ms(t0))
        out.append(r)
        ok = "✓" if r.final == t["categoria"] else "✗"
        print(f"{i:2}. {ok} {t['id']} esperada={t['categoria']} llm={r.llm} final={r.final}")
    return out


def hits(results: list[TResult], attr: str) -> str:
    n = len(results)
    k = sum(getattr(r, attr) == r.t["categoria"] for r in results)
    return f"{k}/{n} ({_pct(k / n)})" if n else "—"


def classifier_tables(results: list[TResult], model: str) -> list[str]:
    con = [r for r in results if r.t["codigo_error"]]
    sin = [r for r in results if not r.t["codigo_error"]]
    lat = statistics.mean(r.ms for r in results) / 1000
    lines = [
        f"| Modelo | Con código ({len(con)}): LLM antes de la regla | Con código: final "
        f"| Sin código ({len(sin)}): solo LLM | Total final | Latencia media |",
        "|---|---|---|---|---|---|",
        f"| {model} | {hits(con, 'llm')} | {hits(con, 'final')} | {hits(sin, 'final')} "
        f"| {hits(results, 'final')} | {_dec(lat)} s |",
    ]
    fails = [r for r in results if r.final != r.t["categoria"] or r.llm != r.t["categoria"]]
    lines += ["", "## Clasificador: fallos", "",
              "Incidencias donde el LLM o el resultado final no coinciden con la categoría correcta.", "",
              "| id | Código | Descripción | Correcta | LLM | Final |", "|---|---|---|---|---|---|"]
    for r in fails:
        lines.append(f"| {r.t['id']} | {r.t['codigo_error'] or '—'} | {r.t['descripcion']} "
                     f"| {r.t['categoria']} | {r.llm or 'sin JSON'} | {r.final or 'sin JSON'} |")
    confusions = Counter((r.t["categoria"], r.final) for r in sin if r.final != r.t["categoria"])
    if confusions:
        lines += ["", "Confusiones sin código (correcta → final): "
                  + "; ".join(f"{a} → {b} ({n})" for (a, b), n in confusions.most_common())]
    return lines


# ---------- Salida ----------

def _ms(t0: float) -> int:
    return round((time.perf_counter() - t0) * 1000)


def _rank(r: int | None) -> str:
    return str(r) if r else "✗"


def _pct(x: float) -> str:
    return f"{x * 100:.0f} %"


def _dec(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # la consola de Windows no es UTF-8
    local = local_provider()
    questions, tickets = load_questions(), load_tickets()

    print("Calentando el reranker y el modelo local...")
    search("calentamiento", role=Role.SOPORTE_N1)
    local.complete_json("Responde en JSON.", [{"role": "user", "content": "ok"}], LLMClassification)

    print(f"\nBúsqueda: {len(questions)} preguntas (puesto en " + ", ".join(n for n, _ in CONFIGS) + ")")
    sr = eval_search(questions)
    print(f"\nClasificador: {len(tickets)} incidencias con {local.name}")
    cr = eval_classifier(tickets, local)

    st = search_tables(sr)
    ct = classifier_tables(cr, local.name)
    summary_end = st.index("")  # la primera tabla acaba en la primera línea vacía
    md = [
        "# Resultados de la evaluación", "",
        "Generado con `uv run python -m eval.run_eval`. Datos sintéticos y preguntas escritas a "
        "mano: ver los límites en `docs/decisiones.md` (apartado Evaluación).", "",
        "## Búsqueda", "",
        f"{len(questions)} preguntas nuevas (`eval/questions.jsonl`), 5 fragmentos por pregunta "
        "(3 de documentación + 2 incidencias), con el rol de cada pregunta.", "",
        *st[:summary_end], "", *st[summary_end + 1:], "",
        "## Clasificador", "",
        f"{len(tickets)} incidencias (`eval/tickets_eval.csv`). Con un código conocido, "
        "`enforce_rules()` fija la categoría del manual: el acierto del LLM se ve en «antes de "
        "la regla» y en las incidencias sin código.", "",
        *ct, "",
        f"- Local: `{local.name}` en Ollama, temperatura 0. Una ejecución: con un LLM, otra "
        "ejecución puede cambiar alguna clasificación.", "",
    ]
    OUT.write_bytes("\n".join(md).encode("utf-8"))  # LF también en Windows
    print("\n" + "\n".join(st[:summary_end] + [""] + ct[:4]) + f"\n\nGuardado en {OUT}")


if __name__ == "__main__":
    main()
