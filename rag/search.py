"""Búsqueda híbrida: vectores + texto completo, fusionados con RRF, y reranking.

Una sola consulta SQL saca el top 30 por vector y el top 30 por texto y los fusiona
con Reciprocal Rank Fusion: score = Σ 1 / (k + posición) en cada lista (k = 60).
RRF solo usa posiciones, no puntuaciones: la distancia coseno y ts_rank están en
escalas distintas y sumarlas directamente no tendría sentido.

Después, el reranker (cross-encoder) lee pregunta y fragmento juntos y reordena
los 30 candidatos; nos quedamos con los 5 mejores.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings
from guardrails.roles import Role, can_see_contact, visible_levels
from rag.embeddings import embed, to_pgvector
from rag.rerank import rerank_scores

Mode = Literal["vector", "text", "hybrid"]  # ≈ type Mode = 'vector' | 'text' | 'hybrid'

CANDIDATES = 30  # por lista (vector y texto) y por grupo (documentación e incidencias)
RRF_K = 60
# Plazas por grupo: en el pool que va al reranker y en el resultado final.
# Si un grupo no llena las suyas, las ocupa el otro.
POOL_SLOTS = {"doc": 20, "ticket": 10}
TOP_SLOTS = {"doc": 3, "ticket": 2}
# Los N primeros de cada lista entran siempre al pool. Con RRF, un 1.º puesto en una
# sola lista (p. ej. un número de serie exacto, que solo encuentra el texto) puntúa
# menos que un fragmento mediocre en las dos, y podría quedarse fuera.
PROTECTED_RANK = 3

# Texto: un fragmento entra si contiene alguna palabra de la pregunta (OR; con AND,
# una pregunta en lenguaje natural casi nunca coincidiría entera) y puntúa por la
# suma del IDF de esas palabras: una versión simplificada de BM25.
_SQL = """
-- Permisos: las tres ramas (vector-documentación, vector-incidencias y texto) filtran
-- por required_role. Lo que el rol no puede ver no sale de Postgres, así que no llega
-- al reranker, al prompt ni al modo debug.
WITH q AS (
  SELECT %(qvec)s::vector AS v,
         tsvector_to_array(to_tsvector('simple_es', %(qtext)s)) AS words
),
-- IDF de cada palabra de la pregunta: cuanto más rara en el índice, más pesa.
-- ts_rank de Postgres no la tiene, y sin ella "caldera" pesaría tanto como "E13".
terms AS (
  SELECT t.word, ln(1 + (n.total - t.ndoc + 0.5) / (t.ndoc + 0.5)) AS idf
  FROM chunk_terms t, q, (SELECT count(*)::float AS total FROM chunks) AS n
  WHERE t.word = ANY(q.words)
),
-- Documentación (manuales y boletines) e incidencias compiten por separado: hay 300
-- incidencias y un solo apartado de manual por código, y en una lista única las
-- incidencias se quedarían con todas las plazas.
vec AS (  -- ORDER BY distancia + LIMIT en cada subconsulta: así puede usar el índice HNSW
  SELECT id, score, row_number() OVER (PARTITION BY grp ORDER BY dist) AS rank
  FROM (
    (SELECT c.id, 'doc' AS grp, c.embedding <=> q.v AS dist, 1 - (c.embedding <=> q.v) AS score
     FROM chunks c, q WHERE c.doc_type <> 'ticket' AND c.required_role = ANY(%(roles)s)
     ORDER BY c.embedding <=> q.v LIMIT %(n)s)
    UNION ALL
    (SELECT c.id, 'ticket', c.embedding <=> q.v, 1 - (c.embedding <=> q.v)
     FROM chunks c, q WHERE c.doc_type = 'ticket' AND c.required_role = ANY(%(roles)s)
     ORDER BY c.embedding <=> q.v LIMIT %(n)s)
  ) AS v
),
txt AS (  -- puntuación = suma del IDF de las palabras de la pregunta que contiene el fragmento
  SELECT id, score, rank
  FROM (
    SELECT id, score, row_number() OVER (PARTITION BY grp ORDER BY score DESC, id) AS rank
    FROM (
      SELECT c.id, (c.doc_type = 'ticket') AS grp, sum(t.idf) AS score
      FROM chunks c JOIN terms t ON c.tsv @@ to_tsquery('simple_es', quote_literal(t.word))
      WHERE c.required_role = ANY(%(roles)s)
      GROUP BY c.id, c.doc_type
    ) AS scored
  ) AS t
  WHERE rank <= %(n)s
),
fused AS (
  SELECT coalesce(vec.id, txt.id) AS id,
         vec.rank AS vec_rank, vec.score AS vec_score,
         txt.rank AS text_rank, txt.score AS text_score,
         coalesce(1.0 / (%(rrf_k)s + vec.rank), 0)
           + coalesce(1.0 / (%(rrf_k)s + txt.rank), 0) AS rrf
  FROM vec FULL OUTER JOIN txt ON vec.id = txt.id  -- un fragmento puede estar en una sola lista
)
SELECT c.id, c.doc_id, c.doc_type, c.doc_title, c.model, c.section, c.page,
       c.required_role, c.context, c.content,
       f.vec_rank, f.vec_score, f.text_rank, f.text_score, f.rrf,
       CASE WHEN tc.ticket_id IS NOT NULL THEN jsonb_build_object(
         'name', tc.name, 'phone', tc.phone, 'address', tc.address, 'email', tc.email)
       END AS contact
