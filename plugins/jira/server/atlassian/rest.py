"""A small JSON client for the REST API of a Server / Data Center product.

TLS is always verified, redirects are never followed (urllib would send the Authorization header
to the new host), and only reads are repeated after a temporary failure.
"""

import base64
import json
import socket
import ssl
import time
import urllib.error
import urllib.request
from urllib.parse import quote, urlencode, urljoin, urlsplit

from .errors import ToolError

TIMEOUT = 30  # seconds without an answer
MAX_BYTES = 20 * 1024 * 1024
RETRIES = 2
RETRY_STATUS = (429, 502, 503, 504)
MAX_WAIT = 10  # seconds between two attempts
HINTS = {
    400: "the request was rejected",
    401: "the token or password is missing, wrong or expired",
    403: "the account has no permission for this",
    404: "it does not exist, or the account cannot see it",
    409: "it changed in the meantime; read it again",
    429: "too many requests; wait a moment",
}
UNKNOWN_OUTCOME = (
    " The change may have been saved. Do not repeat it before checking the current state."
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def path_of(*segments):
    """Join URL path segments. Each stays one segment, so a value cannot reach another endpoint."""
    parts = [str(segment) for segment in segments]
    if any(part in ("", ".", "..") for part in parts):
        raise ToolError("Refused to build a request path from an empty or relative part.")
    return "/".join(quote(part, safe="") for part in parts)


def _ssl_context(bundle):
    context = ssl.create_default_context()
    if bundle:
        try:
            context.load_verify_locations(bundle)
        except (OSError, ssl.SSLError) as error:
            raise ToolError(f"Cannot load the CA bundle {bundle}: {type(error).__name__}.") from error
    return context


def _api_message(text):
    """The message in a JSON error body, on one line. HTML is never repeated."""
    try:
        body = json.loads(text)
    except ValueError:
        return ""
    if not isinstance(body, dict):
        return ""
    found = [str(message) for message in body.get("errorMessages") or []]
    if isinstance(body.get("errors"), dict):
        found += [f"{name}: {message}" for name, message in body["errors"].items()]
    if body.get("message"):
        found.append(str(body["message"]))
    # Confluence explains a refused page here.
    data = body.get("data")
    for error in (data.get("errors") if isinstance(data, dict) else None) or []:
        message = error.get("message") if isinstance(error, dict) else None
        if isinstance(message, dict) and (message.get("translation") or message.get("key")):
            found.append(str(message.get("translation") or message["key"]))
    return " ".join(" ".join(found).split())[:500]


class Client:
    def __init__(self, connection, sleep=time.sleep):
        self.base_url = connection.base_url
        self.source = connection.source
        self._sleep = sleep
        if connection.token:
            self._authorization = f"Bearer {connection.token}"
        else:
            pair = f"{connection.user}:{connection.password}".encode()
            self._authorization = f"Basic {base64.b64encode(pair).decode('ascii')}"
        self._opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=_ssl_context(connection.ca_bundle)), _NoRedirect
        )

    def get(self, *segments, query=None):
        for attempt in range(RETRIES + 1):
            status, headers, text = self._send("GET", segments, query=query)
            if status not in RETRY_STATUS or attempt == RETRIES:
                return self._parse(status, headers, text)
            wait = headers.get("Retry-After", "")
            self._sleep(min(int(wait) if wait.isdigit() else 2**attempt, MAX_WAIT))

    def post(self, *segments, body):
        return self._write("POST", segments, body)

    def put(self, *segments, body):
        return self._write("PUT", segments, body)

    def _write(self, method, segments, body):
        status, headers, text = self._send(method, segments, body=body)
        try:
            return self._parse(status, headers, text)
        except ToolError as error:
            if status >= 500 or 200 <= status < 300:
                raise ToolError(f"{error}{UNKNOWN_OUTCOME}", status) from error
            raise

    def _send(self, method, segments, query=None, body=None):
        url = f"{self.base_url}/{path_of(*segments)}"
        if query:
            url += "?" + urlencode(query)
        headers = {"Accept": "application/json", "Authorization": self._authorization}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        maybe_saved = "" if method == "GET" else UNKNOWN_OUTCOME
        try:
            try:
                response = self._opener.open(request, timeout=TIMEOUT)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                raw = response.read(MAX_BYTES + 1)
                status, answer_headers = response.status, response.headers
        except (OSError, urllib.error.URLError) as error:
            reason = getattr(error, "reason", error)
            if isinstance(reason, ssl.SSLCertVerificationError):
                raise ToolError(
                    f"The certificate of the server is not trusted ({reason.verify_message}). For an "
                    "internal certificate authority, set the CA bundle. Verification is never turned off."
                ) from error
            if isinstance(reason, (ConnectionRefusedError, socket.gaierror)):
                maybe_saved = ""  # the request never left
            raise ToolError(
                f"No answer from the server ({type(reason).__name__}). Check the VPN and the "
                f"configured address.{maybe_saved}"
            ) from error
        if len(raw) > MAX_BYTES:
            raise ToolError(f"The answer is larger than {MAX_BYTES // 1024 // 1024} MB.{maybe_saved}", status)
        if 300 <= status < 400:
            raise ToolError(self._redirect_message(status, url, answer_headers.get("Location")), status)
        return status, answer_headers, raw.decode("utf-8", "replace")

    @staticmethod
    def _redirect_message(status, url, location):
        try:
            target = urlsplit(urljoin(url, location or ""))
            port = f":{target.port}" if target.port else ""
            place = f"{target.scheme}://{target.hostname}{port}" if location else "an unknown address"
        except ValueError:
            place = "an unknown address"
        return (
            f"The server redirected (HTTP {status}) to {place}. Redirects are not followed, because that "
            "would send the token there. If it is the right server, correct the configured address."
        )

    @staticmethod
    def _parse(status, headers, text):
        if not 200 <= status < 300:
            message = f"HTTP {status}: {HINTS.get(status, 'the server reported an error')}."
            detail = _api_message(text)
            if "CAPTCHA" in headers.get("X-Authentication-Denied-Reason", ""):
                detail = "The account is locked by a CAPTCHA after failed logins. Log in once in the browser."
            raise ToolError(f"{message} {detail}".rstrip(), status)
        if not text.strip():
            return {}
        try:
            return json.loads(text)
        except ValueError as error:
            raise ToolError(
                "The server did not answer with JSON. The address may be wrong, or it shows a login page.",
                status,
            ) from error
