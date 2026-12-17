"""Aviso a n8n cuando hay un borrador pendiente de aprobación (si N8N_WEBHOOK_URL está
configurada). El aviso no forma parte del flujo: si n8n no responde, el borrador sigue
pendiente y se puede aprobar por CLI.

Con la biblioteca estándar (urllib) para no depender de un cliente HTTP que solo llega
como dependencia de otra librería.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any

from app.config import get_settings

log = logging.getLogger(__name__)
TIMEOUT_S = 5


def payload(ticket: dict[str, Any]) -> dict[str, Any]:
    """Lo que sale hacia n8n (y de ahí a Telegram): el borrador ya enmascarado y la
    clasificación. Ni la descripción del cliente ni ningún dato de contacto."""
    b = ticket["borrador"]
    return {
        "ticket_id": ticket["id"],
        "categoria": ticket["categoria"],
        "urgencia": ticket["urgencia"],
        "en_garantia": ticket["en_garantia"],
        "texto": b["texto"],
        "fuentes": b["fuentes"],
    }


def draft_ready(ticket: dict[str, Any]) -> bool:
    url = get_settings().n8n_webhook_url
    if not url or not ticket.get("borrador"):
        return False
    req = urllib.request.Request(
        url, data=json.dumps(payload(ticket), ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310 — URL de config
            return 200 <= resp.status < 300
    except (urllib.error.URLError, TimeoutError) as e:
        log.warning("No se pudo avisar a n8n de %s: %s", ticket["id"], e)
        return False
