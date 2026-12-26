"""Tests of the edit guard. Every rule has edits it must stop and similar ones it must let through.

The guard only reads the events in these tables, nothing writes to the files they name.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "plugins/toolkit"
HOOK = PLUGIN / "scripts/hook.py"
HOOKS = ("git", "commands", "confirm", "attribution", "edit", "format", "ide", "review", "session", "context")
HOOKS += ("history", "loop")

# Built from parts, so that no scanner takes this file for a leak.
AWS_KEY = "AKIA" + "Q3EGRT7LUYH2WPSD"
GITHUB_TOKEN = "ghp" + "_" + "a8Kd02mVx7QpLr5TzW3nYc6HsJ9bGf4EuRi1"
SECRET = "hunter2" + "hunter2"
KEY_BEGIN, KEY_END = "-----BEGIN " + "PRIVATE KEY-----", "-----END " + "PRIVATE KEY-----"
KEY_HEAD = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC"  # the same in every RSA key of one size


class HookCase(unittest.TestCase):
    """Runs the hook with an event. `repo` is on the branch `feature`, `main` on the branch `main` with one commit.

    The guards change nothing, so all tests of a class share the repositories.
    """

    only = ("edit",)  # the hooks that may answer

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name).resolve()
        cls.env = {
            name: value for name, value in os.environ.items() if not name.startswith(("GIT_", "TOOLKIT_", "CLAUDE_"))
        }
        cls.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", CLAUDE_PLUGIN_DATA=str(cls.base / "data"))
        cls.env["TOOLKIT_HOOKS_OFF"] = ",".join(name for name in HOOKS if name not in cls.only)
        cls.main = cls.new_repo("main")
        cls.repo = cls.new_repo("work", branch="feature")

    @classmethod
    def git(cls, *args, cwd):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *identity, *args], cwd=cwd, env=cls.env, check=True, capture_output=True)

    @classmethod
    def new_repo(cls, name, branch="main", files=None):
        root = cls.base / name
        root.mkdir(parents=True)
        cls.git("init", "--quiet", f"--initial-branch={branch}", cwd=root)
        cls.write(root, {"app.py": "one\n", **(files or {})})
        cls.git("add", "--all", cwd=root)
        cls.git("commit", "--quiet", "--message", "first", cwd=root)
        return root

    @staticmethod
    def write(root, files):
        for name, text in files.items():
            path = Path(root, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def run_hook(self, event, **env):
        """Return the output of the hook as a dictionary, empty when it said nothing."""
        env = {"CLAUDE_PROJECT_DIR": str(event["cwd"]), **self.env, **env}
        done = subprocess.run(
            [sys.executable, "-B", str(HOOK)],
            input=json.dumps(event), cwd=event["cwd"], env=env, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual((done.returncode, done.stderr), (0, ""), event)
        return json.loads(done.stdout) if done.stdout else {}

    def decide(self, tool, given, cwd=None, agent=None, **env):
        """Return the decision ("deny", "ask" or None) and its reason."""
        event = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": given, "cwd": str(cwd or self.repo)}
        if agent:
            event.update(agent_id="a1", agent_type=agent)
        output = self.run_hook(event, **env).get("hookSpecificOutput", {})
        return output.get("permissionDecision"), output.get("permissionDecisionReason", "")


class EditCase(HookCase):
    def edit(self, path, text="x\n", **options):
        root = Path(options.get("cwd") or self.repo)
        return self.decide("Write", {"file_path": str(root / path), "content": text}, **options)

    def check(self, table, reason="", **options):
        """`table` maps a path to the decision, or to (decision, words of the reason)."""
        for path, expected in table.items():
            with self.subTest(path=path):
                expected, words = expected if isinstance(expected, tuple) else (expected, reason)
                decision, text = self.edit(path, **options)
                self.assertEqual(decision, expected, text)
                if expected:
                    self.assertIn(words, text)
                    self.assertIn(Path(path).name, text)


class PrivateFilesTest(EditCase):
    def test_private_files_are_denied(self):
        self.check(
            {
                ".env": ("deny", "real settings"),
                ".ENV": ("deny", "real settings"),
                "app/.env": ("deny", "real settings"),
                "e2e/.env": ("deny", "real settings"),
                ".env.local": ("deny", "real settings"),
                ".env.production": ("deny", "real settings"),
                ".env.prod": ("deny", "real settings"),
                ".env.staging": ("deny", "real settings"),
                ".env.live": ("deny", "real settings"),
                ".env.production.local": ("deny", "real settings"),
                ".env.development.local": ("deny", "real settings"),
                "id_rsa": ("deny", "private"),
                "keys/id_ed25519": ("deny", "private"),
                "server.pem": ("deny", "private"),
                "Server.KEY": ("deny", "private"),
                "app.p12": ("deny", "private"),
                "ios-dist.p12": ("deny", "private"),
                "certs/apns-dist.key": ("deny", "private"),
                "certs/apns-dist.pem": ("deny", "private"),
                "release.jks": ("deny", "private"),
                "credentials.json": ("deny", "private"),
                "config/client_secret_1.json": ("deny", "private"),
                "service-account-prod.json": ("deny", "private"),
                "service-account.test.json": ("deny", "private"),
                ".github/id_rsa": ("deny", "private"),
                ".htpasswd": ("deny", "private"),
                ".aws/credentials": ("deny", "private"),
                "config/secrets.xml": ("deny", "private"),
                "secrets.ini": ("deny", "private"),
                "deploy/secrets.env": ("deny", "private"),
                ".netrc": ("deny", "private"),
                ".pgpass": ("deny", "private"),
                "secrets/readme.txt": ("deny", "secrets"),
                "secrets/prod.yml": ("deny", "secrets"),
                "packages/secrets/db.json": ("deny", "secrets"),
                "config/.secrets/db.txt": ("deny", "secrets"),
                "tests/.secrets/db.txt": ("deny", "secrets"),
                ".secrets/load.py": ("deny", "secrets"),
                "config/secrets/prod/prod.DATABASE_URL.a1.php": ("deny", "secrets"),
                ".git/config": ("deny", "git commands"),
                ".git/hooks/pre-commit": ("deny", "git commands"),
            }
        )

    def test_similar_files_pass(self):
        self.check(
            dict.fromkeys(
                (
                    ".env.example", ".env.dist", ".env.sample", ".env.template", ".env.test", ".env.testing",
                    ".env.test.local", ".env.local.example", ".env.development", "env.py", "environment.ts",
                    "id_rsa.pub", "keys.py", "src/key.ts", "credentials.py", "src/credentials_form.tsx",
                    "src/secrets.py", "docs/secrets.md", "src/credentials.ts", "bin/secrets", "scripts/credentials",
                    "tests/fixtures/credentials.xml", ".gitignore", ".github/workflows/ci.yml", "src/git/client.py",
                    "tests/fixtures/credentials.json", "tests/ca.pem", "locales/en.key",
                    "config/service-account.example.json", "client_secrets.sample.json", "server.example.key",
                    ".github/workflows/secrets.yml", "credentials.dist.yml", "service-account.json.dist",
                )
            )
        )

    def test_the_code_of_a_feature_called_secrets(self):
        self.check(
            dict.fromkeys(
                (
                    "internal/secrets/vault.go", "src/main/java/com/acme/secrets/SecretService.java",
                    "app/Secrets/Vault.php", "app/secrets/__init__.py", "src/components/secrets/SecretList.tsx",
                    "app/api/secrets/route.ts", "terraform/modules/secrets/main.tf", "docs/secrets/rotation.md",
                    "tests/secrets/test_vault.py", "internal/config/secrets/load.go",
                    "packages/secrets/package.json", "crates/secrets/Cargo.toml", "pkg/secrets/go.mod",
                    "src/secrets/index.mts", "src/components/secrets/SecretList.module.css",
                    "templates/secrets/index.html.twig", "proto/secrets/v1/secrets.proto",
                    ".github/actions/secrets/action.yml", "src/Config/Secrets/SecretLoader.php",
                )
            )
        )

    def test_samples_for_tests(self):
        self.check(
            dict.fromkeys(
                ("tests/data/.env", "src/test/resources/.env.local", "testdata/keys/id_rsa", "tests/secrets/db.json"),
                "ask",
            ),
            reason="A sample for a test",
        )
        self.assertEqual(self.edit("tests/data/.env", agent="toolkit:developer")[0], "deny")
        self.check(dict.fromkeys(("testdata/access.log", "tests/fixtures/broken.log", "src/test/resources/a.log")))

    def test_directories_above_make_no_sample_outside_of_a_project(self):
        shop = self.base / "elsewhere/examples/shop"
        private = (".env", "id_rsa", "credentials.json", "app.log", "secrets/db.yml")
        self.check({str(shop / name): "deny" for name in private})
        self.assertEqual(self.edit(shop / "db.py", f'password = "{SECRET}"')[0], "ask")
        self.assertIsNone(self.edit(shop / "db.py")[0])

    def test_an_env_file_that_git_tracks(self):
        root = self.new_repo("defaults", branch="feature", files={".env": "A=1\n", "a/.env": "A=1\n"})
        for path in (".env", "a/.env"):
            decision, reason = self.edit(path, cwd=root)
            self.assertEqual(decision, "ask")
            self.assertIn("tracked by git", reason)
        self.assertIn("Report it", self.edit(".env", cwd=root, agent="toolkit:developer")[1])
        self.write(root, {".gitignore": ".env\n", "web/.env": "A=1\n"})
        self.assertEqual(self.edit(".env", cwd=root)[0], "ask")
        self.check(dict.fromkeys(("web/.env", "new/.env", "[ab]/.env", ".env.local"), "deny"), cwd=root)
        self.git("switch", "--quiet", "-c", "main", cwd=root)
        self.assertIn("protected branch", self.edit(".env", cwd=root)[1])

    def test_the_template_is_named_when_it_exists(self):
        self.assertIn("Give the user the lines", self.edit("api/.env")[1])
        self.write(self.repo, {"api/.env.dist": "A=\n"})
        self.assertIn("`.env.dist` next to it", self.edit("api/.env")[1])

    def test_the_target_of_a_link_counts(self):
        self.write(self.repo, {".env": "A=1\n"})
        self.addCleanup((self.repo / ".env").unlink)
        for link, target in {"settings.txt": ".env", "conf": ".git"}.items():
            (self.repo / link).symlink_to(target)
            self.addCleanup((self.repo / link).unlink)
        self.assertEqual(self.edit("settings.txt")[0], "deny")
        self.assertEqual(self.edit("conf/config")[0], "deny")
        self.assertEqual(self.edit("src/../.env")[0], "deny")

    def test_a_link_called_secrets(self):
        self.write(self.repo, {"shared/vault/db.yml": ""})
        (self.repo / "secrets").symlink_to("shared/vault")
        self.addCleanup((self.repo / "secrets").unlink)
        self.assertEqual(self.edit("secrets/db.yml")[0], "deny")
        self.assertIsNone(self.edit("shared/vault/db.yml")[0])

    def test_records_of_the_plugin(self):
        for name in ("approvals/s.json", "reviews/plans.json", "loops/s.json"):
            with self.subTest(name):
                decision, reason = self.edit(self.base / "data" / name)
                self.assertEqual(decision, "deny", reason)
                self.assertIn("hooks", reason)
        self.assertIsNone(self.edit(self.base / "data/history/s.recap.md")[0])

    def test_a_refusal_says_to_stop(self):
        for path in (".env", "node_modules/a/index.js"):
            self.assertIn("Do not try another way", self.edit(path)[1])


class ProtectedBranchTest(EditCase):
    def stand_in(self, name, script):
        """Return a PATH that begins with another git. It hands on what `script` does not answer."""
        folder = self.base / name
        self.write(folder, {"git": f'#!/bin/sh\n{script}\nexec {shutil.which("git")} "$@"\n'})
        (folder / "git").chmod(0o755)
        return f"{folder}{os.pathsep}{os.environ['PATH']}"

    def test_files_of_the_project_are_denied(self):
        self.check(
            dict.fromkeys(("app.py", "src/new.py", "docs/guide.md", "docs/README.md", ".claude/notes.md"), "deny"),
            reason="`git switch -c <name>`",
            cwd=self.main,
        )
        decision, reason = self.decide("NotebookEdit", {"notebook_path": "n.ipynb", "new_source": "x"}, cwd=self.main)
        self.assertEqual(decision, "deny")
        self.assertIn("`main`", reason)
        self.assertIn("AskUserQuestion", reason)
        self.assertNotIn("Do not try another way", reason)

    def test_what_may_change_on_a_protected_branch(self):
        self.write(self.main, {".git/info/exclude": "/notes/\n*.tmp\n"})
        self.check(
            dict.fromkeys(
                ("README.md", "readme", "README.pl.md", "CHANGELOG.md", "CONTRIBUTING.md", "changelog.rst")
                + ("LICENSE", "LICENCE", "LICENSE-MIT", "LICENSE.md", ".gitignore")
                + ("README.rdoc", "README.zh_CN", "CHANGELOG.mdx", "LICENSE.MIT")
                + (".gitattributes", "docs/plans/export.md", "notes/today.md", "src/a.tmp")
            ),
            cwd=self.main,
        )
        self.check(
            dict.fromkeys(
                ("license_check.py", "licenses.go", "readme_gen.py", "changelog.js", "README.md.py", "readme.sh"),
                "deny",
            ),
            reason="protected branch",
            cwd=self.main,
        )

    def test_the_branch_of_the_file_counts(self):
        decision, reason = self.edit(self.main / "app.py", cwd=self.repo)
        self.assertEqual(decision, "deny")
        self.assertIn(f"git -C {self.main} switch -c", reason)
        self.assertIsNone(self.edit(self.repo / "app.py", cwd=self.main)[0])
        self.assertIsNone(self.edit(self.base / "scratch.txt", cwd=self.main)[0])
        self.assertIsNone(self.edit("../scratch.txt", cwd=self.main)[0])

    def test_the_command_can_be_run_as_it_stands(self):
        root = self.new_repo("my projects/kunde ä")
        self.assertIn(f"git -C '{root}' switch -c", self.edit(root / "a b.php", cwd=self.repo)[1])

    def test_what_claude_code_writes_itself(self):
        home = self.base / "home"
        own = ("plans/quiet-river.md", "projects/-a/memory/MEMORY.md", "CLAUDE.md", "plugins/data/x/history/s.md")
        for name in ("home", "home/.claude"):
            self.new_repo(name)
            for path in own:
                with self.subTest(repository=name, path=path):
                    self.assertIsNone(self.edit(home / ".claude" / path, HOME=str(home))[0])
            self.assertEqual(self.edit(home / ".claude/notes.md", HOME=str(home))[0], "deny")
        self.assertEqual(self.edit(home / ".claude/plans/.env", HOME=str(home))[0], "deny")
        moved = self.new_repo("settings of claude")
        self.assertEqual(self.edit(moved / own[0])[0], "deny")
        self.assertIsNone(self.edit(moved / own[0], CLAUDE_CONFIG_DIR=str(moved))[0])

    def test_a_bare_repository_with_worktrees(self):
        project = self.base / "bare"
        self.git("clone", "--quiet", "--bare", str(self.main), str(project / ".bare"), cwd=self.base)
        self.write(project, {".git": "gitdir: ./.bare\n"})
        self.git("worktree", "add", "--quiet", str(project / "main"), "main", cwd=project)
        self.git("worktree", "add", "--quiet", "-b", "side", str(project / "side"), "main", cwd=project)
        self.assertIsNone(self.edit("notes.md", cwd=project)[0])
        self.assertIsNone(self.edit("side/a.py", cwd=project)[0])
        self.assertEqual(self.edit("main/a.py", cwd=project)[0], "deny")

    def test_a_repository_of_another_user(self):
        other = {"GIT_TEST_ASSUME_DIFFERENT_OWNER": "1"}
        self.assertEqual(self.edit("app.py", cwd=self.main, **other)[0], "deny")
        self.assertIsNone(self.edit("app.py", **other)[0])
        self.git("clone", "--quiet", str(self.new_repo("theirs", branch="develop")), "of-others", cwd=self.base)
        decision, reason = self.edit("app.py", cwd=self.base / "of-others", **other)
        self.assertEqual(decision, "ask")
        self.assertIn("git gave no answer", reason)

    @unittest.skipIf(os.name == "nt", "the stand-in is a shell script")
    def test_git_that_does_not_answer(self):
        slow = self.stand_in("slow", 'case "$*" in *check-ignore*) exec sleep 20;; esac')
        (self.base / "nothing").mkdir()
        for path in (slow, str(self.base / "nothing")):
            with self.subTest(PATH=path):
                decision, reason = self.edit("yarn.lock", f'{{ token: "{SECRET}" }}', cwd=self.main, PATH=path)
                self.assertEqual(decision, "ask")
                for words in ("git gave no answer", "lock file", "password or token"):
                    self.assertIn(words, reason)
        self.assertEqual(self.edit("node_modules/a.js", cwd=self.main, PATH=path)[0], "deny")
        self.assertIsNone(self.edit("app.py", PATH=path)[0])

    def test_branches_in_one_file(self):
        packed = self.new_repo("packed")
        self.git("pack-refs", "--all", cwd=packed)
        self.assertFalse((packed / ".git/refs/heads/main").exists())
        self.assertEqual(self.edit("app.py", cwd=packed)[0], "deny")

    def test_worktrees(self):
        tree, protected = self.base / "tree", self.base / "protected"
        self.git("worktree", "add", "--quiet", "-b", "side", str(tree), cwd=self.main)
        self.git("worktree", "add", "--quiet", "--force", str(protected), "main", cwd=self.main)
        self.assertIsNone(self.edit("app.py", cwd=tree)[0])
        self.assertEqual(self.edit("app.py", cwd=protected)[0], "deny")

    def test_no_branch_to_protect(self):
        empty, detached = self.base / "empty", self.new_repo("detached")
        empty.mkdir()
        self.git("init", "--quiet", "--initial-branch=main", cwd=empty)
        self.git("switch", "--quiet", "--detach", cwd=detached)
        self.assertIsNone(self.edit("app.py", cwd=empty)[0])
        self.assertIsNone(self.edit("app.py", cwd=detached)[0])

    def test_which_branches_are_protected(self):
        origin = self.new_repo("origin", branch="develop")
        self.git("clone", "--quiet", str(origin), "clone", cwd=self.base)
        clone = self.base / "clone"
        self.assertIn("`develop`", self.edit("app.py", cwd=clone)[1])
        self.git("switch", "--quiet", "-c", "feature/develop", cwd=clone)
        self.assertIsNone(self.edit("app.py", cwd=clone)[0])
        self.git("switch", "--quiet", "-c", "trunk", cwd=clone)
        self.assertIsNone(self.edit("app.py", cwd=clone)[0])

        settings, more = self.base / "gitconfig", self.base / "more"
        more.write_text("[init]\n\tdefaultBranch = trunk\n", encoding="utf-8")
        settings.write_text(f"[include]\n\tpath = {more}\n", encoding="utf-8")
        for file in (more, settings):
            with self.subTest(file.name):
                self.assertEqual(self.edit("app.py", cwd=clone, GIT_CONFIG_GLOBAL=str(file))[0], "deny")

    def test_the_variable_replaces_the_list(self):
        table = {
            (self.main, "release"): None,
            (self.main, ""): None,
            (self.repo, "main, feat*"): "deny",
            (self.repo, "main"): None,
        }
        for (root, value), expected in table.items():
            with self.subTest(root=root.name, value=value):
                decision = self.edit("app.py", cwd=root, TOOLKIT_PROTECTED_BRANCHES=value)[0]
                self.assertEqual(decision, expected)


class MadeFilesTest(EditCase):
    def test_files_that_a_tool_makes_are_denied(self):
        self.write(self.repo, {"php/composer.json": "{}", "env/pyvenv.cfg": "", ".gitignore": "dist/\n/target\n"})
        self.addCleanup((self.repo / ".gitignore").unlink)
        self.check(
            {
                "node_modules/a/index.js": ("deny", "package"),
                "web/node_modules/a/index.js": ("deny", "package"),
                "node_modules/a/package-lock.json": ("deny", "package"),
                "php/vendor/a/b.php": ("deny", "package"),
                ".venv/lib/a.py": ("deny", "package"),
                "env/lib/a.py": ("deny", "virtual environment"),
                ".bundle/config": ("deny", "package"),
                ".terraform/providers/a": ("deny", "package"),
                ".next/server/a.js": ("deny", "build output"),
                "web/.nuxt/a.js": ("deny", "build output"),
                "dist/app.js": ("deny", "git ignores"),
                "target/debug/a.txt": ("deny", "git ignores"),
                "static/app.min.js": ("deny", "minified"),
                "static/app.min.css": ("deny", "minified"),
                "static/app.bundle.js": ("deny", "bundled"),
                "src/api.gen.ts": ("deny", "generated"),
                "src/api.generated.d.ts": ("deny", "generated"),
                "api/user.pb.go": ("deny", "generated"),
                "api/user_pb.js": ("deny", "generated"),
                "api/user_pb.ts": ("deny", "generated"),
                "api/user_pb2.py": ("deny", "generated"),
                "api/user_pb2_grpc.py": ("deny", "generated"),
                "api/user.pb.gw.go": ("deny", "generated"),
                "api/v1/user.pb.validate.go": ("deny", "generated"),
                "internal/wire_gen.go": ("deny", "generated"),
                "api/zz_generated.deepcopy.go": ("deny", "generated"),
                "src/__pycache__/a.txt": ("deny", "cache"),
                "lib/a.so": ("deny", "binary"),
                "backup.tar.gz": ("deny", "binary"),
                "img/Logo.PNG": ("deny", "binary"),
                "fonts/a.woff2": ("deny", "binary"),
                "design/a.sketch": ("deny", "binary"),
                "data/app.sqlite3": ("deny", "database"),
                "infra/terraform.tfstate": ("deny", "Terraform"),
                "app.log": ("deny", "running program"),
                "server.pid": ("deny", "running program"),
            }
        )

    def test_similar_files_pass(self):
        self.write(self.repo, {"build/release.py": "x\n"})
        self.check(
            dict.fromkeys(
                (
                    "vendor/assets/app.js", "build/release.py", "out/readme.txt", "src/target/list.ts", "coverage/a.py",
                    "src/node_modules.ts", "src/generated.ts", "src/gen/api.ts", "buf.gen.yaml", "src/admin.js",
                    "buf.gen.go.yaml", "buf.gen.ts.yml", "src/pb2.py", "cmd/gen.go",
                    "logo.svg", "src/log.ts", "docs/changelog.md", "src/venv/create.py", "db/schema.sql", "main.tf",
                )
            )
        )

    def test_generated_code_says_so(self):
        header = "// Code generated by mockgen. DO NOT EDIT.\n"
        self.write(self.repo, {
            "mocks/db.go": f"//go:build test\n\n{header}package mocks\n",
            "cmd/print.go": f'package main\n\nconst header = "{header.strip()}"\n',
            "testdata/golden.go": header,
            "mocks/long.go": f"/*\n{'The licence. ' * 500}\n*/\n{header}package mocks\n",
            "cmd/write.go": f"package main\n\nconst file = `\n{header}\npackage {{{{.Name}}}}\n`\n",
        })
        self.check(dict.fromkeys(("mocks/db.go", "mocks/long.go"), "deny"), reason="generated")
        self.check(dict.fromkeys(("cmd/print.go", "cmd/write.go", "testdata/golden.go")))

    def test_only_directories_below_the_repository_count(self):
        inside = self.new_repo("node_modules/build/app", branch="feature")
        self.assertIsNone(self.edit("src/a.js", cwd=inside)[0])
        self.assertEqual(self.edit("node_modules/a.js", cwd=inside)[0], "deny")

    def test_a_repository_among_the_packages(self):
        package = self.new_repo("work/node_modules/linked", branch="feature")
        self.assertEqual(self.edit(package / "a.js")[0], "deny")
        self.assertIsNone(self.edit("a.js", cwd=package)[0])


class SensitiveFilesTest(EditCase):
    TABLE = {
        "composer.lock": ("ask", "lock file"),
        "web/package-lock.json": ("ask", "lock file"),
        "yarn.lock": ("ask", "lock file"),
        "bun.lock": ("ask", "lock file"),
        "Cargo.lock": ("ask", "lock file"),
        "go.sum": ("ask", "lock file"),
        "symfony.lock": ("ask", "lock file"),
        "deploy/Chart.lock": ("ask", "lock file"),
        "pixi.lock": ("ask", "lock file"),
        ".npmrc": ("ask", "registry"),
        ".pypirc": ("ask", "registry"),
        ".claude/settings.json": ("ask", "hooks"),
        ".claude/settings.local.json": ("ask", "hooks"),
        ".claude/hooks/check.sh": ("ask", "how Claude works"),
        ".claude/agents/a.md": ("ask", "how Claude works"),
        "sub/.claude/skills/a/SKILL.md": ("ask", "how Claude works"),
        ".claude/rules/a.md": ("ask", "how Claude works"),
        ".claude/commands/a.md": ("ask", "how Claude works"),
        ".Claude/settings.json": ("ask", "hooks"),
        ".CLAUDE/hooks/x.sh": ("ask", "how Claude works"),
        ".mcp.json": ("ask", "MCP servers"),
        "phinx.yml": ("ask", "database"),
    }

    def test_the_user_decides(self):
        self.check(self.TABLE)

    def test_similar_files_pass(self):
        self.check(
            dict.fromkeys(
                (
                    "package.json", "src/lock.ts", "docs/yarn.lock.md", "phinx.yml.dist", ".claude/notes.md",
                    ".claude/worktrees/a/src/a.py", "skills/a/SKILL.md", "src/settings.json", "go.mod",
                )
            )
        )

    def test_a_link_counts_by_its_own_name_too(self):
        self.write(self.repo, {"shared/skills/a/SKILL.md": "", "shared/settings.json": "{}", "shared/env": ""})
        links = {
            ".claude/skills": ("../shared/skills", "a/SKILL.md", "how Claude works"),
            ".claude/settings.json": ("../shared/settings.json", "", "hooks"),
            "web/.npmrc": ("../shared/env", "", "registry"),
        }
        for link, (target, below, words) in links.items():
            with self.subTest(link):
                (self.repo / link).parent.mkdir(exist_ok=True)
                (self.repo / link).symlink_to(target)
                self.addCleanup((self.repo / link).unlink)
                decision, reason = self.edit(Path(link, below))
                self.assertEqual(decision, "ask")
                self.assertIn(words, reason)
        self.assertIsNone(self.edit("shared/env")[0])

    def test_an_agent_of_the_plugin_reports(self):
        for path, (_, words) in list(self.TABLE.items())[::5]:
            with self.subTest(path):
                decision, reason = self.edit(path, agent="toolkit:developer")
                self.assertEqual(decision, "deny")
                self.assertIn(words, reason)
                self.assertIn("Report it as a decision", reason)
                self.assertEqual(self.edit(path, agent="other:developer")[0], "ask")
        self.assertIsNone(self.edit("src/a.py", agent="toolkit:developer")[0])


class SecretsTest(EditCase):
    def check_text(self, texts, expected, path="src/a.txt", words=""):
        for text in texts:
            with self.subTest(text=text):
                decision, reason = self.edit(path, text)
                self.assertEqual(decision, expected, reason)
                self.assertNotIn(SECRET, reason)
                if expected:
                    self.assertIn(words, reason)

    def test_known_formats(self):
        decision, reason = self.edit("src/a.py", f"import os\n\nkey = '{AWS_KEY}'\ntoken = '{GITHUB_TOKEN}'\n")
        self.assertEqual(decision, "ask")
        self.assertIn("AWS access key in line 3", reason)
        self.assertIn("GitHub token in line 4", reason)
        self.assertNotIn(AWS_KEY, reason)
        self.assertNotIn(GITHUB_TOKEN, reason)

    def test_every_way_to_write(self):
        path, line = str(self.repo / "app.py"), f'password = "{SECRET}"'
        for tool, given in {
            "Edit": {"file_path": path, "old_string": "one", "new_string": line},
            "Write": {"file_path": path, "content": line},
            "NotebookEdit": {"notebook_path": path, "new_source": line},
        }.items():
            with self.subTest(tool):
                self.assertEqual(self.decide(tool, given)[0], "ask")

    def test_passwords_in_quotes(self):
        self.check_text(
            (
                f"password = '{SECRET}'",
                f"'password' => '{SECRET}',",
                f"$config['db']['password'] = '{SECRET}';",
                f'{{\n  "password": "{SECRET}"\n}}',
                f'"db_password" : "{SECRET}"',
                f'const c = {{ "api_key": "{SECRET}" }};',
                f"const c = {{ apiKey: `{SECRET}` }};",
                f'password := "{SECRET}"',
                f'password:="{SECRET}"',
                f'PASSWD="{SECRET}"',
                f'client_secret: "{SECRET}"',
                f'accessToken = "{SECRET}"',
                f"auth_token='{SECRET}'",
                f'SECRET_KEY = "{SECRET}"',
                f'password: str = "{SECRET}"',
                f'const token: string = "{SECRET}";',
                f'$password = getenv("DB_PASS");\n$token = "{SECRET}";',
                f'var password string = "{SECRET}"',
                f'const apiKey string = "{SECRET}"',
                f"defaultToken string = `{SECRET}`",
                f'const API_KEY: &str = "{SECRET}";',
                f"let password: &'static str = \"{SECRET}\";",
                f'const char password[] = "{SECRET}";',
            ),
            "ask",
            words="password or token",
        )

    def test_what_secrets_look_like(self):
        values = ("Passw0rd!", "S3cret" + "!pass", "p@ssw0rd123", "Tr0ub4dor&3", "q1w2e3r4t5", "12345678", "1234-5678")
        values += ("3f2504e0-4f89-41d3-9a0c-0305e82c3301", "aB3/xY9z+Kk0Q==", "xK9-mQ2-pL7", "AB12-CD34-EF56")
        values += ("Passw0rd-2024", "dev_Kx82mPq1", "kqzvbnmt" + "rwpxhgfd")
        values += ("Admin" + "@1234", "Welcome" + "@2024", "Company" + "#2024", "Pass" + "@word1", "acme" + "&prod99")
        self.check_text([f"token = '{value}'" for value in values], "ask")

    def test_values_that_are_no_secret(self):
        self.check_text(
            (
                'password = "${DB_PASS}"',
                'password = "$DB_PASSWORD"',
                '"password": "%env(DB_PASSWORD)%"',
                'password = os.environ["DB_PASSWORD_2"]',
                'secret := os.Getenv("APP_SECRET_2")',
                "token: '{{secrets.TOKEN_2}}'",
                'token = f"{prefix2}"',
                'token = "<your token 2>"',
                'password = "your-password-123"',
                'password = "********"',
                "interface U {\n  password: string;\n}",
                '"password": "varchar(255)"',
                '"token": "char(64)[]"',
                'token: "X-CSRF-TOKEN"',
                '"password": "String!"',
                "'password' => 'required|min:8'",
                "'password' => 'required'",
                "'password' => 'Contraseña',",
                "'token' => 'access_token',",
                '"token": "auth.token.expired"',
                '"token": "color-primary-500"',
                'token = "/oauth/token"',
                'token = "https://id.internal/oauth2/token"',
                'password = "DB_PASSWORD"',
                '"password": ""',
                'password = "short1"',
                f"password: {SECRET}",
                f'if password == "{SECRET}":',
                'type U struct {\n\tPassword string `json:"password"`\n}',
                '<input type="password" name="password1234">',
                '"jsonwebtoken": "^10.10.10"',
                'max_tokens = "123456789"',
                f'passwords_seen = "{SECRET}"',
            ),
            None,
        )

    def test_names_routes_and_rules_are_no_secret(self):
        lines = [
            'TOKEN = "/v1/oauth2/token"',
            'SECRET = "spring.security.oauth2.client.secret"',
            'envToken := "S3_ACCESS_TOKEN"',
            'EnvSecret = "OAUTH2_CLIENT_SECRET"',
            "INVALID_PASSWORD = 'ERR-1042'",
            "'password' => 'min:12,max:255',",
            "'token' => 'exists:tokens,token',",
            "'token' => 'required,string',",
            "resetPassword: '/reset-password/[token]',",
            "resetPassword: '/reset-password?token=',",
            "password: '/users/[id]/password',",
            "password: 'Password*',",
            "password: '[REDACTED]',",
            "password: '(hidden)',",
            "'password' => 'パスワードは8文字以上で入力してください',",
            "'password' => '密码必须至少为8个字符',",
            "password = '[data-testid=password]'",
            "token: 'spacing-4xl',",
            "token: 'fontSize.2xl',",
            "token: 'rounded-t-3xl',",
            'tls_secret: "wildcard-tls-2024"',
            'existing_secret: "pg14-credentials"',
            "unk_token = '[UNKNOWN]'",
            "token: 'sessionId',",
            "token: '^[a-z]+$',",
            "password: '!ChangeMe!',",
            "password: 'passwordConfirmation',",
            "'password' => 'Passwortbestätigung',",
            "'token' => 'Sicherheitsschlüssel',",
            "token: 's3AccessToken',",
            "token: 'apiV2Token',",
            "token: 'base64Token',",
            "token: 'k8sSecretName',",
            "requirements: ['token' => '[A-Za-z0-9_-]+']",
            "password: 'ChangeMe123!',",
            '<Input password value="correct1horse"/>',
        ]
        decision, reason = self.edit("src/a.txt", "\n".join(lines))  # the reason names the lines that are wrong
        self.assertIsNone(decision, reason)

    def test_tests_and_examples_are_skipped(self):
        paths = ("tests/a.py", "src/__tests__/a.ts", "a.test.ts", "a.spec.js", "a_test.go", "test_a.py", "ATest.php")
        paths += ("config.example.json", "config.sample.yml", "config.php.dist", ".env.example", "a.template.yml")
        paths += ("accounts/tests.py", "conftest.py", "cypress/support/commands.ts", "src/login.cy.ts")
        paths += ("e2e/pages/login.page.ts", "src/auth.e2e-spec.ts", "playwright/auth.setup.ts", "src/A.stories.tsx")
        paths += ("src/integrationTest/java/Login.java", "src/main/LoginIT.java", "src/testFixtures/java/Users.java")
        paths += ("src/androidTest/java/a/Login.kt", "internal/testutil/db.go", "src/mocks/handlers.ts")
        paths += ("database/seeders/AdminSeeder.php", "examples/login.ts", "templates/config.yml", "stubs/config.yml")
        paths += ("example.env", "wp-config-sample.php", "example.config.yml", "MyApp.Tests/Login.cs")
        paths += ("src/DataFixtures/AppFixtures.php", "database/factories/UserFactory.php", "prisma/seed.ts")
        paths += ("db/seeds.rb", "features/bootstrap/FeatureContext.php", "integration-tests/login.py")
        paths += ("test-utils/user.ts", "src/users.mock.ts", "src/login.fixture.ts")
        for path in paths:
            with self.subTest(path):
                self.check_text([f'password = "{SECRET}"'], None, path)
        paths = ("src/latest.php", "src/contest.py", "example/a.py", "src/i18n/client.ts", "src/EXIT.java")
        for path in (*paths, "latest/a.py", "src/mock.ts", "src/seed/a.ts"):
            with self.subTest(path):
                self.check_text([f'password = "{SECRET}"'], "ask", path)

    def test_a_token_with_a_known_format_is_hardly_made_up(self):
        for path in ("e2e/setup.ts", "examples/upload.ts", "src/mocks/a.ts", "prisma/seed.ts", "src/A.stories.tsx"):
            with self.subTest(path):
                self.check_text([f"key = '{AWS_KEY}'"], "ask", path, "AWS access key")
        for path in ("tests/a.py", "a.test.ts", "config.example.json"):
            with self.subTest(path):
                self.check_text([f"key = '{AWS_KEY}'"], None, path)

    def test_a_line_that_is_there_already(self):
        self.write(self.repo, {"conf.py": f'password = "{SECRET}"\n'})
        self.assertIsNone(self.edit("conf.py", f'password = "{SECRET}"\nport = 1\n')[0])
        self.assertIn("in line 2", self.edit("conf.py", f'port = 1\napi_key = "{SECRET}3"\n')[1])

    def test_a_value_that_is_there_already(self):
        line = f"        'password' => '{SECRET}',"
        self.write(self.repo, {"conf.php": f"{line}\n        'port' => 3306,\n    'aws' => '{AWS_KEY}',\n"})
        self.write(self.repo, {"call.py": f"connect(password='{SECRET}', timeout=5)\n"})
        (self.repo / "windows.ini").write_bytes(f'password = "{SECRET}"\r\nkey = {AWS_KEY}\r\n'.encode())
        table = [
            ("conf.php", f"{line.strip()}\n        'port' => 3307,"),
            ("conf.php", f"    {line}"),
            ("conf.php", f"{line}  // for the tests"),
            ("conf.php", f"'aws' => '{AWS_KEY}', // eu"),
            ("call.py", f"password='{SECRET}', timeout=10"),
            ("windows.ini", f'password = "{SECRET}"\r\nkey = {AWS_KEY}\r\nport = 1\r\n'),
        ]
        for path, text in table:
            with self.subTest(path=path, text=text):
                self.assertIsNone(self.decide("Edit", {"file_path": str(self.repo / path), "new_string": text})[0])
        for text in (f"'password' => '{SECRET}9',", f"'aws' => '{GITHUB_TOKEN}',"):
            with self.subTest(text=text):
                self.assertEqual(self.edit("conf.php", text)[0], "ask")

    def test_a_private_key_next_to_another(self):
        old, new = (f"{KEY_BEGIN}\n{KEY_HEAD}{rest}\n{KEY_END}" for rest in ("Zx81q", "Kp42w"))
        old_line, new_line = (key.replace("\n", "\\n") for key in (old, new))
        self.write(self.repo, {"key.ts": f'export const key = "{old_line}";\n', "pem.txt": f"port = 1\n{old}\n"})
        self.write(self.repo, {"parser.ts": f"export const HEADER = '{KEY_BEGIN}';\n"})
        self.check_text([f'const key = "{old_line}"; // for the tests'], None, "key.ts")
        self.check_text([f'export const key = "{new_line}";'], "ask", "key.ts", "private key in line 1")
        for key, expected in ((old, None), (new, "ask")):
            text = f"port = 2\n{key}\n"
            self.check_text([text, text.replace("\n", "\r\n")], expected, "pem.txt", "private key in line 2")
        self.check_text([f"const key = `{new}`;"], "ask", "parser.ts", "private key")

    def test_a_password_in_a_notebook(self):
        cell = f'password = "{SECRET}"\n'
        self.write(self.repo, {"a.ipynb": json.dumps({"cells": [{"cell_type": "code", "source": [cell, "x = 1\n"]}]})})
        for text, expected in ((cell, None), (cell.replace("2", "3"), "ask")):
            given = {"notebook_path": str(self.repo / "a.ipynb"), "new_source": f"{text}x = 2\n"}
            self.assertEqual(self.decide("NotebookEdit", given)[0], expected)

    def test_a_long_text(self):
        filler = "lorem ipsum dolor sit amet\n" * 7000
        self.assertEqual(self.edit("big.txt", f"{AWS_KEY}\n{filler}")[0], "ask")
        self.assertEqual(self.edit("big.txt", f'{filler}token = "{SECRET}"')[0], "ask")
        self.assertIsNone(self.edit("big.txt", "token:" + " " * 100_000)[0])
        started = time.monotonic()
        syllables = [a + b for a in "bdfgklmnprstvz" for b in "aeiouy"]
        words = ",".join(a + b + c for a in syllables for b in syllables for c in syllables[:5])
        self.assertIsNone(self.edit("big.txt", f"token = '{words}'")[0])
        self.assertLess(time.monotonic() - started, 2)

    def test_many_secrets(self):
        text = f'port = 1\ntoken = "{SECRET}"\nkey = "{AWS_KEY}"\n' * 20_000
        started = time.monotonic()
        reason = self.edit("many.txt", text)[1]
        self.assertIn("token in line 2, AWS access key in line 3", reason)
        self.assertIn(" and more.", reason)
        self.write(self.repo, {"many.txt": text})
        self.assertIsNone(self.edit("many.txt", text)[0])
        self.assertLess(time.monotonic() - started, 5)

    def test_two_questions_become_one(self):
        decision, reason = self.edit(".npmrc", f'token = "{SECRET}"')
        self.assertEqual(decision, "ask")
        self.assertIn("registry", reason)
        self.assertIn("password or token", reason)


class SwitchTest(EditCase):
    def test_the_guard_can_be_switched_off(self):
        for value in ("edit", "all", "git, EDIT"):
            with self.subTest(value):
                self.assertIsNone(self.edit(".env", cwd=self.main, TOOLKIT_HOOKS_OFF=value)[0])

    def test_an_event_without_a_path(self):
        self.assertEqual(self.decide("Write", {}), (None, ""))


if __name__ == "__main__":
    unittest.main()
