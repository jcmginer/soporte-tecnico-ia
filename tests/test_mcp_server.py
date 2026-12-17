"""Herramientas MCP a través del cliente oficial en memoria (el mismo protocolo que usa
Claude Desktop, sin subproceso). Unitarios con la búsqueda y la base de datos simuladas;
los de integración usan Postgres con el índice cargado."""

from datetime import date
from uuid import uuid4

import anyio
import psycopg
import pytest
from mcp import Client

from agents import store
from app.config import get_settings
from guardrails.roles import Role
from mcp_server import server
from rag.search import Hit, SearchResult


def call(name: str, args: dict):
    async def _go():
        async with Client(server.mcp) as client:
            return await client.call_tool(name, args)

    return anyio.run(_go)  # ≈ await en un test síncrono


def _hit(id_: str, doc_type: str = "manual") -> Hit:
    return Hit(
        id=id_, doc_id=id_.split(":")[0], doc_type=doc_type, doc_title=f"Doc {id_}",
        model="td-condens-24", section="5.2", page=4, required_role="soporte_n1",
        context="contexto", content="contenido", vec_rank=1, vec_score=0.8, text_rank=1,
        text_score=2.0, rrf=0.03, rerank_score=0.9,
        contact={"name": "Ana", "phone": "612 345 678", "address": "x", "email": None},
    )


@pytest.fixture
def fake_search(monkeypatch):
    calls = []

    def _search(question, *, role, **kwargs):
        calls.append({"question": question, "role": role, **kwargs})
        return SearchResult(candidates=[], hits=[_hit("td-condens-24:E10"), _hit("TK-00001", "ticket")])

    monkeypatch.setattr(server, "search", _search)
    return calls


def test_lista_las_cuatro_herramientas():
    async def _go():
        async with Client(server.mcp) as client:
            return (await client.list_tools()).tools

    tools = {t.name: t for t in anyio.run(_go)}
    assert set(tools) == {"buscar_documentacion", "buscar_incidencias_similares",
                          "consultar_equipo", "proponer_respuesta"}
    assert set(tools["proponer_respuesta"].input_schema["required"]) == {"ticket_id", "texto", "fuentes"}


def test_buscar_documentacion_aplica_el_rol_y_no_devuelve_contacto(fake_search):
    res = call("buscar_documentacion", {"pregunta": "E10", "rol": "ingenieria"})
    assert not res.is_error
    assert fake_search[0]["role"] is Role.INGENIERIA
    frags = res.structured_content["result"]
    assert [f["id"] for f in frags] == ["td-condens-24:E10", "TK-00001"]
    assert "612 345 678" not in str(res.content)


def test_buscar_documentacion_rol_no_valido_es_error_para_el_modelo(fake_search):
    res = call("buscar_documentacion", {"pregunta": "E10", "rol": "admin"})
    assert res.is_error
    assert "Rol no válido" in res.content[0].text
    assert fake_search == []


def test_incidencias_similares_solo_incidencias_y_como_soporte_n1(fake_search):
    res = call("buscar_incidencias_similares", {"descripcion": "no enciende"})
    assert [f["id"] for f in res.structured_content["result"]] == ["TK-00001"]
    assert fake_search[0]["role"] is Role.SOPORTE_N1


@pytest.mark.parametrize("serial", ["X", "C24-2213-00001", "Z99-2206-00001", ""])
def test_consultar_equipo_numero_no_valido(serial):
    res = call("consultar_equipo", {"numero_serie": serial})
    assert res.is_error and "no válido" in res.content[0].text


@pytest.mark.parametrize(("today", "expected"), [
    (date(2024, 5, 31), True),   # antes del mes de vencimiento
    (date(2024, 6, 15), None),   # en el mes de vencimiento: no se sabe
    (date(2024, 7, 1), False),   # después
])
def test_garantia_por_mes_de_instalacion(today, expected):
    assert server._warranty(date(2022, 6, 1), 2, today) is expected


def test_garantia_que_vence_en_diciembre():
    assert server._warranty(date(2022, 12, 1), 2, date(2025, 1, 1)) is False


@pytest.mark.parametrize(("texto", "fuentes", "msg"), [
    ("corto", ["td-condens-24:E10"], "demasiado corto"),
    ("x" * 50, [], "al menos una fuente"),
    ("x" * 50, ["  "], "al menos una fuente"),
])
def test_proponer_respuesta_valida_antes_de_tocar_la_bd(texto, fuentes, msg):
    res = call("proponer_respuesta", {"ticket_id": "NT-1", "texto": texto, "fuentes": fuentes})
    assert res.is_error and msg in res.content[0].text


# --- Con Postgres real -----------------------------------------------------------------

TEXTO = "Estimado cliente: según el manual, compruebe la presión del circuito (apartado E02)."


@pytest.fixture
def ticket():
    store.ensure_schema()
    tid = store.create_ticket(created_by="test-mcp", descripcion="No calienta, sale E02",
                              numero_serie=None, codigo_error="E02")
    yield tid
    with psycopg.connect(get_settings().database_url) as conn:
        conn.execute("DELETE FROM agent_steps WHERE ticket_id = %s", [tid])
        conn.execute("DELETE FROM ticket_drafts WHERE ticket_id = %s", [tid])
        conn.execute("DELETE FROM tickets WHERE id = %s", [tid])


@pytest.mark.integration
def test_consultar_equipo_real():
    res = call("consultar_equipo", {"numero_serie": "c24-2206-03223"})
    data = res.structured_content
    assert data["modelo"] == "td-condens-24" and data["instalacion"] == "2022-06"
    assert data["garantia_hasta"] == "2024-06"
    assert "TK-00001" in [h["id"] for h in data["historial"]]


@pytest.mark.integration
def test_proponer_respuesta_crea_borrador_pendiente(ticket):
    res = call("proponer_respuesta", {"ticket_id": ticket, "texto": TEXTO,
                                      "fuentes": ["td-condens-24:E02"]})
    assert not res.is_error, res.content
    assert res.structured_content["estado"] == "pendiente_aprobacion"
    t = store.get_ticket(ticket)
    assert t["estado"] == "pendiente_aprobacion"
    assert t["borrador"]["fuentes"] == ["td-condens-24:E02"]

    # Un segundo borrador para la misma incidencia: rechazado
    again = call("proponer_respuesta", {"ticket_id": ticket, "texto": TEXTO,
                                        "fuentes": ["td-condens-24:E02"]})
    assert again.is_error and "pendiente_aprobacion" in again.content[0].text


@pytest.mark.integration
@pytest.mark.parametrize("fuente", ["BT-2025-01", "TK-00044", "inventado:1"])
def test_proponer_respuesta_rechaza_fuentes_internas_o_inventadas(ticket, fuente):
    res = call("proponer_respuesta", {"ticket_id": ticket, "texto": TEXTO,
                                      "fuentes": ["td-condens-24:E02", fuente]})
    assert res.is_error and fuente in res.content[0].text
    assert store.get_ticket(ticket)["borrador"] is None


@pytest.mark.integration
def test_proponer_respuesta_incidencia_inexistente():
    res = call("proponer_respuesta", {"ticket_id": f"NT-{uuid4().hex[:6]}", "texto": TEXTO,
                                      "fuentes": ["td-condens-24:E02"]})
    assert res.is_error and "No existe" in res.content[0].text
