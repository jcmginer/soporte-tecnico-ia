"""Demo: preguntas reales a POST /ask y comparación vectores vs híbrida.

Uso (con docker compose levantado y el índice cargado):
    uv run python -m scripts.demo_busqueda [--api http://127.0.0.1:8000]

1. Hace 3 preguntas (y una fuera de la documentación) a la API y muestra respuesta y citas.
2. Para una pregunta con código de error, compara qué recupera la búsqueda solo por
   vectores y qué recupera la híbrida, antes y después del reranker.
"""

from __future__ import annotations

import argparse
import time

import httpx

from guardrails.roles import Role
from rag.search import search

QUESTIONS = [
    "Mi caldera TD-Condens 30 marca E13, ¿qué hago?",
    "¿Qué le pasó al equipo C24-2206-03223 y cómo se resolvió?",
    "¿Cómo se llena y se purga el circuito de la TD-Condens 24?",
    "¿Qué precio tiene la TD-Aero 9?",  # no está en la documentación
]
COMPARE_QUESTION = "Mi caldera TD-Condens 30 marca E13, ¿qué hago?"
COMPARE_EXPECTED = "td-condens-30:E13"


def ask_demo(api: str) -> None:
    with httpx.Client(base_url=api, timeout=180, headers={"X-Role": "soporte_n1"}) as client:
        for q in QUESTIONS:
            t0 = time.perf_counter()
            r = client.post("/ask", json={"question": q})
            r.raise_for_status()
            data = r.json()
            print(f"\n=== {q}  ({time.perf_counter() - t0:.1f} s)")
            print(f"Respuesta ({data['confidence']}): {data['answer']}")
            for c in data["citations"]:
                # La API omite los campos nulos (las incidencias no tienen apartado ni página)
                where = f", apartado {c['section']}" if c.get("section") else ""
                page = f", pág. {c['page']}" if c.get("page") else ""
                print(f"  · [{c['id']}] {c['document']}{where}{page}")


def _fmt(h, expected: str) -> str:
    mark = "  <== esperado" if h.id == expected else ""
    return (f"{h.id:20} vec#{h.vec_rank or '-':<3} txt#{h.text_rank or '-':<3} "
            f"rerank={h.rerank_score:.3f}{mark}")


def compare_demo() -> None:
    print(f"\n\n=== Comparación: {COMPARE_QUESTION}")
    for mode in ("vector", "hybrid"):
        r = search(COMPARE_QUESTION, mode=mode, role=Role.SOPORTE_N1)
        docs = [h for h in r.candidates if h.doc_type != "ticket"]
        pos = next((i for i, h in enumerate(docs, 1) if h.id == COMPARE_EXPECTED), None)
        label = "Solo vectores" if mode == "vector" else "Híbrida (vectores + texto, RRF)"
        print(f"\n--- {label}")
        print(f"Puesto de {COMPARE_EXPECTED} entre los {len(docs)} candidatos de documentación: "
              f"{pos or 'no aparece'}")
        print("Top 5 tras el reranker:")
        for h in r.hits:
            print(f"  {_fmt(h, COMPARE_EXPECTED)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    ask_demo(args.api)
    compare_demo()


if __name__ == "__main__":
    main()
