"""Evaluación: los ficheros de datos y las métricas de eval/run_eval.py.

Los tests de datos y métricas no necesitan servicios. El último comprueba contra Postgres
que cada id de `fuentes` existe y que el rol de la pregunta lo puede ver.
"""

import psycopg
import pytest
from typing import get_args

from agents.classifier import Categoria
from app.config import get_settings
from eval.run_eval import (CapturingProvider, first_relevant_rank, is_relevant,
                           llm_category, load_questions, load_tickets, recall_mrr)
from guardrails.roles import Role, visible_levels
from llm.providers import Completion
from rag.search import Hit
from scripts.catalog import MODELOS
from tests.test_retrieval import CASES

QUESTIONS = load_questions()
TICKETS = load_tickets()
TIPOS = {"codigo", "serie", "sintoma", "general", "boletin"}
PREFIX = {"td-condens-24": "C24-", "td-condens-30": "C30-", "td-aero-9": "A09-"}
CAT_BY_CODE = {(m.id, c.codigo): c.categoria for m in MODELOS for c in m.codigos}


def _hit(id: str, model: str | None = None, content: str = "") -> Hit:
    return Hit(id=id, doc_id=id, doc_type="manual", doc_title="", model=model, section=None,
               page=None, required_role="soporte_n1", context="", content=content,
               vec_rank=None, vec_score=None, text_rank=None, text_score=None, rrf=0.0)


# ---------- Datos ----------

def test_30_preguntas_bien_formadas():
    assert len(QUESTIONS) == 30
    assert len({q["id"] for q in QUESTIONS}) == 30
    for q in QUESTIONS:
        assert q["tipo"] in TIPOS, q["id"]
        Role(q["rol"])  # lanza si no es un rol válido
        assert q["pregunta"] and q["respuesta_esperada"] and q["fuentes"], q["id"]


def test_preguntas_nuevas_no_las_de_ajuste():
    ajuste = {p.lower() for p, _ in CASES}
    assert not ajuste & {q["pregunta"].lower() for q in QUESTIONS}


def test_50_incidencias_coherentes_con_el_catalogo():
    assert len(TICKETS) == 50
    assert len({t["id"] for t in TICKETS}) == 50
    assert sum(bool(t["codigo_error"]) for t in TICKETS) == 20
    assert {t["categoria"] for t in TICKETS} == set(get_args(Categoria))  # las 9 categorías
    for t in TICKETS:
        assert t["numero_serie"].startswith(PREFIX[t["modelo"]]), t["id"]
        if t["codigo_error"]:  # con código, la categoría correcta es la del manual
            assert CAT_BY_CODE[(t["modelo"], t["codigo_error"])] == t["categoria"], t["id"]


# ---------- Métricas ----------

def test_relevante_por_id_exacto():
    assert is_relevant(_hit("TK-00042"), "TK-00042")
    assert not is_relevant(_hit("TK-00043"), "TK-00042")


def test_relevante_por_modelo_y_codigo():
    manual = _hit("td-aero-9:A05", model="td-aero-9")
    ticket = _hit("TK-00099", model="td-aero-9", content="… Código de error: A05. …")
    otro_modelo = _hit("TK-00100", model="td-condens-24", content="Código de error: A05.")
    otro_codigo = _hit("TK-00101", model="td-aero-9", content="Código de error: A06.")
    assert is_relevant(manual, "td-aero-9 A05")
    assert is_relevant(ticket, "td-aero-9 A05")
    assert not is_relevant(otro_modelo, "td-aero-9 A05")
    assert not is_relevant(otro_codigo, "td-aero-9 A05")


def test_puesto_del_primer_relevante():
    hits = [_hit("a"), _hit("b"), _hit("c")]
    assert first_relevant_rank(hits, ["b", "c"]) == 2
    assert first_relevant_rank(hits, ["x"]) is None
    assert first_relevant_rank([_hit(str(i)) for i in range(6)], ["5"]) is None  # fuera del top 5


def test_recall_y_mrr():
    recall, mrr = recall_mrr([1, 2, None, 4])
    assert recall == 0.75
    assert mrr == pytest.approx((1 + 1 / 2 + 0 + 1 / 4) / 4)


def test_categoria_del_llm_antes_de_la_regla():
    ok = Completion(text='{"categoria": "gas", "urgencia": "alta", "motivo": "x"}',
                    model="m", input_tokens=None, output_tokens=None, latency_ms=1)
    mal = Completion(text="no es JSON", model="m", input_tokens=None, output_tokens=None,
                     latency_ms=1)
    assert llm_category(ok) == "gas"
    assert llm_category(mal) is None
    assert llm_category(None) is None


def test_el_spy_delega_y_guarda_la_ultima_respuesta():
    class Fake:
        name = "fake"
        def complete_json(self, system, messages, schema):
            return Completion(text=messages[0]["content"], model="fake", input_tokens=None,
                              output_tokens=None, latency_ms=1)

    spy = CapturingProvider(Fake())
    spy.complete_json("s", [{"role": "user", "content": "uno"}], None)
    out = spy.complete_json("s", [{"role": "user", "content": "dos"}], None)
    assert spy.name == "fake" and spy.last is out and out.text == "dos"


# ---------- Contra el índice ----------

def _index_ready() -> bool:
    try:
        with psycopg.connect(get_settings().database_url, connect_timeout=2) as conn:
            return conn.execute("SELECT count(*) FROM chunks").fetchone()[0] > 0
    except psycopg.Error:
        return False


@pytest.mark.integration
@pytest.mark.skipif(not _index_ready(), reason="Postgres sin índice: ejecuta rag.ingest")
def test_las_fuentes_existen_y_el_rol_las_ve():
    with psycopg.connect(get_settings().database_url) as conn:
        roles = dict(conn.execute("SELECT id, required_role FROM chunks").fetchall())
    for q in QUESTIONS:
        for f in q["fuentes"]:
            fid = f.replace(" ", ":")  # "modelo CÓDIGO" → su apartado del manual
            assert fid in roles, f"{q['id']}: {f} no está en el índice"
            assert roles[fid] in visible_levels(Role(q["rol"])), f"{q['id']}: {f} no visible"
