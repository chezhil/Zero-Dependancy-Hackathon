import http.server
import json
import sqlite3
import sys
import time
from urllib.parse import urlparse

from . import api
from . import db

class SearchHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Disable default logging to stdout/stderr so we can do it our own way
        pass

    def do_GET(self):
        start_time = time.perf_counter()
        parsed = urlparse(self.path)
        status = 404
        
        try:
            if parsed.path == "/":
                with open("static/index.html", "rb") as f:
                    body = f.read()
                status = 200
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif parsed.path == "/api/search":
                # Thread safety: this layer only ever reads, so open a FRESH 
                # sqlite3 connection per request thread via db.connect() — simplest and safe.
                # We open it here so the request context has a db connection if needed.
                try:
                    conn = db.connect("index.db")
                except NotImplementedError:
                    conn = None  # DB stub
                
                try:
                    status, body = api.handle_search(parsed.query)
                finally:
                    if conn:
                        conn.close()

                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404, "Not Found")
                status = 404
        except Exception as e:
            status = 500
            self.send_error(500, "Internal Server Error")
        
        ms = int((time.perf_counter() - start_time) * 1000)
        sys.stderr.write(f"{self.command} {self.path} {status} {ms}ms\n")


def run_server(port: int) -> None:
    server_address = ('', port)
    httpd = http.server.ThreadingHTTPServer(server_address, SearchHandler)
    sys.stderr.write(f"Listening on port {port}\n")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        sys.stderr.write("\nShutting down server...\n")
        httpd.server_close()
