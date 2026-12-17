"""Router local/nube: decide qué modelo responde y por qué.

Por defecto, local. A Claude solo si la petición lo pide (llm="cloud") y además:
  1. ALLOW_CLOUD=true.
  2. Todos los fragmentos son de nivel soporte_n1. Lo interno (boletines e incidencias
     resueltas con un boletín) nunca sale de la máquina.
  3. Lo que sale va enmascarado: la pregunta y cada fragmento pasan por mask(). No es
     una comprobación aparte: es el único camino hacia la nube.
Si el modelo local no responde, no se pasa a la nube: decide la regla, no la
disponibilidad. El error sube a la API (502).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Literal

from app.config import get_settings
from guardrails.pii import mask
from guardrails.roles import Role
from llm.providers import LLMProvider, cloud_provider, local_provider
from rag.search import Hit

Prefer = Literal["local", "cloud"]  # ≈ type Prefer = 'local' | 'cloud'


class Reason(StrEnum):  # va tal cual a audit_log.route_reason
    LOCAL_POR_DEFECTO = "local_por_defecto"  # no se pidió la nube
    NUBE_DESACTIVADA = "nube_desactivada"  # se pidió, pero ALLOW_CLOUD=false
    CONTENIDO_INTERNO = "contenido_interno"  # se pidió, pero hay fragmentos no públicos
    NUBE_PERMITIDA = "nube_permitida"


@dataclass(frozen=True)
class Route:
    provider: LLMProvider
    reason: Reason
    question: str  # la que va en el prompt (enmascarada si va a la nube)
    hits: list[Hit]  # los que van en el prompt (enmascarados si van a la nube)

    @property
    def is_cloud(self) -> bool:
        return self.reason is Reason.NUBE_PERMITIDA


def _masked(h: Hit) -> Hit:
    return replace(h, context=mask(h.context), content=mask(h.content), contact=None)


def route(question: str, hits: list[Hit], prefer: Prefer = "local") -> Route:
    def local(reason: Reason) -> Route:
        return Route(local_provider(), reason, question, hits)

    if prefer == "local":
        return local(Reason.LOCAL_POR_DEFECTO)
    if not get_settings().allow_cloud:
        return local(Reason.NUBE_DESACTIVADA)
    if any(h.required_role != Role.SOPORTE_N1 for h in hits):
        return local(Reason.CONTENIDO_INTERNO)
    return Route(
        cloud_provider(), Reason.NUBE_PERMITIDA, mask(question), [_masked(h) for h in hits]
    )
