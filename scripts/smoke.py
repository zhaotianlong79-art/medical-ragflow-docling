#!/usr/bin/env python3
"""Exercise the local Docling and RAGFlow public endpoints with synthetic data."""
import base64
import json
import os
import time
from urllib.request import Request, urlopen
from uuid import uuid4

CLAUSE = "The report collection desk closes at 16:45 on Friday."
QUESTION = "When does the report collection desk close on Friday?"
RAGFLOW = "http://127.0.0.1:9380/api/v1"
DOCLING = "http://127.0.0.1:5001"


def sample_pdf():
    stream = f"BT /F1 14 Tf 50 720 Td ({CLAUSE}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    index = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{index}\n%%EOF\n".encode()
    )
    return bytes(pdf)


def request(url, method="GET", payload=None, headers=None, timeout=180):
    headers = dict(headers or {})
    if isinstance(payload, dict):
        payload = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    with urlopen(Request(url, data=payload, headers=headers, method=method), timeout=timeout) as response:
        return json.load(response)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_docling(pdf):
    result = request(DOCLING + "/v1/convert/source", "POST", {
        "sources": [{"kind": "file", "filename": "report-policy.pdf",
                     "base64_string": base64.b64encode(pdf).decode()}],
        "options": {"do_ocr": False, "to_formats": ["md", "json"]},
    }, timeout=300)
    document = result.get("document") or {}
    require(CLAUSE in document.get("md_content", ""), f"Docling did not return the sample clause: {result.get('status')}")
    require(any(item.get("prov") for item in document["json_content"]["texts"]), "Docling JSON has no source positions")
    print("PASS Docling conversion and source positions", flush=True)


def verify_ragflow(pdf, token):
    def api(method, path, payload=None, content_type=None):
        headers = {"Authorization": f"Bearer {token}"}
        if content_type:
            headers["Content-Type"] = content_type
        result = request(RAGFLOW + path, method, payload, headers)
        require(result.get("code") == 0, f"{method} {path}: {result.get('message')}")
        return result.get("data")

    name = "medical-ai-smoke-" + uuid4().hex[:8]
    dataset = api("POST", "/datasets", {
        "name": name, "parse_type": 1, "parser_id": "general",
        "parser_config": {"Parser:HipSignsRhyme": {"pdf": {
            "parse_method": "docling", "docling_do_ocr": False,
        }}},
    })
    path = f"/datasets/{dataset['id']}"
    config = api("GET", f"/datasets?id={dataset['id']}")[0]["parser_config"]
    require(config["Parser:HipSignsRhyme"]["pdf"]["parse_method"] == "docling", "RAGFlow did not persist Docling selection")

    boundary = uuid4().hex
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
        'filename="report-policy.pdf"\r\nContent-Type: application/pdf\r\n\r\n'
    ).encode() + pdf + f"\r\n--{boundary}--\r\n".encode()
    document_id = api("POST", path + "/documents", body, f"multipart/form-data; boundary={boundary}")[0]["id"]
    api("POST", path + "/chunks", {"document_ids": [document_id]})
    print(f"Queued {name} for Docling parsing", flush=True)
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        data = api("GET", path + f"/documents?id={document_id}")
        document = data["docs"][0] if isinstance(data, dict) else data[0]
        status = str(document.get("ingestion_status") or document.get("run", "")).upper()
        if status in {"FAIL", "FAILED", "4"} or (document.get("progress") or 0) < 0:
            raise RuntimeError(f"RAGFlow parsing failed: {document.get('progress_msg')}")
        if status in {"DONE", "3"} or document.get("progress") == 1:
            break
        time.sleep(3)
    else:
        raise TimeoutError("RAGFlow parsing did not finish in five minutes")

    query = {"question": QUESTION, "dataset_ids": [dataset["id"]], "similarity_threshold": 0}
    for _ in range(10):
        retrieved = api("POST", "/retrieval", query)
        if any(CLAUSE in chunk.get("content", "") for chunk in retrieved["chunks"]):
            break
        time.sleep(2)
    else:
        raise RuntimeError(f"Retrieval missed the sample clause: {retrieved['chunks']}")
    print(f"PASS RAGFlow parsing, indexing and retrieval ({name})", flush=True)

    chat = api("POST", "/chats", {"name": name, "dataset_ids": [dataset["id"]]})
    result = api("POST", "/chat/completions", {
        "chat_id": chat["id"], "question": QUESTION, "stream": False,
    })
    require("16:45" in result.get("answer", ""), f"Unexpected answer: {result.get('answer')}")
    reference = result.get("reference") or {}
    require(any(CLAUSE in chunk.get("content", "") for chunk in reference.get("chunks", [])),
            "Answer did not include a reference to the sample clause")
    print(f"PASS RAGFlow answer and citation: {result['answer']}", flush=True)


if __name__ == "__main__":
    pdf = sample_pdf()
    verify_docling(pdf)
    if os.environ.get("RAGFLOW_API_TOKEN"):
        verify_ragflow(pdf, os.environ["RAGFLOW_API_TOKEN"])
    else:
        print("RAGFlow checks skipped. Set RAGFLOW_API_TOKEN to run all checks.")
