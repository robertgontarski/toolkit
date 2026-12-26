"""Tests of the guard for the MCP tools of an IDE. Nothing runs the commands, the SQL or the patches in these tables."""

import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_edit_guard import PLUGIN, SECRET, HookCase

sys.path.insert(0, str(PLUGIN / "scripts"))
import ide_guard  # noqa: E402

FORCE_PUSH = "git push --force origin feature"


def sources(*connections):
    """Return the file in which an IDE keeps its database connections."""
    entries = (
        f'<data-source name="{name}" uuid="{uuid}"><jdbc-url>{address}</jdbc-url></data-source>'
        for uuid, name, address in connections
    )
    return f'<?xml version="1.0"?>\n<project version="4"><component>{"".join(entries)}</component></project>'


class IdeCase(HookCase):
    only = ("ide", "edit", "git", "commands")

    def call(self, tool, given, server="phpstorm", **options):
        return self.decide(f"mcp__{server}__{tool}", given, **options)

    def check(self, tool, table, reason="", **options):
        """`table` is a list of (fields, decision) or (fields, decision, words of the reason)."""
        for given, expected, *words in table:
            with self.subTest(tool, given=given):
                decision, text = self.call(tool, given, **options)
                self.assertEqual(decision, expected, text)
                for word in words or [reason]:
                    self.assertIn(word, text)


class TerminalTest(IdeCase):
    def test_commands_are_judged_like_those_of_bash(self):
        self.check(
            "execute_terminal_command",
            [
                ({"command": FORCE_PUSH}, "deny", "--force-with-lease"),
                ({"command": f"npm test && {FORCE_PUSH}", "executeInShell": False}, "deny"),
                ({"command": "rm -rf ~"}, "deny"),
                ({"command": "ls -la"}, None),
                ({"command": f"echo '{FORCE_PUSH}'"}, None),
                ({"cmd": FORCE_PUSH}, None),
                ({"command": ["git", "push", "--force"]}, None),
            ],
        )
        self.assertEqual(self.call("execute_terminal_command", {"command": FORCE_PUSH}, server="other")[0], "deny")

    def test_the_project_of_the_ide_counts(self):
        given = {"command": "git push origin HEAD", "projectPath": str(self.main)}
        self.assertIn("main", self.call("execute_terminal_command", given)[1])
        self.assertEqual(self.call("execute_terminal_command", {"command": "git push origin HEAD"})[0], None)

    def test_a_guard_that_is_off(self):
        given = {"command": FORCE_PUSH}
        off = "git,confirm,attribution"
        self.assertIsNone(self.call("execute_terminal_command", given, TOOLKIT_HOOKS_OFF=off)[0])


