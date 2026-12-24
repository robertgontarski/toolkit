#!/usr/bin/env python3
"""Git guard: a PreToolUse hook that stops git commands which are easy to regret.

As a hook it reads the event from stdin and prints a decision, or nothing to let the command through:
  deny  a force push without --force-with-lease
  ask   a push to a protected branch, losing uncommitted work, --no-verify, committing a secret

It judges the commands in the text, not the text, and lets through what it cannot parse. It protects against
mistakes and is not a security boundary: an alias, a script or `sh -c` gets past it. If the guard itself fails,
it exits with 1, which Claude Code reports without blocking the command.

  git_guard.py scan [path...]         look for secrets in uncommitted changes
  git_guard.py scan --commits RANGE   look for secrets in the lines that a range of commits added
Both print path, line and kind, never the value, and exit with 1 when they found something.

Needs Python 3.9 and only the standard library.
"""

import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

GIT_TIMEOUT = 4
SCAN_LIMIT = 2_000_000  # bytes of one untracked file
SHOWN = 5
HINTS = ("AKIA", "ASIA", "ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_", "xox", "xapp-", "hooks.slack.com")
HINTS += ("glpat-", "gldt-", "glrt-", "glptt-", "glcbt-", "gloas-", "glsoat-", "glagent-")
HINTS += ("k_live_", "sk-", "AIza", "GOCSPX-", "npm_", "pypi-", "SG.", "PRIVATE KEY")  # much faster than the patterns
DIFF = ("-U0", "--no-relative", "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/")

SECRETS = {
    "AWS_access_key": r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "GitHub_token": r"\b(?:gh[pousr]_[A-Za-z0-9_]{36,}|github_pat_[A-Za-z0-9_]{50,})",
    "GitLab_token": r"\bgl(?:pat|dt|rt|ptt|cbt|oas|soat|agent)-[\w-]{20,}",
    "Slack_token": r"\bxox[abeoprs]-[A-Za-z0-9-]{20,}|\bxapp-\d-[A-Za-z0-9-]{20,}"
    r"|hooks\.slack\.com/services/T\w+/B\w+/\w{16,}",
    "Stripe_live_key": r"\b[sr]k_live_[A-Za-z0-9]{16,}",
    "Anthropic_key": r"\bsk-ant-[\w-]{20,}",
    "OpenAI_key": r"\bsk-(?:proj|svcacct|admin)-[\w-]{20,}|\bsk-[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]{20}",
    "Google_key": r"\bAIza[\w-]{35}|\bGOCSPX-[\w-]{28}",
    "npm_token": r"\bnpm_[A-Za-z0-9]{36}\b",
    "PyPI_token": r"\bpypi-AgEIcHlwaS5vcmc[\w-]{40,}",
    "SendGrid_key": r"\bSG\.[\w-]{22}\.[\w-]{43}",
    # The marker alone also appears in code that reads keys, so it has to end the line or be followed by a key.
    "private_key": r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----(?:\s*$|(?:\\+[rn])+[A-Za-z0-9+/=]{16})",
}
SECRET = re.compile("|".join(f"(?P<{kind}>{pattern})" for kind, pattern in SECRETS.items()))
PLACEHOLDER = re.compile(r"example|placeholder|your[-_]|[-_]here\b|x{6}|0{8}|1234567890|\.{3}|\*{3}", re.IGNORECASE)
ENV_FILE = re.compile(r"\.env(?:\..+)?")
ENV_TEMPLATE = re.compile(r"\.(?:example|sample|dist|template|tpl|defaults?|schema|test|testing|ci|vault)$")
KEY_FILE = re.compile(r"id_(?:rsa|dsa|ecdsa|ed25519)|.+\.(?:p12|pfx|jks|keystore|ppk)")


# --- Reading a shell command ---


class CannotParse(Exception):
    pass


