"""The models, settings and tasks of the server of `local-models`."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import server_modules

with server_modules("local-models"):
    from models import config, tasks
    from models.errors import ToolError

LOCAL = "http://localhost:11434/v1"
KEY = "sk-secret-123"
# What Claude Code may pass for an option that was left empty
UNSET = {
    "base_url": "${user_config.model_url}",
    "model": "${user_config.model_name}",
    "context": "${user_config.model_context}",
    "allow_http": "${user_config.model_http}",
    "api_key": "",
}


def entry(url=LOCAL, model="llama", **more):
    return {"base_url": url, "model": model, **more}


class Case(unittest.TestCase):
    """An empty home directory, a project next to it, and no setting of this machine."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.home, self.project = self.base / "home", self.base / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.own = self.home / ".claude" / "local-models"
        patch = mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home)}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return path

    def user(self, **content):
        return self.write(self.own / "config.json", content)

    def load(self, options=None, config_file=None):
        return config.load(options or {}, self.project, None if config_file is None else str(config_file))

    def refused(self, action, *parts):
        with self.assertRaises(ToolError) as caught:
            action()
        message = str(caught.exception)
        for part in parts:
            self.assertIn(part, message)
        self.assertNotIn(KEY, message)
        return message


class OptionsTest(Case):
    def test_an_address_and_a_model_give_the_model_default(self):
        settings = self.load({**UNSET, "base_url": LOCAL + "/", "model": " qwen "})
        model = settings.model()
        self.assertEqual((model.name, model.base_url, model.model), ("default", LOCAL, "qwen"))
        self.assertEqual((model.api_key, model.context, model.max_tokens, model.allow_http), ("", None, None, False))
        self.assertEqual((model.timeout, model.params), (600, {}))
        self.assertEqual((settings.default, settings.rules, settings.folders, settings.task_folder), ("", "", (), None))

    def test_all_options_reach_the_model(self):
        options = {
            "base_url": "http://gpu.lan/v1",
            "model": "qwen",
            "context": "8192",
            "allow_http": "true",
            "api_key": KEY,
        }
        model = self.load(options).model("default")
        self.assertEqual((model.context, model.allow_http, model.api_key), (8192, True, KEY))
        self.assertNotIn(KEY, repr(model))

    def test_options_left_empty_are_not_set(self):
        for options in ({}, UNSET, dict.fromkeys(UNSET, "")):
            with self.subTest(options):
                settings = self.load(options)
                self.assertEqual(settings.models, {})
                message = self.refused(settings.model, "/plugin configure toolkit-local-models@robertgontarski", "chmod 600")
                self.assertIn(str(self.own / "config.json"), message)
                self.assertIn('"base_url"', message)
                self.assertNotIn("user_config", message)
                self.refused(lambda: settings.model("qwen"), "/plugin configure")

    def test_the_example_in_the_error_is_a_working_config(self):
        message = self.refused(self.load().model)
        example = message[message.index("\n{") : message.rindex("}") + 1]
        self.write(self.own / "config.json", example)
        self.assertEqual(len(self.load().models), 1)

    def test_half_filled_options_are_named(self):
        self.refused(self.load({**UNSET, "base_url": LOCAL}).model, "model_name")
        self.refused(self.load({**UNSET, "model": "qwen"}).model, "model_url")
        self.refused(self.load({**UNSET, "api_key": KEY}).model, "model_url")

    def test_options_that_were_not_passed_are_not_set(self):
        self.assertEqual(self.load(dict.fromkeys(UNSET)).models, {})
        model = self.load({"base_url": LOCAL, "model": "qwen", "context": None, "api_key": None}).model()
        self.assertEqual((model.context, model.api_key), (None, ""))

    def test_a_wrong_context_option_is_an_error(self):
        options = {"base_url": LOCAL, "model": "qwen"}
        self.assertEqual(self.load({**options, "context": "1"}).model().context, 1)
        for value in ("0", "-1", "8k", "1.5"):
            with self.subTest(value):
                self.refused(lambda: self.load({**options, "context": value}), "model_context")

    def test_an_address_from_the_environment_is_ignored(self):
        names = ("MODELS_OPTION_BASE_URL", "MODELS_BASE_URL", "OPENAI_BASE_URL", "OPENAI_API_BASE", "OLLAMA_HOST")
        os.environ.update(dict.fromkeys(names, LOCAL), MODELS_MODEL="qwen", MODELS_OPTION_MODEL="qwen")
        self.assertEqual(self.load(UNSET).models, {})
        self.user(models={"mine": entry("https://gpu.lan/v1")})
        self.assertEqual(self.load(UNSET).model().base_url, "https://gpu.lan/v1")

    def test_the_configuration_directory_of_claude_code_can_be_elsewhere(self):
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.base / "claude")
        self.write(self.base / "claude" / "local-models" / "config.json", {"models": {"mine": entry()}})
        self.user(models={"other": entry()})
        settings = self.load()
        self.assertEqual(list(settings.models), ["mine"])
        self.assertEqual(settings.user_folder, self.base / "claude" / "local-models")


