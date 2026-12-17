"""Flujo completo de una incidencia nueva: clasificar → redactar → esperar aprobación.

    nueva ──clasificador──► nueva (clasificada) ──redactor──► pendiente_aprobacion
                                                    └──(sin borrador)──► requiere_revision
    Si el LLM no responde: error.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import anyio
import anthropic
import openai

from agents import classifier, notify, store, writer


async def run(ticket_id: str) -> dict[str, Any]:
    """Ejecuta los dos agentes sobre la incidencia y devuelve cómo ha quedado."""
    ticket = store.get_ticket(ticket_id)
    run_id = uuid4()  # el mismo para los dos agentes: una ejecución del flujo
    try:
        c = await anyio.to_thread.run_sync(
            lambda: classifier.classify(ticket, run_id=run_id))
        if c is not None:
            store.set_classification(ticket_id, categoria=c.categoria, urgencia=c.urgencia,
                                     en_garantia=c.en_garantia, motivo=c.motivo)
        result = await writer.write(ticket, c.model_dump() if c else None, run_id=run_id)
    except (openai.APIError, anthropic.APIError):
        store.set_estado(ticket_id, "error")
        raise
    if result.status == "sin_borrador":
        store.set_estado(ticket_id, "requiere_revision")
    saved = store.get_ticket(ticket_id)
    # Aviso a n8n (Telegram) si está configurado. Si falla, el borrador sigue pendiente.
    saved["aviso_n8n"] = await anyio.to_thread.run_sync(notify.draft_ready, saved)
    return saved