class FilesTest(IdeCase):
    def test_new_files(self):
        self.check(
            "create_new_file",
            [
                ({"pathInProject": ".env", "text": "A=1"}, "deny", "`.env`"),
                ({"pathInProject": "src/../.env", "text": "A=1"}, "deny", "`.env`"),
                ({"pathInProject": str(self.repo / ".env")}, "deny", "`.env`"),
                ({"pathInProject": "node_modules/a/b.js", "text": ""}, "deny", "packages"),
                ({"pathInProject": "src/a.php", "text": f"$password = '{SECRET}';"}, "ask", "secret"),
                ({"pathInProject": "composer.lock", "text": "{}"}, "ask", "lock file"),
                ({"pathInProject": "src/a.php", "text": "<?php"}, None),
                ({"pathInProject": "src/a.php", "projectPath": str(self.main)}, "deny", "protected branch `main`"),
                ({"pathInProject": "README.md", "projectPath": str(self.main)}, None),
                ({"pathInProject": "", "text": "x"}, "ask", "which files"),
                ({"fileName": "X", "planKey": "team::1", "editorType": "design"}, None),
            ],
        )
        given = {"pathInProject": "src/a.php", "text": "x"}
        self.assertEqual(self.call("create_new_file", given, cwd=self.main)[0], "deny")
        self.assertIsNone(self.call("create_new_file", {**given, "projectPath": str(self.repo)}, cwd=self.main)[0])
        self.assertEqual(self.call("create_new_file", {**given, "projectPath": "/no/such"}, cwd=self.main)[0], "deny")

    def test_other_tools_that_change_files(self):
        self.check("reformat_file", [
            ({"files": ["app.py", ".env"]}, "deny", "`.env`"),
            ({"files": ["app.py"], "projectPath": str(self.main)}, "deny", "protected branch"),
            ({"files": ["app.py", "src/a.py"]}, None),
            ({"path": ".env"}, "deny"),
            ({"files": [1, 2]}, "ask", "which files"),
            ({"files": [f"src/{number}.py" for number in range(60)]}, "ask", "60 files"),
            ({"document": ".env"}, None),
        ])
        self.check("apply_quick_fix", [
            ({"filePath": ".env", "line": 1}, "deny"),
            ({"filePath": "src/a.py", "line": 1}, None),
        ])
        self.check("rename_refactoring", [
            ({"pathInProject": "go.sum", "symbolName": "a", "newName": "b"}, "ask"),
            ({"pathInProject": "src/a.py", "symbolName": "a", "newName": "b"}, None),
        ])
        self.check("replace_text_in_file", [
            ({"pathInProject": "src/a.py", "oldText": "x", "newText": f'token = "{SECRET}"'}, "ask", "secret"),
            ({"pathInProject": "src/a.py", "oldText": "x", "newText": "y"}, None),
            ({"pathInProject": ".env", "oldText": "x", "newText": "y"}, "deny", "`.env`"),
            ({"pathInProject": "composer.lock", "oldText": "x", "newText": "y"}, "ask", "lock file"),
            ({"pathInProject": "app.py", "newText": "y", "projectPath": str(self.main)}, "deny", "protected branch"),
        ])
        self.write(self.repo, {"conf.py": f'connect(password="{SECRET}", timeout=5)\n'})
        given = {"pathInProject": "conf.py", "oldText": "5", "newText": f'password="{SECRET}", timeout=10'}
        self.assertIsNone(self.call("replace_text_in_file", given)[0])

    def test_an_agent_of_the_plugin_reports(self):
        given = {"pathInProject": "yarn.lock", "text": ""}
        decision, reason = self.call("create_new_file", given, agent="toolkit:developer")
        self.assertEqual(decision, "deny")
        self.assertIn("Report it as a decision", reason)

    def test_patches(self):
        begin, end = "*** Begin Patch\n", "*** End Patch\n"
        fine = "*** Add File: src/c.php\n+<?php\n+echo 1;\n*** Update File: src/a.php\n@@\n-a\n+b\n"
        hunk = "@@ -1 +1 @@\n-a\n+b\n"
        table = [
            (f"{begin}*** Add File: .env\n+A=1\n{end}", "deny"),
            (f"{begin}*** Delete File: .env\n{end}", "deny"),
            (f"{begin}{fine}*** Update File: node_modules/a.js\n@@\n-old\n+new\n{end}", "deny"),
            (f"{begin}*** Update File: src/a.php\n*** Move to: .env\n@@\n-a\n+b\n{end}", "deny"),
            (f"{begin}*** Add File: src/c.php\n+$password = '{SECRET}';\n{end}", "ask", "`src/c.php`"),
            (f"{begin}{fine}{end}", None),
            (f"diff --git a/.env b/.env\n--- a/.env\n+++ b/.env\n{hunk}", "deny"),
            (f"--- a/src/a.php\n+++ b/src/a.php\n{hunk}--- a/.env\n+++ b/.env\n{hunk}", "deny"),
            ("--- /dev/null\n+++ b/config/.env\n@@ -0,0 +1 @@\n+A=1\n", "deny"),
            ("--- a/.env\n+++ /dev/null\n@@ -1 +0,0 @@\n-A=1\n", "deny"),
            ("diff --git a/src/a.php b/.env\nsimilarity index 100%\nrename from src/a.php\nrename to .env\n", "deny"),
            (f"--- a/src/a.php\n+++ b/src/a.php\n@@ -1 +1,2 @@\n a\n+token = '{SECRET}'\n", "ask", "secret"),
            (f"--- a/src/a.php\n+++ b/src/a.php\n{hunk}+token = '{SECRET}'\n", "ask", "secret"),
            ("--- a/q.sql\n+++ b/q.sql\n@@ -1,2 +1,2 @@\n--- .env\n+++ .env\n x\n", None),
            (f"--- a/src/a.php\t2026-01-01\n+++ b/src/a.php\t2026-01-02\n{hunk}", None),
            (f"--- a/src/a.php\r\n+++ b/src/a.php\r\n{hunk}", None),
            ("just some text\n+added\n", "ask", "which files"),
        ]
        self.check("apply_patch", [({"input": patch}, *expected) for patch, *expected in table])
        self.assertEqual(self.call("apply_patch", {"patch": table[0][0]})[0], "deny")
        self.assertIsNone(self.call("apply_patch", {"operations": [table[0][0]]})[0])


