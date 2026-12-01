import base64
import binascii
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
from pydantic import BaseModel, ValidationError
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


def parse_pdf(data):
    if not data.startswith(b"%PDF-"):
        raise HTTPException(422, "Invalid PDF header")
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

    if not any(item.prov and item.text.strip() for item in result.document.texts):
        raise HTTPException(422, "No embedded PDF text found")
    return result.document


def index_pdf(data):
    doc_id = hashlib.sha256(data).hexdigest()
    with closing(sqlite3.connect(DB)) as db:
        existing = db.execute("SELECT chunks FROM documents WHERE id=?", (doc_id,)).fetchone()
    if existing:
        return {"id": doc_id, "chunks": existing[0]}

    document = parse_pdf(data)
    pages = defaultdict(list)
    for item in document.texts:
        if item.prov and item.text.strip():
            pages[item.prov[0].page_no].append(item.text.strip())
    chunks = []
    for page, lines in pages.items():
        words = " ".join(lines).split()
        chunks.extend((doc_id, page, " ".join(words[start:start + 150]))
                      for start in range(0, len(words), 150))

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
    return await run_in_threadpool(index_pdf, await read_body(request, MAX_BYTES))


async def read_body(request, limit):
    data = bytearray()
    async for block in request.stream():
        if len(data) + len(block) > limit:
            raise HTTPException(413, "Request exceeds upload limit")
        data.extend(block)
    return bytes(data)


class FileSource(BaseModel):
    kind: str = "file"
    filename: str
    base64_string: str


class ConvertOptions(BaseModel):
    do_ocr: bool = False
    to_formats: list[str] = ["md", "json"]


class ConvertRequest(BaseModel):
    sources: list[FileSource]
    options: ConvertOptions = ConvertOptions()


def export_document(data, filename, formats):
    doc = parse_pdf(data)
    output = {"filename": filename}
    if "md" in formats:
        output["md_content"] = doc.export_to_markdown()
    if "json" in formats:
        output["json_content"] = doc.export_to_dict()
    if "text" in formats:
        output["text_content"] = doc.export_to_text()
    return {"status": "success", "document": output}


@app.get("/ready")
def ready():
    return health()


@app.post("/v1/convert/source")
async def convert(request: Request):
    body = await read_body(request, ((MAX_BYTES + 2) // 3) * 4 + 8192)
    try:
        conversion = ConvertRequest.model_validate_json(body)
    except ValidationError as error:
        raise HTTPException(422, "Invalid Docling conversion request") from error
    if len(conversion.sources) != 1 or conversion.sources[0].kind != "file":
        raise HTTPException(422, "Provide one base64-encoded PDF file")
    if conversion.options.do_ocr:
        raise HTTPException(422, "OCR requires the full Docling Serve deployment")
    source = conversion.sources[0]
    try:
        data = base64.b64decode(source.base64_string, validate=True)
    except (ValueError, binascii.Error) as error:
        raise HTTPException(422, "Invalid PDF encoding") from error
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "PDF exceeds 20 MiB")
    return await run_in_threadpool(export_document, data, source.filename, conversion.options.to_formats)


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
