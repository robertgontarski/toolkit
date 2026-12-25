"""Format check: after an edit it runs the formatter of the project on that one file and tells Claude what is off.

It only checks: the file stays as it is, nothing is downloaded, and only a formatter that the project itself uses is
run. It is silent when the formatter fails, takes too long or cannot read the file.

Needs Python 3.9 and only the standard library.
"""

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
from typing import Callable, NamedTuple

import common
import edit_guard

LIMIT = 7  # seconds for the formatter

BIOME = {"js", "jsx", "mjs", "cjs", "ts", "tsx", "mts", "cts", "json", "jsonc", "css", "graphql"}
PRETTIER = BIOME | {"vue", "svelte", "astro", "scss", "less", "html", "md", "mdx", "yaml", "yml", "json5"}
PYTHON = {"py", "pyi"}
KNOWN = PRETTIER | PYTHON | {"php", "go"}

# Dialects of JSON that allow comments and a comma at the end
DIALECT = re.compile(r"(?:^|/)(?:\.vscode/[^/]+|(?:tsconfig|jsconfig)[^/]*|\.?devcontainer)\.json$")
STRING = re.compile(r'"(?:\\.|[^"\\\n])*"')
# A comment, or a template that becomes JSON later. An address without quotes and a doubled brace are mistakes.
NOT_JSON = re.compile(r"(?<!:)//|/\*|\{\{[\w\s.$-]|\{%|<%")


class Formatter(NamedTuple):
    name: str
    folder: str  # where its settings are and where it runs
    program: str
    check: tuple
    repair: tuple
    differs: Callable  # tells from the exit code and the output that the file is not formatted


def react(event):
    given = event.get("tool_input") or {}
    path = given.get("file_path") or given.get("notebook_path")
    if common.is_off("format") or not path:
        return None
    ending = os.path.splitext(path)[1][1:].lower()
    if ending not in KNOWN:
        return None
    file = edit_guard.File(path, event.get("cwd") or os.getcwd())
    project = os.path.realpath(common.project(event))
    if not common.within(file.path, file.root or project) or not os.path.isfile(file.path):
        return None
    if file.name.lower() in edit_guard.LOCK_FILES or edit_guard.made(file):
        return None
    if ending == "go" and file.lies_in({"testdata"}):  # Go itself leaves these out
        return None
    problem = broken_json(file) if ending == "json" else ""
    if not problem:
        problem = unformatted(file, ending, os.path.realpath(event.get("cwd") or project))
    return {"context": problem} if problem and not file.ignored else None


def broken_json(file):
    # Among the tests a file can be broken so that a test can see what happens then.
    if DIALECT.search(file.below.lower()) or file.lies_among(edit_guard.SAMPLE_FOLDERS):
        return ""
    text = common.read(file.path).lstrip("\ufeff")
    problem = json_problem(text)
    lines = [line for line in text.splitlines() if line.strip()]
    if not problem or NOT_JSON.search(STRING.sub("", text)) or len(lines) > 1 and not any(map(json_problem, lines)):
        return ""  # the last one is a file with one object per line
    return f"`{file.below}` is not valid JSON: {problem}. Repair it, unless it is meant to be broken."


def json_problem(text):
    try:
        json.loads(text)
    except ValueError as error:
        return str(error)
    return ""


def unformatted(file, ending, cwd):
    """Return what to tell Claude when the formatter would change this file, or an empty string."""
    formatter = find_formatter(list(above(file)), ending)
    if not formatter:
        return ""
    folder, program = formatter.folder, formatter.program
    path = os.path.relpath(file.path, folder)
    path = f".{os.sep}{path}" if path.startswith("-") else path  # or else it is taken for an option
    code, output = run([program, *formatter.check, path], folder)
    if code is None or not formatter.differs(code, output):
        return ""
    shown = os.path.relpath(program, folder) if common.within(program, folder) else formatter.name
    command = " ".join(map(shlex.quote, (shown, *formatter.repair, path)))
    if cwd != folder:
        command = f"cd {shlex.quote(folder)} && {command}"
    return (
        f"{formatter.name}, the formatter of this project, would change `{file.below}`. When you are done with this"
        f" file, run `{command}`. If most of the difference was there before your edit, leave it and say so."
    )


