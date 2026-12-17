"""Demo: una incidencia nueva recorre todo el flujo con el modelo local.

Uso (con docker compose levantado, el índice cargado y la API reconstruida):
    uv run python -m scripts.demo_agentes [--api http://127.0.0.1:8000]

1. El servidor MCP por stdio, como lo usaría Claude Code o Claude Desktop: sus herramientas.
2. POST /tickets: clasificador y redactor con gpt-oss en local. Pasos del agente registrados.
3. Aprobación humana por CLI (los mismos endpoints que usa n8n).
"""

from __future__ import annotations

import argparse
import subprocess
import sys

import anyio
import httpx
from mcp import Client, StdioServerParameters

DEMO_USER = "demo-agentes"
INCIDENCIA = {
    "descripcion": "Buenos días, me llamo Marta Ruiz. La bomba de calor está todo el rato "
                   "haciendo desescarche y apenas calienta, en la pantalla sale A07. En casa "
                   "está mi padre, que tiene 91 años. Pueden llamarme al 699 111 222.",
    "numero_serie": "A09-2402-07001",
    "codigo_error": "A07",
    "cliente_nombre": "Marta Ruiz",
}


def title(text: str) -> None:
    print(f"\n\n{'=' * 78}\n{text}\n{'=' * 78}")


async def stdio_tools() -> list[str]:
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"])
    async with Client(params) as client:
        return [f"{t.name}: {(t.description or '').splitlines()[0]}"
                for t in (await client.list_tools()).tools]


def show_steps(steps: list[dict]) -> None:
    print(f"  {'agente':<12} {'paso':>4}  {'tipo':<5} {'herramienta':<29} {'ms':>6}  detalle")
    for p in steps:
        detail = p["error"] and f"ERROR: {p['error']}" or (
            ", ".join(f"{k}={v!r}" for k, v in (p["args"] or {}).items() if k != "texto")
            if p["kind"] == "tool" else (p["result"] or ""))
        print(f"  {p['agent']:<12} {p['step']:>4}  {p['kind']:<5} {p['tool'] or '-':<29} "
              f"{p['latency_ms']:>6}  {detail[:90].replace(chr(10), ' ')}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    title("1. Servidor MCP por stdio (como lo lanzaría Claude Desktop)")
    for line in anyio.run(stdio_tools):
        print(f"  - {line}")

    title("2. POST /tickets: incidencia nueva → clasificador → redactor (gpt-oss, local)")
    print(f"  Descripción del cliente: {INCIDENCIA['descripcion']}")
    headers = {"X-Role": "soporte_n1", "X-User": DEMO_USER}
    with httpx.Client(base_url=args.api, headers=headers, timeout=600) as api:
        r = api.post("/tickets", json=INCIDENCIA)
        r.raise_for_status()
        t = r.json()
        print(f"\n  {t['id']} · estado {t['estado']} · aviso a n8n: {t['aviso_n8n']}")
        print(f"  Guardada como: {t['descripcion']}")
        print(f"  Clasificación: {t['categoria']} / urgencia {t['urgencia']} / "
              f"en garantía {t['en_garantia']}\n  Motivo: {t['motivo']}")
        print("\n  Pasos registrados (agent_steps):")
        show_steps(t["pasos"])
        llm_calls = sum(p["kind"] == "llm" and p["agent"] == "redactor" for p in t["pasos"])
        print(f"\n  Redactor: {llm_calls} llamadas al LLM (máximo 6)")
        b = t["borrador"]
        print(f"\n  Borrador ({b['estado']}), fuentes: {', '.join(b['fuentes'])}\n")
        print("  " + b["texto"].replace("\n", "\n  "))
        internas = [f for f in b["fuentes"] if f.startswith("BT-")]
        print(f"\n  Boletines internos citados: {internas or 'ninguno'}")

        title("3. Aprobación humana por CLI")
        cmd = [sys.executable, "-m", "agents.aprobar", "--api", args.api,
               "--usuario", "demo-revisor", "--aprobar", t["id"]]
        print("  $ uv run python -m agents.aprobar --usuario demo-revisor --aprobar " + t["id"])
        sys.stdout.flush()  # que la salida de la CLI no se adelante a la nuestra
        subprocess.run(cmd, check=True)
        final = api.get(f"/tickets/{t['id']}").json()
        print(f"  Estado final: {final['estado']} · borrador {final['borrador']['estado']} "
              f"por {final['borrador']['revisado_por']} a las {final['borrador']['revisado_at']}")
        again = api.post(f"/tickets/{t['id']}/approve")
        print(f"  Aprobar otra vez: {again.status_code} {again.json()['detail']}")


if __name__ == "__main__":
    main()