class Shell:
    """Splits a command into simple commands. `out` holds lists of words, with "(" and ")" around a subshell."""

    def __init__(self, text):
        self.text = text
        self.at = 0
        self.out = []
        self.heredocs = []

    def parse(self):
        self.commands(None)
        return self.out

    def peek(self, length=1):
        return self.text[self.at : self.at + length]

    def commands(self, end):
        """Read commands up to `end`: a closing parenthesis, a backtick, or None for the end of the text."""
        words, word, discard = [], None, None

        def end_word():
            nonlocal word, discard
            if word is None:
                return
            if discard == "heredoc":
                self.heredocs.append((word, False))
            elif discard == "indented heredoc":
                self.heredocs.append((word, True))
            elif discard is None:
                words.append(word)
            word, discard = None, None

        def end_command():
            nonlocal words
            end_word()
            if words:
                self.out.append(words)
            words = []

        while self.at < len(self.text):
            char = self.peek()
            if char == end:
                self.at += 1
                end_command()
                return
            if char in " \t\r":
                end_word()
                self.at += 1
            elif self.peek(2) == "\\\n":
                self.at += 2
            elif char == "\n":
                end_command()
                self.at += 1
                self.skip_heredocs()
            elif char == "#" and word is None:
                stop = self.text.find("\n", self.at)
                self.at = len(self.text) if stop < 0 else stop
            elif char in "<>" or self.peek(2) == "&>":
                if self.peek(2) in ("<(", ">("):
                    self.at += 2
                    self.nested(")")
                    word = (word or "") + "$()"
                    continue
                if word is not None and word.isdigit():
                    word = None  # the 2 of 2>file
                end_word()
                operator = re.compile(r"<<<|<<-?|&>>?|[<>]+[&|]?").match(self.text, self.at).group()
                self.at += len(operator)
                discard = {"<<": "heredoc", "<<-": "indented heredoc"}.get(operator, "target")
            elif char in ";&|":
                end_command()
                self.at += 1
            elif char == "(":
                if word is None:
                    end_command()
                self.at += 1
                start = len(self.out)
                self.nested(")")
                if word is not None and word.endswith("="):
                    del self.out[start:]  # the elements of an array, nothing runs them
            elif char == ")":
                end_command()  # the pattern of a case branch
                self.at += 1
            else:
                word = (word or "") + self.piece()
        if end is not None:
            raise CannotParse(f"missing {end}")
        end_command()

    def nested(self, end):
        """Read commands inside this one and return them."""
        start = len(self.out)
        self.out.append("(")
        self.commands(end)
        self.out.append(")")
        return self.out[start + 1 : -1]

    def piece(self):
        """Read the next part of a word: a quoted string, an expansion or one character."""
        char = self.peek()
        if char == "\\":
            self.at += 2
            return self.text[self.at - 1 : self.at]
        if char == "'" or self.peek(2) == "$'":
            escapes = char == "$"
            self.at += 2 if escapes else 1
            start = self.at
            while self.peek() != "'":
                if not self.peek():
                    raise CannotParse("missing '")
                self.at += 2 if escapes and self.peek() == "\\" else 1
            self.at += 1
            return self.text[start : self.at - 1]
        if char == '"':
            self.at += 1
            value = ""
            while self.peek() != '"':
                if not self.peek():
                    raise CannotParse('missing "')
                if self.peek() == "\\":
                    self.at += 2
                    escaped = self.text[self.at - 1 : self.at]
                    value += escaped if escaped in '"\\$`' else "" if escaped == "\n" else "\\" + escaped
                elif self.peek() in "$`":
                    value += self.expansion()
                else:
                    value += self.peek()
                    self.at += 1
            self.at += 1
            return value
        if char in "$`":
            return self.expansion()
        self.at += 1
        return char

    def expansion(self):
        """Read $(...), `...`, ${...} or $NAME. What it stands for is unknown, so the result keeps a `$`."""
        if self.peek() == "`" or self.peek(2) == "$(":
            self.at += 1 if self.peek() == "`" else 2
            commands = self.nested("`" if self.text[self.at - 1] == "`" else ")")
            if len(commands) == 1 and commands[0] in CURRENT_BRANCH:
                return "HEAD"
            return ROOT if commands == [["git", "rev-parse", "--show-toplevel"]] else "$()"
        if self.peek(2) == "${":
            stop = self.text.find("}", self.at)
            if stop < 0:
                raise CannotParse("missing }")
            value = self.text[self.at : stop + 1]
            self.at = stop + 1
            return value
        self.at += 1
        return "$"

    def skip_heredocs(self):
        for delimiter, indented in self.heredocs:
            while True:
                if self.at >= len(self.text):
                    raise CannotParse(f"missing {delimiter}")
                stop = self.text.find("\n", self.at)
                stop = len(self.text) if stop < 0 else stop
                line = self.text[self.at : stop]
                self.at = stop + 1
                if (line.lstrip("\t") if indented else line).rstrip("\r") == delimiter:
                    break
        self.heredocs = []


