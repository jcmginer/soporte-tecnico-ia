"""Aprobación humana: aviso a n8n y CLI. Sin servicios: el webhook es un servidor HTTP
local de prueba y la API, un transporte simulado de httpx."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import pytest

from agents import aprobar, notify

TICKET = {"id": "NT-00001", "categoria": "hidraulica", "urgencia": "media", "en_garantia": True,
          "descripcion": "Me llamo [NOMBRE], mi teléfono es [TELÉFONO]",
          "borrador": {"texto": "Estimado/a cliente: ...", "fuentes": ["td-condens-24:E02"]}}


@pytest.fixture
def webhook(monkeypatch):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):  # silencio
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/webhook/borrador"
    settings = notify.get_settings().model_copy(update={"n8n_webhook_url": url})
    monkeypatch.setattr(notify, "get_settings", lambda: settings)
    yield received
    srv.shutdown()


def test_aviso_a_n8n_sin_descripcion_del_cliente(webhook):
    assert notify.draft_ready(TICKET) is True
    assert webhook == [{"ticket_id": "NT-00001", "categoria": "hidraulica", "urgencia": "media",
                        "en_garantia": True, "texto": "Estimado/a cliente: ...",
                        "fuentes": ["td-condens-24:E02"]}]


def test_sin_url_no_avisa(monkeypatch):
    settings = notify.get_settings().model_copy(update={"n8n_webhook_url": None})
    monkeypatch.setattr(notify, "get_settings", lambda: settings)
    assert notify.draft_ready(TICKET) is False


def test_n8n_caido_no_rompe_nada(monkeypatch, caplog):
    settings = notify.get_settings().model_copy(update={"n8n_webhook_url": "http://127.0.0.1:9/x"})
    monkeypatch.setattr(notify, "get_settings", lambda: settings)
    assert notify.draft_ready(TICKET) is False
    assert "No se pudo avisar a n8n de NT-00001" in caplog.text


def test_sin_borrador_no_avisa(webhook):
    assert notify.draft_ready({**TICKET, "borrador": None}) is False
    assert webhook == []


def _api(responses: dict[tuple[str, str], tuple[int, dict]], seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, dict(request.headers),
                     request.content.decode() or None))
        code, body = responses[(request.method, request.url.path)]
        return httpx.Response(code, json=body)

    return httpx.Client(base_url="http://api", transport=httpx.MockTransport(handler),
                        headers={"X-Role": "soporte_n1", "X-User": "ana"})


def test_cli_aprobar_y_rechazar(capsys):
    seen = []
    api = _api({("POST", "/tickets/NT-1/approve"): (200, {"estado": "aprobada"}),
                ("POST", "/tickets/NT-2/reject"): (200, {"estado": "rechazada"})}, seen)
    aprobar.decide(api, "NT-1", True)
    aprobar.decide(api, "NT-2", False, "Falta citar E02")
    assert seen[0][2]["x-user"] == "ana"
    assert json.loads(seen[1][3]) == {"motivo": "Falta citar E02"}
    assert capsys.readouterr().out.splitlines() == ["NT-1: aprobada", "NT-2: rechazada"]


def test_cli_conflicto_sale_con_el_detalle():
    api = _api({("POST", "/tickets/NT-1/approve"):
                (409, {"detail": "La incidencia NT-1 está en estado aprobada"})}, [])
    with pytest.raises(SystemExit, match="409 La incidencia NT-1 está en estado aprobada"):
        aprobar.decide(api, "NT-1", True)


def test_workflow_n8n_exportado():
    wf = json.loads(Path("n8n/aprobacion.json").read_text(encoding="utf-8"))
    nodes = {n["name"]: n for n in wf["nodes"]}
    tg = nodes["Pedir aprobación por Telegram"]["parameters"]
    assert tg["operation"] == "sendAndWait" and tg["responseType"] == "approval"
    assert tg["approvalOptions"]["values"]["approvalType"] == "double"
    # Botones con enlace (n8n solo en localhost); "Approve Within Chat" exigiría HTTPS público
    assert "approveWithinChat" not in json.dumps(tg)
    urls = [n["parameters"]["url"] for n in wf["nodes"] if n["type"].endswith("httpRequest")]
    assert all(u.startswith("=http://api:8000/tickets/") for u in urls)
    # Sin credenciales ni tokens en el repo
    assert "credentials" not in json.dumps(wf)
