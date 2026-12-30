"""Find the address and the credentials of a service.

There are three sources, here for the service "jira": the session environment (JIRA_BASE_URL,
JIRA_PAT, ...), the plugin options (passed by Claude Code as JIRA_OPTION_BASE_URL, ...) and
~/.claude/jira.env. The first complete one wins. Sources are never mixed: an address from one and a token from another would
send the token to a host it does not belong to.
"""

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .errors import ToolError

NAMES = ("BASE_URL", "PAT", "USER", "PASS", "CA_BUNDLE", "ALLOW_HTTP")
SECRETS = ("BASE_URL", "PAT", "USER", "PASS")
LOOPBACK = ("localhost", "127.0.0.1", "::1")
ENV_LINE = re.compile(
    r"""\s*(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(?:"([^"]*)"|'([^']*)'|(.*?))\s*(?:\s\#.*)?"""
)


@dataclass(frozen=True)
class Connection:
    base_url: str
    source: str
    token: str = field(default="", repr=False)
    user: str = ""
    password: str = field(default="", repr=False)
    ca_bundle: str = ""


def config_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def read_env_file(path):
    """Parse KEY=value lines. The file is never executed. A missing file is empty."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as error:
        raise ToolError(f"Cannot read {path}: {type(error).__name__}.") from error
    values = {}
    for line in text.splitlines():
        found = None if line.lstrip().startswith("#") else ENV_LINE.fullmatch(line)
        if found:
            values[found[1]] = next((v for v in found.groups()[1:] if v is not None), "")
    return values


def read_json_file(path):
    """The object in an optional JSON file, or {} without one. A broken file is an error."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except OSError as error:
        raise ToolError(f"Cannot read {path}: {type(error).__name__}.") from error
    except ValueError as error:
        raise ToolError(f"{path} is not valid JSON ({error}). Fix it or remove it.") from error
    if not isinstance(data, dict):
        raise ToolError(f"{path} must hold a JSON object.")
    return data


def _missing(values):
    if not values["BASE_URL"]:
        return "no address"
    if not values["PAT"] and not (values["USER"] and values["PASS"]):
        return "no token, and no user with a password"
    return None


def _check_address(service, url, allow_http):
    """Refuse an address that would leak the token or that is not a Server / Data Center one."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        parts.port  # raises ValueError when it is not a number
    except ValueError:
        parts, host = None, ""
    if not host or parts.scheme not in ("http", "https"):
        raise ToolError(f"The configured address must look like https://{service}.example.com.")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ToolError("The configured address must not contain a user, a password or a query.")
    if host == "atlassian.net" or host.endswith(".atlassian.net"):
        raise ToolError(
            "The configured address is Atlassian Cloud. This plugin supports only Server and Data Center."
        )
    if parts.scheme == "http" and host not in LOOPBACK and not allow_http:
        raise ToolError(
            "The configured address uses http://, which sends the token unencrypted. Use https://, "
            f"or set {service.upper()}_ALLOW_HTTP=1 to accept that."
        )


def load(service):
    """The Connection of `service`, such as "jira", or a ToolError that says how to configure it."""
    prefix = service.upper()
    path = config_dir() / f"{service}.env"
    in_file = read_env_file(path)
    sources = [
        ("the session environment", {n: os.environ.get(f"{prefix}_{n}", "") for n in NAMES}),
        ("the plugin options", {n: os.environ.get(f"{prefix}_OPTION_{n}", "") for n in NAMES}),
        (str(path), {n: in_file.get(f"{prefix}_{n}", "") for n in NAMES}),
    ]
    incomplete = []
    for source, raw in sources:
        values = {name: value.strip() for name, value in raw.items()}
        problem = _missing(values)
        if problem:
            if any(values[name] for name in SECRETS):
                incomplete.append(f"{source} has {problem}")
            continue
        url = values["BASE_URL"].rstrip("/")
        _check_address(service, url, values["ALLOW_HTTP"].lower() in ("1", "true", "yes"))
        bundle = values["CA_BUNDLE"] or os.environ.get("CURL_CA_BUNDLE", "")
        # One way to sign in is used: the token when there is one.
        basic = {} if values["PAT"] else {"user": values["USER"], "password": values["PASS"]}
        return Connection(url, source, token=values["PAT"], ca_bundle=bundle, **basic)
    raise ToolError(_setup_hint(service, prefix, path, incomplete))


def _setup_hint(service, prefix, path, incomplete):
    lines = [f"{service.capitalize()} is not configured."]
    if incomplete:
        lines.append(f"Found, but not usable: {'; '.join(incomplete)}.")
    lines += [
        "",
        "Ask the user to do one of these. The token must not be typed into the conversation:",
        f"- fill in the options with /plugin configure toolkit-{service}@robertgontarski, or",
        f"- create {path}, readable only by them (chmod 600), with:",
        "",
        f'    {prefix}_BASE_URL="https://{service}.example.com"',
        f'    {prefix}_PAT="<personal access token>"',
        "",
        f"Without personal access tokens, use {prefix}_USER and {prefix}_PASS instead of {prefix}_PAT.",
    ]
    return "\n".join(lines)
