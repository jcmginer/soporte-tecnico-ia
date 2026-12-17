"""Troceado por apartado de los documentos de TermoDemo (ficticios).

- Manuales: PDF leído con PyMuPDF. Los títulos se reconocen por la fuente (negrita y
  más grande que el cuerpo del texto). Cada apartado del nivel más bajo es un
  fragmento, y cada código de error (E01, E02...) tiene el suyo.
- Boletines internos: Markdown corto (~1,3 KB). Un fragmento por boletín, porque sus
  apartados (equipos afectados, síntoma, causa, actuación) solo se entienden juntos.
- Incidencias: una fila de tickets.csv = un fragmento, sin los datos de contacto.

Cada fragmento lleva una frase de contexto ("Manual técnico TD-Condens 24, apartado
5. Códigos de error › 5.2 Causas y soluciones › E10: ...") que se antepone al texto
al calcular el embedding y el índice de texto completo.
"""

from __future__ import annotations

import csv
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from guardrails.pii import ADDRESS, NAME, PHONE, find_emails, mask

ROLE_DEFAULT = "soporte_n1"
ROLE_ENGINEERING = "ingenieria"

_DISCLAIMER = "Documento ficticio generado"
_SECTION_KEY = re.compile(r"^(\d+(?:\.\d+)*|[A-Z]+\d+)\b")  # "5.2", "E10", "A07"
_BULLETIN_REF = re.compile(r"\bBT-\d{4}-\d{2}\b")


@dataclass(frozen=True)
class Contact:
    name: str
    phone: str
    address: str
    email: str | None


@dataclass(frozen=True)  # ≈ un Readonly<{...}> de TS
class Chunk:
    id: str
    doc_id: str
    doc_type: str  # manual | bulletin | ticket
    doc_title: str
    model: str | None
    section: str | None
    page: int | None
    required_role: str
    context: str
    content: str
    contact: Contact | None = None  # solo incidencias; nunca entra en el índice ni en el prompt

    def embedding_text(self) -> str:
        return f"{self.context}\n{self.content}"


def model_name(model_id: str) -> str:
    """'td-condens-24' -> 'TD-Condens 24'."""
    prefix, family, size = model_id.split("-")
    return f"{prefix.upper()}-{family.capitalize()} {size}"


def _clean(text: str) -> str:
    # NFKC deshace las ligaduras del PDF ('ﬁ' -> 'fi'): sin esto, buscar
    # "insuficiente" no encontraría "insuﬁciente".
    return unicodedata.normalize("NFKC", text).strip()


# --- Manuales (PDF) ---------------------------------------------------------


@dataclass
class _Row:
    text: str
    size: float
    bold: bool
    page: int  # 1-based


def _pdf_rows(path: Path) -> Iterator[_Row]:
    """Filas de texto del PDF. Las líneas de un bloque a la misma altura son celdas
    de una fila de tabla y se unen con ' | '."""
    with pymupdf.open(path) as doc:
        for page_no, page in enumerate(doc, start=1):
            for block in page.get_text("dict")["blocks"]:
                rows: dict[int, list[dict]] = {}
                for line in block.get("lines", []):
                    if line["spans"]:
                        rows.setdefault(round(line["bbox"][1]), []).append(line)
                for _, lines in sorted(rows.items()):
                    lines.sort(key=lambda ln: ln["bbox"][0])
                    first = lines[0]["spans"][0]
                    text = " | ".join(
                        _clean("".join(s["text"] for s in ln["spans"])) for ln in lines
                    )
                    if text:
                        yield _Row(text, round(first["size"], 1), "Bold" in first["font"], page_no)


