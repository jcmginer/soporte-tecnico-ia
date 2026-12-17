"""Configuración leída de variables de entorno (y de .env en local).

Equivalente en TS: un schema de Zod aplicado a process.env al arrancar.
"""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # LLM local (API compatible con OpenAI: Ollama, vLLM, LM Studio...)
    # 127.0.0.1 y no localhost: en Windows, localhost prueba antes IPv6 (::1) y tarda ~2 s
    # en caer a IPv4, que es donde Docker publica los puertos.
    llm_base_url: str = "http://127.0.0.1:11434/v1"
    llm_model: str = "gpt-oss:20b"
    embed_model: str = "bge-m3"

    # Claude por API (solo si ALLOW_CLOUD=true y el router lo permite)
    anthropic_api_key: SecretStr | None = None
    claude_model: str = "claude-sonnet-5-5"
    allow_cloud: bool = False

    # Reranker (cross-encoder, en CPU)
    rerank_model: str = "BAAI/bge-reranker-v2-m3"

    database_url: str = "postgresql://soporte:soporte@127.0.0.1:5432/soporte"

    n8n_webhook_url: str | None = None

    # Timeout de cada comprobación de /health, en segundos
    health_timeout_s: float = 3.0


@lru_cache  # ≈ un singleton memoizado
def get_settings() -> Settings:
    return Settings()
