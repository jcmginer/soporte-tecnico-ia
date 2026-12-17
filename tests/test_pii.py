"""Enmascarado de datos personales."""

import csv
from pathlib import Path

import pytest

from guardrails.pii import ADDRESS, EMAIL, NAME, PHONE, mask

TICKETS = Path(__file__).resolve().parents[1] / "data" / "tickets.csv"


@pytest.mark.parametrize(
    "phone", ["648 971 261", "648971261", "648-971-261", "+34 648 97 12 61", "0034 912 345 678"]
)
def test_telefono(phone):
    assert mask(f"Llamadme al {phone}, gracias") == f"Llamadme al {PHONE}, gracias"


def test_email():
    assert mask("Mi correo es carmen.serrano@example.com.") == f"Mi correo es {EMAIL}."


@pytest.mark.parametrize(
    "address",
    [
        "Camino Viejo, 119, 33718 Oviedo",
        "Plaza de España, 66, 44418 Teruel",
        "Avenida de la Constitución, 46, 31868 Pamplona",
        "calle Mayor 12",
        "C/ Real, n.º 3",
    ],
)
def test_direccion(address):
    assert mask(f"Vivo en {address}.") == f"Vivo en {ADDRESS}."


@pytest.mark.parametrize("cue", ["Me llamo", "mi nombre es", "Soy"])
def test_nombre_con_pista(cue):
    assert mask(f"{cue} Carmen Serrano y la caldera falla") == f"{cue} {NAME} y la caldera falla"


def test_valores_conocidos_sin_distinguir_mayusculas():
    known = {NAME: "Carmen Serrano Álvarez"}
    assert mask("Atendida CARMEN SERRANO ÁLVAREZ en casa", known) == f"Atendida {NAME} en casa"


@pytest.mark.parametrize(
    "text",
    [
        "Equipo C24-2206-03223, serie A09-2204-06677",  # números de serie
        "Presión de gas 14 mbar, electrodo a 3,5 mm, 1,5 bar",
        "Código E01 el 2026-11-30",
        "Soy técnico de la zona",  # "técnico" no es un nombre propio
        "La placa de la calle no tiene número",  # vía sin número
    ],
)
def test_no_enmascara_datos_tecnicos(text):
    assert mask(text) == text


def test_datos_ficticios_las_35_descripciones_con_contacto():
    """Sobre las 300 incidencias: desaparecen todos los teléfonos y emails y no se toca
    nada más (ni resoluciones ni números de serie). Las direcciones del CSV se detectan."""
    with TICKETS.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    changed = 0
    for r in rows:
        masked = mask(r["descripcion"])
        assert r["cliente_telefono"] not in masked and "@" not in masked, r["id"]
        changed += masked != r["descripcion"]
        assert mask(r["resolucion"]) == r["resolucion"], r["id"]
        assert mask(r["numero_serie"]) == r["numero_serie"], r["id"]
        assert mask(r["cliente_direccion"]) == ADDRESS, r["id"]
    assert changed == 35