class SqlTest(IdeCase):
    def sql(self, queries, expected, *words, **options):
        self.check("execute_sql_query", [({"queryText": query}, expected, *words) for query in queries], **options)

    def test_reads_pass(self):
        self.sql(
            (
                "SELECT * FROM users WHERE id = 1",
                "SELECT 1;",
                "show search_path",
                "describe t",
                "EXPLAIN SELECT 1",
                "EXPLAIN DELETE FROM t WHERE id = 1",
                "WITH x AS (SELECT 1) SELECT * FROM x",
                "(SELECT 1) UNION (SELECT 2)",
                "-- only a comment",
                "SELECT 1 -- DELETE FROM t",
                "SELECT 1 /* ; DELETE FROM t */",
                "SELECT 'DELETE FROM t' AS x",
                "SELECT '; DROP TABLE t' AS x",
                "SELECT 'it''s'",
                "SELECT updated_at, deleted FROM \"update\"",
                "SELECT `delete` FROM t",
                "SELECT insert('abc', 1, 1, 'x'), truncate(1.23, 1)",
                "SELECT data #>> '{a}' FROM t",
                "USE shop; SELECT * FROM orders",
                "USE [my shop]",
                "use `my shop`; SELECT 1",
                "USE shop\nSELECT * FROM orders",
                "SET search_path TO app; SELECT 1",
                "PRAGMA table_info(users)",
                "PRAGMA user_version",
                "TABLE users",
                "VALUES (1), (2)",
                "SELECT p.create, p.update, p.delete, p.execute FROM permissions p",
                "WITH p AS (SELECT * FROM permissions) SELECT p.update, p.delete FROM p",
                "SELECT * FROM users WHERE name = 'O\\'Brien'",
                "# users that don't log in\nSELECT * FROM users",
            ),
            None,
        )

    def test_what_changes_something_asks(self):
        self.sql(
            (
                "UPDATE t SET a = 1 WHERE id = 2",
                "DELETE FROM t WHERE id = 1",
                "INSERT INTO t VALUES (1)",
                "ALTER TABLE t DROP COLUMN a",
                "CREATE TABLE t (id int)",
                "EXPLAIN ANALYZE SELECT 1",
                "EXPLAIN (FORMAT json, ANALYZE) SELECT 1",
                "SELECT * INTO new_t FROM t",
                "SELECT * FROM t INTO OUTFILE '/tmp/x'",
                "SELECT * FROM t FOR UPDATE",
                "SELECT * FROM t FOR SHARE",
                "SELECT * FROM t LOCK IN SHARE MODE",
                "SELECT 1; DELETE FROM t WHERE id = 1",
                "WITH d AS (DELETE FROM t WHERE a = 1 RETURNING *) SELECT * FROM d",
                "SELECT setval('s', 1)",
                "SELECT pg_terminate_backend(1)",
                "SET GLOBAL read_only = 0",
                "SET ROLE admin",
                "PRAGMA journal_mode = DELETE",
                "PRAGMA foreign_keys(0)",
                "PRAGMA wal_checkpoint",
                "TABLE t INTO OUTFILE '/tmp/x'",
                "VALUES (nextval('s'))",
                "VACUUM t",
                "USE shop\nUPDATE orders SET paid = 1",  # SQL Server needs no semicolon
                "USE shop\nINSERT INTO orders VALUES (1)",
                "USE shop EXEC sp_rename 'a', 'b'",
                "SELECT 1\nDELETE FROM t",
                "SELECT 1\nEXEC sp_rename 'a', 'b'",
                "SELECT 1\nEXECUTE ('DELETE FROM t')",
                "SELECT 1\nBACKUP DATABASE shop TO DISK = 'x'",
                "DELETE FROM p WHERE p.delete = 1",
                "CALL cleanup()",
                "SELECT 1 # DELETE FROM t",  # a comment only in MySQL
                "SELECT 'a\\'; DELETE FROM t; -- '",  # a string only in MySQL
                "SELECT 'a\\'; DELETE FROM t; SELECT '",  # likewise, and elsewhere the last string stays open
                "UPDATE t SET name = 'O\\'Brien' WHERE id = 1",
            ),
            "ask",
            "does not only read",
        )
        self.sql(("SELECT 'open", "SELECT /* open", "/*!50000 DELETE FROM t */ SELECT 1"), "ask", "could not be read")
        self.sql((f"SELECT '{'a' * 70_000}'", "/*" * 40_000), "ask", "too long")

    def test_what_destroys_data_is_denied(self):
        self.sql(
            (
                "DROP TABLE t",
                "drop database shop",
                "TRUNCATE t",
                "DELETE FROM t",
                "delete from t;",
                "SELECT 1; DELETE FROM t",
                "DELETE FROM t -- WHERE id = 1",
                "DELETE FROM t RETURNING 'WHERE'",
                "WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d",
                "EXPLAIN ANALYZE DELETE FROM t",
                "USE shop\nDELETE FROM orders",
                "DELETE p.delete FROM p",
            ),
            "deny",
            "Do not try another way",
        )

    def test_an_unclosed_text_does_not_take_long(self):
        self.sql(("/*" * 31_000, "'" * 63_999, "$a$" * 21_001), "ask")

    def test_another_shape(self):
        self.check("execute_sql_query", [({"query": "DROP TABLE t"}, None), ({"queryText": 1}, None)])