CURRENT_BRANCH = (
    ["git", "branch", "--show-current"],
    ["git", "rev-parse", "--abbrev-ref", "HEAD"],
    ["git", "symbolic-ref", "--short", "HEAD"],
)
ROOT = "$(root)"
KEYWORDS = {"if", "then", "elif", "else", "do", "while", "until", "!", "{"}
# Programs that run the command after them, with their options that take the next word.
WRAPPERS = dict.fromkeys(("time", "command", "builtin", "exec", "nohup", "noglob"), ())
WRAPPERS.update(sudo=("-u", "-g", "-p"), env=("-u",), nice=("-n",), stdbuf=("-i", "-o", "-e"), timeout=("-k", "-s"))


def strip_prefix(words):
    """Drop assignments, shell keywords and wrappers in front of the program."""
    words = list(words)
    while words:
        if words[0] in KEYWORDS or re.match(r"\w+=", words[0]):
            words.pop(0)
        elif words[0] in WRAPPERS:
            wrapper = words.pop(0)
            while words and words[0].startswith("-"):
                words = words[2:] if words[0] in WRAPPERS[wrapper] else words[1:]
            if wrapper == "timeout":
                words = words[1:]
        else:
            break
    return words


class Options:
    """Options of one git command: `flags` by name without dashes, `args`, and `paths` after `--` or None."""

    def __init__(self, words, names=(), values=(), attached=()):
        """Read `words`.

        `names` are the long options the caller asks about, `values` the options that take the next word, and
        `attached` the short options whose value, if any, is in the same word.
        """
        self.flags, self.args, self.paths = set(), [], None
        words = list(words)
        while words:
            word = words.pop(0)
            if word == "--":
                self.paths = words
                return
            if word.startswith("--"):
                name, equals, value = word[2:].partition("=")
                known = [n for n in (*names, *values) if len(n) > 1 and n.startswith(name)]
                name = name if name in known or len(known) != 1 else known[0]  # git accepts a unique prefix
                self.flags.add(name)
                if name in values and (equals or words):
                    self.flags.add(f"{name}={value if equals else words.pop(0)}")
            elif word.startswith("-") and len(word) > 1:
                for index, letter in enumerate(word[1:], 2):
                    self.flags.add(letter)
                    if letter in values:
                        value = word[index:] or (words.pop(0) if words else "")
                        self.flags.add(f"{letter}={value}")
                    if letter in values or letter in attached:
                        break
            else:
                self.args.append(word)

    def has(self, *names):
        return any(name in self.flags for name in names)

    def value(self, *names):
        return next((f.partition("=")[2] for f in self.flags if f.partition("=")[0] in names and "=" in f), None)


# --- Asking git ---


