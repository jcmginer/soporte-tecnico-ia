-- Incidencias nuevas, borradores de respuesta y pasos de los agentes.
-- Idempotente: la API lo aplica al arrancar.

-- Incidencias que entran por POST /tickets. Las históricas (TK-xxxxx) siguen en chunks.
CREATE SEQUENCE IF NOT EXISTS tickets_seq;
CREATE TABLE IF NOT EXISTS tickets (
  id            text PRIMARY KEY DEFAULT 'NT-' || lpad(nextval('tickets_seq')::text, 5, '0'),
  created_at    timestamptz NOT NULL DEFAULT now(),
  created_by    text NOT NULL,
  numero_serie  text,
  codigo_error  text,
  descripcion   text NOT NULL,   -- enmascarada (guardrails/pii.py): así llega a los agentes
  estado        text NOT NULL DEFAULT 'nueva' CHECK (estado IN (
                  'nueva',                  -- recién creada
                  'pendiente_aprobacion',   -- hay un borrador esperando a una persona
                  'aprobada',               -- borrador aprobado: se da por enviado
                  'rechazada',              -- borrador rechazado
                  'requiere_revision',      -- el agente no llegó a proponer respuesta
                  'error')),                -- el LLM no respondió
  -- Clasificación (agents/classifier.py)
  categoria     text,
  urgencia      text,
  en_garantia   boolean,          -- calculada con los datos del equipo; NULL si no se conoce
  motivo        text
);

-- Borradores de respuesta al cliente. Solo los crea la herramienta proponer_respuesta,
-- y solo una persona los pasa a aprobado o rechazado.
CREATE TABLE IF NOT EXISTS ticket_drafts (
  id            bigserial PRIMARY KEY,
  ticket_id     text NOT NULL REFERENCES tickets (id),
  created_at    timestamptz NOT NULL DEFAULT now(),
  texto         text NOT NULL,   -- enmascarado
  fuentes       text[] NOT NULL, -- ids de chunks citados
  estado        text NOT NULL DEFAULT 'pendiente_aprobacion'
                  CHECK (estado IN ('pendiente_aprobacion', 'aprobado', 'rechazado')),
  revisado_por  text,
  revisado_at   timestamptz,
  motivo_rechazo text
);
-- Como mucho un borrador pendiente por incidencia
CREATE UNIQUE INDEX IF NOT EXISTS ticket_drafts_one_pending
  ON ticket_drafts (ticket_id) WHERE estado = 'pendiente_aprobacion';

-- Registro de cada paso de los agentes: una fila por llamada al LLM o a una herramienta.
CREATE TABLE IF NOT EXISTS agent_steps (
  id            bigserial PRIMARY KEY,
  created_at    timestamptz NOT NULL DEFAULT now(),
  ticket_id     text NOT NULL REFERENCES tickets (id),
  run_id        uuid NOT NULL,   -- una ejecución de un agente
  agent         text NOT NULL CHECK (agent IN ('clasificador', 'redactor')),
  step          int NOT NULL,    -- n.º de llamada al LLM dentro de la ejecución (1..6)
  kind          text NOT NULL CHECK (kind IN ('llm', 'tool')),
  tool          text,            -- solo en kind = 'tool'
  args          jsonb,           -- enmascarados
  result        text,            -- enmascarado y recortado
  error         text,
  model         text,            -- solo en kind = 'llm'
  latency_ms    int NOT NULL
);
CREATE INDEX IF NOT EXISTS agent_steps_ticket ON agent_steps (ticket_id, id);
