import csv
import hashlib
import io
import math
import re
import zipfile
from collections import Counter
from functools import lru_cache

from docx import Document as WordDocument
from pypdf import PdfReader
from sqlalchemy import select, update

from app.config import settings
from app.database import Chunk, Document, Session
from app.security import redact

TOKEN = re.compile(r"[\w-]{2,}", re.UNICODE)
FORMATS = {
    ".pdf": {"application/pdf"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/zip"},
    ".txt": {"text/plain"},
    ".md": {"text/markdown", "text/plain"},
    ".csv": {"text/csv", "text/plain", "application/vnd.ms-excel"},
    ".py": {"text/x-python", "text/plain"},
    ".js": {"text/javascript", "application/javascript", "text/plain"},
    ".ts": {"video/mp2t", "text/typescript", "text/plain"},
    ".json": {"application/json", "text/plain"},
}


def validate(filename, mime, raw):
    from pathlib import PurePosixPath

    if filename != PurePosixPath(filename).name or "\\" in filename or not filename or len(filename) > 200:
        raise ValueError("Use a filename without a directory.")
    suffix = PurePosixPath(filename.lower()).suffix
    mime = mime.split(";")[0].strip().lower()
    if suffix not in FORMATS or mime not in FORMATS[suffix] | {"application/octet-stream", ""}:
        raise ValueError("Unsupported file extension or MIME type.")
    if not raw:
        raise ValueError("The file is empty.")
    if suffix == ".pdf" and not raw.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF signature.")
    if suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                entries = archive.infolist()
                if len(entries) > 512 or sum(entry.file_size for entry in entries) > 40 * 1024 * 1024:
                    raise ValueError("The expanded DOCX exceeds processing limits.")
                if "word/document.xml" not in archive.namelist():
                    raise ValueError("The DOCX is missing its document body.")
        except zipfile.BadZipFile:
            raise ValueError("Invalid DOCX container.") from None
    if suffix not in {".pdf", ".docx"}:
        try:
            decoded = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("Text files must use UTF-8 encoding.") from None
        if "\x00" in decoded:
            raise ValueError("Invalid text file.")
    return suffix


def extract(filename, mime, raw):
    suffix = validate(filename, mime, raw)
    if suffix == ".pdf":
        pdf = PdfReader(io.BytesIO(raw))
        if pdf.is_encrypted or len(pdf.pages) > 200:
            raise ValueError("Upload an unencrypted PDF with at most 200 pages.")
        return [(f"Page {n}", page.extract_text() or "") for n, page in enumerate(pdf.pages, 1)]
    if suffix == ".docx":
        doc = WordDocument(io.BytesIO(raw))
        paragraphs = [(f"Paragraph {i}", p.text) for i, p in enumerate(doc.paragraphs, 1)]
        tables = [(f"Table {i}", "\n".join("\t".join(c.text for c in row.cells) for row in table.rows))
                  for i, table in enumerate(doc.tables, 1)]
        return paragraphs + tables
    text = raw.decode("utf-8-sig")
    if suffix == ".md":
        sections = re.split(r"(?m)(?=^#{1,6} )", text)
        return [(section.splitlines()[0].lstrip("# ").strip()[:140], section)
                for section in sections if section.strip()]
    lines = text.splitlines()
    return [(f"Lines {offset + 1}–{min(len(lines), offset + 35)}", "\n".join(lines[offset:offset + 35]))
            for offset in range(0, len(lines), 35)]


@lru_cache(maxsize=1)
def transformer(name):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(name, trust_remote_code=False)


def tokens(text):
    return TOKEN.findall(text.lower())


def embed(texts):
    model = settings().embedding_model
    if model != "hashing":
        return transformer(model).encode(texts, normalize_embeddings=True).tolist()
    vectors = []
    for text in texts:
        vector = [0.0] * 384
        for token, count in Counter(tokens(text)).items():
            bucket = int.from_bytes(hashlib.blake2s(token.encode(), digest_size=4).digest(), "little")
            vector[bucket % len(vector)] += (1 if bucket & 512 else -1) * (1 + math.log(count))
        norm = math.sqrt(sum(value * value for value in vector))
        vectors.append([value / norm for value in vector] if norm else vector)
    return vectors


def ingest(document_id):
    with Session.begin() as db:
        doc = db.get(Document, document_id)
        if doc is None:
            return
        filename, mime, raw = doc.filename, doc.media_type, doc.raw
    try:
        records = []
        width = settings().chunk_size
        for locator, section in extract(filename, mime, raw):
            section = redact(section.strip())[:250_000]
            for start in range(0, len(section), width - 100):
                segment = section[start:start + width].strip()
                if segment:
                    records.append((locator, segment))
                if start + width >= len(section) or len(records) >= 1500:
                    break
            if len(records) >= 1500:
                break
        if not records:
            raise ValueError("No extractable text was found. Image-only documents need OCR first.")
        with Session.begin() as db:
            db.execute(update(Document).where(Document.id == document_id).values(progress=55))
        vectors = embed([segment for _, segment in records])
        with Session.begin() as db:
            doc = db.get(Document, document_id, with_for_update=True)
            if doc is None:
                return
            db.add_all([
                Chunk(document_id=document_id, ordinal=i, locator=locator, text=segment, embedding=vector)
                for i, ((locator, segment), vector) in enumerate(zip(records, vectors, strict=True))
            ])
            doc.status, doc.progress, doc.embedding_model = "ready", 100, settings().embedding_model
    except Exception as exc:
        with Session.begin() as db:
            doc = db.get(Document, document_id)
            if doc:
                doc.status = "failed"
                doc.error = str(exc)[:300] if isinstance(exc, ValueError) else "Document processing failed."


def search(owner, query, document_ids=(), limit=6):
    vector = embed([query])[0]
    query_terms = set(tokens(query))
    with Session() as db:
        statement = select(Chunk, Document.filename).join(Document).where(
            Document.owner_id == owner, Document.status == "ready", Document.embedding_model == settings().embedding_model
        )
        if document_ids:
            statement = statement.where(Document.id.in_(document_ids))
        if settings().postgres and any(vector):
            statement = statement.order_by(Chunk.embedding.cosine_distance(vector)).limit(120)
        elif settings().postgres:
            statement = statement.order_by(Chunk.ordinal).limit(120)
        scored = []
        for chunk, filename in db.execute(statement):
            similarity = sum(float(a) * b for a, b in zip(chunk.embedding, vector, strict=False))
            lexical = len(query_terms.intersection(tokens(chunk.text))) / max(len(query_terms), 1)
            scored.append((0.72 * similarity + 0.28 * lexical, chunk, filename))
    scored.sort(key=lambda row: (-row[0], row[1].ordinal, row[1].document_id))
    return [
        {"document_id": chunk.document_id, "title": filename, "locator": chunk.locator,
         "text": chunk.text, "score": round(score, 4)}
        for score, chunk, filename in scored[:limit]
    ]


def preview(owner, ids, limit=14):
    with Session() as db:
        statement = (select(Chunk, Document.filename).join(Document)
                     .where(Document.owner_id == owner, Document.id.in_(ids), Document.status == "ready")
                     .order_by(Chunk.ordinal, Chunk.document_id).limit(limit))
        return [{"document_id": chunk.document_id, "title": name, "locator": chunk.locator,
                 "text": chunk.text} for chunk, name in db.execute(statement)]


def analyze_csv(owner, document_id):
    with Session() as db:
        doc = db.scalar(select(Document).where(Document.id == document_id, Document.owner_id == owner,
                                                Document.filename.ilike("%.csv")))
        if doc is None or doc.raw is None:
            raise ValueError("CSV unavailable.")
        reader = csv.DictReader(io.StringIO(doc.raw.decode("utf-8-sig")))
        columns = (reader.fieldnames or [])[:100]
        if not columns:
            raise ValueError("The CSV requires a header row.")
        aggregates = {column: {"count": 0, "sum": 0.0, "missing": 0} for column in columns}
        samples = []
        count = 0
        for row in reader:
            if count == 50_000:
                break
            count += 1
            if count <= 5:
                samples.append({column: redact(str(row.get(column) or "")[:200]) for column in columns})
            for column in columns:
                value = row.get(column)
                stats = aggregates[column]
                if not value:
                    stats["missing"] += 1
                    continue
                try:
                    number = float(value)
                except ValueError:
                    continue
                if math.isfinite(number) and math.isfinite(stats["sum"] + number):
                    stats["sum"] += number
                    stats["count"] += 1
        return {"title": doc.filename, "rows_analyzed": count, "row_limit_reached": count == 50_000,
                "columns": aggregates, "samples": samples}
