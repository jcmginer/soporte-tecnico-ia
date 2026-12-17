"""Proveedores de LLM con la misma interfaz: el resto del código no sabe si responde
Ollama (o vLLM, LM Studio: cualquier API compatible con OpenAI) o Claude."""

from __future__ import annotations

import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

from anthropic import Anthropic, transform_schema
from openai import OpenAI
from openai.types.chat import ChatCompletionMessage
from pydantic import BaseModel

from app.config import get_settings


@dataclass(frozen=True)
class Completion:
    text: str  # el JSON tal cual lo devuelve el modelo; se valida fuera
    model: str  # "local:gpt-oss:20b" o "cloud:claude-sonnet-5-5"
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int


@dataclass(frozen=True)
class ChatTurn:
    """Un turno del bucle de agente: el mensaje del modelo (texto o llamadas a herramientas)."""

    message: ChatCompletionMessage
    model: str
    latency_ms: int


class LLMProvider(Protocol):
    """≈ una interface de TS: vale cualquier clase con este método, sin heredar."""

    name: str

    def complete_json(
        self, system: str, messages: list[dict[str, str]], schema: type[BaseModel]
    ) -> Completion: ...


class OpenAICompatProvider:
    """Ollama hoy; vLLM o LM Studio cambiando solo LLM_BASE_URL."""

    def __init__(self, base_url: str, model: str) -> None:
        self.name = f"local:{model}"
        self._model = model
        self._client = OpenAI(base_url=base_url, api_key="not-needed", timeout=120, max_retries=0)

    def complete_json(
        self, system: str, messages: list[dict[str, str]], schema: type[BaseModel]
    ) -> Completion:
        t0 = time.perf_counter()
        resp = self._client.chat.completions.create(
            model=self._model,
            messages=[{"role": "system", "content": system}, *messages],
            # Salida estructurada: Ollama restringe la generación a este JSON Schema
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "respuesta",
                    "strict": True,
                    "schema": schema.model_json_schema(),
                },
            },
            reasoning_effort="low",  # gpt-oss razona antes de responder; "low" basta aquí
            temperature=0,
        )
        usage = resp.usage
        return Completion(
            text=resp.choices[0].message.content or "",
            model=self.name,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
            latency_ms=round((time.perf_counter() - t0) * 1000),
        )

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> ChatTurn:
        """Tool calling para el bucle del redactor. Solo en el proveedor local: los
        agentes no usan Claude, así que no forma parte de LLMProvider."""
        t0 = time.perf_counter()
        resp = self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            tools=tools,
            tool_choice="auto",
            reasoning_effort="low",
            temperature=0,
        )
        return ChatTurn(
            message=resp.choices[0].message,
            model=self.name,
            latency_ms=round((time.perf_counter() - t0) * 1000),
        )


@lru_cache  # ≈ singleton: un cliente HTTP reutilizado
def local_provider() -> OpenAICompatProvider:
    s = get_settings()
    return OpenAICompatProvider(s.llm_base_url, s.llm_model)


class ClaudeProvider:
    """Claude por API. Solo lo usa el router cuando las reglas lo permiten."""

    def __init__(self, model: str, api_key: str | None) -> None:
        self.name = f"cloud:{model}"
        self._model = model
        # Sin api_key, el SDK busca ANTHROPIC_API_KEY en el entorno o la sesión de
        # `ant auth login`. Ojo: pydantic-settings lee el .env pero no lo vuelca a
        # os.environ, por eso la clave se pasa explícitamente desde Settings.
        # max_retries=2: el SDK reintenta solo 429/5xx/conexión (≠ Ollama, que no reintenta).
        self._client = Anthropic(api_key=api_key, timeout=60, max_retries=2)

    def complete_json(
        self, system: str, messages: list[dict[str, str]], schema: type[BaseModel]
    ) -> Completion:
        t0 = time.perf_counter()
        resp = self._client.messages.create(
            model=self._model,
            max_tokens=8000,  # el razonamiento adaptativo también cuenta aquí
            system=system,
            messages=messages,
            output_config={
                "effort": "low",  # ≈ reasoning_effort="low" de gpt-oss
                # transform_schema añade additionalProperties: false, que exige la API
                "format": {"type": "json_schema", "schema": transform_schema(schema)},
            },
            # Sin temperature: en la versión de API 2026-10-21 da un 400 en todos los modelos
        )
        # Rechazo por seguridad ("refusal") o corte por max_tokens: texto vacío, y la
        # validación lo trata como salida no válida (reintento y, si no, «No lo sé»).
        text = (
            "".join(b.text for b in resp.content if b.type == "text")
            if resp.stop_reason == "end_turn"
            else ""
        )
        return Completion(
            text=text,
            model=self.name,
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
            latency_ms=round((time.perf_counter() - t0) * 1000),
        )


@lru_cache
def cloud_provider() -> ClaudeProvider:
    s = get_settings()
    key = s.anthropic_api_key.get_secret_value() if s.anthropic_api_key else None
    return ClaudeProvider(s.claude_model, key)