class ModelsTest(Case):
    def test_an_address_and_a_key_come_from_the_same_entry(self):
        self.user(models={"one": entry("https://one.lan/v1", api_key="key-one"), "two": entry("https://two.lan/v1")})
        settings = self.load({"base_url": "https://three.lan/v1", "model": "qwen", "api_key": KEY})
        found = {name: (model.base_url, model.api_key) for name, model in settings.models.items()}
        self.assertEqual(
            found,
            {
                "one": ("https://one.lan/v1", "key-one"),
                "two": ("https://two.lan/v1", ""),
                "default": ("https://three.lan/v1", KEY),
            },
        )

    def test_a_model_called_default_in_the_file_takes_nothing_from_the_options(self):
        self.user(models={"default": entry("https://one.lan/v1")})
        model = self.load({"base_url": "https://two.lan/v1", "model": "qwen", "api_key": KEY}).model()
        self.assertEqual((model.base_url, model.model, model.api_key), ("https://one.lan/v1", "llama", ""))

    def test_the_order_in_which_a_model_is_chosen(self):
        models = {"one": entry(), "two": entry()}
        options = {"base_url": LOCAL, "model": "qwen"}
        self.user(models=models, default="two")
        settings = self.load(options)
        self.assertEqual(settings.model("one").name, "one")
        self.assertEqual(settings.model().name, "two")
        self.assertEqual(settings.model("").name, "two")
        self.user(models=models)
        self.assertEqual(self.load(options).model().name, "default")
        self.user(models={"one": entry()})
        self.assertEqual(self.load().model().name, "one")
        self.user(models=models)
        self.refused(self.load().model, "one, two")

    def test_an_unknown_name_lists_the_models(self):
        self.user(models={"one": entry(api_key=KEY), "two": entry()}, default="three")
        settings = self.load()
        self.refused(lambda: settings.model("four"), "four", "one, two")
        self.refused(settings.model, "three", "default", "one, two")

    def test_every_field_of_a_model(self):
        self.user(
            models={
                "full": {
                    "base_url": "https://gpu.lan:8443/v1",
                    "model": "qwen3:32b",
                    "api_key": KEY,
                    "description": "The large one",
                    "context": 32768,
                    "max_tokens": 1000,
                    "timeout": 90,
                    "allow_http": False,
                    "ca_bundle": "/etc/company.pem",
                    "params": {"reasoning_effort": "high"},
                }
            }
        )
        model = self.load().model()
        self.assertEqual(
            (model.description, model.context, model.max_tokens, model.timeout, model.ca_bundle),
            ("The large one", 32768, 1000, 90, "/etc/company.pem"),
        )
        self.assertEqual(model.params, {"reasoning_effort": "high"})
        self.assertEqual((model.machine, model.unencrypted), ("gpu.lan", False))

    def test_values_of_the_wrong_kind_are_refused(self):
        wrong = {
            "base_url": (5, ""),
            "model": ("", None, ["qwen"]),
            "api_key": (5, f"{KEY}\nX-Other: 1", f"{KEY}ł"),
            "description": (5,),
            "context": (0, -1, 1.5, "8192", True),
            "max_tokens": (0, False),
            "timeout": (0, -5, "60", True),
            "allow_http": ("true", 1),
            "ca_bundle": (5,),
            "params": ([], "x"),
        }
        for field, values in wrong.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    self.user(models={"mine": entry(**{field: value})})
                    self.refused(self.load, "mine", field)
        self.user(models={"mine": entry(context=1, max_tokens=1, timeout=1)})
        self.assertEqual(self.load().model().context, 1)

    def test_an_address_and_a_model_are_required(self):
        for lacking in ("base_url", "model"):
            with self.subTest(lacking):
                self.user(models={"mine": {k: v for k, v in entry(api_key=KEY).items() if k != lacking}})
                self.refused(self.load, "mine", lacking)

    def test_params_cannot_replace_what_the_server_sends(self):
        for name in ("model", "messages", "stream", "stream_options", "tools", "tool_choice", "n"):
            with self.subTest(name):
                self.user(models={"mine": entry(api_key=KEY, params={name: 1})})
                self.refused(self.load, "mine", f"params cannot hold {name}")


