"""API de soporte técnico TermoDemo (ficticio)."""

import asyncio
import time
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

import anthropic
import openai
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response, status
from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from agents import flow, store
from app.config import get_settings
from guardrails import audit
from guardrails.roles import Role
from rag.answer import AskResponse, ask_traced
from rag.rerank import warm_up


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await asyncio.to_thread(audit.ensure_schema)
    await asyncio.to_thread(store.ensure_schema)
    # Carga el reranker al arrancar (~20 s) para que no lo pague la primera pregunta
    await asyncio.to_thread(warm_up)
    yield


app = FastAPI(title="Soporte técnico TermoDemo", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def json_utf8(request, call_next):
    # Sin charset, Windows PowerShell 5.1 (Invoke-RestMethod) decodifica el JSON como
    # ISO-8859-1 y los acentos salen rotos. Se aplica también a las respuestas de error.
    response = await call_next(request)
    if response.headers.get("content-type") == "application/json":
        response.headers["content-type"] = "application/json; charset=utf-8"
    return response


def _check_db_sync(database_url: str, timeout_s: float) -> dict[str, Any]:
    # psycopg síncrono en un hilo: el modo async de psycopg no funciona con el
    # event loop por defecto de Windows (Proactor), y así vale en Windows y en Linux.
    with psycopg.connect(database_url, connect_timeout=max(1, int(timeout_s))) as conn:
        row = conn.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()
    return {"ok": True, "pgvector": row[0] if row else None}


async def check_db() -> dict[str, Any]:
    s = get_settings()
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_check_db_sync, s.database_url, s.health_timeout_s),
            timeout=s.health_timeout_s + 1,
        )
    except Exception as e:  # noqa: BLE001 — /health informa del error, no lo propaga
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


async def check_llm() -> dict[str, Any]:
    s = get_settings()
    # Ollama ignora la API key, pero el SDK de openai exige una.
    client = AsyncOpenAI(
        base_url=s.llm_base_url, api_key="not-needed", timeout=s.health_timeout_s, max_retries=0
    )
    try:
        models = [m.id async for m in client.models.list()]
        return {
            "ok": True,
            "base_url": s.llm_base_url,
            "models": {
                s.llm_model: s.llm_model in models,
                s.embed_model: any(m.split(":")[0] == s.embed_model for m in models),
            },
        }
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "base_url": s.llm_base_url, "error": f"{type(e).__name__}: {e}"}
    finally:
        await client.close()


@app.get("/health")
async def health(response: Response) -> dict[str, Any]:
    # ≈ Promise.all: las dos comprobaciones van en paralelo
    db, llm = await asyncio.gather(check_db(), check_llm())
    ok = db["ok"] and llm["ok"]
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ok" if ok else "degraded", "checks": {"db": db, "llm": llm}}


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    debug: bool = False
    # Se pide la nube; las reglas del router pueden denegarla (y lo registran)
    llm: Literal["local", "cloud"] = "local"


def get_role(x_role: Annotated[str | None, Header()] = None) -> Role:
    """Dependencia de FastAPI (≈ un preHandler de Fastify) que lee y valida X-Role."""
    if x_role is None:
        raise HTTPException(status_code=401, detail="Falta la cabecera X-Role")
    try:
        return Role(x_role)
    except ValueError:
        valid = ", ".join(r.value for r in Role)
        raise HTTPException(status_code=403, detail=f"Rol no válido. Roles: {valid}") from None


def get_user(x_user: Annotated[str, Header(max_length=100)] = "anonimo") -> str:
    """Usuario para la auditoría. En producción sería el 'sub' del JWT, no una cabecera."""
    return x_user


def _record(entry: audit.AuditEntry) -> None:
    """Sin registro no hay respuesta: si no se puede auditar, la petición falla."""
    try:
        audit.record(entry)
    except psycopg.Error as e:
        raise HTTPException(status_code=500, detail="No se pudo registrar la petición") from e


def _ask_audited(req: AskRequest, role: Role, user: str) -> AskResponse:
    t0 = time.perf_counter()
    common = {"user_id": user, "role": str(role), "question": req.question}
    try:
        resp, trace = ask_traced(req.question, role=role, debug=req.debug, llm=req.llm)
    except (openai.APIError, anthropic.APIError) as e:
        # Ollama caído, Claude sin credenciales o caído... 502 y sin plan B: el modelo local
        # no pasa a la nube ni la nube al local. Decide la regla, no la disponibilidad.
        who = "Claude" if isinstance(e, anthropic.APIError) else "El modelo local"
        _record(audit.new_entry(**common, status="error", error=f"{who} no responde",
                                latency_ms=round((time.perf_counter() - t0) * 1000)))
        raise HTTPException(status_code=502, detail=f"{who} no responde") from e
    _record(audit.new_entry(
        **common, status=trace.status, answer=resp.answer,
        retrieved_ids=trace.retrieved_ids, cited_ids=[c.id for c in resp.citations],
        model=trace.model, route_reason=trace.route_reason, llm_attempts=trace.llm_attempts,
        latency_ms=round((time.perf_counter() - t0) * 1000),
    ))
    return resp


