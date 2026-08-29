"""Person 3 — threaded HTTP dashboard.

STUB: signature is frozen by the Section 1 contract sync.
"""


def run_server(port: int) -> None:
    """Serve the dashboard on *port* with a ``ThreadingHTTPServer``.

    Routes: ``GET /`` serves ``static/index.html``; ``GET /api/search?q=...``
    delegates to ``api``. Each request thread opens its own read-only SQLite
    connection.
    """
    raise NotImplementedError