class ProductionTest(IdeCase):
    HOSTS = {"TOOLKIT_PROD_HOSTS": "shop.example.org, prod.example.com"}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        project = sources(
            ("p-1", "orders live", "jdbc:mysql://db1.prod.example.com:3306/orders"),
            ("d-1", "orders test", "jdbc:postgresql://localhost:5432/orders"),
            ("d-2", "look-alike", "jdbc:mysql://notprod.example.com/orders"),
        )
        user = sources(("g-1", "reports", "jdbc:oracle:thin:@prod.example.com:1521:X"))
        cls.write(cls.repo, {".idea/dataSources.xml": project})
        cls.write(cls.base, {"home/.config/JetBrains/X1/options/dataSources.xml": user})
        cls.env["HOME"] = str(cls.base / "home")

    def test_production_connections(self):
        read = "SELECT 1"
        table = [
            ({"connectionId": "p-1", "queryText": read}, "deny", "`prod.example.com`"),
            ({"connectionId": "g-1", "queryText": read}, "deny", "`prod.example.com`"),
            ({"connectionId": "orders live", "queryText": read}, "deny"),
            ({"connectionId": "x", "host": "db.prod.example.com", "queryText": read}, "deny"),
            ({"connectionId": "d-1", "queryText": read}, None),
            ({"connectionId": "d-2", "queryText": read}, None),
            ({"connectionId": "d-1", "queryText": "UPDATE t SET a = 1 -- prod.example.com"}, "ask", "only read"),
            ({"connectionId": "nobody", "queryText": read}, "ask", "may be production"),
            ({"connectionId": "nobody", "queryText": "DROP TABLE t"}, "deny", "DROP"),
        ]
        self.check("execute_sql_query", table, **self.HOSTS)
        self.check("preview_table_data", [
            ({"connectionId": "p-1", "tableName": "t"}, "deny"),
            ({"connectionId": "d-1", "tableName": "prod.example.com"}, None),
            ({"connectionId": "p-1", "dashboard": "t"}, None),
        ], **self.HOSTS)

    def test_the_settings(self):
        given = {"connectionId": "p-1", "queryText": "SELECT 1"}
        for expected, env in (
            (None, {}),
            (None, {"TOOLKIT_PROD_HOSTS": " , "}),
            ("ask", {**self.HOSTS, "TOOLKIT_PROD_HOSTS_MODE": "ask"}),
            (None, {**self.HOSTS, "TOOLKIT_HOOKS_OFF": "commands"}),
        ):
            with self.subTest(env):
                self.assertEqual(self.call("execute_sql_query", given, **env)[0], expected)


