import hashlib
import re
import sqlite3
from collections import defaultdict
from contextlib import asynccontextmanager, closing
from io import BytesIO

from docling.datamodel.base_models import ConversionStatus, InputFormat
from docling.datamodel.document import DocumentStream
from docling.datamodel.pipeline_options import NativePdfPipelineOptions
from docling.document_converter import DocumentConverter, NativePdfFormatOption
from fastapi import FastAPI, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

DB = "/data/index.sqlite"
MAX_BYTES = 20 * 1024 * 1024


@asynccontextmanager
async def lifespan(app):
    with closing(sqlite3.connect(DB)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, chunks INTEGER)")
        db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS evidence USING fts5(
            document_id UNINDEXED, page UNINDEXED, text, tokenize='unicode61'
        )""")
    yield


app = FastAPI(title="Docling Lite", lifespan=lifespan)


def index_pdf(data):
    doc_id = hashlib.sha256(data).hexdigest()
    with closing(sqlite3.connect(DB)) as db:
        existing = db.execute("SELECT chunks FROM documents WHERE id=?", (doc_id,)).fetchone()
    if existing:
        return {"id": doc_id, "chunks": existing[0]}

    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: NativePdfFormatOption(
            pipeline_options=NativePdfPipelineOptions(document_timeout=30),
        )},
    )
    try:
        result = converter.convert(
            DocumentStream(name="upload.pdf", stream=BytesIO(data)),
            max_num_pages=100, max_file_size=MAX_BYTES, raises_on_error=False,
        )
    except (RuntimeError, ValueError) as error:
        raise HTTPException(422, "PDF could not be parsed") from error
    if result.status != ConversionStatus.SUCCESS:
        raise HTTPException(422, "PDF conversion failed or exceeded processing limits")

    pages = defaultdict(list)
    for item in result.document.texts:
        if item.prov and item.text.strip():
            pages[item.prov[0].page_no].append(item.text.strip())
    chunks = []
    for page, lines in pages.items():
        words = " ".join(lines).split()
        chunks.extend((doc_id, page, " ".join(words[start:start + 150]))
                      for start in range(0, len(words), 150))
    if not chunks:
        raise HTTPException(422, "No embedded PDF text found")

    with closing(sqlite3.connect(DB)) as db, db:
        inserted = db.execute("INSERT OR IGNORE INTO documents VALUES (?, ?)", (doc_id, len(chunks)))
        if inserted.rowcount:
            db.executemany("INSERT INTO evidence VALUES (?, ?, ?)", chunks)
        else:
            chunks_count = db.execute("SELECT chunks FROM documents WHERE id=?", (doc_id,)).fetchone()[0]
            return {"id": doc_id, "chunks": chunks_count}
    return {"id": doc_id, "chunks": len(chunks)}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/documents")
async def upload(request: Request):
    if request.headers.get("content-type", "").split(";")[0].lower() != "application/pdf":
        raise HTTPException(415, "Send application/pdf as the request body")
    data = bytearray()
    async for block in request.stream():
        if len(data) + len(block) > MAX_BYTES:
            raise HTTPException(413, "PDF exceeds 20 MiB")
        data.extend(block)
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "Invalid PDF header")
    return await run_in_threadpool(index_pdf, bytes(data))


@app.get("/search")
def search(q: str = Query(min_length=1, max_length=300), limit: int = Query(5, ge=1, le=20)):
    terms = re.findall(r"[^\W_]+", q)
    if not terms:
        return {"hits": []}
    match = " OR ".join(f'"{term}"' for term in dict.fromkeys(terms))
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        hits = db.execute("""SELECT document_id, page, text FROM evidence
            WHERE evidence MATCH ? ORDER BY rank LIMIT ?""", (match, limit))
        return {"hits": [dict(row) for row in hits]}