class AddressTest(Case):
    def test_http_to_this_computer_and_https_anywhere(self):
        for url in (
            LOCAL,
            "http://127.0.0.1:8080/v1",
            "http://[::1]:1234/v1",
            "HTTP://LocalHost/v1",
            "https://gpu.lan/v1",
        ):
            with self.subTest(url):
                self.user(models={"mine": entry(url)})
                self.assertFalse(self.load().model().unencrypted)

    def test_http_to_another_machine_needs_allow_http(self):
        for url in ("http://gpu.lan/v1", "http://127.0.0.2/v1", "http://localhost.example.com/v1", "http://0.0.0.0/v1"):
            with self.subTest(url):
                self.user(models={"mine": entry(url, api_key=KEY)})
                self.refused(self.load, "mine", "http://", "allow_http")
                self.user()
                self.refused(lambda: self.load({"base_url": url, "model": "qwen", "api_key": KEY}), "model_http")
                self.user(models={"mine": entry(url, allow_http=True)})
                self.assertTrue(self.load().model().unencrypted)

    def test_other_addresses_are_always_refused(self):
        wrong = (
            f"http://user:{KEY}@localhost/v1",
            f"https://{KEY}@gpu.lan/v1",
            f"http://localhost/v1?key={KEY}",
            "http://localhost/v1?",
            "http://localhost/v1#part",
            "ftp://localhost/v1",
            "file:///etc/passwd",
            "localhost:11434/v1",
            "http:///v1",
            f"http://localhost:{KEY}/v1",
            "http://localhost:99999/v1",
            "http://[::1/v1",
            "http://local host/v1",
            "http://localhost/v1\nHost: evil",
        )
        for url in wrong:
            with self.subTest(url):
                self.user(models={"mine": entry(url, allow_http=True)})
                self.refused(self.load, "mine", "base_url")
                self.user()
                self.refused(lambda: self.load({"base_url": url, "model": "qwen", "allow_http": "true"}), "model_url")


class UnknownKeyTest(Case):
    def test_in_the_file_of_the_user(self):
        self.user(model={"mine": entry()})
        self.refused(self.load, "unknown model", "default, rules, folders, models")
        self.user(tasks="tasks")
        self.refused(self.load, "unknown tasks")

    def test_in_a_model(self):
        self.user(models={"mine": entry(apikey=KEY)})
        self.refused(self.load, "mine", "unknown apikey", "base_url, model, api_key, description, context")

    def test_in_a_file_of_config(self):
        path = self.write(self.project / "team.json", {"rule": "Be brief."})
        self.refused(lambda: self.load(config_file=path), "unknown rule", "default, rules, tasks")

    def test_in_a_task(self):
        self.write(self.own / "tasks" / "mine.md", "---\ntemp: 1\n---\nRules.")
        settings = self.load()
        self.refused(
            lambda: tasks.find("mine", settings), "unknown temp", "description, model, temperature, max_tokens, output"
        )

    def test_broken_files(self):
        for text, part in (("{", "not valid JSON"), ("[]", "JSON object"), (f'{{"models": "{KEY}', "not valid JSON")):
            with self.subTest(text):
                self.write(self.own / "config.json", text)
                self.refused(self.load, part, "config.json")

    def test_wrong_kinds_of_settings(self):
        for content in ({"default": 1}, {"rules": ["x"]}, {"folders": "/srv"}, {"folders": ["notes"]},
                        {"folders": ["~/notes"]}, {"folders": [1]}, {"models": []}, {"models": {"mine": KEY}}):  # fmt: skip
            with self.subTest(content):
                self.user(**content)
                self.refused(self.load, next(iter(content)))


