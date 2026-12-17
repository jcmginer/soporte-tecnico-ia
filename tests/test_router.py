"""Reglas del router local/nube, con proveedores y configuración simulados."""

from types import SimpleNamespace

import pytest

from llm import router
from llm.router import Reason, route
from rag.search import Hit

LOCAL = SimpleNamespace(name="local:fake")
CLOUD = SimpleNamespace(name="cloud:fake")


def _hit(id_: str, *, role: str = "soporte_n1", doc_type: str = "manual",
         content: str = "Rellenar el circuito a 1,5 bar.") -> Hit:
    return Hit(
        id=id_, doc_id=id_.split(":")[0], doc_type=doc_type, doc_title="Doc",
        model="td-condens-24", section="5", page=4, required_role=role,
        context="contexto", content=content, vec_rank=1, vec_score=0.8, text_rank=1,
        text_score=3.0, rrf=0.03, rerank_score=0.9,
        contact={"name": "Ana", "phone": "612345678", "address": "x", "email": None},
    )


@pytest.fixture
def allow_cloud(monkeypatch):
    """Fija ALLOW_CLOUD y sustituye los proveedores (≈ vi.mock del módulo)."""
    monkeypatch.setattr(router, "local_provider", lambda: LOCAL)
    monkeypatch.setattr(router, "cloud_provider", lambda: CLOUD)

    def _set(value: bool):
        monkeypatch.setattr(router, "get_settings", lambda: SimpleNamespace(allow_cloud=value))

    return _set


def test_sin_pedir_la_nube_va_a_local_aunque_este_permitida(allow_cloud):
    allow_cloud(True)
    r = route("¿Qué es E10?", [_hit("td-condens-24:E10")])
    assert r.provider is LOCAL and r.reason is Reason.LOCAL_POR_DEFECTO and not r.is_cloud


def test_nube_desactivada_va_a_local(allow_cloud):
    allow_cloud(False)
    r = route("¿Qué es E10?", [_hit("td-condens-24:E10")], prefer="cloud")
    assert r.provider is LOCAL and r.reason is Reason.NUBE_DESACTIVADA


@pytest.mark.parametrize("internal", [
    _hit("bt-2025-01", role="ingenieria", doc_type="bulletin"),
    _hit("TK-00044", role="ingenieria", doc_type="ticket"),
])
def test_contenido_interno_nunca_sale(allow_cloud, internal):
    allow_cloud(True)
    r = route("¿Placas PB-07?", [_hit("td-condens-24:E10"), internal], prefer="cloud")
    assert r.provider is LOCAL and r.reason is Reason.CONTENIDO_INTERNO


def test_a_la_nube_todo_enmascarado(allow_cloud):
    allow_cloud(True)
    hits = [_hit("td-condens-24:E10"),
            _hit("TK-00300", doc_type="ticket", content="Escribidme a ana.ruiz@example.com")]
    r = route("Me llama el cliente al 612 345 678, ¿qué es E10?", hits, prefer="cloud")
    assert r.provider is CLOUD and r.reason is Reason.NUBE_PERMITIDA and r.is_cloud
    assert "612" not in r.question and "[TELÉFONO]" in r.question
    assert r.hits[1].content == "Escribidme a [EMAIL]"
    assert all(h.contact is None for h in r.hits)
    assert [h.id for h in r.hits] == [h.id for h in hits]  # las citas se validan por id


def test_ruta_local_no_toca_el_texto(allow_cloud):
    allow_cloud(False)
    hits = [_hit("TK-00300", doc_type="ticket", content="ana.ruiz@example.com")]
    q = "Cliente al 612 345 678"
    r = route(q, hits, prefer="cloud")
    assert r.question == q and r.hits == hits
