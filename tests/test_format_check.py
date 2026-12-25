"""Tests of the format check. Small scripts stand in for the formatters: they answer the way the real ones do."""

import os
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_edit_guard import HookCase

# Exit code and output for a file that is not formatted, and the exit code for one that cannot be read
ANSWERS = {
    "prettier": (1, "[warn] Code style issues found in the above file. Run Prettier with --write to fix.", 2),
    "biome": (1, "  x Formatter would have printed the following content:", 1),
    "php-cs-fixer": (8, "   1) src/a.php", 4),
    "pint": (1, '{"tool":"pint","result":"fail","files":[{"path":"a.php","fixers":["x"]}]}', 1),
    "ruff": (1, "1 file would be reformatted", 2),
    "black": (1, "", 123),
    "gofmt": (0, "a.go", 2),
}
SCRIPT = """#!/bin/sh
echo "$@" >> "{log}"
for file; do :; done
if grep -q UGLY "$file"; then echo '{output}'; exit {ugly}; fi
if grep -q BROKEN "$file"; then echo 'cannot read this'; exit {broken}; fi
"""


@unittest.skipIf(os.name == "nt", "the stand-ins are shell scripts")
class FormatCase(HookCase):
    only = ("format",)

    def setUp(self):
        self.root = self.base / self.id().rpartition(".")[2]
        self.new_repo(self.root.name)

    def install(self, path):
        """Put a stand-in for the formatter with this name into the project."""
        program = self.root / path
        ugly, output, broken = ANSWERS[program.name]
        script = SCRIPT.format(log=self.log(program.name), output=output, ugly=ugly, broken=broken)
        self.write(self.root, {path: script})
        program.chmod(0o755)

    def log(self, name):
        return self.base / f"{self.root.name}-{name}.log"

    def after(self, path, text=None, cwd=None, **env):
        """Return what Claude reads after an edit of this file."""
        if text is not None:
            self.write(self.root, {path: text})
        event = {
            "hook_event_name": "PostToolUse", "tool_name": "Edit", "cwd": str(cwd or self.root),
            "tool_input": {"file_path": str(self.root / path)}, "tool_response": {},
        }
        output = self.run_hook(event, **env)
        self.assertLessEqual(output.keys(), {"hookSpecificOutput"})
        return output.get("hookSpecificOutput", {}).get("additionalContext", "")

    def check(self, path, command):
        """The formatter in this project complains about ugly files only, and the reason names the command."""
        context = self.after(path, "UGLY\n")
        self.assertIn(f"`{command}`", context)
        self.assertIn(f"`{path}`", context)
        self.assertEqual((self.root / path).read_text(encoding="utf-8"), "UGLY\n")
        self.assertEqual(self.after(path, "fine\n"), "")
        self.assertEqual(self.after(path, "BROKEN\n"), "")


class FormattersTest(FormatCase):
    def test_prettier(self):
        self.install("node_modules/.bin/prettier")
        self.write(self.root, {"package.json": '{"devDependencies": {"prettier": "^3.0.0"}}'})
        self.check("src/a.ts", "node_modules/.bin/prettier --write src/a.ts")
        self.check("docs/a b.md", "node_modules/.bin/prettier --write 'docs/a b.md'")
        self.assertIn("--check src/a.ts", self.log("prettier").read_text())
        self.assertEqual(self.after("a.py", "UGLY\n"), "")

    def test_prettier_that_only_another_package_needs(self):
        self.install("node_modules/.bin/prettier")
        self.write(self.root, {"package.json": '{"devDependencies": {"storybook": "^9.0.0"}}'})
        self.assertEqual(self.after("a.ts", "UGLY\n"), "")
        self.write(self.root, {".prettierrc.json": "{}"})
        self.assertIn("prettier", self.after("a.ts"))

    def test_biome(self):
        self.install("node_modules/.bin/biome")
        self.install("node_modules/.bin/prettier")
        self.write(self.root, {"package.json": '{"devDependencies": {"@biomejs/biome": "2", "prettier": "3"}}'})
        self.check("src/a.ts", "node_modules/.bin/biome format --write src/a.ts")
        self.check("a.md", "node_modules/.bin/prettier --write a.md")

    def test_a_package_inside_the_repository(self):
        self.install("node_modules/.bin/prettier")
        self.write(self.root, {"packages/a/package.json": '{"devDependencies": {"prettier": "3"}}'})
        self.check("packages/a/src/a.ts", "node_modules/.bin/prettier --write packages/a/src/a.ts")

    def test_php(self):
        self.install("vendor/bin/pint")
        self.check("src/a.php", "vendor/bin/pint src/a.php")
        self.install("vendor/bin/php-cs-fixer")
        self.write(self.root, {".php-cs-fixer.dist.php": "<?php\n"})
        self.check("src/a.php", "vendor/bin/php-cs-fixer fix src/a.php")
        self.assertIn("--dry-run", self.log("php-cs-fixer").read_text())
        self.assertIn("--test", self.log("pint").read_text())

    def test_python(self):
        self.install(".venv/bin/ruff")
        self.install(".venv/bin/black")
        self.assertEqual(self.after("a.py", "UGLY\n"), "")
        self.write(self.root, {"pyproject.toml": "[tool.ruff]\nline-length = 100\n"})
        self.check("a.py", ".venv/bin/ruff format a.py")
        self.write(self.root, {"pyproject.toml": "[tool.ruff.lint]\n[tool.black]\n"})
        self.check("a.py", ".venv/bin/black a.py")

    def test_a_program_on_the_path(self):
        self.install("tools/gofmt")
        path = f"{self.root / 'tools'}{os.pathsep}{os.environ['PATH']}"
        self.assertIn("`tools/gofmt -w a.go`", self.after("a.go", "UGLY\n", PATH=path))
        self.assertEqual(self.after("a.go", "BROKEN\n", PATH=path), "")

    def test_a_name_that_looks_like_an_option(self):
        self.install("node_modules/.bin/prettier")
        self.write(self.root, {".prettierrc": ""})
        self.assertIn("`node_modules/.bin/prettier --write ./-dash.ts`", self.after("-dash.ts", "UGLY\n"))
        self.assertIn("--check ./-dash.ts", self.log("prettier").read_text())

    @unittest.skipUnless(shutil.which("gofmt"), "needs Go")
    def test_the_real_gofmt(self):
        self.assertIn("`gofmt -w a.go`", self.after("a.go", "package a\nfunc  f(){}\n"))
        self.assertEqual(self.after("a.go", "package a\n\nfunc f() {}\n"), "")
        self.assertEqual(self.after("a.go", "package a\nfunc f( {\n"), "")
        self.assertIn("`gofmt -w ./-x.go`", self.after("-x.go", "package a\nfunc  f(){}\n"))
        self.assertEqual(self.after("testdata/src/bad.go", "package a\nfunc  f(){}\n"), "")


