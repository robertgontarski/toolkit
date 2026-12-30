"""Which files a call may read and write: those of the project and of the folders of the user, without the private ones
and without the configuration of this plugin.

Names are compared without the case of letters, because macOS and Windows open the same file for both spellings.
"""

import os
import re
import unicodedata
from pathlib import Path

from .config import within
from .errors import ToolError

# What the hook `edit` of toolkit refuses to change, and a little more. This plugin is installed alone and cannot import
# that code, so a test compares the two.
PRIVATE_FOLDERS = frozenset((".git", ".ssh", ".aws", ".gnupg", ".secrets", "secrets"))
ENV_TEMPLATES = (".example", ".sample", ".dist", ".template", ".tpl")
KEY_FILE = re.compile(r"id_(?:rsa|dsa|ecdsa|ed25519)|.*\.(?:key|pem|p12|pfx|jks|keystore|ppk)")
LOGIN_FILE = re.compile(
    r"\.?(?:credentials|secrets)(?:\.(?:json|ya?ml|xml|ini|env))?|client_secret.*\.json|service-account.*\.json"
    r"|\.(?:htpasswd|netrc|pgpass|git-credentials|npmrc|pypirc)"
)
# Claude Code would follow what a model wrote there
FOLLOWED = frozenset((".claude", "claude.md", "claude.local.md", "agents.md", ".mcp.json"))


def source(path, settings):
    """The real path of a file that may be read."""
    real, _, ways = _judged(path, settings, "read")
    if any(map(_private, ways)):
        raise ToolError(f"{shown(path)} is private: its name says that it holds keys or logins. It is not read.")
    return real


def output(path, settings):
    """The real path at which a new file may be written. Nothing is created."""
    real, root, ways = _judged(path, settings, "written")
    if any(map(_private, ways)):
        raise ToolError(f"{shown(path)} is private: its name says that it holds keys or logins. It is not written.")
    if any(FOLLOWED.intersection(map(_fold, way)) for way in ways) or _of_claude(real, root):
        raise ToolError(f"{shown(path)} is a place that Claude Code follows, so no model writes there.")
    if os.path.lexists(path) or os.path.lexists(real):
        raise ToolError(f"{shown(path)} exists already, and no file is overwritten. Give a new name.")
    if not real.parent.is_dir():
        raise ToolError(f"There is no folder {shown(real.parent)}. Give a path in a folder that exists.")
    return real


def withheld(names, settings):
    """Of these files of the project, each by its path below it with `/`, those that a diff leaves out."""
    own = _own(settings)
    return [
        name
        for name in names
        if _private(name.split("/")) or _inside(os.path.realpath(os.path.join(settings.project, name)), own)
    ]


def shown(text):
    """A path as part of one line: a line break in a file name would look like a line of the server."""
    return "".join(character if character.isprintable() else "?" for character in str(text))


def _judged(path, settings, verb):
    """Return the real path of what a call names, the project or folder of the user that holds it, and the two ways to
    it from there: as it was named, which can go through links, and as it really is."""
    if "\0" in path or not os.path.isabs(path):
        raise ToolError(f"A file is named by its absolute path, not {shown(path)[:200]!r}.")
    try:
        real = Path(os.path.realpath(path))
    except (OSError, ValueError) as error:
        raise ToolError(f"Cannot find the file {shown(path)[:200]}: {type(error).__name__}.") from None
    if _inside(real, _own(settings)):
        raise ToolError(
            f"{shown(path)} belongs to the configuration of local-models, which can hold keys. It is not {verb}."
        )
    roots = [root for root in (settings.project, *settings.folders) if within(real, root)]
    if not roots:
        raise ToolError(
            f"{shown(path)} lies outside the project and the folders of the user, so it is not {verb}. The user can "
            f"list its folder under `folders` in {settings.user_folder / 'config.json'}."
        )
    root = max(roots, key=lambda found: len(found.parts))
    return real, root, (_way(Path(path), root), real.relative_to(root).parts or (real.name,))


def _way(given, root):
    """The names of a path that count: the last one, and every folder that stands in the root or below it. What lies
    above says nothing, so a project in `.claude/worktrees` is an ordinary one."""
    folders = [
        name
        for number, name in enumerate(given.parts[1:-1], 1)
        if within(os.path.realpath(Path(*given.parts[:number])), root)
    ]
    return (*folders, given.name)


def _private(way):
    """Whether these names, the one of the file last, say that it holds keys or logins."""
    names = [_fold(name) for name in way]
    if PRIVATE_FOLDERS.intersection(names):
        return True
    name = names[-1]
    if name == ".env" or name.startswith(".env."):
        return not name.endswith(ENV_TEMPLATES)
    return bool(KEY_FILE.fullmatch(name) or LOGIN_FILE.fullmatch(name))


def _fold(name):
    # Windows drops dots and spaces at the end of a name
    return unicodedata.normalize("NFC", name).casefold().rstrip(". ")


def _folded(path):
    return Path(*map(_fold, Path(path).parts))


def _inside(path, folders):
    """Whether the path lies in one of these folders, which are folded already."""
    path = _folded(path)
    return any(within(path, folder) for folder in folders)


def _own(settings):
    """The folder of the user's configuration and what its links point to, because dotfiles are often kept that way."""
    places = [settings.user_folder]
    for folder, folders, files in os.walk(settings.user_folder):
        paths = (os.path.join(folder, name) for name in folders + files)
        places += [os.path.realpath(path) for path in paths if os.path.islink(path)]
    return [_folded(place) for place in places]


def _of_claude(real, root):
    """True in the configuration directory of Claude Code, when the root is that directory or holds it. A root below it,
    such as a worktree, is an ordinary folder."""
    claude = _folded(os.path.realpath(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"))
    return within(claude, _folded(root)) and within(_folded(real), claude)
