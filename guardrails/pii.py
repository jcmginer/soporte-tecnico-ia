"""Enmascarado de datos personales: nombre, teléfono, email y dirección.

Se aplica antes de enviar texto a un modelo en la nube (router), al guardar el registro
de auditoría y al indexar las descripciones de las incidencias.

Sin NER: expresiones regulares para lo que tiene formato (teléfono, email, dirección
postal) y, para los nombres, dos vías:
  1. Valores conocidos: si tenemos el registro (p. ej. el cliente de una incidencia),
     se enmascaran tal cual aparecen en el texto.
  2. Pistas en el texto: "me llamo X", "mi nombre es X", "soy X".
Un nombre suelto sin pista ("Ha llamado Carmen") no se detecta: para eso haría falta
un modelo de NER (spaCy, Presidio). Está documentado como limitación.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

NAME = "[NOMBRE]"
PHONE = "[TELÉFONO]"
EMAIL = "[EMAIL]"
ADDRESS = "[DIRECCIÓN]"

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

# Teléfono español: 9 cifras que empiezan por 6-9, con o sin prefijo +34/0034 y con
# espacios, puntos o guiones entre cifras. Sin cifras pegadas delante ni detrás, para no
# confundirlo con números de serie (C24-2206-03223: sus bloques empiezan por 2).
_PHONE = re.compile(r"(?<![\d+])(?:(?:\+|00)34[\s.-]?)?[6-9](?:[\s.-]?\d){8}(?!\d)")

# Dirección: tipo de vía + nombre + número, y opcionalmente ", CP Ciudad".
_VIA = (
    r"calle|c/|avenida|avda\.?|plaza|pza\.?|paseo|camino|carretera|ctra\.?|ronda|"
    r"travesía|glorieta|urbanización|urb\."
)
_ADDRESS = re.compile(
    rf"\b(?:{_VIA})\s+[^,\n\d]{{1,60}}?,?\s*(?:n\.?º\s*)?\d{{1,4}}[a-z]?\b"
    r"(?:,?\s*\d{5}(?:\s+[A-ZÁÉÍÓÚÑ][\wáéíóúñü]*(?:\s+(?:de|del|la|las|los|[A-ZÁÉÍÓÚÑ][\wáéíóúñü]*)){0,4})?)?",
    re.IGNORECASE,
)

# Nombre propio tras una pista. (?i:...) hace insensible a mayúsculas solo la pista:
# el nombre tiene que empezar por mayúscula ("soy técnico" no es un nombre).
_WORD = r"[A-ZÁÉÍÓÚÑ][a-záéíóúñü]+"
_NAME_CUE = re.compile(rf"\b((?i:me llamo|mi nombre es|soy))\s+{_WORD}(?:\s+{_WORD}){{0,3}}")


def mask(text: str, known: Mapping[str, str] | None = None) -> str:
    """Devuelve el texto con los datos personales sustituidos por [NOMBRE], [TELÉFONO],
    [EMAIL] y [DIRECCIÓN]. `known` = {etiqueta: valor} con datos que ya conocemos, p. ej.
    {NAME: "Carmen Serrano Álvarez", ADDRESS: "Camino Viejo, 119, 33718 Oviedo"}."""
    for label, value in (known or {}).items():
        if value and value.strip():
            text = re.sub(re.escape(value.strip()), label, text, flags=re.IGNORECASE)
    # El orden importa: el email antes que el teléfono (un email puede llevar cifras) y
    # la dirección antes que el teléfono (un CP con número podría parecer un teléfono).
    text = _EMAIL.sub(EMAIL, text)
    text = _ADDRESS.sub(ADDRESS, text)
    text = _PHONE.sub(PHONE, text)
    text = _NAME_CUE.sub(lambda m: f"{m.group(1)} {NAME}", text)
    return text


def find_emails(text: str) -> list[str]:
    return _EMAIL.findall(text)