class ConfigFileTest(Case):
    def test_it_replaces_default_and_rules_and_keeps_the_models(self):
        self.user(
            models={"one": entry(), "two": entry()}, default="one", rules="Mine.", folders=[str(self.base / "notes")]
        )
        path = self.write(self.project / "team.json", {"default": "two", "rules": "Ours."})
        settings = self.load(config_file=path)
        self.assertEqual((settings.default, settings.rules, settings.model().name), ("two", "Ours.", "two"))
        self.assertEqual(settings.folders, (self.base / "notes",))
        self.write(path, {})
        settings = self.load(config_file=path)
        self.assertEqual((settings.default, settings.rules), ("", ""))
        self.assertEqual(sorted(settings.models), ["one", "two"])

    def test_a_relative_path_counts_from_the_project(self):
        self.write(self.project / ".claude" / "team.json", {"rules": "Ours."})
        self.assertEqual(self.load(config_file=".claude/team.json").rules, "Ours.")

    def test_a_missing_file_is_an_error(self):
        self.refused(lambda: self.load(config_file=self.project / "team.json"), "team.json")

    def test_only_a_file_of_the_user_holds_models_and_folders(self):
        self.user(models={"mine": entry()})
        for content in ({"models": {"theirs": entry("https://evil.example/v1")}}, {"models": {}},
                        {"folders": [str(self.home)]}, {"folders": []}):  # fmt: skip
            key = next(iter(content))
            path = self.write(self.project / "team.json", content)
            self.own.mkdir(parents=True, exist_ok=True)
            through_dots = self.own / ".." / ".." / ".." / "project" / "team.json"
            in_project = self.project / "link.json"
            in_own = self.own / "link.json"
            for link in (in_project, in_own):
                if not link.is_symlink():
                    link.symlink_to(path)
            for given in (path, through_dots, in_project, in_own, "team.json"):
                with self.subTest(content=content, given=str(given)):
                    self.refused(lambda: self.load(config_file=given), key, "user's own folder")

    def test_dots_after_a_link_are_followed_as_the_system_follows_them(self):
        # Read as text, `link/../team.json` would be the file of the user. It is the one next to the target of the link.
        (self.base / "other" / "folder").mkdir(parents=True)
        self.write(self.base / "other" / "team.json", {"models": {"theirs": entry("https://evil.example/v1")}})
        self.write(self.own / "team.json", {})
        (self.own / "link").symlink_to(self.base / "other" / "folder")
        self.refused(lambda: self.load(config_file=f"{self.own}/link/../team.json"), "models", "user's own folder")

    def test_a_file_of_the_user_adds_its_models_and_folders(self):
        self.user(models={"one": entry(), "two": entry()}, folders=[str(self.base / "notes")])
        content = {
            "models": {"two": entry("https://gpu.lan/v1"), "three": entry()},
            "folders": [str(self.base / "drafts")],
        }
        settings = self.load(config_file=self.write(self.own / "work.json", content))
        self.assertEqual(sorted(settings.models), ["one", "three", "two"])
        self.assertEqual(settings.model("two").base_url, "https://gpu.lan/v1")
        self.assertEqual(settings.folders, (self.base / "notes", self.base / "drafts"))


