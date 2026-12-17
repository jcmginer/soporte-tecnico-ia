"""Roles y qué fragmentos puede ver cada uno.

El rol llega en la cabecera X-Role. En producción saldría de un token validado
(SSO/JWT), nunca de algo que el cliente pueda escribir a su gusto.
"""

from enum import StrEnum


class Role(StrEnum):  # ≈ enum Role { SoporteN1 = 'soporte_n1', ... } de TS
    SOPORTE_N1 = "soporte_n1"
    TECNICO_CAMPO = "tecnico_campo"
    INGENIERIA = "ingenieria"


# Valores de chunks.required_role que puede ver cada rol. Cada rol ve lo suyo y lo de
# los roles de debajo.
_VISIBLE: dict[Role, tuple[Role, ...]] = {
    Role.SOPORTE_N1: (Role.SOPORTE_N1,),
    Role.TECNICO_CAMPO: (Role.SOPORTE_N1, Role.TECNICO_CAMPO),
    Role.INGENIERIA: (Role.SOPORTE_N1, Role.TECNICO_CAMPO, Role.INGENIERIA),
}


def visible_levels(role: Role) -> list[str]:
    return [str(r) for r in _VISIBLE[role]]


# Roles que reciben los datos de contacto del cliente en las incidencias
_SEES_CONTACT = {Role.TECNICO_CAMPO, Role.INGENIERIA}


def can_see_contact(role: Role) -> bool:
    return role in _SEES_CONTACT