@app.post("/ask", response_model=AskResponse, response_model_exclude_none=True)
async def ask_endpoint(
    req: AskRequest,
    role: Annotated[Role, Depends(get_role)],
    user: Annotated[str, Depends(get_user)],
) -> AskResponse:
    # La búsqueda, el LLM y la auditoría son síncronos: a un hilo para no bloquear el event loop
    return await asyncio.to_thread(_ask_audited, req, role, user)


# --- Incidencias y aprobación -----------------------------------------------------------

Estado = Literal["nueva", "pendiente_aprobacion", "aprobada", "rechazada",
                 "requiere_revision", "error"]


class TicketIn(BaseModel):
    descripcion: str = Field(min_length=10, max_length=4000)
    numero_serie: str | None = Field(default=None, max_length=40)
    codigo_error: str | None = Field(default=None, pattern=r"^[EeAa]\d{2}$")
    # Solo para enmascararlo en la descripción; no se guarda
    cliente_nombre: str | None = Field(default=None, max_length=200)


class RejectIn(BaseModel):
    motivo: str = Field(min_length=3, max_length=1000)


def _ticket_or_404(ticket_id: str) -> dict[str, Any]:
    try:
        return store.get_ticket(ticket_id)
    except store.NotFound:
        raise HTTPException(status_code=404, detail=f"No existe la incidencia {ticket_id}") from None


@app.post("/tickets", status_code=201)
async def create_ticket(
    body: TicketIn,
    _role: Annotated[Role, Depends(get_role)],
    user: Annotated[str, Depends(get_user)],
) -> dict[str, Any]:
    """Crea la incidencia y ejecuta el flujo completo (clasificar y redactar el borrador).
    Síncrono: tarda lo que tarden los dos agentes (~30-60 s con el modelo local)."""
    ticket_id = await asyncio.to_thread(
        store.create_ticket, created_by=user, descripcion=body.descripcion,
        numero_serie=body.numero_serie.strip().upper() if body.numero_serie else None,
        codigo_error=body.codigo_error.upper() if body.codigo_error else None,
        known_name=body.cliente_nombre,
    )
    try:
        return await flow.run(ticket_id)
    except (openai.APIError, anthropic.APIError) as e:
        # La incidencia queda guardada en estado 'error', con los pasos que llegaron a darse
        raise HTTPException(status_code=502,
                            detail=f"El modelo local no responde (incidencia {ticket_id})") from e


@app.get("/tickets")
async def list_tickets(
    _role: Annotated[Role, Depends(get_role)],
    estado: Annotated[Estado | None, Query()] = None,
) -> list[dict[str, Any]]:
    return await asyncio.to_thread(store.list_tickets, estado)


@app.get("/tickets/{ticket_id}")
async def get_ticket(ticket_id: str, _role: Annotated[Role, Depends(get_role)]) -> dict[str, Any]:
    return await asyncio.to_thread(_ticket_or_404, ticket_id)


def _decide(ticket_id: str, *, approve: bool, user: str, motivo: str | None) -> dict[str, Any]:
    try:
        store.decide_draft(ticket_id, approve=approve, user=user, motivo=motivo)
    except store.NotFound:
        raise HTTPException(status_code=404, detail=f"No existe la incidencia {ticket_id}") from None
    except store.Conflict as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    return store.get_ticket(ticket_id)


@app.post("/tickets/{ticket_id}/approve")
async def approve_ticket(
    ticket_id: str,
    _role: Annotated[Role, Depends(get_role)],
    user: Annotated[str, Depends(get_user)],
) -> dict[str, Any]:
    """Una persona aprueba el borrador: se da por enviado al cliente."""
    return await asyncio.to_thread(_decide, ticket_id, approve=True, user=user, motivo=None)


@app.post("/tickets/{ticket_id}/reject")
async def reject_ticket(
    ticket_id: str,
    body: RejectIn,
    _role: Annotated[Role, Depends(get_role)],
    user: Annotated[str, Depends(get_user)],
) -> dict[str, Any]:
    return await asyncio.to_thread(_decide, ticket_id, approve=False, user=user,
                                   motivo=body.motivo)
