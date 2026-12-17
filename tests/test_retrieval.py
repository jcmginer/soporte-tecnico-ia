"""Recuperación real (búsqueda híbrida + reranking) con 10 preguntas.

Test de integración: necesita Postgres con el índice cargado (uv run python -m rag.ingest)
y Ollama con bge-m3. Si no están, se salta. Ejecutar solo estos: uv run pytest -m integration
"""

import psycopg
import pytest

from app.config import get_settings
from guardrails.roles import Role
from rag import search as search_mod
from rag.search import search


def _index_ready() -> bool:
    try:
        with psycopg.connect(get_settings().database_url, connect_timeout=2) as conn:
            return conn.execute("SELECT count(*) FROM chunks").fetchone()[0] > 0
    except psycopg.Error:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not _index_ready(), reason="Postgres sin índice: ejecuta rag.ingest"),
]

# (pregunta, fragmento esperado entre los 5 recuperados): un id, o "modelo CÓDIGO" para
# aceptar el apartado del manual o cualquier incidencia de ese código en ese modelo.
CASES = [
    # Código de error exacto
    ("Mi caldera TD-Condens 30 marca E13, ¿qué hago?", "td-condens-30:E13"),
    ("La TD-Condens 24 muestra el error E02", "td-condens-24:E02"),
    ("¿Qué significa el código A07 en la bomba de calor TD-Aero 9?", "td-aero-9:A07"),
    ("Error E20 en la TD-Condens 30", "td-condens-30:E20"),  # E20 solo existe en la 30
    # Número de serie (solo lo encuentra el texto completo)
    ("¿Qué incidencias ha tenido el equipo C24-2206-03223?", "TK-00001"),
    ("Historial de la bomba de calor con número de serie A09-2204-06677", "TK-00016"),
    # Síntoma sin código. El manual no describe este síntoma ("desagüe helado"): lo
    # recuperan las incidencias de E13 resueltas, por eso vale manual o incidencia.
    ("Gotea agua por debajo de la caldera TD-Condens 30 y se bloquea", "td-condens-30 E13"),
    # Preguntas generales de manual
    ("¿Qué presión debe tener el circuito de la TD-Condens 24?", "td-condens-24:1"),
    ("¿Cómo se llena y se purga el circuito de la TD-Condens 30?", "td-condens-30:4.3"),
    ("¿Dónde se instala la unidad exterior de la TD-Aero 9?", "td-aero-9:3.1"),
]


@pytest.mark.parametrize(("question", "expected"), CASES, ids=[c[1] for c in CASES])
def test_documento_correcto_entre_los_5(question, expected):
    hits = search(question, role=Role.SOPORTE_N1).hits
    ids = [h.id for h in hits]
    assert len(hits) == 5
    if " " in expected:
        model, code = expected.split()
        ok = any(
            h.model == model and (h.id == f"{model}:{code}" or f"Código de error: {code}." in h.content)
            for h in hits
        )
    else:
        ok = expected in ids
    assert ok, f"{expected} no está en {ids}"


def test_hnsw_con_filtro_llena_los_candidatos(monkeypatch):
    """Obliga a Postgres a usar el índice HNSW (con 390 filas prefiere recorrer la tabla).
    Con el filtro de grupo y de rol, sin hnsw.iterative_scan la rama de documentación
    devolvería 0 filas para una pregunta parecida a una incidencia."""
    s = get_settings()
    forced = s.model_copy(update={"database_url": s.database_url + "?options=-c%20enable_seqscan%3Doff"})
    monkeypatch.setattr(search_mod, "get_settings", lambda: forced)
    r = search(
        "Hola, la caldera no enciende, se oye un clic varias veces y luego se para.",
        role=Role.SOPORTE_N1, use_rerank=False,
    )
    docs = [h for h in r.candidates if h.doc_type != "ticket"]
    assert len(docs) == search_mod.POOL_SLOTS["doc"]


@pytest.mark.parametrize(
    ("role", "phone"), [(Role.SOPORTE_N1, None), (Role.TECNICO_CAMPO, "648 971 261")]
)
def test_contacto_de_la_incidencia_segun_rol(role, phone):
    hits = search("Incidencia del equipo C24-2501-02540", role=role).hits
    ticket = next(h for h in hits if h.id == "TK-00300")
    assert "[TELÉFONO]" in ticket.content and "648 971 261" not in ticket.content
    assert (ticket.contact or {}).get("phone") == phone
