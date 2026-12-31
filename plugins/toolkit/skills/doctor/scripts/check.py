#!/usr/bin/env python3
"""Checks what the toolkit plugin needs in this environment and prints one row for each thing.

  check.py --workflow-tool yes|no [--project DIR] [--data DIR]

A row is a status, a name and a detail, and below it the fix when there is something to do:
  ok        works
  fix       broken, or switched off by accident
  optional  the plugin works without it
  off       the user or the organization switched it off, so it is not a fault

The exit code is 0 also with gaps. It changes nothing, and of the settings files it reads only the keys in
`read_settings`, because the rest can hold tokens. It never prints a value from them or the URL of a remote.

Whether hooks really run cannot be seen from files. The skill proves that with a command the git guard refuses.

The syntax stays readable for Python 3.6, so that an old Python gets a row instead of a traceback.
"""

import argparse
import ast
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.path.abspath(__file__)).parents[3]  # not resolved: a permission rule has to match the path as it is used
PYTHON = (3, 9)
GIT = (2, 38)  # git merge-tree --write-tree, which submit uses
CLAUDE = (2, 1, 335)  # the Interrupt hook; used when plugin.json has no "engines"
USER_BEFORE_PROJECT = (2, 1, 353)  # from here on disableAllHooks of the user beats the one of the project
INSTRUCTIONS = ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md")
AGENTS_PLUGIN = "cc-plugin-agents-md@builtin"  # the part of Claude Code that reads AGENTS.md
SHARED = ("common", "shell", "plan", "stacks")  # scripts that the modules of the hooks import
RUNNING = 3600  # seconds since the last change of a loop that may still be at work
INSTALL = {
    "git": {"darwin": "`brew install git`", "win32": "`winget install --id Git.Git -e`"},
    "gh": {
        "darwin": "`brew install gh`",
        "win32": "`winget install --id GitHub.cli`",
        "linux": "https://github.com/cli/cli/blob/trunk/docs/install_linux.md",
    },
    "glab": {
        "darwin": "`brew install glab`",
        "win32": "`winget install glab.glab`",
        "linux": "https://gitlab.com/gitlab-org/cli#installation",
    },
}


