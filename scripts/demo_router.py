"""Demo: router local/nube con un ejemplo de cada decisión.

Uso (con docker compose levantado, el índice cargado y la API reconstruida):
    uv run python -m scripts.demo_router [--api http://127.0.0.1:8000]

El repo es público y no incluye credenciales de Claude: la demo NUNCA llama a la nube.
1. Por defecto, local (real, vía /ask).
2. Se pide la nube con ALLOW_CLOUD=false: responde el local (real, vía /ask).
3. Contenido interno: aunque la nube estuviera permitida, el boletín no sale (en proceso,
   con ALLOW_CLOUD=true simulado; la respuesta es real, del modelo local).
4. Qué saldría hacia Claude si estuviera permitido: el prompt enmascarado, sin enviarlo.
5. Registro de auditoría: modelo y motivo de cada petición a /ask de esta demo.
"""

from __future__ import annotations

import argparse
import sys

import httpx
import psycopg

from app.config import get_settings
from guardrails.roles import Role
from llm import router
from rag import answer
from rag.search import search

DEMO_USER = "demo-router"
E13_Q = "Mi caldera TD-Condens 30 marca E13, ¿qué hago?"
BULLETIN_Q = "¿Hay algún boletín interno sobre placas del lote PB-07 con E09 en la TD-Condens 24?"
PII_Q = ("El cliente del 612 345 678 (ana.ruiz@example.com) tiene una TD-Condens 30 con E13. "
         "¿Qué le digo?")


def title(text: str) -> None:
    print(f"\n\n{'=' * 78}\n{text}\n{'=' * 78}")


def post(client: httpx.Client, question: str, role: str, llm: str | None = None) -> dict:
    body = {"question": question, "debug": True} | ({"llm": llm} if llm else {})
    r = client.post("/ask", json=body, headers={"X-Role": role, "X-User": DEMO_USER})
    r.raise_for_status()
    return r.json()


def show(data: dict) -> None:
    d = data["debug"]
    print(f"  Modelo: {d['model']}   Motivo: {d['route_reason']}")
    print(f"  Respuesta: {data['answer']}")
    print(f"  Citas: {', '.join(c['id'] for c in data['citations']) or '-'}")


def cloud_allowed_in_process() -> None:
    """ALLOW_CLOUD=true SOLO dentro de este proceso (≈ vi.spyOn sobre la configuración)."""
    allowed = get_settings().model_copy(update={"allow_cloud": True})
    router.get_settings = lambda: allowed


def default_demo(client: httpx.Client) -> None:
    title("1. Por defecto, local (sin pedir la nube)")
    print(f"Pregunta: {E13_Q}")
    show(post(client, E13_Q, "soporte_n1"))


def disabled_demo(client: httpx.Client) -> None:
    title('2. Se pide la nube ("llm": "cloud") pero ALLOW_CLOUD=false')
    print(f"Pregunta: {E13_Q}")
    show(post(client, E13_Q, "soporte_n1", llm="cloud"))


def internal_demo() -> None:
    title("3. Contenido interno: el boletín nunca sale (ALLOW_CLOUD=true simulado)")
    print(f"Rol ingenieria pide la nube. Pregunta: {BULLETIN_Q}")
    resp, trace = answer.ask_traced(BULLETIN_Q, role=Role.INGENIERIA, llm="cloud", debug=True)
    internal = [c.id for c in resp.citations if c.doc_type == "bulletin"]
    print(f"  Fragmentos del prompt: {', '.join(trace.retrieved_ids)}")
    print(f"  Modelo: {trace.model}   Motivo: {trace.route_reason}")
    print(f"  Respuesta (real, del modelo local): {resp.answer}")
    print(f"  Boletines citados: {', '.join(internal) or '-'}")


def would_send_demo() -> None:
    title("4. Qué saldría hacia Claude si estuviera permitido (NO se envía)")
    hits = search(PII_Q, role=Role.SOPORTE_N1).hits
    r = router.route(PII_Q, hits, "cloud")
    print(f"Decisión del router: {r.reason}  ->  {r.provider.name}")
    print(f"\nPregunta original:  {PII_Q}")
    print(f"Pregunta que sale:  {r.question}")
    print(f"Fragmentos que salen ({len(r.hits)}), todos de nivel soporte_n1:")
    for h in r.hits:
        print(f"  · {h.id:<20} required_role={h.required_role}  contacto={h.contact}")
    print("\nNO SE ENVÍA: el repo no incluye credenciales. Con ALLOW_CLOUD=true y "
          "ANTHROPIC_API_KEY en .env, /ask con \"llm\": \"cloud\" mandaría exactamente esto.")


def db_now():
    with psycopg.connect(get_settings().database_url) as conn:
        return conn.execute("SELECT now()").fetchone()[0]


def audit_demo(since) -> None:
    title(f"5. Registro de auditoría (filas de X-User={DEMO_USER} de esta ejecución)")
    with psycopg.connect(get_settings().database_url) as conn:
        rows = conn.execute(
            "SELECT created_at::time(0), role, status, model, route_reason, latency_ms,"
            " left(question, 50) FROM audit_log WHERE user_id = %s AND created_at >= %s"
            " ORDER BY id", [DEMO_USER, since],
        ).fetchall()
    print("hora      rol          estado  modelo             motivo             ms     pregunta")
    for t, role, status, model, reason, ms, q in rows:
        print(f"{t}  {role:<12} {status:<7} {model or '-':<18} {reason or '-':<18} {ms:<6} {q}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # la consola de Windows no es UTF-8 por defecto
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    started = db_now()  # el registro solo se añade: no se borra nada, se filtra por hora
    with httpx.Client(base_url=args.api, timeout=180) as client:
        default_demo(client)
        disabled_demo(client)
    cloud_allowed_in_process()  # a partir de aquí, solo en este proceso
    internal_demo()
    would_send_demo()
    audit_demo(started)


if __name__ == "__main__":
    main()
