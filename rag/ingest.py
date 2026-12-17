"""Ingesta: trocea data/, calcula los embeddings y los guarda en Postgres.

Uso:  uv run python -m rag.ingest [--data data]

Es reejecutable. En una sola transacción borra los fragmentos de cada documento que
reindexa (y los de documentos que ya no existen) y los vuelve a insertar: mientras
tanto, quien consulte sigue viendo la versión anterior completa.
"""

from __future__ import annotations

import argparse
import time
from collections import Counter
from pathlib import Path

import psycopg

from app.config import get_settings
from rag.chunking import Chunk, load_all
from rag.embeddings import embed, to_pgvector

SCHEMA = Path(__file__).with_name("schema.sql")

_INSERT = """
INSERT INTO chunks (id, doc_id, doc_type, doc_title, model, section, page,
                    required_role, context, content, embedding)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
"""
_INSERT_CONTACT = """
INSERT INTO ticket_contacts (ticket_id, name, phone, address, email) VALUES (%s, %s, %s, %s, %s)
"""


def store(conn: psycopg.Connection, chunks: list[Chunk], vectors: list[list[float]]) -> None:
    doc_ids = sorted({c.doc_id for c in chunks})
    with conn.transaction():  # ≈ BEGIN ... COMMIT, con ROLLBACK si algo lanza
        conn.execute("DELETE FROM chunks WHERE NOT (doc_id = ANY(%s))", [doc_ids])  # huérfanos
        conn.execute("DELETE FROM chunks WHERE doc_id = ANY(%s)", [doc_ids])
        conn.execute("DELETE FROM ticket_contacts")  # la ingesta los reinserta todos
        with conn.cursor() as cur:
            cur.executemany(
                _INSERT,
                [
                    (c.id, c.doc_id, c.doc_type, c.doc_title, c.model, c.section, c.page,
                     c.required_role, c.context, c.content, to_pgvector(v))
                    for c, v in zip(chunks, vectors, strict=True)
                ],
            )
            cur.executemany(
                _INSERT_CONTACT,
                [(c.id, c.contact.name, c.contact.phone, c.contact.address, c.contact.email)
                 for c in chunks if c.contact],
            )
        conn.execute("REFRESH MATERIALIZED VIEW chunk_terms")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()

    t0 = time.perf_counter()
    chunks = load_all(args.data)
    t1 = time.perf_counter()
    vectors = embed([c.embedding_text() for c in chunks])
    t2 = time.perf_counter()
    with psycopg.connect(get_settings().database_url) as conn:
        conn.execute(SCHEMA.read_text(encoding="utf-8"))
        store(conn, chunks, vectors)
    t3 = time.perf_counter()

    print(f"{len(chunks)} fragmentos: {dict(Counter(c.doc_type for c in chunks))}")
    print(f"troceado {t1 - t0:.1f} s · embeddings {t2 - t1:.1f} s · Postgres {t3 - t2:.1f} s")


if __name__ == "__main__":
    main()
