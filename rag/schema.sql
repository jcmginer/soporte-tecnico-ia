-- Esquema del índice RAG. Idempotente: la ingesta lo aplica cada vez que arranca.
CREATE EXTENSION IF NOT EXISTS vector;

-- Texto completo: palabras tal cual, sin stemming (E21 o C24-2206-03223 se indexan
-- intactos) y sin palabras vacías en español (de, la, el...), que en una búsqueda
-- con OR coincidirían con todos los fragmentos.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_ts_dict WHERE dictname = 'simple_es') THEN
    CREATE TEXT SEARCH DICTIONARY simple_es (TEMPLATE = pg_catalog.simple, STOPWORDS = spanish);
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_ts_config WHERE cfgname = 'simple_es') THEN
    CREATE TEXT SEARCH CONFIGURATION simple_es (COPY = pg_catalog.simple);
    ALTER TEXT SEARCH CONFIGURATION simple_es ALTER MAPPING REPLACE simple WITH simple_es;
  END IF;
END $$;

CREATE TABLE IF NOT EXISTS chunks (
  id            text PRIMARY KEY,   -- legible y estable: 'td-condens-24:E10', 'TK-00001'
  doc_id        text NOT NULL,      -- 'td-condens-24', 'BT-2025-01', 'TK-00001'
  doc_type      text NOT NULL CHECK (doc_type IN ('manual', 'bulletin', 'ticket')),
  doc_title     text NOT NULL,
  model         text,               -- td-condens-24 | td-condens-30 | td-aero-9
  section       text,               -- '5.2 Códigos de error › E10: Circulación insuficiente…'
  page          int,                -- solo en los PDF
  required_role text NOT NULL,      -- soporte_n1 | ingenieria (el filtro se aplica en search())
  context       text NOT NULL,      -- frase de contexto antepuesta al fragmento
  content       text NOT NULL,
  embedding     vector(1024) NOT NULL,
  -- La calcula Postgres (≈ un campo derivado que nunca se desincroniza)
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple_es', context || ' ' || content)) STORED,
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS chunks_tsv_gin ON chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS chunks_doc_id ON chunks (doc_id);

-- Contacto del cliente de cada incidencia. En una tabla aparte: no entra en el embedding,
-- en el índice de texto ni en el prompt, y la búsqueda solo lo devuelve a los roles que
-- pueden verlo. También simplifica el RGPD: borrar o anonimizar a un cliente es tocar
-- esta tabla, sin reindexar (la descripción ya se guarda enmascarada en chunks).
CREATE TABLE IF NOT EXISTS ticket_contacts (
  ticket_id text PRIMARY KEY,
  name      text NOT NULL,
  phone     text NOT NULL,
  address   text NOT NULL,
  email     text            -- solo si el cliente lo escribió en la descripción
);

-- Frecuencia de cada palabra en el índice (en cuántos fragmentos aparece), para el IDF.
-- Se recalcula al final de cada ingesta.
CREATE MATERIALIZED VIEW IF NOT EXISTS chunk_terms AS
  SELECT word, ndoc FROM ts_stat('SELECT tsv FROM chunks');
CREATE UNIQUE INDEX IF NOT EXISTS chunk_terms_word ON chunk_terms (word);