def chunk_manual_pdf(path: Path) -> list[Chunk]:
    doc_id = path.stem  # el nombre del fichero es el id del modelo: td-condens-24
    rows = list(_pdf_rows(path))
    body_size = Counter(r.size for r in rows).most_common(1)[0][0]
    # Tamaños de título, de mayor a menor: el primero es el del documento (nivel 0)
    heading_sizes = sorted({r.size for r in rows if r.bold and r.size > body_size}, reverse=True)
    level_of = {size: lvl for lvl, size in enumerate(heading_sizes)}
    title = next(r.text for r in rows if r.size == heading_sizes[0])

    chunks: list[Chunk] = []
    path_: list[str] = []  # títulos abiertos, ≈ una pila
    buf: list[str] = []
    start_page = 1
    prev_heading_level: int | None = None

    def flush() -> None:
        if not (buf and path_):
            return
        m = _SECTION_KEY.match(path_[-1])
        key = m.group(1) if m else str(len(chunks))
        section = " › ".join(path_)
        chunks.append(
            Chunk(
                id=f"{doc_id}:{key}",
                doc_id=doc_id,
                doc_type="manual",
                doc_title=title,
                model=doc_id,
                section=section,
                page=start_page,
                required_role=ROLE_DEFAULT,
                context=f"{title}, apartado {section}.",
                content="\n".join(buf),
            )
        )

    for row in rows:
        level = level_of.get(row.size) if row.bold else None
        if level is None:
            if _DISCLAIMER not in row.text:
                buf.append(row.text)
            prev_heading_level = None
            continue
        if level == prev_heading_level and not buf and level > 0:
            path_[-1] += " " + row.text  # título partido en dos líneas
            continue
        flush()
        buf.clear()
        prev_heading_level = level
        if level == 0:
            continue
        del path_[level - 1 :]
        path_.append(row.text)
        start_page = row.page
    flush()

    ids = [c.id for c in chunks]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name}: ids de fragmento repetidos: {ids}")
    return chunks


# --- Boletines (Markdown) ---------------------------------------------------


def _front_matter(text: str) -> tuple[dict[str, str], str]:
    _, head, body = text.split("---\n", 2)
    meta = dict(line.split(": ", 1) for line in head.strip().splitlines())
    return meta, body


def chunk_bulletin_md(path: Path) -> Chunk:
    meta, body = _front_matter(path.read_text(encoding="utf-8"))
    lines = [
        ln for ln in body.splitlines() if not ln.startswith("# ") and _DISCLAIMER not in ln
    ]
    content = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    title = f"Boletín técnico interno {meta['id']}: {meta['titulo']}"
    return Chunk(
        id=meta["id"],
        doc_id=meta["id"],
        doc_type="bulletin",
        doc_title=title,
        model=meta["modelo"],
        section=None,
        page=None,
        required_role=ROLE_ENGINEERING if meta.get("audiencia") == "ingenieria" else ROLE_DEFAULT,
        context=f"{title}. Modelo {model_name(meta['modelo'])}. Documento interno.",
        content=_clean(content),
    )


# --- Incidencias (CSV) ------------------------------------------------------


def chunk_tickets_csv(path: Path) -> list[Chunk]:
    chunks = []
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            name = model_name(row["modelo"])
            known = {NAME: row["cliente_nombre"], PHONE: row["cliente_telefono"],
                     ADDRESS: row["cliente_direccion"]}
            # El cliente a veces deja su teléfono o su email en la descripción: se indexa
            # enmascarada y el contacto va aparte (tabla ticket_contacts).
            description = mask(row["descripcion"], known)
            emails = find_emails(row["descripcion"])
            # Sin nombre, teléfono ni dirección del cliente: no aportan a la búsqueda
            content = (
                f"Equipo: {name}, n.º de serie {row['numero_serie']}. "
                f"Código de error: {row['codigo_error'] or 'ninguno'}.\n"
                f"Descripción del cliente: {description}\n"
                f"Categoría: {row['categoria']}. Urgencia: {row['urgencia']}. "
                f"En garantía: {row['en_garantia']}.\n"
                f"Resolución: {row['resolucion']}"
            )
            # Las resueltas con un boletín interno heredan su restricción
            role = ROLE_ENGINEERING if _BULLETIN_REF.search(row["resolucion"]) else ROLE_DEFAULT
            chunks.append(
                Chunk(
                    id=row["id"],
                    doc_id=row["id"],
                    doc_type="ticket",
                    doc_title=f"Incidencia {row['id']}",
                    model=row["modelo"],
                    section=None,
                    page=None,
                    required_role=role,
                    context=f"Incidencia resuelta {row['id']} del {row['fecha']}, {name}.",
                    content=content,
                    contact=Contact(
                        name=row["cliente_nombre"], phone=row["cliente_telefono"],
                        address=row["cliente_direccion"], email=emails[0] if emails else None,
                    ),
                )
            )
    return chunks


def load_all(data_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for pdf in sorted((data_dir / "manuals").glob("*.pdf")):
        chunks += chunk_manual_pdf(pdf)
    for md in sorted((data_dir / "bulletins").glob("*.md")):
        chunks.append(chunk_bulletin_md(md))
    chunks += chunk_tickets_csv(data_dir / "tickets.csv")
    return chunks
