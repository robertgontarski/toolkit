"""Tests of the doctor script, in a temporary home and project with stand-ins for claude, gh and glab."""

import ast
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
SCRIPT = PLUGIN / "skills/doctor/scripts/check.py"
SECRET = "do-not-print-me"

spec = importlib.util.spec_from_file_location("doctor_check", SCRIPT)
check = importlib.util.module_from_spec(spec)
with mock.patch.object(sys, "dont_write_bytecode", True):
    spec.loader.exec_module(check)
REAL_RUN = check.run


class DoctorCase(unittest.TestCase):
    """A healthy environment. Every test breaks one thing."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.template = Path(temp.name) / "work"
        subprocess.run(["git", "init", "--quiet", "--template=", str(cls.template)], check=True, capture_output=True)
        add = ["remote", "add", "origin", f"https://me:{SECRET}@github.com/me/work.git"]
        subprocess.run(["git", *add], cwd=cls.template, check=True, capture_output=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.home, self.project, self.bin, self.data = (self.base / name for name in ("home", "work", "bin", "data"))
        for folder in (self.home / ".claude", self.bin, self.data / "loops"):
            folder.mkdir(parents=True)
        self.root = self.base / "plugin"
        for name in (".claude-plugin", "hooks", "scripts", "skills/doctor"):
            shutil.copytree(PLUGIN / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__"))
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1"}
        self.managed = self.base / "managed.json"

        self.tools = {"git": None}  # name -> function that gets the arguments; None is the real one
        self.calls = []
        self.answers = {}
        shutil.copytree(self.template, self.project)
        self.write(self.project / "AGENTS.md", "Rules\n")
        self.claude("2.1.358")
        self.gh("2.106.0", {"state": "success", "active": True, "login": "me"})
        rule = {"allow": [f"Read(/{self.root}/**)"], "deny": ["Read(//**/.env)"]}
        self.settings(self.home, permissions=rule, env={"TOKEN": SECRET}, attribution={"commit": "", "pr": ""})

    # What the environment is made of

    def tool(self, name, version, code=0, out="", error=""):
        """Put a stand-in on PATH. It answers --version, and everything else in the same way."""
        self.tools[name] = lambda *args: (0, version, "") if args == ("--version",) else (code, out, error)

    def run_tool(self, command, **options):
        name = Path(command[0]).name
        answer = self.tools.get(name)
        if name == "git" and answer is None:
            key = (*command[1:], options.get("cwd"))
            if key not in self.answers:  # git is slow, and most tests ask it the same thing several times
                self.answers[key] = REAL_RUN(["git", *command[1:]], **options)
            return self.answers[key]
        self.calls.append(command)
        return answer(*command[1:])

    def which(self, name):
        return str(self.bin / name) if name in self.tools else None

    def git(self, *args, cwd=None):
        self.answers.clear()
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *identity, *args], cwd=cwd or self.project, env=self.env, check=True, capture_output=True)

    def write(self, path, text):
        if path.name in ("AGENTS.md", ".gitignore"):
            self.answers.clear()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
        return path

    def settings(self, folder, name="settings.json", **keys):
        return self.write(folder / ".claude" / name, keys)

    def claude(self, version, *plugins):
        self.tool("claude", f"{version} (Claude Code)\n", out=json.dumps(plugins))

    def copy(self, marketplace="one", **keys):
        plugin = {"id": f"toolkit@{marketplace}", "scope": "user", "enabled": True, "installPath": str(self.root)}
        return {**plugin, **keys}

    def gh(self, version, *accounts, host="github.com"):
        answer = json.dumps({"hosts": {host: accounts} if accounts else {}})
        self.tool("gh", f"gh version {version} (2026-01-01)\n", out=answer)

    def glab(self, output, code=0):
        self.write(self.home / ".config/glab-cli/config.yml", "")
        self.tool("glab", "glab 1.119.0\n", code, error=output)

    def origin(self, url):
        self.git("remote", "set-url", "origin", url)

    # What the script says

    def rows(self, workflow_tool="yes", project=None, **env):
        with mock.patch.dict(os.environ, {**self.env, **env}, clear=True), mock.patch.object(
            check, "ROOT", self.root
        ), mock.patch.object(check, "managed_files", lambda: [self.managed]), mock.patch.object(
            check, "run", self.run_tool
        ), mock.patch.object(check.shutil, "which", self.which):
            rows = check.Checkup(str(project or self.project), str(self.data), workflow_tool).run()
        self.assertNotIn(SECRET, str(rows))
        self.assertNotIn("could not be checked", str(rows))
        return rows

    def expect(self, status, name, *texts, **options):
        """Exactly one row has this name. It has the status, and all texts are in its detail or fix."""
        rows = [row for row in self.rows(**options) if row[1] == name]
        self.assertEqual([row[0] for row in rows], [status], rows)
        for text in texts:
            self.assertIn(text, " ".join(rows[0]))
        self.assertEqual(bool(rows[0][3]), status != "ok", "a gap has a fix, and only a gap")

    def absent(self, name, **options):
        self.assertEqual([row for row in self.rows(**options) if row[1] == name], [])


class ToolsTest(DoctorCase):
    def test_healthy(self):
        rows = self.rows()
        self.assertEqual({row[0] for row in rows}, {"ok"}, rows)
        names = ["python", "git", "pull requests", "claude code", "plugin", "hooks", "ai credits", "workflows"]
        self.assertEqual([row[1] for row in rows], names + ["instructions", "reading", "secret files"])

    def test_command_line(self):
        git = self.bin / "git"
        git.write_text(f'#!/bin/sh\nexec "{shutil.which("git")}" "$@"\n', encoding="utf-8")
        git.chmod(0o755)
        env = {**self.env, "PATH": str(self.bin), "PYTHONDONTWRITEBYTECODE": "1"}
        script = self.root / "skills/doctor/scripts/check.py"
        command = [sys.executable, str(script), "--workflow-tool", "no", "--project", "", "--data", ""]
        done = subprocess.run(command, cwd=self.project, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertRegex(done.stdout, r"(?m)^ok        git            \d")
        self.assertRegex(done.stdout, r"(?m)^optional  workflows .*\n {25}-> Switch on")
        self.assertNotIn(SECRET, done.stdout)

    def test_nothing_is_written(self):
        def state():
            return {path: path.stat().st_mtime_ns for path in self.base.rglob("*") if path.is_file()}

        before = state()
        self.rows()
        self.assertEqual(state(), before)

    def test_old_python(self):
        with mock.patch.object(check.sys, "version_info", (3, 8, 2)):
            rows = self.rows()
        self.assertEqual([row[:2] for row in rows], [("fix", "python")])
        ast.parse(SCRIPT.read_text(encoding="utf-8"), feature_version=(3, 6))

    def test_git(self):
        with mock.patch.object(self, "which", lambda name: None):
            self.expect("fix", "git", "not found")
            self.absent("pull requests")
        self.tools["git"] = lambda *args: (1, "", "xcrun: error: invalid active developer path\nmore")
        self.expect("fix", "git", "invalid active developer path")
        self.absent("repository")
        self.tool("git", "git version 2.37.1 (Apple Git-137)\n", 128, error="fatal: not a git repository")
        self.expect("fix", "git", "2.37")
        self.tool("git", "git version 2.56.1.windows.2\n", 128, error="fatal: bad config line 1")
        self.expect("ok", "git", "2.56")
        self.expect("fix", "repository", "bad config line 1")

    def test_repository(self):
        self.absent("repository")
        other = self.base / "elsewhere"
        other.mkdir()
        self.expect("optional", "repository", "git init", project=other)
        self.tool("git", "git version 2.54.0\n", 128, error="fatal: detected dubious ownership in repository at '/top'")
        self.expect("fix", "repository", 'safe.directory "/top"')

    def test_directory_above_worktrees(self):
        above = self.base / "above"
        self.git("clone", "--quiet", "--bare", str(self.project), str(above / ".bare"), cwd=self.base)
        self.write(above / ".git", "gitdir: ./.bare\n")
        self.expect("optional", "repository", "one of its worktrees", project=above)

    def test_a_broken_check_does_not_hide_the_others(self):
        with mock.patch.object(check.Checkup, "check_plugin", side_effect=KeyError(SECRET)) as broken:
            broken.__name__ = "check_plugin"
            with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(check, "run", self.run_tool):
                rows = check.Checkup(str(self.project), "", "yes").run()
        self.assertIn(("optional", "plugin", "could not be checked (KeyError)"), [row[:3] for row in rows])
        self.assertIn("instructions", [row[1] for row in rows])


class HostTest(DoctorCase):
    def test_no_remote(self):
        self.git("remote", "remove", "origin")
        self.expect("optional", "pull requests", "git remote add origin")

    def test_forms_of_the_address(self):
        for url in ("git@github.com:me/x.git", "ssh://git@github.com:22/me/x", "https://github.com/me/x", "git@ssh.github.com:me/x"):
            with self.subTest(url):
                self.origin(url)
                self.expect("ok", "pull requests", "github.com")
        for url in (str(self.base), "../other", f"file://{self.base}", "C:/repos/x.git", "C:\\repos\\x.git"):
            with self.subTest(url):
                self.origin(url)
                self.expect("ok", "pull requests", "local path")
        self.origin("git@github.com-work:me/x.git")
        self.expect("optional", "pull requests", "looks like an alias")
        self.origin(f"https://me:p@{SECRET}@github.com/me/x.git")
        self.expect("ok", "pull requests", "github.com")
        self.origin("https://[2001:db8::1]:8443/me/x.git")
        self.expect("optional", "pull requests", "not readable")
        self.origin("git@work:me/x.git")
        self.expect("optional", "pull requests", "`work` looks like an alias")

    def test_gh(self):
        del self.tools["gh"]
        self.expect("optional", "pull requests", "not installed", "gh auth login --hostname github.com")
        self.gh("2.106.0")
        self.expect("optional", "pull requests", "not logged in", "gh auth login --hostname github.com")
        cases = {
            "HTTP 401: Bad credentials": "not logged in",
            "dial tcp: lookup api.github.com: no such host": "did not confirm",
        }
        for error, text in cases.items():
            with self.subTest(error):
                self.gh("2.106.0", {"state": "error", "error": error})
                self.expect("optional", "pull requests", text)
        self.tool("gh", "gh version 2.80.0\n", 1, error="Failed to log in to github.com. The token is invalid.")
        self.expect("optional", "pull requests", "did not confirm")
        self.tool("gh", "gh version 2.80.0\n", 1, error="You are not logged into any GitHub hosts.")
        self.expect("optional", "pull requests", "not logged in")
        self.gh("2.106.0", {"state": "error", "error": "expired", "refreshable": True})
        self.expect("ok", "pull requests")

    def test_gh_does_not_store_a_new_token(self):
        def arguments():
            self.rows()
            return next(call for call in reversed(self.calls) if "auth" in call)

        self.assertIn("--no-refresh", arguments())
        self.gh("2.102.1", {"state": "success"})
        self.assertNotIn("--no-refresh", arguments())
        self.gh("2.40.0")
        self.assertNotIn("--json", arguments())
        self.expect("ok", "pull requests")

    def test_glab(self):
        self.origin("git@gitlab.example.com:me/x.git")
        self.expect("optional", "pull requests", "`glab` is not installed")
        self.glab("Logged in to gitlab.example.com as me")
        self.expect("ok", "pull requests", "gitlab.example.com")
        cases = {
            ("x API call failed: 401 Unauthorized", 1): "not logged in",
            ("x No token provided", 0): "not logged in",
            ("x API call failed: dial tcp: no such host", 1): "did not confirm",
        }
        for (output, code), text in cases.items():
            with self.subTest(output):
                self.glab(output, code)
                self.expect("optional", "pull requests", text)

    def test_glab_without_configuration_is_not_started(self):
        self.origin("git@gitlab.example.com:me/x.git")
        self.glab("Logged in")
        shutil.rmtree(self.home / ".config")
        self.expect("optional", "pull requests", "not logged in")
        self.expect("optional", "pull requests", "did not confirm", GITLAB_ACCESS_TOKEN=SECRET)
        self.origin("https://bitbucket.org/me/x.git")
        self.gh("2.106.0")
        self.expect("optional", "pull requests", "neither", GITLAB_TOKEN=SECRET)
        self.assertEqual([call for call in self.calls if "glab" in call[0]], [])

    def test_host_of_a_company(self):
        self.origin("git@code.example.com:me/x.git")
        self.gh("2.106.0", {"state": "success"}, host="code.example.com")
        self.expect("ok", "pull requests", "`gh` is logged in to code.example.com")
        self.gh("2.106.0")
        self.expect("optional", "pull requests", "gh auth login --hostname code.example.com", "glab auth login")


class PluginTest(DoctorCase):
    def test_version(self):
        self.claude("2.1.334")
        self.expect("fix", "claude code", "2.1.334", "2.1.335", "claude update")
        self.claude("2.1.335")
        self.expect("ok", "claude code")
        manifest = json.loads((self.root / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.write(self.root / ".claude-plugin/plugin.json", {**manifest, "engines": {"claude-code": ">=2.1.340 <3"}})
        self.expect("fix", "claude code", "2.1.340")

    def test_version_of_this_session(self):
        self.tool("session", "2.1.200 (Claude Code)\n", out="[]")
        self.expect("fix", "claude code", "2.1.200", CLAUDE_CODE_EXECPATH="/opt/session")
        self.tool("node", "v22.1.0\n")
        self.expect("ok", "claude code", "2.1.358", CLAUDE_CODE_EXECPATH="/opt/node")

    def test_no_claude_command(self):
        del self.tools["claude"]
        self.expect("optional", "claude code", "/status", "there is no `claude` command")
        self.tool("session", "")
        self.expect("optional", "claude code", "did not answer", CLAUDE_CODE_EXECPATH="/opt/session")
        self.expect("optional", "plugin")

    def test_copies(self):
        elsewhere = self.copy("two", scope="project", projectPath=str(self.base))
        here = self.copy("two", scope="project", projectPath=str(self.project), installPath="/other")
        healthy = {
            "started with --plugin-dir": [],
            "installed": [self.copy()],
            "for the user and for the project": [self.copy(), self.copy(scope="project", projectPath=str(self.project))],
            "another project": [self.copy(), elsewhere, {**elsewhere, "errors": ["broken"]}],
            "switched off": [self.copy(), self.copy("two", enabled=False)],
            "another plugin": [self.copy(), {"id": "toolkit-extra@two", "enabled": True, "scope": "user"}],
            "a session copy": [self.copy(), self.copy("inline", scope="session")],
        }
        for name, plugins in healthy.items():
            with self.subTest(name):
                self.claude("2.1.358", *plugins)
                self.expect("ok", "plugin")
        self.claude("2.1.358", here, self.copy())
        self.expect("fix", "plugin", "enabled twice", "claude plugin disable toolkit@two")

    def test_errors(self):
        self.claude("2.1.358", self.copy(errors=["agents/x.md\nnot found"]))
        self.expect("fix", "plugin", "agents/x.md not found", "claude plugin install toolkit@one --scope user")
        others = {
            "Run `claude update`": {"errorDetails": [{"type": "engine-range-unsatisfied"}]},
            "administrator": {"scope": "managed"},
            "Correct the files": {"scope": "synced"},
        }
        for text, keys in others.items():
            with self.subTest(text):
                self.claude("2.1.358", self.copy(errors=["broken"], **keys))
                self.expect("fix", "plugin", text)

    def test_list_that_cannot_be_read(self):
        self.tool("claude", "2.1.358 (Claude Code)\n", out="oops")
        self.expect("optional", "plugin", "not available")


class HooksTest(DoctorCase):
    def test_files(self):
        self.expect("ok", "hooks", "PreToolUse")
        for name in ("git_guard", "history", "common", "hook"):  # hooks.json names only the last one
            with self.subTest(name):
                file = self.root / f"scripts/{name}.py"
                text = file.read_text(encoding="utf-8")
                file.unlink()
                self.expect("fix", "hooks", f"missing: scripts/{name}.py")
                file.write_text(text, encoding="utf-8")
        (self.root / "scripts/git_guard.py").unlink()
        self.claude("2.1.358", self.copy())
        self.expect("fix", "hooks", "claude plugin uninstall toolkit@one --scope user --keep-data")
        for text in ("{", "[]", '{"hooks": {"Stop": [1]}}'):
            with self.subTest(text):
                self.write(self.root / "hooks/hooks.json", text)
                self.expect("fix", "hooks", "cannot be read")
        (self.root / "hooks/hooks.json").unlink()
        self.expect("fix", "hooks", "is missing")

    def test_any_hook_in_the_file(self):
        hook = {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/scripts/other.py" stop'}
        self.write(self.root / "hooks/hooks.json", {"hooks": {"Stop": [{"hooks": [hook]}]}})
        self.expect("fix", "hooks", "scripts/other.py")
        self.write(self.root / "scripts/other.py", "")
        self.expect("ok", "hooks", "Stop")
        (self.root / "scripts/history.py").unlink()  # only hook.py needs it, and nothing starts that here
        self.expect("ok", "hooks", "Stop")

    def test_disable_all_hooks(self):
        self.settings(self.project, disableAllHooks=True)
        self.expect("fix", "hooks", "work/.claude/settings.json")
        self.settings(self.home, disableAllHooks=False)
        self.expect("ok", "hooks")
        self.claude("2.1.352")
        self.expect("fix", "hooks")
        self.settings(self.project, "settings.local.json", disableAllHooks=False)
        self.expect("ok", "hooks")
        self.write(self.managed, {"disableAllHooks": True})
        self.expect("fix", "hooks", "managed.json")

    def test_only_hooks_of_the_organization(self):
        self.settings(self.home, allowManagedHooksOnly=True)
        self.expect("ok", "hooks")
        self.write(self.managed, {"allowManagedHooksOnly": True})
        self.expect("fix", "hooks", "administrator")
        self.claude("2.1.358", self.copy(requiredByOrganization=True))
        self.expect("ok", "hooks")
        self.claude("2.1.358", self.copy())
        self.write(self.managed, {"allowManagedHooksOnly": True, "enabledPlugins": {"toolkit@one": True}})
        self.settings(self.home, disableAllHooks=True)
        self.expect("ok", "hooks")
        self.write(self.managed, {"disableAllHooks": True, "enabledPlugins": {"toolkit@one": True}})
        self.expect("fix", "hooks", "administrator")

    def test_switched_off_by_the_user(self):
        self.expect("off", "hooks", "git, loop", TOOLKIT_HOOKS_OFF="GIT,loop")
        self.expect("off", "hooks", "confirm, history", TOOLKIT_HOOKS_OFF="confirm history")
        self.expect("off", "hooks", "all", TOOLKIT_HOOKS_OFF="all")
        self.expect("ok", "hooks", TOOLKIT_HOOKS_OFF="")
        rows = [row for row in self.rows(TOOLKIT_HOOKS_OFF="none") if row[1] == "hooks"]
        self.assertEqual([row[0] for row in rows], ["optional", "ok"])
        self.assertIn("no hook with none", rows[0][2])
        self.assertIn("all, git, commands, confirm, ", rows[0][3])

    def test_local_settings_of_a_worktree(self):
        self.git("add", ".")
        self.git("commit", "--quiet", "--message", "first")
        self.git("worktree", "add", "--quiet", str(self.base / "tree"))
        self.settings(self.project, "settings.local.json", disableAllHooks=True)
        self.expect("fix", "hooks", "work/.claude/settings.local.json", project=self.base / "tree")

    def test_home_directory_as_repository(self):
        self.git("init", "--quiet", cwd=self.home)
        self.settings(self.home, "settings.local.json", disableAllHooks=True)
        notes = self.home / "notes"
        notes.mkdir()
        self.expect("ok", "hooks", project=notes)
        self.write(self.home / ".claude/settings.json", "{")
        self.expect("fix", "settings", project=self.home)

    def test_broken_settings(self):
        self.write(self.home / ".claude/settings.json", f'{{"env": "{SECRET}"')
        self.expect("fix", "settings", "settings.json", "/doctor")
        self.write(self.home / ".claude/settings.json", {"permissions": [1], "pluginConfigs": 3, "disableAllHooks": "yes"})
        self.absent("settings")
        self.expect("ok", "hooks")
        self.settings(self.home, disableAllHooks=True)
        file = self.write(self.project / ".claude/settings.json", "[" * 100_000)
        self.expect("fix", "settings")
        self.expect("fix", "hooks")
        file.write_text("")
        self.absent("settings")

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "root reads everything")
    def test_settings_without_permission(self):
        self.settings(self.home, disableAllHooks=True)
        folder = self.settings(self.project).parent
        folder.chmod(0)
        self.addCleanup(folder.chmod, 0o755)
        rows = [row[:2] for row in self.rows()]
        self.assertIn(("fix", "settings"), rows)
        self.assertIn(("fix", "hooks"), rows)

    def test_no_forged_rows(self):
        self.write(self.project / "CLAUDE.md", "Rules")
        self.write(self.project / "a\nfix  git\x1b[31m/AGENTS.md", "Rules")
        self.expect("fix", "instructions", "a?fix  git?[31m")


class CreditsTest(DoctorCase):
    def test_settings(self):
        empty = {"commit": "", "pr": ""}
        cases = (  # of the user, of the project, status
            ({}, {}, "optional"),
            ({"attribution": {"commit": ""}}, {}, "optional"),
            ({"attribution": {"commit": "", "pr": SECRET}}, {}, "optional"),
            ({"attribution": {"sessionUrl": False}}, {}, "optional"),
            ({"attribution": 5}, {}, "optional"),
            ({"attribution": empty}, {"attribution": {"commit": "By Claude"}}, "optional"),
            ({"attribution": {"commit": "x"}, "includeCoAuthoredBy": False}, {}, "optional"),
            ({"attribution": empty}, {}, "ok"),
            ({"attribution": False}, {}, "ok"),
            ({}, {"attribution": empty}, "ok"),
            ({"attribution": {"commit": ""}}, {"attribution": {"pr": ""}}, "ok"),
            ({"includeCoAuthoredBy": False}, {}, "ok"),
        )
        for user, project, status in cases:
            with self.subTest(user=user, project=project):
                self.settings(self.home, **user)
                self.settings(self.project, **project)
                texts = ['"attribution": {"commit": "", "pr": "", "sessionUrl": false}'] if status != "ok" else []
                self.expect(status, "ai credits", *texts)

    def test_hook_is_off(self):
        self.settings(self.home)
        self.absent("ai credits", TOOLKIT_HOOKS_OFF="attribution")
        self.absent("ai credits", TOOLKIT_HOOKS_OFF="all")


class WorkflowsTest(DoctorCase):
    def test_reasons(self):
        self.expect("optional", "workflows", "Pro plan", workflow_tool="no")
        self.settings(self.project, enableWorkflows=False)
        self.expect("off", "workflows", "enableWorkflows", "remove that key", workflow_tool="no")
        self.settings(self.home, "settings.json", permissions={"deny": ["Workflow"]})
        self.expect("off", "workflows", "deny rule", workflow_tool="no")
        self.settings(self.home)
        self.settings(self.project, "settings.local.json", enableWorkflows=True)
        self.expect("optional", "workflows", workflow_tool="no")
        self.settings(self.home, disableWorkflows=True)
        self.expect("off", "workflows", "disableWorkflows", workflow_tool="no")
        self.expect("off", "workflows", "variable", workflow_tool="no", CLAUDE_CODE_DISABLE_WORKFLOWS="1")
        self.expect("ok", "workflows", workflow_tool="yes")


class InstructionsTest(DoctorCase):
    def test_none(self):
        (self.project / "AGENTS.md").unlink()
        self.expect("optional", "instructions", "/toolkit:agents-md")
        self.write(self.home / ".claude/CLAUDE.md", "mine")
        self.expect("optional", "instructions")
        self.write(self.project / "CLAUDE.md", "ours")
        self.expect("ok", "instructions")

    def test_skipped(self):
        for name in ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md", "../CLAUDE.md"):
            with self.subTest(name):
                file = self.write(self.project / name, "Read `@AGENTS.md`\n```\n@AGENTS.md\n```\n")
                self.expect("fix", "instructions", "does not read AGENTS.md", "/toolkit:agents-md")
                file.unlink()

    def test_personal_file_does_not_matter(self):
        self.write(self.home / ".claude/CLAUDE.md", "mine")
        self.git("init", "--quiet", cwd=self.home)
        self.write(self.home / "AGENTS.md", "Rules")
        self.expect("ok", "instructions", project=self.home)

    def test_imported(self):
        forms = {
            "CLAUDE.md": ("@AGENTS.md", "Read @./AGENTS.md, then work."),
            ".claude/CLAUDE.md": ("@../AGENTS.md",),
        }
        for name, texts in forms.items():
            for text in texts:
                with self.subTest(text):
                    file = self.write(self.project / name, text)
                    self.expect("ok", "instructions")
                    file.unlink()
        self.write(self.project / "docs/all.md", "@../AGENTS.md")
        self.write(self.project / "CLAUDE.md", "@docs/all.md")
        self.expect("ok", "instructions")
        self.write(self.project / "docs/all.md", "@../CLAUDE.md")
        self.expect("fix", "instructions")
        (self.project / "CLAUDE.md").unlink()
        (self.project / "CLAUDE.md").symlink_to("AGENTS.md")
        self.expect("ok", "instructions")

    def test_imports_in_code(self):
        healthy = (
            "```npm test``` first\n@AGENTS.md\n\n```sh\nx\n```\n",
            "\n" * 50_000 + "@AGENTS.md",
            "@a.md @b1.md",
        )
        self.write(self.project / "a.md", "@AGENTS.md")
        self.write(self.project / "b1.md", "@b2.md")
        self.write(self.project / "b2.md", "@b3.md")
        self.write(self.project / "b3.md", "@a.md")
        for text in healthy:
            with self.subTest(text[-40:]):
                self.write(self.project / "CLAUDE.md", text)
                self.expect("ok", "instructions")
        for text in ("````\n```\n@AGENTS.md\n```\n````\n", "```\n@AGENTS.md\n", "> ```\n> @AGENTS.md\n> ```"):
            with self.subTest(text):
                self.write(self.project / "CLAUDE.md", text)
                self.expect("fix", "instructions")

    def test_subdirectories_that_cannot_be_listed(self):
        with mock.patch.object(check.Checkup, "git", autospec=True, side_effect=self.no_list(check.Checkup.git)):
            self.expect("optional", "instructions", "not checked")

    @staticmethod
    def no_list(git):
        return lambda checkup, *args: (None, "", "") if args[0] == "ls-files" else git(checkup, *args)

    def test_subdirectory(self):
        self.write(self.project / ".gitignore", "vendor/\n")
        self.write(self.project / "vendor/lib/AGENTS.md", "Rules")
        self.write(self.project / "api/AGENTS.md", "Rules")
        self.expect("ok", "instructions")
        self.write(self.project / "CLAUDE.md", "@AGENTS.md")
        self.expect("fix", "instructions", "does not read api/AGENTS.md, because")
        self.write(self.project / "api/CLAUDE.md", "@AGENTS.md")
        self.expect("ok", "instructions")
        (self.project / "CLAUDE.md").unlink()
        self.write(self.project / "api/CLAUDE.md", "Rules")
        self.expect("fix", "instructions", "api/AGENTS.md")

    def test_session_in_a_subdirectory(self):
        self.write(self.project / "api/CLAUDE.md", "Rules")
        self.expect("fix", "instructions", "does not read AGENTS.md", project=self.project / "api")

    def test_choice_of_the_user(self):
        def choose(mode, folder=self.home):
            self.settings(folder, pluginConfigs={"cc-plugin-agents-md@builtin": {"options": {"instructionFiles": mode}}})

        self.write(self.project / "CLAUDE.md", "Rules")
        choose("claude-md-and-agents-md")
        self.expect("ok", "instructions")
        choose("claude-md")
        self.expect("off", "instructions", "/config")
        (self.project / "CLAUDE.md").unlink()
        self.expect("off", "instructions", "AGENTS.md")
        self.settings(self.home, enabledPlugins={"cc-plugin-agents-md@builtin": False})
        self.expect("off", "instructions", "/plugin")
        self.settings(self.home, claudeMdExcludes=["**/AGENTS.md"])
        self.expect("ok", "instructions", "claudeMdExcludes")
        self.expect("off", "instructions", "remove the variable", CLAUDE_CODE_DISABLE_CLAUDE_MDS="1")
        choose("managed-only")
        self.expect("off", "instructions", "managed-only")
        self.write(self.project / "CLAUDE.md", "Rules")
        choose("claude-md-or-agents-md")
        choose("claude-md", self.project)
        self.expect("fix", "instructions")


class RestTest(DoctorCase):
    def test_reading(self):
        self.settings(self.home, permissions={"allow": ["Read(~/other/**)", "Read(src/**)", "Bash(ls)", 5]})
        self.expect("optional", "reading", f'"Read(/{self.root}/**)"')
        self.settings(self.home, permissions={"allow": ["Read(**)", "Read(*)"]})
        self.expect("optional", "reading")
        for rule in ("Read", "Read(//**)", "Read(~/../plugin/**)"):
            with self.subTest(rule):
                self.settings(self.project, permissions={"allow": [rule]})
                self.expect("ok", "reading")

    def test_reading_from_the_cache(self):
        cached = self.home / ".claude/plugins/cache/shop/toolkit/1.0.0"
        shutil.copytree(self.root, cached)
        self.root = cached
        self.expect("optional", "reading", '"Read(~/.claude/plugins/cache/shop/**)"', "~/.claude/settings.json")

    def test_secret_files(self):
        for rules in ([], ["Bash(cat .env)", "Edit(.env)"], ["Read(!.env)"], ["Read(//**/*.pem)"], ["Read(environment)"],
                      ["Read(.env.*)"], ["Read(**/.env.example)", "Read(//**/.env.local)"], ["Read(secrets/**)"],
                      ["Read(config/.env)"], ["Read(~/.env)", "Read(./.env)"]):
            with self.subTest(rules):
                self.settings(self.home, permissions={"deny": rules})
                self.expect("optional", "secret files", '"Read(//**/.env)"', "`permissions.deny`", "Symfony")
        for rule in ("Read", "Read(.env)", "Read(**/.env)", "Read(.env*)", "Read(//**/.env)", "Read(~/**/.env)", "Read(**)",
                     "Read(//**)"):
            with self.subTest(rule):
                self.settings(self.project, permissions={"deny": [rule]})
                self.expect("ok", "secret files")

    def test_secret_files_name_the_whole_list(self):
        self.settings(self.home, permissions={"deny": []})
        address = "https://robertgontarski.github.io/toolkit/reference/settings/#keep-claude-from-reading-secrets"
        self.expect("optional", "secret files", address)

    def test_loops(self):
        plan = str(self.project / "docs/plans/x.md")
        loop = self.write(self.data / "loops/abc.json", {"plan": plan, "turns": 3})
        self.expect("ok", "loop", "another session")
        self.expect("ok", "loop", "this session", CLAUDE_CODE_SESSION_ID="abc")
        os.utime(loop, (1_700_000_000, 1_700_000_000))
        self.expect("optional", "loop", "docs/plans/x.md", "2023-11-1", "claude --resume abc", str(loop))
        (self.data / "loops/gone.json").symlink_to("nowhere")
        for text in ("{", "[]", "{}", '{"plan": 5}', '{"plan": "a\\u0000b"}', "[" * 100_000):
            with self.subTest(text[:20]):
                self.write(loop, text)
                os.utime(loop, (1_700_000_000, 1_700_000_000))
                self.expect("optional", "loop", "does not name")
        self.write(loop, {"plan": str(self.base / "other/plan.md"), "root": str(self.base / "other")})
        self.absent("loop")
        self.write(loop, {"plan": str(self.base / "other/plan.md"), "root": str(self.project)})
        self.expect("ok", "loop", "other/plan.md")
        shutil.rmtree(self.data)
        self.absent("loop")

    def test_output(self):
        rows = [("fix", "git", "not found", "Install it."), ("ok", "python", "3.12", "")]
        with mock.patch.object(check.Checkup, "run", return_value=rows), contextlib.redirect_stdout(io.StringIO()) as out:
            with mock.patch.object(sys, "argv", ["check.py", "--workflow-tool", "yes"]), mock.patch.object(os, "chdir"):
                check.main()
        self.assertEqual(
            out.getvalue(),
            "fix       git            not found\n                         -> Install it.\nok        python         3.12\n",
        )


if __name__ == "__main__":
    unittest.main()