class Repo:
    def __init__(self, directory, options=()):
        self.directory = directory  # None when a `cd` could not be followed
        self.options = list(options)

        self.known_root = None

    @property
    def root(self):
        """The top directory of the working tree, or an empty string outside one."""
        if self.known_root is None:
            self.known_root = self.line("rev-parse", "--show-toplevel")
        return self.known_root

    def git(self, *args):
        """Return the output, or None if git failed. Runs no program that the repository configures for diffs."""
        if self.directory is None or not os.path.isdir(self.directory):
            return None
        safe = ["--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false"]
        done = subprocess.run(
            ["git", *self.options, *safe, *args],
            cwd=self.directory,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "LC_ALL": "C", "LANGUAGE": "C"},
            capture_output=True,
            timeout=GIT_TIMEOUT,
        )
        return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None

    def line(self, *args):
        return (self.git(*args) or "").strip()

    def items(self, *args):
        return [item for item in (self.git(*args) or "").split("\0") if item]

    def diff(self, *args):
        """Return the added lines as a diff. A failure is an error, so that it never looks like a clean result."""
        output = self.git("diff", *DIFF, *args)
        if output is None:
            raise RuntimeError("git diff failed")
        return output

    def changed(self, paths=(), unstaged_only=False):
        """Tracked files with uncommitted changes."""
        output = self.items(
            "status", "--porcelain", "-z", "--no-renames", "--untracked-files=no", "--ignore-submodules", "--", *paths
        )
        return [item[3:] for item in output if not unstaged_only or item[1] != " "]


