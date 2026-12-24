"""Shared by the tests of the MCP servers."""

import json
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PLUGINS = Path(__file__).resolve().parent.parent / "plugins"


@contextmanager
def server_modules(plugin):
    """Import the modules of one server inside this block.

    Every server has its own `main` and `atlassian`. They are forgotten afterwards, so that the
    next test file imports those of its own plugin and not the ones that are loaded already.
    """
    root = PLUGINS / plugin / "server"
    names = {path.stem for path in root.iterdir()}

    def forget():
        for name in [name for name in sys.modules if name.split(".")[0] in names]:
            del sys.modules[name]

    forget()
    sys.path.insert(0, str(root))
    try:
        yield
    finally:
        sys.path.remove(str(root))
        forget()


class FakeServer:
    """Answers registered requests and records all of them. Anything else is a 404."""

    def __init__(self):
        self.routes, self.log = {}, []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def handle_any(self):
                url = urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body = json.loads(body) if body else None
                fake.log.append((self.command, url.path, parse_qs(url.query), body, dict(self.headers)))
                answer = fake.routes.get((self.command, url.path), (404, {"errorMessages": ["not registered"]}))
                if callable(answer):
                    answer = answer(parse_qs(url.query), body)
                status, content, *headers = answer if isinstance(answer, tuple) else (200, answer)
                data = content.encode() if isinstance(content, str) else json.dumps(content).encode()
                if status == 204:
                    data = b""
                self.send_response(status)
                for name, value in headers[0].items() if headers else ():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = handle_any

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def on(self, method, path, answer):
        self.routes[method, path] = answer

    def writes(self):
        return [(method, path, body) for method, path, _, body, _ in self.log if method != "GET"]