class JsonTest(FormatCase):
    def test_broken_files(self):
        texts = ('{"a": 1,}', '{"a": ', "", '{"a": "https://example.com" "b": 2}', '{"a": "{{ b }}",}')
        for text in (*texts, '{{"a": 1}}', '{"a": https://example.com}', '{"a": "https://example.com}'):
            with self.subTest(text):
                self.assertIn("not valid JSON", self.after("config/a.json", text))
        self.assertIn("line 3 column 1", self.after("a.json", '{\n"a": 1\n"b": 2}'))
        for path in ("locales/en.json", "src/tsconfig/a.json", "vscode/a.json"):
            with self.subTest(path):
                self.assertIn("unless it is meant", self.after(path, "{"))

    def test_files_that_may_be_broken(self):
        for path in ("tests/fixtures/invalid.json", "src/__tests__/fixtures/a.json", "templates/config.json"):
            with self.subTest(path):
                self.assertEqual(self.after(path, '{"a": '), "")

    def test_valid_files_and_dialects(self):
        table = {
            "a.json": '{"a": [1, 2]}',
            "null.json": "null",
            "mark.json": '\ufeff{"a": 1}',
            "tsconfig.json": '{\n  // the target\n  "target": "es2022",\n}',
            ".vscode/settings.json": '{"a": 1, /* no */ }',
            "a.jsonc": '{"a": 1,}',
            "tsconfig.build.json": '{"files": [],}',
            "web/jsconfig.json": '{"files": [],}',
            ".vscode/launch.json": '{"a": 1,}',
            ".devcontainer/devcontainer.json": '{"a": 1,}',
            ".devcontainer.json": '{"a": 1,}',
            "chart/name.json": '{"name": {{.Values.name}}, "tag": {{- $tag }}}',
            "chart/values.json": '{"replicas": {{ .Values.replicas }}}',
            "data/lines.json": '{"a": 1}\n{"a": 2}\n',
            "package-lock.json": "{",
        }
        for path, text in table.items():
            with self.subTest(path):
                self.assertEqual(self.after(path, text), "")


class SilenceTest(FormatCase):
    def setUp(self):
        super().setUp()
        self.install("node_modules/.bin/prettier")
        self.write(self.root, {".prettierrc": "", ".gitignore": "/notes/\n/node_modules/\n"})

    def test_files_nobody_formats_by_hand(self):
        paths = ("notes/a.ts", "node_modules/a/a.ts", "a.min.js", "a.gen.ts", "yarn.lock", "a.txt", "a.svg")
        for path in paths:
            with self.subTest(path):
                self.assertEqual(self.after(path, "UGLY\n"), "")
        self.assertEqual(self.after("missing.ts"), "")
        self.assertIn("prettier", self.after("a.ts", "UGLY\n"))

    def test_files_outside_the_project(self):
        outside = self.base / "scratch"
        self.write(outside, {"a.ts": "UGLY\n", "a.json": "{", ".prettierrc": ""})
        for name in ("a.ts", "a.json"):
            self.assertEqual(self.after(outside / name), "")

    def test_the_command_works_from_where_claude_is(self):
        self.write(self.root, {"src/a.ts": "UGLY\n"})
        context = self.after("src/a.ts", cwd=self.root / "src")
        self.assertIn(f"`cd {self.root} && node_modules/.bin/prettier --write src/a.ts`", context)

    def test_a_formatter_that_cannot_run(self):
        self.write(self.root, {"node_modules/.bin/prettier": "#!/no/such/program\n"})
        self.assertEqual(self.after("a.ts", "UGLY\n"), "")

    def test_a_slow_formatter(self):
        self.write(self.root, {"node_modules/.bin/prettier": "#!/bin/sh\nsleep 30 &\nsleep 30\nexit 1\n"})
        self.assertEqual(self.after("a.ts", "UGLY\n"), "")

    def test_switched_off(self):
        self.assertEqual(self.after("a.ts", "UGLY\n", TOOLKIT_HOOKS_OFF="format,review"), "")


if __name__ == "__main__":
    unittest.main()
