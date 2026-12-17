"""Embeddings con bge-m3 a través de la API compatible con OpenAI de Ollama."""

from __future__ import annotations

from functools import lru_cache

from openai import OpenAI

from app.config import get_settings

BATCH_SIZE = 32


@lru_cache
def _client() -> OpenAI:
    s = get_settings()
    # Ollama ignora la API key, pero el SDK de openai exige una
    return OpenAI(base_url=s.llm_base_url, api_key="not-needed", timeout=120)


def embed(texts: list[str]) -> list[list[float]]:
    """Un vector de 1024 dimensiones por texto, en lotes de BATCH_SIZE."""
    model = get_settings().embed_model
    vectors: list[list[float]] = []
    for i in range(0, len(texts), BATCH_SIZE):
        resp = _client().embeddings.create(model=model, input=texts[i : i + BATCH_SIZE])
        # La API devuelve un índice por vector: se ordena por si llegan desordenados
        vectors += [d.embedding for d in sorted(resp.data, key=lambda d: d.index)]
    return vectors


def to_pgvector(vector: list[float]) -> str:
    """Formato literal de pgvector: '[0.1,0.2,...]'. Evita añadir el paquete pgvector
    para Python solo para esto."""
    return "[" + ",".join(f"{x:.7g}" for x in vector) + "]"
