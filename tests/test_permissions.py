"""Permisos por rol con la búsqueda real: lo que el rol no puede ver no sale de Postgres.

Test de integración: necesita el índice cargado y Ollama (bge-m3 y, el último, gpt-oss).
"""

import psycopg
import pytest

from app.config import get_settings
from guardrails.roles import Role
from rag.answer import ask
from rag.search import search

BULLETIN_Q = "¿Hay algún boletín interno sobre placas del lote PB-07 con E09 en la TD-Condens 24?"
# TK-00044 se resolvió con el boletín BT-2025-01: hereda su restricción (solo ingeniería)
ENGINEERING_TICKET_Q = "Historial del equipo C24-2406-03844"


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


def test_soporte_n1_no_recibe_el_boletin_ni_como_candidato():
    r = search(BULLETIN_Q, role=Role.SOPORTE_N1)
    assert r.candidates
    assert all(h.required_role == "soporte_n1" for h in r.candidates)
    assert "BT-2025-01" not in [h.id for h in r.candidates]


def test_ingenieria_si_recibe_el_boletin():
    r = search(BULLETIN_Q, role=Role.INGENIERIA)
    assert "BT-2025-01" in [h.id for h in r.hits]


@pytest.mark.parametrize(
    ("role", "visible"),
    [(Role.SOPORTE_N1, False), (Role.TECNICO_CAMPO, False), (Role.INGENIERIA, True)],
)
def test_incidencia_resuelta_con_boletin_solo_para_ingenieria(role, visible):
    ids = [h.id for h in search(ENGINEERING_TICKET_Q, role=role).candidates]
    assert ("TK-00044" in ids) == visible


def test_la_respuesta_a_soporte_n1_no_cita_ni_menciona_el_boletin():
    r = ask(BULLETIN_Q, role=Role.SOPORTE_N1)
    assert "BT-2025-01" not in r.answer
    assert all(c.doc_type != "bulletin" for c in r.citations)
