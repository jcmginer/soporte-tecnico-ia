"""Reranking con un cross-encoder (bge-reranker-v2-m3) en CPU.

A diferencia del embedding, que resume pregunta y fragmento por separado en un vector
cada uno, el cross-encoder lee los dos juntos y puntúa cuánto responde uno al otro.
Es más preciso pero mucho más caro (~6 s por 30 pares en CPU), por eso solo se aplica
a los candidatos que ya ha filtrado la búsqueda híbrida.
"""

from __future__ import annotations

from functools import lru_cache

from app.config import get_settings


@lru_cache  # el modelo se carga una vez (~20 s) y se reutiliza
def _model():
    # Import diferido: torch tarda en importarse y solo hace falta al reordenar
    from sentence_transformers import CrossEncoder

    return CrossEncoder(get_settings().rerank_model, max_length=512, device="cpu")


def warm_up() -> None:
    """Carga el modelo por adelantado (al arrancar la API)."""
    _model()


def rerank_scores(question: str, passages: list[str]) -> list[float]:
    """Puntuación entre 0 y 1 (sigmoide) de cada fragmento para la pregunta."""
    scores = _model().predict([(question, p) for p in passages], batch_size=16)
    return [float(s) for s in scores]
