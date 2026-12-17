"""Servidor MCP con las herramientas del asistente de soporte TermoDemo (ficticio).

Tres herramientas de lectura y una con efecto, que solo crea un borrador:
  - buscar_documentacion(pregunta, rol): búsqueda híbrida, con permisos.
  - buscar_incidencias_similares(descripcion): incidencias resueltas parecidas.
  - consultar_equipo(numero_serie): modelo, garantía e historial (SQL de solo lectura).
  - proponer_respuesta(ticket_id, texto, fuentes): guarda un borrador pendiente de
    aprobación. No envía nada: solo una persona lo aprueba (POST /tickets/{id}/approve).

Uso por stdio (Claude Code, Claude Desktop, el Inspector):
    uv run python -m mcp_server.server
La API lo usa en el mismo proceso con el cliente en memoria (agents/writer.py).

En la v2 del SDK, FastMCP se llama MCPServer; el decorador @mcp.tool() es el mismo.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import psycopg
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from psycopg.rows import dict_row

from agents import store
from app.config import get_settings
from guardrails.roles import Role, visible_levels
from rag.search import Hit, search
from scripts.catalog import MODELOS

mcp = MCPServer("soporte-termodemo")

# Lo que se puede citar en una respuesta al cliente: nada interno (boletines ni
# incidencias resueltas con un boletín).
CUSTOMER_ROLE = Role.SOPORTE_N1
SIMILAR_TICKETS = 5
MIN_TEXT_CHARS = 40

# C24-2206-03223 → prefijo del modelo, año y mes de instalación (AAMM) y contador
_SERIAL = re.compile(r"^(?P<prefix>[A-Z]\d{2})-(?P<yy>\d{2})(?P<mm>\d{2})-\d{5}$")
_MODEL_BY_PREFIX = {m.prefijo_serie: m for m in MODELOS}


def _fragment(h: Hit) -> dict[str, Any]:
    """Lo que ve el modelo de cada fragmento. Sin contacto del cliente, nunca."""
    return {
        "id": h.id,
        "tipo": h.doc_type,
        "documento": h.doc_title,
        "apartado": h.section,
        "texto": f"{h.context}\n{h.content}",
        "relevancia": round(h.rerank_score, 3) if h.rerank_score is not None else None,
    }


@mcp.tool()
def buscar_documentacion(pregunta: str, rol: str) -> list[dict[str, Any]]:
    """Busca en los manuales técnicos, los boletines (solo rol ingenieria) y las
    incidencias resueltas de TermoDemo. Devuelve los 5 fragmentos más relevantes con su
    id, que es lo que hay que citar. rol: soporte_n1, tecnico_campo o ingenieria."""
    try:
        role = Role(rol)
    except ValueError:
        raise ToolError(f"Rol no válido: {rol}. Roles: {', '.join(Role)}") from None
    return [_fragment(h) for h in search(pregunta, role=role).hits]


@mcp.tool()
def buscar_incidencias_similares(descripcion: str) -> list[dict[str, Any]]:
    """Busca incidencias ya resueltas parecidas a una descripción (síntomas, código de
    error, modelo). Devuelve hasta 5, con su resolución."""
    result = search(descripcion, role=CUSTOMER_ROLE, top_slots={"ticket": SIMILAR_TICKETS})
    return [_fragment(h) for h in result.hits if h.doc_type == "ticket"]


def _warranty(installed: date, years: int, today: date) -> bool | None:
    """El número de serie solo dice el mes de instalación: durante el mes en que vence la
    garantía no se puede saber sin la fecha exacta (None)."""
    end_month = date(installed.year + years, installed.month, 1)
    if today < end_month:
        return True
    after = date(end_month.year + end_month.month // 12, end_month.month % 12 + 1, 1)
    return False if today >= after else None


@mcp.tool()
def consultar_equipo(numero_serie: str) -> dict[str, Any]:
    """Datos de un equipo por su número de serie (formato C24-2206-03223): modelo, mes de
    instalación, si está en garantía e historial de incidencias."""
    serial = numero_serie.strip().upper()
    m = _SERIAL.match(serial)
    if not m or m["prefix"] not in _MODEL_BY_PREFIX or not 1 <= int(m["mm"]) <= 12:
        raise ToolError(f"Número de serie no válido: {numero_serie!r} (ej.: C24-2206-03223)")
    modelo = _MODEL_BY_PREFIX[m["prefix"]]
    installed = date(2000 + int(m["yy"]), int(m["mm"]), 1)

    # Solo lectura: Postgres rechaza cualquier escritura en esta conexión.
    with psycopg.connect(get_settings().database_url, row_factory=dict_row) as conn:
        conn.read_only = True
        historico = conn.execute(
            "SELECT id, content FROM chunks WHERE doc_type = 'ticket' "
            "AND required_role = ANY(%s) AND position(%s IN content) > 0 ORDER BY id",
            [visible_levels(CUSTOMER_ROLE), f"n.º de serie {serial}."],
        ).fetchall()
        nuevas = conn.execute(
            "SELECT id, created_at::date AS fecha, codigo_error, estado FROM tickets "
            "WHERE numero_serie = %s ORDER BY id",
            [serial],
        ).fetchall()

    return {
        "numero_serie": serial,
        "modelo": modelo.id,
        "nombre": modelo.nombre,
        "instalacion": installed.strftime("%Y-%m"),
        "garantia_anios": modelo.garantia_anios,
        "garantia_hasta": f"{installed.year + modelo.garantia_anios}-{installed.month:02d}",
        "en_garantia": _warranty(installed, modelo.garantia_anios, date.today()),
        "historial": [{"id": r["id"], "texto": r["content"]} for r in historico],
        "incidencias_abiertas": [{**r, "fecha": str(r["fecha"])} for r in nuevas],
    }


@mcp.tool()
def proponer_respuesta(ticket_id: str, texto: str, fuentes: list[str]) -> dict[str, Any]:
    """Guarda el borrador de respuesta al cliente de una incidencia, pendiente de
    aprobación humana. NO envía nada. fuentes: lista de ids (texto) de los fragmentos
    usados, tal como los devuelve buscar_documentacion o buscar_incidencias_similares.
    Ejemplo: ["td-condens-24:E01", "td-condens-24:5.2"]. No objetos ({"id": ...})."""
    if len(texto.strip()) < MIN_TEXT_CHARS:
        raise ToolError("El texto de la respuesta está vacío o es demasiado corto.")
    fuentes = list(dict.fromkeys(f.strip() for f in fuentes if f.strip()))
    if not fuentes:
        raise ToolError("Hace falta al menos una fuente: el id de un fragmento consultado.")

    with psycopg.connect(get_settings().database_url) as conn:
        conn.read_only = True
        ok = {r[0] for r in conn.execute(
            "SELECT id FROM chunks WHERE id = ANY(%s) AND required_role = ANY(%s)",
            [fuentes, visible_levels(CUSTOMER_ROLE)],
        ).fetchall()}
    # Una fuente interna (o inventada) no puede respaldar una respuesta al cliente
    if bad := [f for f in fuentes if f not in ok]:
        raise ToolError(f"Fuentes no válidas para una respuesta al cliente: {', '.join(bad)}")

    try:
        draft_id = store.create_draft(ticket_id, texto.strip(), fuentes)
    except store.NotFound:
        raise ToolError(f"No existe la incidencia {ticket_id}") from None
    except store.Conflict as e:
        raise ToolError(str(e)) from None
    return {"borrador_id": draft_id, "ticket_id": ticket_id, "estado": "pendiente_aprobacion"}


if __name__ == "__main__":
    mcp.run()  # stdio
