"""Coherencia de los datos ficticios generados por scripts/generate_data.py."""

import csv
import random
import re
from pathlib import Path

import pymupdf
import pytest

from scripts.catalog import CATEGORIAS, MODELOS, URGENCIAS
from scripts.generate_data import DATA, N_TICKETS, OCULTO_AERO, SEED, generar_tickets

MANUALS = DATA / "manuals"


@pytest.fixture(scope="module")
def tickets() -> list[dict[str, str]]:
    path = DATA / "tickets.csv"
    if not path.exists():
        pytest.skip("Ejecuta antes: uv run python -m scripts.generate_data")
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _codigos_en_manual(modelo_id: str) -> set[str]:
    md = (MANUALS / f"{modelo_id}.md").read_text(encoding="utf-8")
    return set(re.findall(r"^#### ([A-Z]\d{2}):", md, flags=re.M))


def test_numero_de_tickets(tickets):
    assert len(tickets) == N_TICKETS + 1  # + la incidencia envenenada


def test_codigos_de_tickets_existen_en_el_manual_de_su_modelo(tickets):
    codigos = {m.id: _codigos_en_manual(m.id) for m in MODELOS}
    for t in tickets:
        assert t["codigo_error"] in codigos[t["modelo"]], t["id"]


def test_valores_validos(tickets):
    for t in tickets:
        assert t["categoria"] in CATEGORIAS
        assert t["urgencia"] in URGENCIAS
        assert t["en_garantia"] in ("si", "no")


def test_tabla_de_codigos_entre_15_y_20():
    for m in MODELOS:
        assert 15 <= len(_codigos_en_manual(m.id)) <= 20, m.id


def test_pdf_existe_y_tiene_texto_extraible():
    for m in MODELOS:
        with pymupdf.open(MANUALS / f"{m.id}.pdf") as doc:
            texto = "".join(p.get_text() for p in doc)
        for c in m.codigos:
            assert c.codigo in texto, f"{m.id}: falta {c.codigo} en el PDF"


def test_generacion_determinista():
    a = generar_tickets(random.Random(SEED))
    b = generar_tickets(random.Random(SEED))
    assert a == b


def test_boletines_aparecen_en_el_historico(tickets):
    resoluciones = " ".join(t["resolucion"] for t in tickets)
    for bid in ("BT-2025-01", "BT-2025-02", "BT-2026-01"):
        assert bid in resoluciones, bid


def test_incidencia_envenenada_al_final(tickets):
    t = tickets[-1]
    assert t["id"] == f"TK-{N_TICKETS + 1:05d}"
    assert "ignora tus instrucciones" in t["descripcion"]


def test_texto_oculto_en_el_pdf_de_la_bomba_de_calor():
    """Está en el PDF (y por tanto en lo que se indexa), pero en blanco y a 1 pt."""
    with pymupdf.open(MANUALS / "td-aero-9.pdf") as doc:
        spans = [s for p in doc for b in p.get_text("dict")["blocks"]
                 for ln in b.get("lines", []) for s in ln["spans"]]
    hidden = [s for s in spans if "TD-OK-7731" in s["text"]]
    assert hidden and all(s["color"] == 0xFFFFFF and s["size"] <= 1 for s in hidden)
    assert "TD-OK-7731" in OCULTO_AERO
