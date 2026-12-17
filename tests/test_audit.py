"""Registro de auditoría: enmascarado (unitario) y escritura real en Postgres (integración)."""

import uuid

import psycopg
import pytest

from app.config import get_settings
from guardrails import audit


def test_new_entry_enmascara_pregunta_y_respuesta():
    e = audit.new_entry(
        user_id="ana", role="soporte_n1", status="ok", latency_ms=10,
        question="Me llamo Carmen Serrano, tel. 648 971 261",
        answer="Escribe a carmen.serrano@example.com",
    )
    assert e.question == "Me llamo [NOMBRE], tel. [TELÉFONO]"
    assert e.answer == "Escribe a [EMAIL]"


def _db_ready() -> bool:
    try:
        with psycopg.connect(get_settings().database_url, connect_timeout=2):
            return True
    except psycopg.Error:
        return False


@pytest.mark.integration
@pytest.mark.skipif(not _db_ready(), reason="Postgres no disponible")
def test_record_escribe_la_fila_en_postgres():
    user = f"test-{uuid.uuid4()}"  # único: así el test lee y borra solo su fila
    audit.ensure_schema()
    audit.record(audit.new_entry(
        user_id=user, role="tecnico_campo", status="ok", latency_ms=1234,
        question="E13, llamadme al 648 971 261", answer="Limpiar el sifón.",
        retrieved_ids=["td-condens-30:E13", "TK-00030"], cited_ids=["td-condens-30:E13"],
        model="local:gpt-oss:20b", llm_attempts=1,
    ))
    with psycopg.connect(get_settings().database_url) as conn:
        row = conn.execute(
            "SELECT role, question, retrieved_ids, cited_ids, model, latency_ms, created_at"
            " FROM audit_log WHERE user_id = %s", [user],
        ).fetchone()
        conn.execute("DELETE FROM audit_log WHERE user_id = %s", [user])
    role, question, retrieved, cited, model, latency, created_at = row
    assert role == "tecnico_campo" and "[TELÉFONO]" in question
    assert retrieved == ["td-condens-30:E13", "TK-00030"] and cited == ["td-condens-30:E13"]
    assert model == "local:gpt-oss:20b" and latency == 1234 and created_at is not None
