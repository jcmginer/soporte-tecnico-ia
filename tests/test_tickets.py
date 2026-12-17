"""Endpoints de incidencias. Unitarios: flujo y base de datos simulados. Integración:
POST /tickets real (gpt-oss, MCP, Postgres) y aprobación/rechazo."""

import httpx
import openai
import psycopg
import pytest
from fastapi.testclient import TestClient

from agents import store
from app import main
from app.config import get_settings

client = TestClient(main.app)  # sin "with": no ejecuta el lifespan
H = {"X-Role": "soporte_n1", "X-User": "ana.revisora"}


@pytest.fixture
def fake_store(monkeypatch):
    created, decided = [], []

    def _create(**kw):
        created.append(kw)
        return "NT-00001"

    def _decide(ticket_id, *, approve, user, motivo=None):
        if ticket_id == "NT-404":
            raise store.NotFound(ticket_id)
        if ticket_id == "NT-409":
            raise store.Conflict("La incidencia NT-409 está en estado aprobada")
        decided.append((ticket_id, approve, user, motivo))

    def _get(ticket_id):
        if ticket_id == "NT-404":
            raise store.NotFound(ticket_id)
        return {"id": ticket_id, "estado": "pendiente_aprobacion"}

    monkeypatch.setattr(main.store, "create_ticket", _create)
    monkeypatch.setattr(main.store, "decide_draft", _decide)
    monkeypatch.setattr(main.store, "get_ticket", _get)
    return created, decided


@pytest.fixture
def fake_flow(monkeypatch):
    async def _run(ticket_id):
        return {"id": ticket_id, "estado": "pendiente_aprobacion", "pasos": []}

    monkeypatch.setattr(main.flow, "run", _run)


def test_crear_sin_rol_401(fake_store, fake_flow):
    assert client.post("/tickets", json={"descripcion": "No enciende la caldera"}).status_code == 401


def test_crear_normaliza_y_lanza_el_flujo(fake_store, fake_flow):
    created, _ = fake_store
    r = client.post("/tickets", headers=H, json={
        "descripcion": "No enciende la caldera", "numero_serie": " c24-2206-03223 ",
        "codigo_error": "e01", "cliente_nombre": "Luis Gómez"})
    assert r.status_code == 201 and r.json()["estado"] == "pendiente_aprobacion"
    assert created == [{"created_by": "ana.revisora", "descripcion": "No enciende la caldera",
                        "numero_serie": "C24-2206-03223", "codigo_error": "E01",
                        "known_name": "Luis Gómez"}]


@pytest.mark.parametrize("body", [{"descripcion": "corta"},
                                  {"descripcion": "No enciende la caldera", "codigo_error": "X1"}])
def test_crear_valida_la_entrada(fake_store, fake_flow, body):
    assert client.post("/tickets", headers=H, json=body).status_code == 422


def test_crear_con_el_modelo_caido_502(fake_store, monkeypatch):
    async def _run(ticket_id):
        raise openai.APIConnectionError(request=httpx.Request("POST", "http://x"))

    monkeypatch.setattr(main.flow, "run", _run)
    r = client.post("/tickets", headers=H, json={"descripcion": "No enciende la caldera"})
    assert r.status_code == 502 and "NT-00001" in r.json()["detail"]


def test_aprobar_registra_quien(fake_store):
    _, decided = fake_store
    r = client.post("/tickets/NT-00001/approve", headers=H)
    assert r.status_code == 200
    assert decided == [("NT-00001", True, "ana.revisora", None)]


def test_rechazar_exige_motivo(fake_store):
    _, decided = fake_store
    assert client.post("/tickets/NT-00001/reject", headers=H, json={}).status_code == 422
    r = client.post("/tickets/NT-00001/reject", headers=H, json={"motivo": "Falta el paso 2"})
    assert r.status_code == 200 and decided == [("NT-00001", False, "ana.revisora", "Falta el paso 2")]


@pytest.mark.parametrize(("tid", "code"), [("NT-404", 404), ("NT-409", 409)])
def test_aprobar_inexistente_o_en_otro_estado(fake_store, tid, code):
    assert client.post(f"/tickets/{tid}/approve", headers=H).status_code == code


def test_aprobar_sin_rol_401(fake_store):
    assert client.post("/tickets/NT-00001/approve").status_code == 401


def test_get_inexistente_404(fake_store):
    assert client.get("/tickets/NT-404", headers=H).status_code == 404


def test_listar_estado_no_valido_422():
    assert client.get("/tickets?estado=enviada", headers=H).status_code == 422


# --- Con servicios reales -------------------------------------------------------------


@pytest.fixture
def cleanup():
    ids = []
    yield ids
    with psycopg.connect(get_settings().database_url) as conn:
        for q in ("DELETE FROM agent_steps WHERE ticket_id = ANY(%s)",
                  "DELETE FROM ticket_drafts WHERE ticket_id = ANY(%s)",
                  "DELETE FROM tickets WHERE id = ANY(%s)"):
            conn.execute(q, [ids])


@pytest.mark.integration
def test_real_crear_aprobar_y_no_aprobar_dos_veces(cleanup):
    store.ensure_schema()
    r = client.post("/tickets", headers=H, json={
        "descripcion": "Me llamo Luis Gómez. La caldera pierde presión y sale E02. "
                       "Mi teléfono es 612 345 678.",
        "numero_serie": "C30-2405-04478", "codigo_error": "E02", "cliente_nombre": "Luis Gómez"})
    assert r.status_code == 201, r.text
    t = r.json()
    cleanup.append(t["id"])
    assert t["estado"] == "pendiente_aprobacion"
    assert t["categoria"] == "hidraulica"
    assert "612 345 678" not in t["descripcion"] and "Luis Gómez" not in t["descripcion"]
    assert t["borrador"]["estado"] == "pendiente_aprobacion" and t["pasos"]

    pendientes = client.get("/tickets?estado=pendiente_aprobacion", headers=H).json()
    assert t["id"] in [p["id"] for p in pendientes]

    ok = client.post(f"/tickets/{t['id']}/approve", headers=H)
    assert ok.status_code == 200
    assert ok.json()["estado"] == "aprobada"
    assert ok.json()["borrador"]["revisado_por"] == "ana.revisora"
    assert client.post(f"/tickets/{t['id']}/reject", headers=H,
                       json={"motivo": "tarde"}).status_code == 409


@pytest.mark.integration
def test_real_rechazar(cleanup):
    store.ensure_schema()
    tid = store.create_ticket(created_by="test", descripcion="No enciende", numero_serie=None,
                              codigo_error="E01")
    cleanup.append(tid)
    store.create_draft(tid, "Estimado/a cliente: revise la llave de gas (apartado 5.2).",
                       ["td-condens-24:E01"])
    r = client.post(f"/tickets/{tid}/reject", headers=H, json={"motivo": "Falta citar E01"})
    assert r.status_code == 200
    assert r.json()["estado"] == "rechazada"
    assert r.json()["borrador"]["motivo_rechazo"] == "Falta citar E01"
