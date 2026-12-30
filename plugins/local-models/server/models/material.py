"""What a call sends besides its instruction: a short text, files and a git diff."""

import os
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import places
from .errors import ToolError
from .places import shown

MOST_FILES = 50
MOST_BYTES = 8 * 1024 * 1024  # of all files together, and of what git shows
MOST_UNTRACKED = 50  # names in the result
GIT_SECONDS = 60
# No external diff, textconv or file monitor of the repository starts here. A `clean` filter in the user's git
# configuration still runs, as in every diff of changed files. A submodule stays one line without its files.
DIFF = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--relative", "--no-color", "--submodule=short")


@dataclass(frozen=True)
class Material:
    """`text` goes to the model. `left_out` is for the result: each entry is a path and why its content did not go."""

    text: str
    left_out: tuple = ()


def collect(settings, files=None, text=None, diff=None):
    """The Material of one call. `files` are absolute paths, and `diff` is HEAD, a branch or a commit."""
    blocks = [text] if text else []
    blocks += _files(files or [], settings)
    left_out = ()
    if diff:
        block, left_out = _diff(diff, settings)
        blocks.append(block)
    return Material("\n\n".join(blocks), left_out)


def _files(paths, settings):
    if len(paths) > MOST_FILES:
        raise ToolError(f"More than {MOST_FILES} files in one call. Split the work.")
    blocks, left = [], MOST_BYTES
    for given in paths:
        path = places.source(given, settings)
        data = _content(path, left + 1)
        left -= len(data)
        if left < 0:
            raise ToolError("The files are larger than 8 MB together. Give fewer of them.")
        blocks.append(f"File: {_below(path, settings.project)}\n{_decoded(path, data)}")
    return blocks


def _content(path, most):
    try:
        # Reading a pipe would wait for someone to write into it
        if not stat.S_ISREG(os.stat(path).st_mode):
            raise ToolError(f"{shown(path)} is not a file, so it cannot be read.")
        with open(path, "rb") as file:
            return file.read(most)
    except FileNotFoundError:
        raise ToolError(f"There is no file {shown(path)}.") from None
    except OSError as error:
        raise ToolError(f"Cannot read the file {shown(path)[:200]}: {type(error).__name__}.") from None


def _decoded(path, data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = None
    if text is None or "\0" in text:
        raise ToolError(f"{shown(path)} is not UTF-8 text. Only text files can be sent.")
    return text


def _below(path, project):
    try:
        return shown(Path(os.path.relpath(path, project)).as_posix())
    except ValueError:  # another drive on Windows
        return shown(path)


def _diff(revision, settings):
    """Return the changes of the project since the merge base with this revision, and the names that are left out."""
    project, named = settings.project, shown(revision)[:80]
    if (_git(project, "rev-parse", "--is-inside-work-tree") or b"").strip() != b"true":
        raise ToolError("The project is not a git repository, so there is no diff.")
    commit = _git(project, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{revision}^{{commit}}")
    if not commit:
        raise ToolError(f"There is no commit {named!r} here. Give HEAD, a branch or a commit.")
    base = _git(project, "merge-base", commit.split()[-1].decode(), "HEAD")
    if not base:
        raise ToolError(f"{named} and HEAD have no common commit, so there is nothing to compare.")
    base = base.split()[0].decode()

    changed = _names(_shown_by_git(project, *DIFF, "--name-only", "-z", base, "--"))
    private = places.withheld(changed, settings)
    exclude = [f":(exclude,literal){name}" for name in private]
    changes = _shown_by_git(project, *DIFF, base, "--", ".", *exclude)
    untracked = _names(_shown_by_git(project, "ls-files", "--others", "--exclude-standard", "-z", "--"))

    left_out = [f"{shown(name)} (private)" for name in private]
    left_out += [f"{shown(name)} (untracked)" for name in untracked[:MOST_UNTRACKED]]
    if len(untracked) > MOST_UNTRACKED:
        left_out.append(f"{len(untracked) - MOST_UNTRACKED} more untracked files")
    if not changes:
        message = f"The diff against {named} is empty."
        if left_out:
            message += f" Left out: {', '.join(left_out)}."
        if untracked:
            message += " A diff shows no untracked file: pass it in `files`."
        raise ToolError(message)
    return f"git diff against {named}:\n{changes.decode('utf-8', 'replace')}", tuple(left_out)


def _names(output):
    return [os.fsdecode(name) for name in output.split(b"\0") if name]


def _shown_by_git(project, *arguments):
    output = _git(project, *arguments)
    if output is None:
        raise ToolError("git failed, so there is no diff.")
    return output


def _git(project, *arguments):
    """The output of git, or None when it failed. It starts without a shell, and no variable that steers git reaches it,
    because the settings of a project can set them."""
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith("GIT_")}
    command = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false", *arguments]
    try:
        # A file and not a pipe, so that a huge diff does not fill the memory
        with tempfile.TemporaryFile() as out:
            done = subprocess.run(
                command,
                cwd=project,
                env=env,
                stdin=subprocess.DEVNULL,  # the input of the server carries its messages
                stdout=out,
                stderr=subprocess.DEVNULL,
                timeout=GIT_SECONDS,
            )
            out.seek(0)
            output = out.read(MOST_BYTES + 1)
    except subprocess.TimeoutExpired:
        raise ToolError(f"git did not answer within {GIT_SECONDS} seconds.") from None
    except (OSError, ValueError) as error:
        raise ToolError(f"Cannot run git: {type(error).__name__}.") from None
    # A list of names that was cut would let a private file through
    if len(output) > MOST_BYTES:
        raise ToolError("git shows more than 8 MB here. Compare with a nearer commit, or pass single files in `files`.")
    return output if done.returncode == 0 else None
