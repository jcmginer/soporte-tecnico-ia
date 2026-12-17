-- Registro de auditoría: una fila por petición a /ask. Idempotente: la API lo aplica al arrancar.
CREATE TABLE IF NOT EXISTS audit_log (
  id            bigserial PRIMARY KEY,
  created_at    timestamptz NOT NULL DEFAULT now(),
  user_id       text NOT NULL,
  role          text NOT NULL,
  question      text NOT NULL,                 -- enmascarada (guardrails/pii.py)
  status        text NOT NULL CHECK (status IN ('ok', 'not_found', 'dont_know', 'error')),
  retrieved_ids text[] NOT NULL DEFAULT '{}',  -- los 5 fragmentos finales de la búsqueda
  cited_ids     text[] NOT NULL DEFAULT '{}',
  model         text,                          -- 'local:gpt-oss:20b' o 'cloud:claude-sonnet-5-5'; NULL si no se llamó al LLM
  route_reason  text,                          -- por qué ese modelo (llm/router.py)
  llm_attempts  int NOT NULL DEFAULT 0,
  answer        text,                          -- enmascarada; NULL si hubo error
  latency_ms    int NOT NULL,
  error         text
);
-- Si la tabla ya existe en el volumen, CREATE TABLE IF NOT EXISTS no añade columnas
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS route_reason text;
CREATE INDEX IF NOT EXISTS audit_log_created_at ON audit_log (created_at);  -- para purgar por antigüedad