FROM fused f JOIN chunks c USING (id)
-- Contacto solo si el rol puede verlo: con %(contact)s = false el JOIN no encuentra nada
LEFT JOIN ticket_contacts tc ON tc.ticket_id = c.id AND %(contact)s
ORDER BY f.rrf DESC, c.id
"""


@dataclass(frozen=True)
class Hit:
    id: str
    doc_id: str
    doc_type: str
    doc_title: str
    model: str | None
    section: str | None
    page: int | None
    required_role: str
    context: str
    content: str
    vec_rank: int | None
    vec_score: float | None
    text_rank: int | None
    text_score: float | None
    rrf: float
    rerank_score: float | None = None
    contact: dict[str, str | None] | None = None  # no va al reranker ni al prompt


@dataclass(frozen=True)
class SearchResult:
    candidates: list[Hit]  # los que entran al reranker, en su orden de entrada
    hits: list[Hit]  # los 5 finales (3 de documentación + 2 incidencias)


def _order(rows: list[Hit], mode: Mode) -> list[Hit]:
    if mode == "vector":
        return sorted((h for h in rows if h.vec_rank), key=lambda h: h.vec_rank)
    if mode == "text":
        return sorted((h for h in rows if h.text_rank), key=lambda h: h.text_rank)
    return rows  # hybrid: ya viene ordenado por RRF


def _group(h: Hit) -> str:
    return "ticket" if h.doc_type == "ticket" else "doc"


def _take(ranked: list[Hit], slots: dict[str, int]) -> list[Hit]:
    """Los mejores de cada grupo según sus plazas, conservando el orden de `ranked`.
    Las plazas que un grupo no llena pasan al otro."""
    chosen: set[str] = set()
    for group, n in slots.items():
        chosen.update([h.id for h in ranked if _group(h) == group][:n])
    for h in ranked:  # relleno
        if len(chosen) >= sum(slots.values()):
            break
        chosen.add(h.id)
    return [h for h in ranked if h.id in chosen]


def search(
    question: str,
    *,
    role: Role,  # obligatorio y sin valor por defecto: no se puede buscar sin rol
    mode: Mode = "hybrid",
    use_rerank: bool = True,
    candidates: int = CANDIDATES,
    top_slots: dict[str, int] | None = None,
) -> SearchResult:
    # Plazas finales por grupo; un grupo que no aparece tampoco entra en el pool
    # (p. ej. {"ticket": 5}: solo incidencias, y el reranker puntúa 10 en vez de 30).
    top = top_slots or TOP_SLOTS
    pool_slots = {g: POOL_SLOTS[g] for g in top}
    qvec = to_pgvector(embed([question])[0])
    params = {"qvec": qvec, "qtext": question, "n": candidates, "rrf_k": RRF_K,
              "roles": visible_levels(role), "contact": can_see_contact(role)}
    with psycopg.connect(get_settings().database_url, row_factory=dict_row) as conn:
        with conn.transaction():
            # Con un WHERE, HNSW saca primero los ef_search (40) vecinos más cercanos y
            # después filtra: si casi todos son del otro grupo o de un rol sin permiso,
            # devuelve menos de 30 filas, o ninguna. El escaneo iterativo de pgvector 0.8
            # sigue recorriendo el grafo hasta llenar el LIMIT. relaxed_order puede
            # desordenar algo, pero el row_number() de la consulta reordena por distancia.
            conn.execute("SET LOCAL hnsw.iterative_scan = relaxed_order")
            rows = [Hit(**r) for r in conn.execute(_SQL, params).fetchall()]

    ordered = _order(rows, mode)
    if mode == "hybrid":
        protected = [h for h in ordered if min(h.vec_rank or 99, h.text_rank or 99) <= PROTECTED_RANK]
        ordered = protected + [h for h in ordered if h not in protected]
    pool = _take(ordered, pool_slots)
    if not use_rerank or not pool:
        return SearchResult(candidates=pool, hits=_take(pool, top))

    scores = rerank_scores(question, [h.context + "\n" + h.content for h in pool])
    scored = [replace(h, rerank_score=s) for h, s in zip(pool, scores, strict=True)]
    ranked = sorted(scored, key=lambda h: h.rerank_score, reverse=True)
    return SearchResult(candidates=scored, hits=_take(ranked, top))