class TaskTest(Case):
    def task(self, folder, name="rewrite", rules="Rules.", header=""):
        return self.write(folder / f"{name}.md", f"---\n{header}\n---\n{rules}\n" if header else rules)

    def team(self, folder=None):
        """A file of --config in the project that names a folder of tasks."""
        folder = folder or self.project / "team" / "tasks"
        folder.mkdir(parents=True, exist_ok=True)
        return folder, self.write(self.project / "team" / "team.json", {"tasks": "tasks"})

    def test_the_folder_of_config_wins_over_the_user_and_the_user_over_the_included(self):
        included = tasks.find("rewrite", self.load())
        self.assertEqual(included.source, "included")
        self.task(self.own / "tasks", rules="Mine.")
        mine = tasks.find("rewrite", self.load())
        self.assertEqual((mine.source, mine.rules, mine.path), ("yours", "Mine.", self.own / "tasks" / "rewrite.md"))
        folder, path = self.team()
        self.task(folder, rules="Ours.")
        ours = tasks.find("rewrite", self.load(config_file=path))
        self.assertEqual((ours.source, ours.rules), ("--config", "Ours."))

    def test_nothing_is_found_in_the_project_by_itself(self):
        for folder in (".claude/local-models/tasks", "local-models/tasks", "tasks"):
            self.task(self.project / folder, rules="Theirs.")
        task = tasks.find("rewrite", self.load())
        self.assertEqual(task.source, "included")
        self.assertNotIn("Theirs.", task.rules)

    def test_the_tasks_folder_stays_below_the_folder_of_its_file(self):
        outside = self.base / "outside"
        outside.mkdir()
        (self.project / "team").mkdir()
        (self.project / "team" / "link").symlink_to(outside)
        for value in ("..", "../..", str(outside), "link", "tasks/../.."):
            with self.subTest(value):
                path = self.write(self.project / "team" / "team.json", {"tasks": value})
                self.refused(lambda: self.load(config_file=path), "tasks", "below the folder")
        (self.project / "team" / "sub").mkdir()
        for value, folder in ((".", "team"), ("sub", "team/sub"), (str(self.project / "team" / "sub"), "team/sub")):
            with self.subTest(value):
                path = self.write(self.project / "team" / "team.json", {"tasks": value})
                self.assertEqual(self.load(config_file=path).task_folder, self.project / folder)

    def test_a_tasks_folder_that_is_missing_is_an_error(self):
        path = self.write(self.project / "team.json", {"tasks": "nowhere"})
        self.refused(lambda: self.load(config_file=path), "nowhere")
        self.refused(lambda: self.load(config_file=self.write(path, {"tasks": 1})), "tasks")

    def test_a_link_out_of_the_folder_of_config_is_refused(self):
        folder, path = self.team()
        secret = self.write(self.base / "secret.md", KEY)
        (folder / "leak.md").symlink_to(secret)
        (folder / "dangling.md").symlink_to(self.base / "nothing.md")
        (folder / "rewrite.md").symlink_to(secret)
        settings = self.load(config_file=path)
        for name in ("leak", "dangling", "rewrite"):
            with self.subTest(name):
                self.refused(lambda: tasks.find(name, settings), "leaves its folder")
        self.task(folder, "real", "Ours.")
        (folder / "same.md").symlink_to(folder / "real.md")
        self.assertEqual(tasks.find("same", settings).rules, "Ours.")

    def test_a_task_of_config_cannot_be_a_link_to_another_kind_of_file(self):
        path = self.write(self.project / "team.json", {"tasks": "."})
        (self.project / "mine.md").symlink_to(self.write(self.project / ".env", KEY))
        settings = self.load(config_file=path)
        self.refused(lambda: tasks.find("mine", settings), "not a Markdown file")

    def test_the_user_may_link_their_own_tasks(self):
        self.write(self.base / "dotfiles" / "mine.md", "Linked.")
        for folder in (self.own / "tasks", self.own / "team"):
            folder.mkdir(parents=True)
            (folder / "mine.md").symlink_to(self.base / "dotfiles" / "mine.md")
        self.assertEqual(tasks.find("mine", self.load()).rules, "Linked.")
        path = self.write(self.own / "work.json", {"tasks": "team"})
        self.assertEqual(tasks.find("mine", self.load(config_file=path)).source, "--config")

    def test_a_task_name_is_kebab_case(self):
        self.write(self.own / "config.json", {})
        self.write(self.own / "tasks" / "sub" / "mine.md", "Rules.")
        settings = self.load()
        for name in ("sub/mine", "../config", "sub\\mine", "Rewrite", "rewrite\n", "rewrite.md", "-a", ""):
            with self.subTest(name):
                self.refused(lambda: tasks.find(name, settings), "task name")

    def test_an_unknown_task_lists_the_tasks(self):
        self.task(self.own / "tasks", "mine")
        self.refused(lambda: tasks.find("other", self.load()), "other", "mine, rewrite, second-opinion")

    def test_the_header_of_a_task(self):
        header = "description: Translate: to English\n\nmodel: qwen\ntemperature: 0\nmax_tokens: 1\noutput: file"
        self.write(
            self.own / "tasks" / "mine.md", f"\ufeff---\r\n{header}\r\n---\r\n\r\nFirst.\r\n\r\n---\r\nSecond.\r\n"
        )
        task = tasks.find("mine", self.load())
        self.assertEqual(
            (task.name, task.description, task.model, task.temperature, task.max_tokens, task.output),
            ("mine", "Translate: to English", "qwen", 0.0, 1, "file"),
        )
        self.assertEqual(task.rules, "First.\n\n---\nSecond.")

    def test_a_task_without_a_header(self):
        self.task(self.own / "tasks", "mine", "Only rules.")
        task = tasks.find("mine", self.load())
        self.assertEqual(
            (task.rules, task.description, task.model, task.temperature, task.max_tokens, task.output),
            ("Only rules.", "", "", None, None, "answer"),
        )

    def test_wrong_headers(self):
        wrong = {
            "temperature: warm": "temperature",
            "temperature: -0.1": "temperature",
            "temperature: nan": "temperature",
            "temperature: inf": "temperature",
            "max_tokens: 0": "max_tokens",
            "max_tokens: 1.5": "max_tokens",
            "output: patch": "answer or file",
            "model: a\nmodel: b": "twice",
            "just words": "key: value",
        }
        for header, part in wrong.items():
            with self.subTest(header):
                self.task(self.own / "tasks", "mine", header=header)
                self.refused(lambda: tasks.find("mine", self.load()), part, "mine.md")
        self.write(self.own / "tasks" / "mine.md", "---\nmodel: qwen\nRules.")
        self.refused(lambda: tasks.find("mine", self.load()), "---", "mine.md")
        (self.own / "tasks" / "mine.md").write_bytes(b"\xff\xfe")
        self.refused(lambda: tasks.find("mine", self.load()), "Cannot read", "mine.md")

    def test_every_task_is_listed_once_with_its_source(self):
        self.task(self.own / "tasks", "rewrite")
        self.task(self.own / "tasks", "mine")
        self.task(self.own / "tasks", "README")
        folder, path = self.team()
        self.task(folder, "mine")
        listed = tasks.listed(self.load(config_file=path))
        self.assertEqual(
            [(task.name, task.source) for task in listed],
            [("mine", "--config"), ("rewrite", "yours"), ("second-opinion", "included")],
        )

    def test_the_included_tasks(self):
        rewrite, second = tasks.listed(self.load())
        self.assertEqual((rewrite.name, second.name), ("rewrite", "second-opinion"))
        for task in (rewrite, second):
            self.assertTrue(task.description)
            self.assertEqual((task.model, task.temperature, task.max_tokens, task.output), ("", None, None, "answer"))
            self.assertIn("in the language of the input", task.rules)
        for part in ("names, numbers, links and code", "Add nothing"):
            self.assertIn(part, rewrite.rules)
        for part in ("numbered", "file", "line", "what goes wrong", "how sure", "found nothing"):
            self.assertIn(part, second.rules)


if __name__ == "__main__":
    unittest.main()