def run(command, cwd=None, timeout=20):
    """Return (exit code, stdout, stderr). The code is None when the command did not start or did not finish."""
    env = dict(os.environ, LC_ALL="C", NO_COLOR="1")
    try:
        done = subprocess.run(
            command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return None, "", str(error)
    return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")


def version(text, parts=2):
    found = re.search(r"(\d+)" + r"\.(\d+)" * (parts - 1), text)
    return tuple(int(number) for number in found.groups()) if found else None


def dotted(numbers):
    return ".".join(str(number) for number in numbers)


def install(tool):
    return INSTALL[tool].get(sys.platform, "your package manager")


def show(path):
    """Shorten the home directory to ~."""
    try:
        return (Path("~") / Path(path).relative_to(Path.home())).as_posix()
    except ValueError:
        return str(path)


def same(first, second):
    return os.path.realpath(str(first)) == os.path.realpath(str(second))


def inside(path, folder):
    path, folder = os.path.realpath(str(path)), os.path.realpath(str(folder))
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def identity(path):
    """What makes two paths the same file, also on a disk that ignores case. None if there is no such file."""
    try:
        found = os.stat(str(path))
    except (OSError, ValueError):
        return None
    return found.st_dev, found.st_ino


def switched_on(name):
    return os.environ.get(name, "").lower() in ("1", "true", "yes", "on")


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def as_dict(value):
    return value if isinstance(value, dict) else {}


def read_settings(path):
    """Return only the keys the checks need, or None when the file is not a JSON object."""
    try:
        data = json.loads(read_text(path))
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    keys = ("disableAllHooks", "allowManagedHooksOnly", "disableWorkflows", "enableWorkflows")
    found = {key: data[key] for key in keys if isinstance(data.get(key), bool)}
    for key in ("allow", "deny"):
        rules = as_dict(data.get("permissions")).get(key)
        found[key] = [rule for rule in rules if isinstance(rule, str)] if isinstance(rules, list) else []
    found["claudeMdExcludes"] = bool(data.get("claudeMdExcludes"))
    credit = data.get("attribution")
    for key in ("commit", "pr"):
        text = credit.get(key) if isinstance(credit, dict) else "" if credit is False else None
        if isinstance(text, str):
            found[key + " credit"] = bool(text.strip())
    if isinstance(data.get("includeCoAuthoredBy"), bool):  # the older form of the same
        found["any credit"] = data["includeCoAuthoredBy"]
    enabled = as_dict(data.get("enabledPlugins"))
    found["enabled"] = [name for name, value in enabled.items() if value is True]
    if isinstance(enabled.get(AGENTS_PLUGIN), bool):
        found["readsAgents"] = enabled[AGENTS_PLUGIN]
    plugins = as_dict(data.get("pluginConfigs"))
    for plugin in ("agents-md@builtin", AGENTS_PLUGIN):
        mode = as_dict(as_dict(plugins.get(plugin)).get("options")).get("instructionFiles")
        if isinstance(mode, str):
            found["instructionFiles"] = mode
    return found


def switched_off():
    return os.environ.get("TOOLKIT_HOOKS_OFF", "").lower().replace(",", " ").split()


def hook_names():
    """Return what TOOLKIT_HOOKS_OFF can name. The script that knows it is read and not run."""
    for node in ast.parse(read_text(ROOT / "scripts/common.py")).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "HOOKS":
            return ("all", *ast.literal_eval(node.value))
    return ("all",)


def hook_modules():
    """Return the scripts that hook.py imports by name when an event comes, which hooks.json does not show."""
    found = set(SHARED)
    for node in ast.parse(read_text(ROOT / "scripts/hook.py")).body:
        if isinstance(node, ast.FunctionDef) and node.name == "concerned":
            lists = [part.elts for part in ast.walk(node) if isinstance(part, ast.List)]
            found |= {name.value for names in lists for name in names if isinstance(name, ast.Constant)}
    return {"scripts/{}.py".format(name) for name in found}


def managed_files():
    """Settings of the organization, the strongest first. Those that come from a server or MDM are in no file."""
    folder = {
        "darwin": "/Library/Application Support/ClaudeCode",
        "win32": r"C:\Program Files\ClaudeCode",
    }.get(sys.platform, "/etc/claude-code")
    extra = sorted(Path(folder, "managed-settings.d").glob("[!.]*.json"), reverse=True)
    return extra + [Path(folder, "managed-settings.json")]


def prose(text):
    """Return the lines outside of fenced code blocks, without code spans. Claude Code imports nothing from those."""
    fence, kept = "", []
    for line in text.splitlines():
        line = re.sub(r"^[ \t>]*", "", line)
        if fence:
            if re.match(re.escape(fence) + re.escape(fence[0]) + r"*\s*$", line):
                fence = ""
            continue
        opened = re.match(r"(`{3,})[^`]*$|(~{3,})", line)
        if opened:
            fence = opened.group(1) or opened.group(2)
        else:
            kept.append(re.sub(r"(`+).+?\1", "", line))
    return "\n".join(kept)


def imported(files):
    """Return the identities of these files and of everything they import with @path, at most four hops deep."""
    seen, queue = set(), [(Path(file), 0) for file in files]
    while queue:
        file, hops = queue.pop(0)  # the shortest way to a file comes first
        found = identity(file)
        if found in seen or not os.path.isfile(str(file)):
            continue
        seen.add(found)
        if hops == 4:
            continue
        for name in re.findall(r"(?<![\w\"'])@((?:\\ |[^\s\"'])+)", prose(read_text(file))):
            name = os.path.expanduser(name.replace("\\ ", " ").rstrip(".,;:)"))
            queue.append((file.parent / name, hops + 1))
    return seen


def keeps_env(rule):
    """Whether a rule covers every `.env` of a project: `Read(.env)`, `Read(//**/.env*)`, not `Read(**/.env.local)`."""
    if rule == "Read":
        return True
    found = re.match(r"Read\(((?:~|\.)?/+)?(.*)\)$", rule)
    *folders, last = found.group(2).split("/") if found else [""]
    if last == "**":
        return set(folders) <= {"**"}
    return fnmatch.fnmatchcase(".env", last) and ("**" in folders or not folders and not found.group(1))


class Checkup:
    def __init__(self, project, data, workflow_tool):
        self.project = Path(os.path.abspath(project or "."))
        self.data = data
        self.workflow_tool = workflow_tool
        self.config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
        self.rows = []
        self.repo = self.main = None  # this checkout, and the one it is a worktree of
        self.claude = self.claude_version = None
        self.settings = []  # (level, path, wanted keys), the strongest first
        self.installed = None  # the row of this plugin in `claude plugin list`

    def row(self, status, name, detail, fix=""):
        # A path or an error text could hold a line break or an escape sequence and forge a row.
        detail, fix = ("".join(c if c.isprintable() else "?" for c in text) for text in (detail, fix))
        self.rows.append((status, name, detail, fix))

    def git(self, *args):
        return run(["git", "-c", "core.fsmonitor=false", *args], cwd=str(self.project))  # it would start a daemon

    # Tools

    def check_python(self):
        found = dotted(sys.version_info[:3])
        if sys.version_info >= PYTHON:
            self.row("ok", "python", found)
            return True
        self.row(
            "fix", "python", "`python3` is {}, the hooks need {} or newer".format(found, dotted(PYTHON)),
            "Install a newer Python and make sure that `python3` starts it. Nothing else was checked.",
        )
        return False

    def check_git(self):
        if not shutil.which("git"):
            self.row("fix", "git", "not found", "Install it: {}.".format(install("git")))
            return
        code, out, error = run(["git", "--version"])
        found = version(out)
        if code != 0 or not found:
            self.row(
                "fix", "git", "does not run: {}".format((error or out).strip().split("\n")[0][:200]),
                "Run `xcode-select --install`." if sys.platform == "darwin" else "Install it again: {}.".format(install("git")),
            )
            return
        if found < GIT:
            self.row(
                "fix", "git", "{}, `/toolkit:submit` needs {} to predict conflicts".format(dotted(found), dotted(GIT)),
                "Install a newer one: {}.".format(install("git")),
            )
        else:
            self.row("ok", "git", dotted(found))
        code, top, error = self.git("rev-parse", "--show-toplevel")
        if code == 0 and top.strip():
            self.repo = self.main = Path(top.strip())
            common = self.git("rev-parse", "--git-common-dir")[1].strip()
            if common and Path(common).name == ".git":
                self.main = Path(os.path.realpath(str(self.project / common))).parent
        elif "dubious ownership" in error:
            place = re.search(r"repository at '(.+?)'", error)
            self.row(
                "fix", "repository", "git refuses to work here, because the directory belongs to another user",
                'If you trust it, run `git config --global --add safe.directory "{}"`.'.format(
                    place.group(1) if place else self.project
                ),
            )
        elif self.git("rev-parse", "--git-dir")[0] == 0:
            self.row(
                "optional", "repository", "{} belongs to a repository but has no files of it".format(show(self.project)),
                "Start Claude Code in one of its worktrees. `git worktree list` shows them.",
            )
        elif "not a git repository" not in error:
            self.row(
                "fix", "repository", "git cannot read it: {}".format(error.strip().split("\n")[0][:200]),
                "Run `git status` and correct what it reports.",
            )
        else:
            self.row(
                "optional", "repository", "{} is not in a git repository".format(show(self.project)),
                "Start Claude Code inside the project, or run `git init` there.",
            )

    def check_host(self):
        """The tool that opens pull requests, only for the host this repository uses."""
        if not self.repo:
            return
        code, url, _ = self.git("remote", "get-url", "origin")
        if code != 0:
            self.row(
                "optional", "pull requests", "no remote `origin`, so `/toolkit:submit` can only commit",
                "Run `git remote add origin <url>`.",
            )
            return
        url = url.strip()
        found = re.match(r"(?:[\w+.-]+://)?([^/]*)", url)
        host = found.group(1).rpartition("@")[2].split(":")[0].lower()  # what stands before the last @ can be a password
        if not host or "://" not in url and not re.match(r"[^/]{2,}:", url) or url.startswith("file:"):
            self.row("ok", "pull requests", "`origin` is a local path, so there is no host to log in to")
            return
        host = {"ssh.github.com": "github.com", "altssh.gitlab.com": "gitlab.com"}.get(host, host)
        if not re.match(r"[a-z0-9.-]+$", host):
            self.row("optional", "pull requests", "not checked, the host of `origin` is not readable", "Run `git remote -v`.")
            return
        if "." not in host or re.match(r"(github|gitlab)\.com-", host):
            self.row(
                "optional", "pull requests", "not checked, `{}` looks like an alias from your SSH config".format(host),
                "Check the login with `gh auth status` or `glab auth status`.",
            )
            return
        tools = [tool for tool, word in (("gh", "github"), ("glab", "gitlab")) if word in host]
        known = bool(tools)
        for tool in tools or ("gh", "glab"):
            state = self.login(tool, host)
            if state == "ok":
                self.row("ok", "pull requests", "`{}` is logged in to {}".format(tool, host))
                return
            if state == "unknown":
                self.row(
                    "optional", "pull requests", "not checked, `{}` did not confirm the login to {}, for example because "
                    "there is no connection".format(tool, host),
                    "Run `{} auth status --hostname {}` to see the reason.".format(tool, host),
                )
                return
        if not known:
            self.row(
                "optional", "pull requests", "neither `gh` nor `glab` is logged in to {}".format(host),
                "`/toolkit:submit` still commits and pushes there. For GitHub Enterprise run `gh auth login --hostname "
                "{0}`, for GitLab `glab auth login --hostname {0}`.".format(host),
            )
            return
        tool = tools[0]
        login = "`{} auth login --hostname {}`".format(tool, host)
        if state == "missing":
            self.row(
                "optional", "pull requests", "`{}` is not installed, `/toolkit:submit` needs it for {}".format(tool, host),
                "Install it: {}. Then run {}.".format(install(tool), login),
            )
        else:
            self.row("optional", "pull requests", "`{}` is not logged in to {}".format(tool, host), "Run {}.".format(login))

    def login(self, tool, host):
        """Return "ok", "missing", "logged out" or "unknown"."""
        path = shutil.which(tool)
        if not path:
            return "missing"
        if tool == "glab":
            return self.login_glab(path, host)
        found = version(run([path, "--version"])[1]) or (0, 0)
        command = [path, "auth", "status", "--hostname", host]
        if found < (2, 81):  # no JSON yet
            code, out, error = run(command)
            return "ok" if code == 0 else "logged out" if "not logged in" in out + error else "unknown"
        command += ["--active", "--json", "hosts"]
        if found >= (2, 103):
            command.append("--no-refresh")  # it would store a new token
        code, out, _ = run(command)
        if code is None:
            return "unknown"
        try:
            accounts = as_dict(as_dict(json.loads(out)).get("hosts")).get(host)
        except ValueError:
            return "unknown"
        if not isinstance(accounts, list) or not accounts:
            return "logged out"
        account = as_dict(accounts[0])
        if account.get("state") == "success" or account.get("refreshable") is True:
            return "ok"
        rejected = account.get("state") == "refresh_expired" or "401" in str(account.get("error"))
        return "logged out" if rejected else "unknown"

    @staticmethod
    def login_glab(path, host):
        home = Path.home()
        folders = [
            os.environ.get("GLAB_CONFIG_DIR"),
            Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "glab-cli",
            home / "Library/Application Support/glab-cli",
            Path(os.environ.get("LOCALAPPDATA") or home) / "glab-cli",
        ]
        configured = any(folder and Path(folder, "config.yml").is_file() for folder in folders)
        if not configured:  # any glab command would create its configuration now
            ours = "gitlab" in host or host == os.environ.get("GITLAB_HOST")
            token = any(os.environ.get(name) for name in ("GITLAB_TOKEN", "GITLAB_ACCESS_TOKEN", "OAUTH_TOKEN"))
            return "unknown" if ours and token else "logged out"
        code, out, error = run([path, "auth", "status", "--hostname", host], timeout=45)
        text = " ".join((out + error).split())
        # Before 1.41 the exit code was 0 without a login too.
        if re.search(r"\b401\b|No token|has not been authenticated", text):
            return "logged out"
        return "ok" if code == 0 else "unknown"

    # Claude Code and the plugin

    def find_claude(self):
        """Prefer the binary of this session: the one on PATH can be newer already, or missing."""
        paths = [path for path in (os.environ.get("CLAUDE_CODE_EXECPATH"), shutil.which("claude")) if path]
        self.no_claude = "`claude` did not answer" if paths else "there is no `claude` command"
        for path in paths:
            out = run([path, "--version"])[1]
            if "(Claude Code)" in out:
                self.claude, self.claude_version = path, version(out, 3)
                return

    def check_claude(self):
        manifest = as_dict(json.loads(read_text(ROOT / ".claude-plugin/plugin.json") or "{}"))
        engines = re.search(r">=\s*(\d+)\.(\d+)\.(\d+)", str(as_dict(manifest.get("engines")).get("claude-code")))
        needed = tuple(int(number) for number in engines.groups()) if engines else CLAUDE
        if not self.claude_version:
            self.row(
                "optional", "claude code", "the version is not known, because " + self.no_claude,
                "Compare the version in `/status` with {}, the oldest that works.".format(dotted(needed)),
            )
        elif self.claude_version < needed:
            self.row(
                "fix", "claude code", "{}, the plugin needs {}".format(dotted(self.claude_version), dotted(needed)),
                "Run `claude update`, or update the app or extension you use. Then start a new session.",
            )
        else:
            self.row("ok", "claude code", dotted(self.claude_version))

    def check_plugin(self):
        manifest = as_dict(json.loads(read_text(ROOT / ".claude-plugin/plugin.json") or "{}"))
        name = manifest.get("name", "toolkit")
        here = "{} {} from {}".format(name, manifest.get("version", "without a version"), show(ROOT))
        code, out, _ = run([self.claude, "plugin", "list", "--json"], cwd=str(self.project)) if self.claude else (1, "", "")
        try:
            listed = json.loads(out)
        except ValueError:
            listed = None
        if code != 0 or not isinstance(listed, list):
            self.row("optional", "plugin", here + ", the list of plugins is not available", "Look for errors in `/plugin`.")
            return
        places = [self.project, self.repo, self.main]
        copies = {}
        for plugin in listed:
            plugin = as_dict(plugin)
            copy = str(plugin.get("id"))
            if copy.split("@")[0] != name or copy.endswith("@inline"):
                continue
            # The list has the installations of all projects.
            if plugin.get("scope") in ("project", "local"):
                if not any(place and same(place, plugin.get("projectPath")) for place in places):
                    continue
            # One plugin can be installed for the user and for the project, which is no conflict.
            if plugin.get("enabled") is True and (copy not in copies or plugin.get("errors")):
                copies[copy] = plugin
        for plugin in copies.values():
            if any(same(ROOT, plugin.get(key)) for key in ("installPath", "readFromFolder") if plugin.get(key)):
                self.installed = plugin
        errors = [(copy, plugin["errors"]) for copy, plugin in copies.items() if plugin.get("errors")]
        for copy, texts in errors:
            text = "; ".join(str(text) for text in texts) if isinstance(texts, list) else str(texts)
            self.row(
                "fix", "plugin", "{} did not load completely: {}".format(copy, " ".join(text.split())[:300]),
                self.reinstall(copies[copy]),
            )
        if len(copies) > 1:
            running = str(self.installed["id"]) if self.installed else sorted(copies)[0]
            others = [copy for copy in sorted(copies) if copy != running]
            self.row(
                "fix", "plugin", "installed and enabled twice: {}. Only one of them runs its hooks".format(", ".join(sorted(copies))),
                "Keep one, for example with `claude plugin disable {}`. Then start a new session.".format(others[0]),
            )
        elif not errors:
            self.row("ok", "plugin", here)

    @staticmethod
    def reinstall(plugin):
        scope, name = plugin.get("scope", "user"), plugin.get("id")
        if any(as_dict(detail).get("type") == "engine-range-unsatisfied" for detail in plugin.get("errorDetails") or ()):
            return "Run `claude update`, then start a new session."
        if scope == "managed" or plugin.get("requiredByOrganization"):
            return "Ask your administrator, because your organization installed it."
        if scope not in ("user", "project", "local") or str(name).endswith("@skills-dir"):
            return "Correct the files in {}.".format(show(plugin.get("installPath", ROOT)))
        return (
            "Install it again: `claude plugin uninstall {0} --scope {1} --keep-data`, then `claude plugin install {0} "
            "--scope {1}`.".format(name, scope)
        )

    def load_settings(self):
        files = [("managed", path) for path in managed_files()]
        # The local file is the one of the main checkout, except on Windows and when the home directory is a repository.
        if self.main and sys.platform != "win32" and not same(self.main, Path.home()):
            files.append(("local", self.main / ".claude/settings.local.json"))
        files += [
            ("local", self.project / ".claude/settings.local.json"),
            ("user", self.config / "settings.json"),
            ("project", self.project / ".claude/settings.json"),
        ]
        done = set()
        for level, path in files:
            if os.path.realpath(str(path)) in done:
                continue
            done.add(os.path.realpath(str(path)))
            if not os.path.lexists(str(path)) and os.access(str(path.parent), os.X_OK) or not os.path.isdir(str(path.parent)):
                continue
            if not os.access(str(path), os.R_OK):
                self.row(
                    "fix", "settings", "{} cannot be read, so its settings were not checked".format(show(path)),
                    "Check the permissions of the file and its directory.",
                )
                continue
            if not read_text(path).strip():
                continue
            found = read_settings(path)
            if found is None:
                self.row(
                    "fix", "settings", "{} is not valid JSON, so Claude Code ignores it".format(show(path)),
                    "Correct the file. The built-in `/doctor` shows where the error is.",
                )
            else:
                self.settings.append((level, path, found))

    def deciding(self, key, order=("managed", "local", "project", "user")):
        """Return (value, path, level) from the strongest file that has this key."""
        for wanted in order:
            for level, path, found in self.settings:
                if level == wanted and key in found:
                    return found[key], path, level
        return None, None, None

    def check_hooks(self):
        file = ROOT / "hooks/hooks.json"
        again = "Restore the file in {}.".format(show(ROOT))
        if self.installed and not self.installed.get("readFromFolder"):
            again = self.reinstall(self.installed)
        try:
            events = json.loads(file.read_text(encoding="utf-8"))["hooks"]
            hooks = [hook for groups in events.values() for group in groups for hook in group["hooks"]]
            words = [str(word) for hook in hooks for word in [hook.get("command", ""), *hook.get("args", [])]]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            reason = "is missing" if isinstance(error, FileNotFoundError) else "cannot be read"
            self.row("fix", "hooks", "hooks/hooks.json {}, so no hook of the plugin runs".format(reason), again)
            return
        paths = {path for word in words for path in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^\"'\s]+)", word)}
        if "scripts/hook.py" in paths:
            paths |= hook_modules()
        missing = sorted(path for path in paths if not (ROOT / path).is_file())
        healthy = True
        if missing:
            healthy = False
            self.row("fix", "hooks", "missing: {}".format(", ".join(missing)), again)
        order = ("managed", "local", "user", "project")
        if self.claude_version and self.claude_version < USER_BEFORE_PROJECT:
            order = ("managed", "local", "project", "user")
        installed = self.installed or {}
        forced = installed.get("requiredByOrganization") or any(
            level == "managed" and installed.get("id") in found["enabled"] for level, _, found in self.settings
        )
        value, path, level = self.deciding("disableAllHooks", order)
        if value and (level == "managed" or not forced):
            healthy = False
            self.row(
                "fix", "hooks", "`disableAllHooks` in {} stops the hooks of all plugins".format(show(path)),
                "Ask your administrator to remove it." if level == "managed"
                else "Remove that key from the file, unless you want to work without any guard.",
            )
        value, path, _ = self.deciding("allowManagedHooksOnly", ("managed",))
        if value and not forced:
            healthy = False
            self.row(
                "fix", "hooks", "your organization allows only its own hooks ({})".format(show(path)),
                "Ask your administrator to enable the plugin in the managed `enabledPlugins`.",
            )
        names, known = switched_off(), hook_names()
        off, unknown = [name for name in names if name in known], [name for name in names if name not in known]
        if unknown:
            self.row(
                "optional", "hooks", "`TOOLKIT_HOOKS_OFF` names no hook with {}, so that has no effect".format(", ".join(unknown)),
                "Use one of {}, or remove it.".format(", ".join(known)),
            )
        if off:
            healthy = False
            self.row(
                "off", "hooks", "`TOOLKIT_HOOKS_OFF` switches off: {}".format(", ".join(off)),
                "To switch them on, remove the variable from your shell or from `env` in the settings, and start a new "
                "session.",
            )
        if healthy:
            self.row("ok", "hooks", "hooks.json and its scripts are there, for {}".format(", ".join(events)))

    def check_credits(self):
        """Claude Code tells Claude to add a credit line, unless the settings empty it, and our hook refuses it."""
        if {"all", "attribution"} & set(switched_off()):
            return
        credits = [self.deciding(key)[0] for key in ("commit credit", "pr credit")]
        if credits == [None, None]:
            credits = [self.deciding("any credit")[0]]
        if all(credit is False for credit in credits):
            self.row("ok", "ai credits", "Claude Code adds none to commits and pull requests")
            return
        self.row(
            "optional", "ai credits",
            "Claude Code adds a credit for Claude to commits and pull requests by default, and the hook `attribution` "
            "refuses it, so Claude needs a second attempt",
            'Add "attribution": {{"commit": "", "pr": "", "sessionUrl": false}} to {}.'.format(
                show(self.config / "settings.json")
            ),
        )

    def check_workflows(self):
        name = "workflows"
        if self.workflow_tool == "yes":
            self.row("ok", name, "available, so `/toolkit:develop --flow` can run")
            return
        without = "`/toolkit:develop --flow` cannot run"
        if switched_on("CLAUDE_CODE_DISABLE_WORKFLOWS"):
            self.row(
                "off", name, "`CLAUDE_CODE_DISABLE_WORKFLOWS` is set, so {}".format(without),
                "To use it, remove the variable from your shell or from `env` in the settings, and start a new session.",
            )
            return
        for level, path, found in self.settings:
            denied = {"Workflow", "Workflow(*)", "*"} & set(found["deny"])
            if found.get("disableWorkflows") or denied:
                what = "`disableWorkflows` is true" if found.get("disableWorkflows") else "a deny rule covers `Workflow`"
                self.row(
                    "off", name, "{} in {}, so {}".format(what, show(path), without),
                    "To use it, ask your administrator." if level == "managed"
                    else "To use it, remove that and start a new session.",
                )
                return
        value, path, level = self.deciding("enableWorkflows")
        if value is False:
            fix = "To use it, remove that key. If it is still off then, switch on \"Dynamic workflows\" in `/config`."
            if level in ("managed", "user"):
                fix = "To use it, {}.".format(
                    "ask your administrator" if level == "managed" else "switch on \"Dynamic workflows\" in `/config`"
                )
            self.row("off", name, "`enableWorkflows` is false in {}, so {}".format(show(path), without), fix)
            return
        self.row(
            "optional", name, "this session has no Workflow tool, so {}. The settings do not say why".format(without),
            "Switch on \"Dynamic workflows\" in `/config`: on the Pro plan it is off by default. If that row is missing, your "
            "organization switched it off.",
        )

    # The project

    def check_instructions(self):
        """AGENTS.md is skipped without a word as soon as a CLAUDE.md exists that does not import it."""
        name = "instructions"
        top = self.repo or self.project
        folders = [self.project, *self.project.parents][:-1] or [self.project]
        personal = [self.config / "CLAUDE.md", Path.home() / ".claude/CLAUDE.md"]
        claude = [folder / file for folder in folders for file in INSTRUCTIONS if os.path.isfile(str(folder / file))]
        claude = [file for file in claude if not any(same(file, other) for other in personal)]
        mode = self.deciding("instructionFiles", ("managed", "user"))[0]
        reason, change = "\"Project instructions\" is `{}`".format(mode), "To change that, use `/config`."
        if self.deciding("readsAgents")[0] is False and mode != "managed-only":
            mode, reason = "claude-md", "the built-in plugin \"AGENTS.md\" is disabled"
            change = "To change that, enable it in `/plugin`."
        if switched_on("CLAUDE_CODE_DISABLE_CLAUDE_MDS"):
            mode, reason = "managed-only", "`CLAUDE_CODE_DISABLE_CLAUDE_MDS` is set"
            change = "To change that, remove the variable and start a new session."
        if mode == "managed-only":
            self.row("off", name, "Claude reads no instructions of this project: " + reason, change)
            return
        reached = imported(claude)
        agents = [folder / file for folder in folders if inside(folder, top) for file in ("AGENTS.md", ".claude/AGENTS.md")]
        agents = [file for file in agents if os.path.isfile(str(file))]
        skipped = [file for file in agents if (claude or mode == "claude-md") and identity(file) not in reached]

        code, listed = 0, ""
        if self.repo:
            code, listed, _ = self.git("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ":(glob)**/AGENTS.md")
        for path in sorted({self.project / path for path in listed.split("\0") if path}):
            if path in agents or path.parent.name == ".claude" or not os.path.isfile(str(path)):
                continue
            agents.append(path)
            between = [folder for folder in [path.parent, *path.parent.parents] if inside(folder, self.project)]
            beside = [folder / file for folder in between for file in INSTRUCTIONS if os.path.isfile(str(folder / file))]
            own = any(file.parent == path.parent or file.parent.parent == path.parent for file in beside)
            if (claude or own or mode == "claude-md") and identity(path) not in reached | imported(beside):
                skipped.append(path)

        if skipped and mode != "claude-md-and-agents-md":
            shown = ", ".join(os.path.relpath(str(path), str(top)) for path in skipped[:3])
            if len(skipped) > 3:
                shown += " and {} more".format(len(skipped) - 3)
            if mode == "claude-md":
                self.row("off", name, "Claude does not read {}: {}".format(shown, reason), change)
                return
            self.row(
                "fix", name, "Claude does not read {}, because a CLAUDE.md or CLAUDE.local.md exists that does not import it"
                .format(shown),
                "Run `/toolkit:agents-md`, or put the line `@AGENTS.md` into a CLAUDE.md in the same directory.",
            )
        elif code != 0:
            self.row(
                "optional", name, "the subdirectories were not checked, because `git ls-files` failed or took too long",
                "Look there for an AGENTS.md without a CLAUDE.md that imports it.",
            )
        elif agents or any(inside(file, top) for file in claude):
            hidden = any(found["claudeMdExcludes"] for _, _, found in self.settings)
            except_for = ", except the files that `claudeMdExcludes` in your settings names" if hidden else ""
            self.row("ok", name, "Claude reads the instructions of this project" + except_for)
        else:
            self.row(
                "optional", name, "this project has no AGENTS.md or CLAUDE.md",
                "Run `/toolkit:agents-md` to write down what the code does not show.",
            )

    def check_reading(self):
        """Without a rule Claude Code may ask before it reads the reference files of a skill."""
        for _, _, found in self.settings:
            for rule in found["allow"]:
                pattern = re.match(r"Read(?:\((.*)\))?$", rule)
                if not pattern:
                    continue
                path = pattern.group(1)
                if not path:  # Read(**) covers only the working directory
                    self.row("ok", "reading", "a rule allows reading the files of the plugin")
                    return
                if path.startswith(("~/", "//")) and path.endswith("/**"):
                    folder = os.path.expanduser(path[:-3]) if path[0] == "~" else path[1:-3] or "/"
                    if sys.platform == "win32":  # rules name drives as //c/
                        folder = re.sub(r"^/([a-z])(?=/|$)", r"\1:/", folder)
                    if inside(ROOT, folder):
                        self.row("ok", "reading", "a rule allows reading the files of the plugin")
                        return
        folder = ROOT.parents[1] if ROOT.parts[-4:-3] == ("cache",) else ROOT  # cache/<marketplace>/<plugin>/<version>
        path = show(folder)
        if not path.startswith("~"):
            path = "/" + re.sub(r"^([A-Za-z]):", lambda drive: "/" + drive.group(1).lower(), folder.as_posix())
        self.row(
            "optional", "reading", "Claude Code may ask before it reads a file of a skill",
            'Add "Read({}/**)" to `permissions.allow` in {}.'.format(path, show(self.config / "settings.json")),
        )

    def check_secret_files(self):
        """No hook looks at what Claude reads. Only a rule in the settings keeps the values of a `.env` out."""
        rules = [rule for _, _, found in self.settings for rule in found["deny"]]
        if any(map(keeps_env, rules)):
            self.row("ok", "secret files", "a rule keeps Claude from reading `.env`")
            return
        self.row(
            "optional", "secret files",
            "no rule keeps Claude from reading `.env`, so its values can get into a conversation",
            'Add "Read(//**/.env)" to `permissions.deny` in {}, unless your projects track a `.env` with defaults, as with '
            'Symfony. The whole list: '
            'https://robertgontarski.github.io/toolkit/reference/settings/#keep-claude-from-reading-secrets'.format(
                show(self.config / "settings.json")
            ),
        )

    def check_loops(self):
        """A loop has a file only while it runs. An old one was probably left behind, but a long turn does not touch it either."""
        for file in sorted(Path(self.data, "loops").glob("*.json")) if self.data else ():
            if not os.path.isfile(str(file)):
                continue
            try:
                state = as_dict(json.loads(read_text(file)))
            except (ValueError, RecursionError):
                state = {}
            # A worktree can work with a plan that lies in the main checkout.
            plan, root = (path if isinstance(path, str) and "\0" not in path else "" for path in map(state.get, ("plan", "root")))
            if not plan:
                plan = "a plan that the file does not name"
            elif not any(path and inside(path, self.repo or self.project) for path in (plan, root)):
                continue
            changed = file.stat().st_mtime
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(changed))
            if file.stem == os.environ.get("CLAUDE_CODE_SESSION_ID"):
                self.row("ok", "loop", "this session works on {}".format(show(plan)))
            elif time.time() - changed < RUNNING:
                self.row("ok", "loop", "{}, last active {}, probably still at work in another session".format(show(plan), when))
            else:
                self.row(
                    "optional", "loop", "{} is not finished, last active {}".format(show(plan), when),
                    'A session in the middle of a long turn looks the same. Only if none is at work on it, go on with '
                    '`claude --resume {}`, or delete "{}" if you do not need it.'.format(file.stem, file),
                )

    def run(self):
        if not self.check_python():
            return self.rows
        steps = (
            self.check_git, self.check_host, self.find_claude, self.check_claude, self.check_plugin, self.load_settings,
            self.check_hooks, self.check_credits, self.check_workflows, self.check_instructions, self.check_reading,
            self.check_secret_files, self.check_loops,
        )
        for step in steps:
            try:
                step()
            except Exception as error:  # one broken check must not hide the others
                name = step.__name__.replace("check_", "").replace("_", " ")
                self.row(
                    "optional", name, "could not be checked ({})".format(type(error).__name__),
                    "Please report it: https://github.com/robertgontarski/toolkit/issues",
                )
        return self.rows


def main():
    parser = argparse.ArgumentParser(description="Check what the toolkit plugin needs in this environment.")
    parser.add_argument("--workflow-tool", choices=("yes", "no"), required=True, help="whether the session has the Workflow tool")
    parser.add_argument("--project", default="", help="where the session started, by default the current directory")
    parser.add_argument("--data", default="", help="the data directory of the plugin")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):  # a Windows console may not know every character of a path
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    checkup = Checkup(args.project, args.data and os.path.abspath(args.data), args.workflow_tool)
    os.chdir(str(ROOT))  # Windows looks for programs here first, and a project must not bring its own git
    for status, name, detail, fix in checkup.run():
        print("{:<9} {:<14} {}".format(status, name, detail))
        if fix:
            print(" " * 25 + "-> " + fix)


if __name__ == "__main__":
    main()
