"""Person 3 — threaded HTTP dashboard.

Concurrency model, stated honestly: ``ThreadingHTTPServer`` gives each request
its own thread, and the standard library documents ``http.server`` as not for
production use. That is acceptable here because this serves a local index to
one person on their own machine. The web layer only ever reads, and the read
path (``ranking.search``) opens its own short-lived ``sqlite3`` connection per
call — so a connection is never shared across threads and no lock is needed.
"""

import http.server
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from . import api

#: Resolved from this file rather than the working directory, so ``serve``
#: works no matter where it is launched from.
STATIC_INDEX = Path(__file__).resolve().parent.parent / "static" / "index.html"


class SearchHandler(http.server.BaseHTTPRequestHandler):
    """Routes ``/`` and ``/api/search``; everything else is a 404."""

    def log_message(self, format: str, *args: object) -> None:
        """Silence the default logger; do_GET writes one line per request.

        Logging goes to stderr and never stdout, which belongs to the CLI's
        pipeable output.
        """

    def _respond(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        # The dashboard renders file paths and snippets; stop a browser
        # second-guessing the declared type of either response.
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        started = time.perf_counter()
        parsed = urlparse(self.path)
        status = 404

        try:
            if parsed.path == "/":
                body = STATIC_INDEX.read_bytes()
                status = 200
                self._respond(status, body, "text/html; charset=utf-8")
            elif parsed.path == "/api/search":
                status, body = api.handle_search(parsed.query)
                self._respond(status, body, "application/json; charset=utf-8")
            else:
                self.send_error(404, "Not Found")
        except Exception:
            # Report the cause to stderr — a bare 500 with the traceback
            # swallowed is what let a crash in the search path look like a
            # mystery for far too long.
            status = 500
            import traceback

            traceback.print_exc(file=sys.stderr)
            self.send_error(500, "Internal Server Error")

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        print(f"{self.command} {self.path} {status} {elapsed_ms}ms", file=sys.stderr)


def run_server(port: int) -> None:
    """Serve the dashboard on *port* until interrupted."""
    httpd = http.server.ThreadingHTTPServer(("", port), SearchHandler)
    print(f"Listening on http://127.0.0.1:{port}", file=sys.stderr)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...", file=sys.stderr)
    finally:
        httpd.server_close()
