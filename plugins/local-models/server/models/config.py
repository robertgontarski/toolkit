"""The models and settings of the user.

They come from the folder `local-models` in the configuration directory of Claude Code and from the options of the
plugin. A project cannot write there. An address is never read from the environment, which the settings of a project
can change, and a file of `--config` outside that folder cannot add one.
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from .errors import ToolError

LOOPBACK = ("localhost", "127.0.0.1", "::1")
USER_KEYS = ("default", "rules", "folders", "models")
FILE_KEYS = ("default", "rules", "tasks", "folders", "models")
OWN_ONLY = ("folders", "models")
MODEL_KEYS = (
    "base_url",
    "model",
    "api_key",
    "description",
    "context",
    "max_tokens",
    "timeout",
    "allow_http",
    "ca_bundle",
    "params",
)
# What the server sends itself, and what would make a model do more than answer
RESERVED = ("model", "messages", "stream", "stream_options", "tools", "tool_choice", "n")


@dataclass(frozen=True)
class Model:
    """A model that was checked: its address may be used. `context` and `max_tokens` are None when not set."""

    name: str
    base_url: str
    model: str
    api_key: str = field(default="", repr=False)
    description: str = ""
    context: Optional[int] = None
    max_tokens: Optional[int] = None
    timeout: float = 600
    allow_http: bool = False
    ca_bundle: str = ""
    params: dict = field(default_factory=dict)

    @property
    def machine(self):
        return urlsplit(self.base_url).hostname

    @property
    def unencrypted(self):
        """True when what is sent can be read on the way to another machine."""
        return urlsplit(self.base_url).scheme == "http" and self.machine not in LOOPBACK


@dataclass(frozen=True)
class Settings:
    """What one call works with. All paths are real paths, without links and `..`."""

    project: Path
    user_folder: Path
    models: dict
    default: str = ""
    rules: str = ""
    folders: tuple = ()
    task_folder: Optional[Path] = None  # the one that a file of --config names
    half_options: str = ""  # what keeps the options of the plugin from making a model

    def model(self, name=None):
        """The model of this name, or without a name the one to use. A ToolError says what there is."""
        if not self.models:
            raise ToolError(_setup_hint(self.user_folder / "config.json", self.half_options))
        known = f"Models: {', '.join(sorted(self.models))}."
        if name:
            if name not in self.models:
                raise ToolError(f"There is no model named {name[:80]!r}. {known}")
            return self.models[name]
        if self.default:
            if self.default not in self.models:
                raise ToolError(
                    f"The settings name {self.default[:80]!r} as `default`, but there is no such model. {known}"
                )
            return self.models[self.default]
        if "default" in self.models:
            return self.models["default"]
        if len(self.models) == 1:
            return next(iter(self.models.values()))
        raise ToolError(f"Which model? Name one, or set `default` in config.json. {known}")


def user_folder():
    claude = os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"
    return Path(os.path.realpath(os.path.join(claude, "local-models")))


def within(path, folder):
    """Whether this path is the folder or lies in it. Both have to be real paths, without links and `..`."""
    return Path(folder) == Path(path) or Path(folder) in Path(path).parents


def load(options, project, config_file=None):
    """Return the Settings. `options` are those of the plugin as they arrived: base_url, model, context, allow_http and
    api_key. `config_file` is the file of --config, and a relative path counts from the project."""
    project = Path(os.path.realpath(project))
    folder = user_folder()
    path = folder / "config.json"
    chosen = _read(path, optional=True)
    _known(chosen, USER_KEYS, path)
    models = _models(chosen, path)
    folders = _folders(chosen, path)
    task_folder = None
    if config_file:
        # realpath follows a link before the `..` behind it, as opening the file would
        path = Path(os.path.realpath(os.path.join(project, os.path.expanduser(config_file))))
        chosen = _read(path)
        _known(chosen, FILE_KEYS, path)
        extra = [key for key in OWN_ONLY if key in chosen]
        if extra and not within(path, folder):
            raise ToolError(
                f"{path} holds {' and '.join(extra)}, which only a file in the user's own folder {folder} may hold. "
                "Nothing was sent. The user decides whether these lines belong in their config.json."
            )
        models.update(_models(chosen, path))
        folders += _folders(chosen, path)
        task_folder = _task_folder(chosen, path)
    from_options, half_options = _from_options(options)
    if from_options:
        models.setdefault("default", from_options)  # an entry of the file wins as a whole, never field by field
    return Settings(
        project=project,
        user_folder=folder,
        models=models,
        default=_text(chosen, "default", path),
        rules=_text(chosen, "rules", path),
        folders=folders,
        task_folder=task_folder,
        half_options=half_options,
    )


def _read(path, optional=False):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        if optional:
            return {}
        raise ToolError(f"There is no file {path}.") from None
    except (OSError, UnicodeDecodeError) as error:
        raise ToolError(f"Cannot read {path}: {type(error).__name__}.") from None
    except ValueError as error:
        raise ToolError(f"{path} is not valid JSON ({error}).") from None
    if not isinstance(data, dict):
        raise ToolError(f"{path} must hold a JSON object.")
    return data


def _known(data, known, where):
    unknown = [key for key in data if key not in known]
    if unknown:
        raise ToolError(f"{where}: unknown {', '.join(unknown)}. Known: {', '.join(known)}.")


def _text(data, key, where):
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ToolError(f"{where}: {key} must be text.")
    return value.strip()


def _folders(data, where):
    value = data.get("folders", [])
    if not isinstance(value, list) or not all(isinstance(item, str) and os.path.isabs(item) for item in value):
        raise ToolError(f"{where}: folders must be a list of absolute paths.")
    return tuple(Path(os.path.realpath(item)) for item in value)


def _task_folder(data, path):
    value = _text(data, "tasks", path)
    if not value:
        return None
    folder = Path(os.path.realpath(path.parent / value))
    if not within(folder, path.parent):
        raise ToolError(f"{path}: tasks must name a folder below the folder of this file.")
    if not folder.is_dir():
        raise ToolError(f"{path}: tasks names {value!r}, and there is no such folder.")
    return folder


def _models(data, path):
    entries = data.get("models", {})
    if not isinstance(entries, dict) or not all(isinstance(entry, dict) for entry in entries.values()):
        raise ToolError(f"{path}: models must be an object that holds one object for each name.")
    return {name: _model(name, entry, f"{path}: model {name!r}") for name, entry in entries.items()}


def _model(name, entry, where):
    """A checked Model. No message quotes a value, because it could be a key."""
    _known(entry, MODEL_KEYS, where)
    values = {key: _text(entry, key, where) for key in ("base_url", "model", "api_key", "description", "ca_bundle")}
    for key in ("base_url", "model"):
        if not values[key]:
            raise ToolError(f"{where}: {key} is missing.")
    for key in ("context", "max_tokens"):
        if key in entry:
            values[key] = entry[key]
            if type(values[key]) is not int or values[key] < 1:
                raise ToolError(f"{where}: {key} must be a whole number above 0.")
    if "timeout" in entry:
        values["timeout"] = entry["timeout"]
        if type(values["timeout"]) not in (int, float) or not values["timeout"] > 0:
            raise ToolError(f"{where}: timeout must be a number of seconds above 0.")
    values["allow_http"] = entry.get("allow_http", False)
    if not isinstance(values["allow_http"], bool):
        raise ToolError(f"{where}: allow_http must be true or false.")
    values["params"] = entry.get("params", {})
    if not isinstance(values["params"], dict):
        raise ToolError(f"{where}: params must be an object.")
    reserved = [key for key in values["params"] if key in RESERVED]
    if reserved:
        raise ToolError(f"{where}: params cannot hold {', '.join(reserved)}.")
    _check_key(values["api_key"], f"{where}: api_key")
    values["base_url"] = _address(values["base_url"], values["allow_http"], f"{where}: base_url", "allow_http")
    return Model(name=name, **values)


def _from_options(options):
    """Return (the model that the options of the plugin make, or None, and why half-filled ones make none)."""
    values = {}
    for name, value in options.items():
        value = "" if value is None else str(value).strip()
        # An option that was left empty can arrive as its own placeholder
        values[name] = "" if "${user_config." in value else value
    url, model, key, context = (values.get(name, "") for name in ("base_url", "model", "api_key", "context"))
    if not url or not model:
        missing = "model_url" if not url else "model_name"
        return None, f"the options of the plugin lack {missing}" if url or model or key else ""
    if context and not (context.isascii() and context.isdigit() and int(context)):
        raise ToolError("The plugin option model_context must be a whole number above 0.")
    allow_http = values.get("allow_http", "").lower() in ("1", "true", "yes")
    _check_key(key, "The plugin option model_key")
    url = _address(url, allow_http, "The plugin option model_url", "the plugin option model_http")
    context = int(context) if context else None
    return Model("default", url, model, api_key=key, context=context, allow_http=allow_http), ""


def _check_key(key, where):
    # Anything else makes the HTTP library fail with an error that quotes the header
    if not (key.isascii() and key.isprintable()):
        raise ToolError(f"{where} must be one line of printable ASCII characters.")


def _address(url, allow_http, where, switch):
    """Return the address without a slash at the end, or refuse one that would leak what is sent."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port  # raises ValueError when it is not a number
    except ValueError:
        parts, host = None, None
    if not host or parts.scheme not in ("http", "https") or not url.isprintable() or " " in url:
        raise ToolError(f"{where} must look like http://localhost:11434/v1 or https://<host>/v1.")
    if "@" in parts.netloc or "?" in url or "#" in url:
        raise ToolError(f"{where} must not hold a user, a password, a query or a fragment.")
    if parts.scheme == "http" and host not in LOOPBACK and not allow_http:
        raise ToolError(
            f"{where} uses http:// to another machine, which sends everything unencrypted. Use https://, or let the "
            f"user accept that with {switch}."
        )
    return url.rstrip("/")


def _setup_hint(path, half_options):
    lines = ["No model is configured."]
    if half_options:
        lines.append(f"Found, but not usable: {half_options}.")
    lines += [
        "",
        "Ask the user to do one of these. A key must not be typed into the conversation:",
        "- fill in the options with /plugin configure toolkit-local-models@robertgontarski, or",
        f"- create {path}, readable only by them (chmod 600), with the address and the name of a model:",
        "",
        "{",
        '  "models": {',
        '    "local": {"base_url": "http://localhost:11434/v1", "model": "<name of the model>"}',
        "  }",
        "}",
    ]
    return "\n".join(lines)
