"""Shared by the tests of the MCP servers."""

import json
import os
import subprocess
import sys
import tempfile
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


def talk(plugin, *messages, options=None, env=None):
    """Start the server of a plugin the way Claude Code does, send the messages, and return its answers and the
    finished process.

    It gets an empty home directory and no setting of this machine, so it finds no address and no token. Its encoding is
    ASCII, unless the server itself chooses UTF-8. `options` are those of the plugin that the user filled in. Without
    one, an argument keeps its `${user_config.…}`.
    """
    manifest = json.loads((PLUGINS / plugin / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    (server,) = manifest["mcpServers"].values()
    filled = {f"${{user_config.{key}}}": value for key, value in (options or {}).items()}
    arguments = []
    for argument in server["args"]:
        argument = argument.replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGINS / plugin))
        for placeholder, value in filled.items():
            argument = argument.replace(placeholder, value)
        arguments.append(argument)
    # Of the variables of the manifest only those that hold a given option
    variables = {name: filled[value] for name, value in server.get("env", {}).items() if value in filled}
    with tempfile.TemporaryDirectory() as home:
        done = subprocess.run(
            [sys.executable, *arguments],
            input="".join(json.dumps(message, ensure_ascii=False) + "\n" for message in messages).encode(),
            capture_output=True,
            cwd=home,
            env={
                **{name: os.environ[name] for name in ("PATH", "SYSTEMROOT") if name in os.environ},
                "HOME": home,
                "USERPROFILE": home,
                "PYTHONIOENCODING": "ascii",
                **variables,
                **(env or {}),
            },
            timeout=30,
        )
    return [json.loads(line) for line in done.stdout.decode().splitlines()], done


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