# --- Which formatter the project uses ---


def find_formatter(folders, ending):
    """Return the formatter for files with this ending, or None. `folders` go from the file up to the repository."""
    if ending == "php":
        return php(folders)
    if ending == "go":
        program = shutil.which("gofmt")
        folder = next((folder for folder in folders if has(folder, "go.mod")), folders[0])
        listed = ("gofmt", folder, program, ("-l",), ("-w",), lambda code, output: code == 0 and bool(output.strip()))
        return Formatter(*listed) if program else None
    return python(folders) if ending in PYTHON else web(folders, ending)


def php(folders):
    fixer, folder = installed(folders, "vendor", "bin", "php-cs-fixer")
    if fixer and has(folder, ".php-cs-fixer.php", ".php-cs-fixer.dist.php"):
        # `intersection` respects the files that the settings leave out
        check = ("fix", "--dry-run", "--no-interaction", "--using-cache=no", "--path-mode=intersection")
        return Formatter("php-cs-fixer", folder, fixer, check, ("fix",), lambda code, output: code == 8)
    pint, folder = installed(folders, "vendor", "bin", "pint")
    check = ("--test", "--format=json")
    return Formatter("pint", folder, pint, check, (), lambda code, output: '"files":[{' in output) if pint else None


def web(folders, ending):
    # A program in node_modules can also be there because another package needs it, so the project has to name it.
    packages = "".join(common.read(folder, "package.json") for folder in folders)
    names = " ".join(name for folder in folders for name in os.listdir(folder))
    biome, folder = installed(folders, "node_modules", ".bin", "biome")
    if biome and ending in BIOME and ("@biomejs/biome" in packages or has(folder, "biome.json", "biome.jsonc")):
        check = ("format", "--no-errors-on-unmatched")
        return Formatter(
            "biome", folder, biome, check, ("format", "--write"), lambda code, output: "would have printed" in output
        )
    prettier, folder = installed(folders, "node_modules", ".bin", "prettier")
    if prettier and ('"prettier"' in packages or ".prettierrc" in names or "prettier.config." in names):
        return Formatter("prettier", folder, prettier, ("--check",), ("--write",), lambda code, output: code == 1)
    return None


def python(folders):
    for folder in folders:
        settings = common.read(folder, "pyproject.toml")
        hooks = common.read(folder, ".pre-commit-config.yaml")
        # A project with both formats with black and only checks with ruff.
        if "[tool.black" in settings or re.search(r"\bid:\s*black\b", hooks):
            name, check, repair = "black", ("--check", "--quiet"), ()
        elif "[tool.ruff" in settings or "ruff-format" in hooks or has(folder, "ruff.toml", ".ruff.toml"):
            name, check, repair = "ruff", ("format", "--check", "--no-cache", "--force-exclude"), ("format",)
        else:
            continue
        program = installed([folder], ".venv", "bin", name)[0] or shutil.which(name)
        return Formatter(name, folder, program, check, repair, lambda code, output: code == 1) if program else None
    return None


def above(file):
    """Yield the directories from the file up to the root of its repository, or up to the project without one."""
    folder = os.path.dirname(file.path)
    while True:
        yield folder
        if folder in (file.root, file.base) or os.path.dirname(folder) == folder:
            return
        folder = os.path.dirname(folder)


def installed(folders, *path):
    """Return the nearest program with this path and the directory it lies below, or two None."""
    for folder in folders:
        program = os.path.join(folder, *path)
        if os.path.isfile(program) and os.access(program, os.X_OK):
            return program, folder
    return None, None


def has(folder, *names):
    return any(os.path.exists(os.path.join(folder, name)) for name in names)


def run(command, folder):
    """Return the exit code and the output, or (None, "") when the program cannot start or does not finish in time."""
    try:
        process = subprocess.Popen(
            command,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env={**os.environ, "NO_COLOR": "1"},
            start_new_session=True,  # so that what the program starts can be stopped with it
        )
    except OSError:
        return None, ""
    try:
        output = process.communicate(timeout=common.time_left(LIMIT))[0]
    except subprocess.TimeoutExpired:
        if hasattr(os, "killpg"):
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
        return None, ""
    return process.returncode, output.decode("utf-8", "replace")
