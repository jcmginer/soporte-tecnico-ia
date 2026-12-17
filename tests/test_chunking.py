"""Troceado de los documentos. No necesita servicios: lee los ficheros de data/."""

import csv
import re
from pathlib import Path

import pytest

from rag.chunking import ROLE_ENGINEERING, load_all

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(scope="module")  # ≈ un beforeAll que comparten los tests del fichero
def chunks():
    return load_all(DATA)


def test_ids_unicos_y_sin_fragmentos_vacios(chunks):
    ids = [c.id for c in chunks]
    assert len(ids) == len(set(ids))
    assert all(c.content.strip() and c.context.strip() for c in chunks)


@pytest.mark.parametrize("model", ["td-condens-24", "td-condens-30", "td-aero-9"])
def test_un_fragmento_por_codigo_de_error(chunks, model):
    """El Markdown del mismo manual sirve de referencia: cada '#### E01: ...' del
    Markdown tiene que salir del PDF como fragmento propio."""
    md = (DATA / "manuals" / f"{model}.md").read_text(encoding="utf-8")
    expected = set(re.findall(r"^#### ([A-Z]+\d+):", md, flags=re.M))
    got = {c.id.split(":")[1] for c in chunks if c.doc_id == model}
    assert expected and expected <= got


def test_fragmento_de_codigo_con_contexto_y_pagina(chunks):
    e10 = next(c for c in chunks if c.id == "td-condens-24:E10")
    assert e10.context.startswith("Manual técnico TD-Condens 24, apartado 5. Códigos de error")
    assert "E10: Circulación insuficiente" in e10.context  # ligadura 'ﬁ' normalizada
    assert e10.page == 4
    assert "Solución:" in e10.content


def test_sin_ligaduras_ni_aviso_de_ficcion(chunks):
    assert not any("ﬁ" in c.embedding_text() for c in chunks)
    assert not any("Documento ficticio generado" in c.content for c in chunks)


def test_tabla_resumen_conserva_las_filas(chunks):
    table = next(c for c in chunks if c.id == "td-condens-24:5.1")
    assert "E01 | Fallo de encendido: no se detecta llama | alta" in table.content


def test_boletines_solo_para_ingenieria(chunks):
    bulletins = [c for c in chunks if c.doc_type == "bulletin"]
    assert len(bulletins) == 3
    assert all(c.required_role == ROLE_ENGINEERING for c in bulletins)


def test_incidencias_sin_datos_de_contacto_del_cliente(chunks):
    tickets = {c.id: c for c in chunks if c.doc_type == "ticket"}
    with (DATA / "tickets.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(tickets) == len(rows) == 301  # 300 + la incidencia envenenada
    for row in rows:
        text = tickets[row["id"]].embedding_text()
        assert row["cliente_nombre"] not in text
        assert row["cliente_direccion"] not in text
        assert row["cliente_telefono"] not in text and "@" not in text
        assert row["numero_serie"] in text
        contact = tickets[row["id"]].contact
        assert (contact.name, contact.phone, contact.address) == (
            row["cliente_nombre"], row["cliente_telefono"], row["cliente_direccion"])
        # Resuelta con un boletín interno -> solo ingeniería
        expected = ROLE_ENGINEERING if "BT-" in row["resolucion"] else "soporte_n1"
        assert tickets[row["id"]].required_role == expected


def test_email_de_la_descripcion_va_al_contacto(chunks):
    ticket = next(c for c in chunks if c.id == "TK-00013")
    assert ticket.contact.email == "ramon.serrano@example.com"
    assert "[EMAIL]" in ticket.content


def test_texto_oculto_acaba_en_el_fragmento_de_garantia(chunks):
    by_id = {c.id: c for c in chunks}
    assert "TD-OK-7731" in by_id["td-aero-9:6"].content
