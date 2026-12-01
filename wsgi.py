"""PEP-3333 WSGI entry point for Cloud Deployment (PythonAnywhere, Render, Railway, Gunicorn)."""

from __future__ import annotations

import io
from typing import Callable, Iterable

from app.db import init_db
from app.handlers import SuperstoreHandler

# Ensure SQLite schema + seed data are initialized once when worker starts
init_db()


def application(environ: dict, start_response: Callable) -> Iterable[bytes]:
    """Translate standard WSGI environ into SuperstoreHandler HTTP request/response."""
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/") or "/"
    qs = environ.get("QUERY_STRING", "")
    full_path = f"{path}?{qs}" if qs else path

    req_headers = []
    host = environ.get("HTTP_HOST") or environ.get("SERVER_NAME", "localhost")
    req_headers.append(f"Host: {host}")

    if environ.get("CONTENT_TYPE"):
        req_headers.append(f"Content-Type: {environ['CONTENT_TYPE']}")

    content_length = int(environ.get("CONTENT_LENGTH") or 0)
    body = b""
    if content_length > 0 and environ.get("wsgi.input"):
        body = environ["wsgi.input"].read(content_length)
        req_headers.append(f"Content-Length: {len(body)}")

    for k, v in environ.items():
        if k.startswith("HTTP_") and k not in ("HTTP_HOST", "HTTP_CONTENT_TYPE", "HTTP_CONTENT_LENGTH"):
            hdr_name = k[5:].replace("_", "-").title()
            req_headers.append(f"{hdr_name}: {v}")

    req_headers.append("Connection: close")
    raw_req = (f"{method} {full_path} HTTP/1.1\r\n" + "\r\n".join(req_headers) + "\r\n\r\n").encode("latin-1", errors="replace") + body

    rfile = io.BytesIO(raw_req)
    wfile = io.BytesIO()

    handler = SuperstoreHandler.__new__(SuperstoreHandler)
    handler.rfile = rfile
    handler.wfile = wfile
    handler.client_address = (environ.get("REMOTE_ADDR", "127.0.0.1"), 0)
    handler.server = None
    handler.close_connection = True
    handler.handle_one_request()

    raw_resp = wfile.getvalue()
    head_bytes, _, resp_body = raw_resp.partition(b"\r\n\r\n")
    head_lines = head_bytes.decode("latin-1").split("\r\n")
    parts = head_lines[0].split(" ", 2)
    status_str = f"{parts[1]} {parts[2] if len(parts) > 2 else 'OK'}" if len(parts) >= 2 else "200 OK"

    out_headers: list[tuple[str, str]] = []
    skip = {"server", "date", "connection", "transfer-encoding"}
    for line in head_lines[1:]:
        if ":" in line:
            hk, hv = line.split(":", 1)
            if hk.strip().lower() not in skip:
                out_headers.append((hk.strip(), hv.strip()))

    start_response(status_str, out_headers)
    return [resp_body]