def protected_branches(repo):
    configured = os.environ.get("TOOLKIT_PROTECTED_BRANCHES")
    if configured is not None:
        return configured.replace(",", " ").split()
    default = repo.line("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    return [default.partition("/")[2]] if default else ["main", "master"]


def is_protected(repo, branch):
    return any(fnmatch.fnmatchcase(branch, pattern) for pattern in protected_branches(repo))


# --- Secrets ---


def find_secrets(numbered_lines):
    for number, line in numbered_lines:
        if any(hint in line for hint in HINTS):
            for match in SECRET.finditer(line):
                if match.lastgroup == "private_key" or not PLACEHOLDER.search(match.group()):
                    yield number, match.lastgroup.replace("_", " ")
                    break


def added_lines(diff):
    """Yield (path, line number, text) for the lines a diff adds."""
    path, number, removed, added = None, 0, 0, 0
    for line in diff.split("\n"):
        if removed > 0 and line.startswith("-"):
            removed -= 1
        elif added > 0 and line.startswith("+"):
            yield path, number, line[1:]
            number += 1
            added -= 1
        elif line.startswith("+++ "):
            path = line[4:].rstrip("\t").strip('"')[2:]
        elif line.startswith("@@ "):
            old, new = re.match(r"@@ -\d+(?:,(\d+))? \+(\d+(?:,\d+)?) @@", line).groups()
            removed = int(old or 1)
            number, _, count = new.partition(",")
            number, added = int(number), int(count or 1)


def scan_diff(diff):
    if not any(hint in diff for hint in HINTS):
        return []
    return [(path, n, kind) for path, line, text in added_lines(diff) for n, kind in find_secrets([(line, text)])]


def scan_names(paths):
    found = []
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        if ENV_FILE.fullmatch(name) and not ENV_TEMPLATE.search(name):
            found.append((path, 0, "environment file"))
        elif KEY_FILE.fullmatch(name) and name != "debug.keystore":
            found.append((path, 0, "key file"))
    return found


def scan_staged(repo, paths=()):
    names = repo.items("diff", "--cached", "--find-renames", "--name-only", "--diff-filter=AC", "-z", "--", *paths)
    return scan_names(names) + scan_diff(repo.diff("--cached", "--", *paths))


def scan_working_tree(repo, paths=(), untracked=True, ignored=False, skipped=None):
    """Look at what these paths would add to the last commit, whatever the index holds now."""
    skipped = [] if skipped is None else skipped
    last = repo.line("rev-parse", "--verify", "--quiet", "HEAD") or repo.line("hash-object", "-t", "tree", os.devnull)
    diff = repo.diff(last, "--", *paths)
    skipped += [f"{name} (binary)" for name in re.findall(r"^Binary files .* and b/(.*) differ$", diff, re.MULTILINE)]
    names = repo.items("diff", last, "--find-renames", "--name-only", "--diff-filter=AC", "-z", "--", *paths)
    found = scan_names(names) + scan_diff(diff)
    if not untracked:
        return found
    standard = [] if ignored else ["--exclude-standard"]
    names = repo.items("ls-files", "--others", "--full-name", "-z", *standard, "--", *paths)
    found += scan_names(names)
    total = 0
    for name in names:
        file = Path(repo.root, name)
        if file.is_symlink():
            continue
        if not file.is_file():
            skipped.append(f"{name} (not a file)")
            continue
        size = file.stat().st_size
        total += size
        if size > SCAN_LIMIT or total > 10 * SCAN_LIMIT:
            skipped.append(f"{name} (too much text)")
            continue
        content = file.read_bytes()
        if b"\0" in content:
            skipped.append(f"{name} (binary)")
            continue
        text = content.decode("utf-8", "replace")
        if any(hint in text for hint in HINTS):
            found += [(name, number, kind) for number, kind in find_secrets(enumerate(text.split("\n"), 1))]
    return found


def describe(finding):
    path, line, kind = finding
    return f"{path}:{line} ({kind})" if line else f"{path} ({kind})"


def listed(items):
    items = list(dict.fromkeys(items))
    more = f" and {len(items) - SHOWN} more" if len(items) > SHOWN else ""
    return ", ".join(items[:SHOWN]) + more


# --- Judging one command ---


class Guard:
    def __init__(self, directory):
        self.directory = directory
        self.denied, self.asked, self.errors = [], [], []
        self.pushed = []  # directories that `popd` returns to
        # What earlier parts of the same command do, by the root of the repository:
        self.branches, self.previous = {}, {}
        self.index_changes = {}

    def judge(self, command):
        outer = []
        for words in Shell(command).parse():
            if words == "(":
                outer.append(self.directory)
            elif words == ")":
                self.directory = outer.pop()
            else:
                try:
                    self.simple_command(strip_prefix(words))
                except Exception as error:  # keep what the other commands gave
                    self.errors.append(f"{type(error).__name__}: {error}")

    def simple_command(self, words):
        if not words:
            return
        if words[0] in ("cd", "pushd"):
            if words[0] == "pushd":
                self.pushed.append(self.directory)
            self.directory = self.follow(self.directory, words[1:])
        elif words[0] == "popd":
            self.directory = self.pushed.pop() if self.pushed else None
        elif words[0].rsplit("/", 1)[-1] in ("git", "git.exe"):
            self.git_command(words[1:])

    @staticmethod
    def follow(directory, words):
        words = [word for word in words if word not in ("--", "-P", "-L")]
        if len(words) == 1 and words[0].startswith(ROOT):
            root = Repo(directory).root
            return os.path.join(root, words[0][len(ROOT) :].lstrip("/")) if root else None
        if directory is None or len(words) != 1 or "$" in words[0] or words[0] == "-":
            return None
        return os.path.join(directory, os.path.expanduser(words[0]))

    def git_command(self, words):
        directory, options, skips_hooks = self.directory, [], False
        while words and words[0].startswith("-"):
            option = words.pop(0)
            if option == "-C" and words:
                directory = self.follow(directory, [words.pop(0)])
            elif option == "-c" and words:
                skips_hooks |= words.pop(0).lower().startswith("core.hookspath=")
            elif option in ("--git-dir", "--work-tree") and words:
                options.append(f"{option}={words.pop(0)}")
            elif option.startswith(("--git-dir=", "--work-tree=")):
                options.append(option)
        if not words or "--help" in words:
            return
        name, repo = words.pop(0), Repo(directory, options)
        if name == "toolkit-hook-check":
            self.denied.append("toolkit hooks are active")
        handler = getattr(self, f"on_{name}", None)
        if handler:
            handler(repo, words)
        if skips_hooks and name in ("commit", "push"):
            self.asked.append(f"`core.hooksPath` replaces the git hooks this project uses for `git {name}`.")

    # Pushes

    def on_push(self, repo, words):
        options = Options(
            words,
            names=("force", "force-with-lease", "force-if-includes", "mirror", "delete", "all", "branches", "tags")
            + ("dry-run", "no-verify", "prune"),
            values=("o", "push-option", "receive-pack", "exec", "repo"),
        )
        if options.has("n", "dry-run"):
            return
        if options.has("no-verify"):
            self.asked.append("`--no-verify` skips the checks this project runs before a push.")
        words = options.args + (options.paths or [])
        refspecs = words if options.value("repo") else words[1:]
        if options.has("f", "force") or any(ref.startswith("+") for ref in refspecs):
            self.denied.append(
                "A force push can delete commits that someone else pushed. Use `--force-with-lease` instead of"
                " `--force`, `-f` or a `+` refspec: it stops when the remote branch has changed since the last fetch."
            )
            return
        targets = self.push_targets(repo, options, refspecs)
        protected = sorted({branch for branch in targets if is_protected(repo, branch)})
        if protected:
            action = "deletes" if options.has("d", "delete") else "goes directly to"
            if any(ref == f":{branch}" or ref == f":refs/heads/{branch}" for ref in refspecs for branch in protected):
                action = "deletes"
            self.asked.append(f"This push {action} the protected branch {listed(protected)}.")
        elif options.has("mirror"):
            self.asked.append("`--mirror` overwrites every remote branch and deletes those that do not exist here.")

    def push_targets(self, repo, options, refspecs):
        everything = options.has("all", "branches", "mirror")
        if not refspecs and not everything:
            if options.has("tags"):
                return []
            upstream = None if repo.root in self.branches else repo.line("rev-parse", "--abbrev-ref", "@{push}")
            return [upstream.partition("/")[2]] if upstream else [self.current_branch(repo)]
        local = repo.line("for-each-ref", "--format=%(refname)", "refs/heads").split("\n")
        targets, previous = [], None
        for ref in refspecs:
            if ref != "tag" and previous != "tag":
                source, colon, target = ref.lstrip("+").partition(":")
                target = target if colon else source
                everything |= ref == ":"
                if "*" in source:
                    start, _, end = source.partition("*")
                    matching = [b for b in local if b.startswith(start) and b.endswith(end)]
                    targets += [target.replace("*", b[len(start) : len(b) - len(end)], 1) for b in matching]
                else:
                    targets.append(self.current_branch(repo) if target in ("HEAD", "@") else target)
            previous = ref
        targets += local if everything else []
        return [re.sub(r"^(refs/)?heads/", "", target) for target in targets if not target.startswith("refs/tags/")]

    def current_branch(self, repo):
        return self.branches.get(repo.root) or repo.line("symbolic-ref", "--quiet", "--short", "HEAD")

    def switch_to(self, repo, branch):
        before = self.current_branch(repo)
        if branch == "-":
            branch = self.previous.get(repo.root) or repo.line("rev-parse", "--abbrev-ref", "@{-1}")
        self.branches[repo.root], self.previous[repo.root] = branch, before

    def on_branch(self, repo, words):
        options = Options(words, names=("move",))
        if options.has("m", "M", "move") and options.args and options.args[0] in (
            options.args[-1],
            self.current_branch(repo),
        ):
            self.branches[repo.root] = options.args[-1]

    # Uncommitted work

    def lost(self, files, what="uncommitted changes in"):
        if files:
            count = "1 file" if len(files) == 1 else f"{len(files)} files"
            self.asked.append(f"This throws away {what} {count}, and git keeps no copy: {listed(files)}.")

    @staticmethod
    def broad(repo, paths):
        """Paths that cover more than files named one by one."""
        return [
            path
            for path in paths
            if path.startswith(":") or "*" in path or os.path.isdir(os.path.join(repo.directory or "", path))
        ]

    def on_reset(self, repo, words):
        if Options(words, names=("hard", "help")).has("hard"):
            self.lost(repo.changed())

    def on_checkout(self, repo, words):
        options = Options(words, names=("force", "patch", "track"), values=("b", "B", "orphan", "conflict"))
        if options.has("p", "patch"):
            return
        if options.has("f", "force"):
            self.lost(repo.changed())
        branch = options.value("b", "B", "orphan")
        if branch:
            self.switch_to(repo, branch)
            return
        if options.has("t", "track") and options.args:
            self.switch_to(repo, options.args[0].partition("/")[2])
            return
        args, paths = options.args, options.paths
        from_commit = bool(args) and bool(repo.line("rev-parse", "--verify", "--quiet", f"{args[0]}^{{commit}}"))
        is_path = len(args) == 1 and (
            os.path.lexists(os.path.join(repo.directory or "", args[0]))
            or args[0].startswith(":")
            or bool(repo.line("ls-files", "--", args[0]))
        )
        if len(args) == 1 and paths is None and not is_path:
            self.switch_to(repo, args[0])  # also a branch that exists only on the remote or is created just before
            return
        if paths is None:
            paths = args[1:] if from_commit else args
        if paths:
            broad = self.broad(repo, paths)
            if broad and not options.has("f", "force"):
                self.lost(repo.changed(broad, unstaged_only=not from_commit))

    def on_switch(self, repo, words):
        options = Options(
            words,
            names=("force", "discard-changes", "detach", "track"),
            values=("c", "C", "create", "force-create", "orphan", "conflict"),
        )
        if options.has("f", "force", "discard-changes"):
            self.lost(repo.changed())
        branch = options.value("c", "C", "create", "force-create", "orphan")
        if not branch and options.args:
            branch = options.args[0].partition("/")[2] if options.has("t", "track") else options.args[0]
        if branch:
            self.switch_to(repo, branch)

    def on_restore(self, repo, words):
        options = Options(
            words, names=("staged", "worktree", "patch", "source"), values=("s", "source", "conflict")
        )
        staged = options.has("S", "staged")
        if options.has("p", "patch"):
            return
        if staged and not options.has("W", "worktree"):
            self.index_change(repo, options.args + (options.paths or []), adds=False)
            return
        broad = self.broad(repo, options.args + (options.paths or []))
        if broad:
            self.lost(repo.changed(broad, unstaged_only=not staged))

    def on_clean(self, repo, words):
        options = Options(words, names=("force", "dry-run", "interactive", "quiet", "exclude"), values=("e", "exclude"))
        if not options.has("f", "force") or options.has("n", "dry-run", "i", "interactive"):
            return
        same = [f"-{letter}" for letter in "dxX" if options.has(letter)]
        if sum(word.count("f") for word in words if re.fullmatch(r"-\w+|--force", word)) > 1:
            same.append("-ff")  # also removes other repositories inside this one; --dry-run still only lists
        same += [f"--exclude={f.partition('=')[2]}" for f in options.flags if re.match(r"(e|exclude)=", f)]
        output = repo.git("clean", "--dry-run", *same, "--", *options.args, *(options.paths or []))
        files = [line.partition("Would remove ")[2] for line in (output or "").split("\n") if "Would remove " in line]
        self.lost(files, "untracked files:")

    def on_stash(self, repo, words):
        if words[:1] == ["clear"]:
            count = len(repo.line("stash", "list").splitlines())
            if count:
                self.asked.append(f"This deletes every stash ({count}), including those made in other worktrees.")

    # Commits

    def on_add(self, repo, words):
        options = Options(
            words, names=("all", "update", "force", "patch", "dry-run"), values=("chmod", "pathspec-from-file")
        )
        if options.has("n", "dry-run", "p", "patch"):
            return
        paths = options.args + (options.paths or [])
        if not paths and options.has("A", "all", "u", "update"):
            paths = [":/"]
        untracked, ignored = not options.has("u", "update"), options.has("f", "force")
        self.index_change(repo, paths, adds=True, untracked=untracked, ignored=ignored)

    on_stage = on_add

    def on_rm(self, repo, words):
        options = Options(words, names=("cached",))
        self.index_change(repo, options.args + (options.paths or []), adds=False)

    def index_change(self, repo, paths, **change):
        if paths and repo.root:
            self.index_changes.setdefault(repo.root, []).append((repo, [path for path in paths if path], change))

    def on_commit(self, repo, words):
        options = Options(
            words,
            names=("all", "no-verify", "no-verbose", "dry-run", "include", "only", "patch"),
            values=("m", "F", "C", "c", "t", "message", "file", "author", "date", "fixup", "squash", "trailer")
            + ("reuse-message", "reedit-message", "template", "cleanup", "pathspec-from-file"),
            attached=("u", "S"),
        )
        if options.has("dry-run"):
            return
        if options.has("n", "no-verify"):
            self.asked.append("`--no-verify` skips the checks this project runs before a commit.")
        if not repo.root:
            return
        paths = options.args + (options.paths or [])
        found = scan_staged(repo, () if options.has("i", "include") else paths)
        changes = list(self.index_changes.get(repo.root, []))
        if paths or options.has("a", "all"):
            changes.append((repo, paths or [":/"], {"adds": True, "untracked": False}))
        for where, changed_paths, change in changes:
            change = dict(change)
            others = ("--others", "--exclude-standard") if not change["adds"] else ()
            replaced = set(where.items("ls-files", "--cached", *others, "--full-name", "-z", "--", *changed_paths))
            found = [finding for finding in found if finding[0] not in replaced]
            if change.pop("adds"):
                found += scan_working_tree(where, changed_paths, **change)
                # A file that an earlier part of the command is about to write
                missing = [p for p in changed_paths if not os.path.lexists(os.path.join(where.directory, p))]
                found += scan_names(path for path in missing if not where.line("ls-files", "--", path))
        if found:
            self.asked.append(f"This commit seems to contain a secret: {listed(map(describe, found))}.")


# --- Entry points ---


def is_off():
    return bool({"git", "all"} & set(os.environ.get("TOOLKIT_HOOKS_OFF", "").lower().replace(",", " ").split()))


def hook():
    event = json.load(sys.stdin)
    command = (event.get("tool_input") or {}).get("command") or ""
    if is_off() or "git" not in command:
        return 0
    guard = Guard(event.get("cwd") or os.getcwd())
    try:
        guard.judge(command)
    except CannotParse:
        return 0
    reasons = guard.denied or guard.asked
    if guard.errors and not reasons:
        raise RuntimeError("; ".join(guard.errors))
    if reasons:
        decision = {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny" if guard.denied else "ask",
            "permissionDecisionReason": " ".join(dict.fromkeys(reasons)),
        }
        print(json.dumps({"hookSpecificOutput": decision}))
    return 0


def scan(args):
    repo, skipped = Repo(os.getcwd()), []
    if not repo.root:
        raise RuntimeError("not inside a git repository")
    if args[:1] == ["--commits"]:
        if len(args) != 2 or args[1].startswith("-"):
            raise RuntimeError("--commits needs one range, such as origin/main..HEAD")
        # remerge shows what someone changed by hand while resolving the conflicts of a merge
        log = ("log", "--no-show-signature", "--diff-merges=remerge")
        diff = repo.git(*log, "--patch", "--format=", *DIFF, args[1], "--")
        names = repo.git(*log, "--name-only", "--format=", "--diff-filter=ACR", "-z", args[1], "--")
        if diff is None or names is None:
            raise RuntimeError(f"git cannot read the range {args[1]}")
        found = scan_names(name for name in names.split("\0") if name) + scan_diff(diff)
    else:
        paths = args or [":/"]
        for path in args:
            if not os.path.lexists(path) and not repo.git("diff", "--name-only", "HEAD", "--", path):
                raise RuntimeError(f"no such file: {path}")
            if repo.git("check-ignore", "--quiet", "--", path) is not None:
                skipped.append(f"{path} (ignored by git)")
        found = scan_working_tree(repo, paths, skipped=skipped)
    for finding in dict.fromkeys(found):
        print(describe(finding))
    for name in skipped:
        print(f"not scanned: {name}")
    if not found:
        print("No known secret formats found.")
    return 1 if found else 0


def main():
    try:
        return scan(sys.argv[2:]) if sys.argv[1:2] == ["scan"] else hook()
    except Exception as error:  # the hook must never block a command because of its own fault
        print(f"git_guard: {type(error).__name__}: {error}", file=sys.stderr)
        return 2 if sys.argv[1:2] == ["scan"] else 1


if __name__ == "__main__":
    sys.exit(main())
