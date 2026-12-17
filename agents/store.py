"""Acceso a Postgres de los agentes: incidencias nuevas, borradores y pasos de los agentes.

Todo lo que se guarda pasa antes por mask(): ni la descripción, ni el borrador, ni los
argumentos o resultados de las herramientas guardan teléfonos, emails o direcciones.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import get_settings
from guardrails.pii import NAME, mask

SCHEMA = Path(__file__).with_name("schema.sql")
MAX_RESULT_CHARS = 2000  # lo que se guarda del resultado de cada paso


class Conflict(Exception):
    """La incidencia no está en el estado que pide la operación (la API responde 409)."""


class NotFound(Exception):
    """La incidencia no existe (la API responde 404)."""


def _connect() -> psycopg.Connection:
    return psycopg.connect(get_settings().database_url, row_factory=dict_row)


def ensure_schema() -> None:
    with _connect() as conn:
        conn.execute(SCHEMA.read_text(encoding="utf-8"))


# --- Incidencias -----------------------------------------------------------------


def create_ticket(
    *, created_by: str, descripcion: str, numero_serie: str | None, codigo_error: str | None,
    known_name: str | None = None,
) -> str:
    known = {NAME: known_name} if known_name else None
    with _connect() as conn:
        row = conn.execute(
            "INSERT INTO tickets (created_by, numero_serie, codigo_error, descripcion) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            [created_by, numero_serie, codigo_error, mask(descripcion, known)],
        ).fetchone()
    return row["id"]


def get_ticket(ticket_id: str) -> dict[str, Any]:
    with _connect() as conn:
        ticket = conn.execute("SELECT * FROM tickets WHERE id = %s", [ticket_id]).fetchone()
        if ticket is None:
            raise NotFound(ticket_id)
        ticket["borrador"] = conn.execute(
            "SELECT * FROM ticket_drafts WHERE ticket_id = %s ORDER BY id DESC LIMIT 1",
            [ticket_id],
        ).fetchone()
        ticket["pasos"] = conn.execute(
            "SELECT agent, step, kind, tool, args, result, error, model, latency_ms "
            "FROM agent_steps WHERE ticket_id = %s ORDER BY id",
            [ticket_id],
        ).fetchall()
    return ticket


def list_tickets(estado: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    with _connect() as conn:
        return conn.execute(
            "SELECT id, created_at, numero_serie, codigo_error, estado, categoria, urgencia "
            "FROM tickets WHERE %(estado)s::text IS NULL OR estado = %(estado)s "
            "ORDER BY created_at DESC LIMIT %(limit)s",
            {"estado": estado, "limit": limit},
        ).fetchall()


def set_classification(
    ticket_id: str, *, categoria: str, urgencia: str, en_garantia: bool | None, motivo: str
) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE tickets SET categoria = %s, urgencia = %s, en_garantia = %s, motivo = %s "
            "WHERE id = %s",
            [categoria, urgencia, en_garantia, mask(motivo), ticket_id],
        )


def set_estado(ticket_id: str, estado: str) -> None:
    with _connect() as conn:
        conn.execute("UPDATE tickets SET estado = %s WHERE id = %s", [estado, ticket_id])


# --- Borradores ------------------------------------------------------------------


def create_draft(ticket_id: str, texto: str, fuentes: list[str]) -> int:
    """Guarda el borrador y pasa la incidencia a pendiente_aprobacion. No envía nada."""
    with _connect() as conn, conn.transaction():
        estado = conn.execute(
            "SELECT estado FROM tickets WHERE id = %s FOR UPDATE", [ticket_id]
        ).fetchone()
        if estado is None:
            raise NotFound(ticket_id)
        if estado["estado"] != "nueva":
            raise Conflict(f"La incidencia {ticket_id} está en estado {estado['estado']}")
        row = conn.execute(
            "INSERT INTO ticket_drafts (ticket_id, texto, fuentes) VALUES (%s, %s, %s) "
            "RETURNING id",
            [ticket_id, mask(texto), fuentes],
        ).fetchone()
        conn.execute(
            "UPDATE tickets SET estado = 'pendiente_aprobacion' WHERE id = %s", [ticket_id]
        )
    return row["id"]


def decide_draft(ticket_id: str, *, approve: bool, user: str, motivo: str | None = None) -> None:
    """Aprobar o rechazar el borrador pendiente. Solo desde pendiente_aprobacion."""
    draft_estado, ticket_estado = ("aprobado", "aprobada") if approve else ("rechazado", "rechazada")
    with _connect() as conn, conn.transaction():
        ticket = conn.execute(
            "SELECT estado FROM tickets WHERE id = %s FOR UPDATE", [ticket_id]
        ).fetchone()
        if ticket is None:
            raise NotFound(ticket_id)
        if ticket["estado"] != "pendiente_aprobacion":
            raise Conflict(f"La incidencia {ticket_id} está en estado {ticket['estado']}")
        conn.execute(
            "UPDATE ticket_drafts SET estado = %s, revisado_por = %s, revisado_at = now(), "
            "motivo_rechazo = %s WHERE ticket_id = %s AND estado = 'pendiente_aprobacion'",
            [draft_estado, user, mask(motivo) if motivo else None, ticket_id],
        )
        conn.execute("UPDATE tickets SET estado = %s WHERE id = %s", [ticket_estado, ticket_id])


# --- Pasos de los agentes ----------------------------------------------------------


def _mask_json(value: Any) -> Any:
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, dict):
        return {k: _mask_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_json(v) for v in value]
    return value


def log_step(
    *, ticket_id: str, run_id: UUID, agent: str, step: int, kind: str, latency_ms: int,
    tool: str | None = None, args: dict[str, Any] | None = None, result: str | None = None,
    error: str | None = None, model: str | None = None,
) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO agent_steps (ticket_id, run_id, agent, step, kind, tool, args, result, "
            "error, model, latency_ms) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [ticket_id, run_id, agent, step, kind, tool,
             Jsonb(_mask_json(args)) if args is not None else None,
             mask(result)[:MAX_RESULT_CHARS] if result else None,
             mask(error) if error else None, model, latency_ms],
        )


def dumps(value: Any) -> str:
    """JSON legible (con tildes) para guardar o pasar al modelo."""
    return json.dumps(value, ensure_ascii=False, default=str)
