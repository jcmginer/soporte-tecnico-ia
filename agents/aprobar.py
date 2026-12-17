"""Aprobación humana por CLI: lista los borradores pendientes y los aprueba o rechaza
llamando a la API (los mismos endpoints que usa n8n).

Uso (con la API levantada):
    uv run python -m agents.aprobar                       # interactivo
    uv run python -m agents.aprobar --aprobar NT-00001
    uv run python -m agents.aprobar --rechazar NT-00001 --motivo "Falta citar el apartado"
"""

from __future__ import annotations

import argparse
import getpass
import sys

import httpx


def show(t: dict) -> None:
    b = t["borrador"] or {}
    garantia = {True: "sí", False: "no", None: "?"}[t.get("en_garantia")]
    print(f"\n{'=' * 78}\n{t['id']}  serie {t['numero_serie'] or '-'}  código "
          f"{t['codigo_error'] or '-'}  ·  {t['categoria'] or '?'} / {t['urgencia'] or '?'}"
          f"  ·  garantía {garantia}")
    print(f"Cliente: {t['descripcion']}")
    print(f"Clasificación: {t['motivo'] or '-'}")
    print(f"{'-' * 78}\n{b.get('texto', '(sin borrador)')}\n{'-' * 78}")
    print(f"Fuentes: {', '.join(b.get('fuentes', []))}   ·   pasos del agente: {len(t['pasos'])}")


def decide(api: httpx.Client, ticket_id: str, approve: bool, motivo: str | None = None) -> None:
    if approve:
        r = api.post(f"/tickets/{ticket_id}/approve")
    else:
        r = api.post(f"/tickets/{ticket_id}/reject", json={"motivo": motivo})
    if r.status_code != 200:
        sys.exit(f"{ticket_id}: {r.status_code} {r.json().get('detail')}")
    print(f"{ticket_id}: {r.json()['estado']}")


def interactive(api: httpx.Client) -> None:
    pending = api.get("/tickets", params={"estado": "pendiente_aprobacion"}).raise_for_status()
    if not pending.json():
        print("No hay borradores pendientes de aprobación.")
        return
    for row in reversed(pending.json()):  # de la más antigua a la más reciente
        t = api.get(f"/tickets/{row['id']}").raise_for_status().json()
        show(t)
        choice = input("[a]probar · [r]echazar · [s]altar · [q] salir: ").strip().lower()
        if choice == "q":
            return
        if choice == "a":
            decide(api, t["id"], True)
        elif choice == "r":
            decide(api, t["id"], False, input("Motivo del rechazo: ").strip() or "Sin motivo")


def main() -> None:
    p = argparse.ArgumentParser(description="Aprobación de borradores de respuesta")
    p.add_argument("--api", default="http://127.0.0.1:8000")
    p.add_argument("--rol", default="soporte_n1")
    p.add_argument("--usuario", default=getpass.getuser(), help="queda como revisor")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--aprobar", metavar="TICKET_ID")
    g.add_argument("--rechazar", metavar="TICKET_ID")
    p.add_argument("--motivo", help="obligatorio con --rechazar")
    args = p.parse_args()
    if args.rechazar and not args.motivo:
        p.error("--rechazar necesita --motivo")

    headers = {"X-Role": args.rol, "X-User": args.usuario}
    with httpx.Client(base_url=args.api, headers=headers, timeout=30) as api:
        if args.aprobar:
            decide(api, args.aprobar, True)
        elif args.rechazar:
            decide(api, args.rechazar, False, args.motivo)
        else:
            interactive(api)


if __name__ == "__main__":
    main()
