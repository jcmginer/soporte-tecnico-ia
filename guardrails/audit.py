"""Registro de auditoría de /ask.

Se guarda: usuario, rol, pregunta y respuesta (enmascaradas), ids recuperados y citados,
modelo y motivo de la ruta, intentos, estado y tiempo. No se guarda: el contacto del cliente (va en las citas,
no aquí) ni el texto de los fragmentos (basta su id).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import psycopg

from app.config import get_settings
from guardrails.pii import mask

SCHEMA = Path(__file__).with_name("audit.sql")

_INSERT = """
INSERT INTO audit_log (user_id, role, question, status, retrieved_ids, cited_ids, model,
                       route_reason, llm_attempts, answer, latency_ms, error)
VALUES (%(user_id)s, %(role)s, %(question)s, %(status)s, %(retrieved_ids)s, %(cited_ids)s,
        %(model)s, %(route_reason)s, %(llm_attempts)s, %(answer)s, %(latency_ms)s, %(error)s)
"""


@dataclass(frozen=True)
class AuditEntry:
    user_id: str
    role: str
    question: str  # ya enmascarada
    status: str  # ok | not_found | dont_know | error
    latency_ms: int
    retrieved_ids: list[str] = field(default_factory=list)
    cited_ids: list[str] = field(default_factory=list)
    model: str | None = None
    route_reason: str | None = None
    llm_attempts: int = 0
    answer: str | None = None  # ya enmascarada
    error: str | None = None


def new_entry(*, question: str, answer: str | None = None, **fields) -> AuditEntry:
    """Crea la fila enmascarando los datos personales de la pregunta y de la respuesta."""
    return AuditEntry(question=mask(question), answer=mask(answer) if answer else None, **fields)


def record(entry: AuditEntry) -> None:
    with psycopg.connect(get_settings().database_url) as conn:
        conn.execute(_INSERT, asdict(entry))


def ensure_schema() -> None:
    with psycopg.connect(get_settings().database_url) as conn:
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