class OtherToolsTest(IdeCase):
    def test_tools_that_run_something_ask(self):
        self.check("execute_run_configuration", [({"configurationName": "tests"}, "ask", "`tests`", "starts code")])
        self.check("xdebug_evaluate_expression", [({"expression": "$a->save()"}, "ask", "`$a->save()`")])
        for tool in ("xdebug_start_debugger_session", "xdebug_set_variable", "create_database_connection",
                     "edit_database_connection", "build_project", "run_inspection_kts",
                     "laravel_idea_generate_helper_code"):
            self.check(tool, [({}, "ask", f"`{tool}`")])
        self.check("invoke_ide_action", [
            ({"actionId": "ReformatCode"}, "ask", "`ReformatCode`"),
            ({"actionId": "ReformatCode", "filePaths": ["app.py", ".env"]}, "deny", "`.env`"),
            ({"actionId": "ReformatCode", "filePaths": ["app.py"], "projectPath": str(self.main)}, "deny"),
        ])
        self.check("xdebug_set_breakpoint", [
            ({"filePath": "a.php", "line": 3, "condition": "$a > 1"}, "ask", "`$a > 1`"),
            ({"filePath": "a.php", "line": 3, "logExpression": "$a"}, "ask"),
            ({"filePath": "a.php", "line": 3, "condition": ""}, None),
        ])

    def test_execute_tool_is_judged_by_the_tool_it_names(self):
        table = [
            (f'execute_terminal_command --command "{FORCE_PUSH}"', "deny", "--force-with-lease"),
            (f"execute_terminal_command --command '{FORCE_PUSH}'", "deny"),
            (f'execute_terminal_command --command "{FORCE_PUSH}', "deny"),
            (f'execute_terminal_command --command "echo \\"x\\" && {FORCE_PUSH}"', "deny"),
            (f'execute_terminal_command --command ls --command "{FORCE_PUSH}"', "deny"),
            (f'execute_terminal_command --command "{FORCE_PUSH}" --command ls', None),
            (f'mcp__phpstorm__Execute_Terminal_Command "--command" "{FORCE_PUSH}"', "deny"),
            ("create_new_file --pathInProject .env --text A=1", "deny", "`.env`"),
            (f"create_new_file --pathInProject a.py --text x --projectPath {self.main}", "deny", "protected branch"),
            ("create_new_file --pathInProject a.py --text x", None),
            ("reformat_file --files '[\".env\"]'", "deny"),
            ('execute_sql_query --queryText "SELECT 1"', None),
            ('execute_sql_query --queryText "DROP TABLE t"', "deny"),
            ("execute_run_configuration --configurationName tests", "ask", "`tests`"),
            ("open_file --q foo", "ask", "`open_file`"),
            ("find_and_replace --q foo", "ask", "`find_and_replace`"),
            ("read_write_file --q foo", "ask", "`read_write_file`"),
            ("get_or_create_file --q foo", "ask", "`get_or_create_file`"),
            ("search_and_edit --q foo", "ask", "`search_and_edit`"),
            ("get_fixtures --q foo", None),
            ("get_run_configurations", None),
            ("get_file_text_by_path --pathInProject src/A.php", None),
            ("search_in_files_by_text --searchText password", None),
            ('execute_tool --command "execute_terminal_command --command ls"', "ask", "`execute_tool`"),
            ("execute_sql_query --queryText", "ask", "could not be read"),
            ("search_text foo bar", "ask", "could not be read"),
            ("", "ask", "could not be read"),
        ]
        self.check("execute_tool", [({"command": command}, *expected) for command, *expected in table])
        self.check("execute_tool", [({"tool_slug": "GMAIL_SEND", "arguments": {}}, None)])
        given = {"command": "create_new_file --pathInProject a.py --text x", "projectPath": str(self.main)}
        self.assertEqual(self.call("execute_tool", given)[0], "deny")

    def test_tools_that_only_read_pass(self):
        for tool in ("list_database_connections", "get_file_problems", "read_file", "xdebug_control_session",
                     "laravel_idea_get_routes"):
            self.check(tool, [({"filePath": ".env", "path": ".env"}, None)])

    def test_switched_off(self):
        self.assertIsNone(self.call("execute_sql_query", {"queryText": "DROP TABLE t"}, TOOLKIT_HOOKS_OFF="ide")[0])


class RegistrationTest(unittest.TestCase):
    def test_the_guard_is_called_for_every_tool_it_knows_and_no_other(self):
        groups = json.loads((PLUGIN / "hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        matcher = next(group["matcher"] for group in groups if group["matcher"].startswith("mcp__"))
        self.assertEqual(set(matcher.partition("(")[2].rstrip(")").split("|")), ide_guard.TOOLS)

    def test_every_tool_with_a_rule_of_its_own_is_in_the_list(self):
        source = (PLUGIN / "scripts/ide_guard.py").read_text(encoding="utf-8")
        named = set(re.findall(r'\btool == "(\w+)"', source))
        self.assertIn("execute_sql_query", named)
        self.assertLessEqual(named, ide_guard.TOOLS)


if __name__ == "__main__":
    unittest.main()
