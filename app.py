"""Entry point for Superstore Nhom 5 Web Application (Local & Cloud Container)."""

from http.server import ThreadingHTTPServer

from app.config import APP_VERSION, DB_BACKEND, HOST, PORT
from app.db import init_db
from app.handlers import SuperstoreHandler


def main() -> None:
    init_db()
    server = ThreadingHTTPServer((HOST, PORT), SuperstoreHandler)
    display_host = "127.0.0.1" if HOST == "0.0.0.0" else HOST
    print(f"Superstore Nhom 5 ({APP_VERSION}) running on http://{display_host}:{PORT} [bind={HOST}:{PORT}, backend={DB_BACKEND}]", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...", flush=True)
        server.server_close()


if __name__ == "__main__":
    main()
