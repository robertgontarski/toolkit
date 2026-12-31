#!/usr/bin/env python3
"""Git guard: stops git commands which are easy to regret. `hook.py` asks it before every Bash call.

  deny  a push to a protected branch or its deletion, a push of all branches, a force push without a lease,
        `reset --hard` and `clean -f` when files would be lost
        The first push to a remote without any branch passes: a repository has to begin with its main branch.
  ask   a push to a branch that the text does not show, `branch -D`, other ways to lose uncommitted work, --no-verify, a
        secret in a commit, and what git gave no answer about. Also a force push with a lease, also the one of a stack
        command, and that first push, but only when the hook `confirm` is off: it asks about every push, and one
        question is enough

It judges the commands in the text, not the text, see `shell.py`. It protects against mistakes and is not a security
boundary: an alias or a script gets past it.
The commits of `gh stack add`, `glab stack save` and `glab stack amend` are searched like those of `git commit`.

  git_guard.py scan [path...]         look for secrets in uncommitted changes
  git_guard.py scan --commits RANGE   look for secrets in the lines that a range of commits added
Both print path, line and kind, never the value, and exit with 1 when they found something.

Needs Python 3.9 and only the standard library.
"""

import fnmatch
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import common
import stacks
from shell import COMMIT, NEW, PUSH, VARIABLE, CannotParse, Git, Options, output, program, refspec, resolve, walk

GIT_TIMEOUT = 4  # seconds for one call of git, and less when the time for the whole event ends before, see `common`
REMOTE_TIMEOUT = 3  # seconds for the one question to a remote, see `has_empty_remote`
TIME_LIMIT = 5  # seconds for one text
SCAN_LIMIT = 2_000_000  # bytes of one untracked file
SHOWN = 5
HINTS = ("AKIA", "ASIA", "ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_", "xox", "xapp-", "hooks.slack.com")
HINTS += ("glpat-", "gldt-", "glrt-", "glptt-", "glcbt-", "gloas-", "glsoat-", "glagent-")
HINTS += ("k_live_", "sk-", "AIza", "GOCSPX-", "ya29.", "npm_", "pypi-", "dckr_", "SG.", "PRIVATE KEY", "eyJ", "://")
HINTS += ("ecret_", "ECRET_", "ecret-", "ecretA", "ecretK")  # all of them are much faster than the patterns
DIFF = ("-U0", "--no-relative", "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/")

ASSIGNED = r"[\"']?\]?\s{0,9}(?:=>|:=|[:=])\s{0,9}[\"']?"
# What stands in a connection string instead of a password: a variable, or a word that everybody uses for development
NO_PASSWORD = (
    r"[$<{\[]|%[({s]|%env|(?i:pass\w*|pwd|pw|secret|!?change_?me!?|root|admin|user\w*|test\w*|guest|postgres|mysql"
    r"|mariadb|redis|rabbitmq|mongo|dev\w*|local\w*|your\w*|app|foo|bar|x+)@"
)
SECRETS = {
    "AWS_access_key": r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "AWS_secret_key": rf"(?i:secret[_-]?access[_-]?key|aws[_-]?secret[_-]?key){ASSIGNED}[A-Za-z0-9/+]{{40}}(?![\w/+=])",
    "GitHub_token": r"\b(?:gh[pousr]_[A-Za-z0-9_]{36,}|github_pat_[A-Za-z0-9_]{50,})",
    "GitLab_token": r"\bgl(?:pat|dt|rt|ptt|cbt|oas|soat|agent)-[\w-]{20,}",
    "Slack_token": r"\bxox[abeoprs]-[A-Za-z0-9-]{20,}|\bxapp-\d-[A-Za-z0-9-]{20,}"
    r"|hooks\.slack\.com/services/T\w+/B\w+/\w{16,}",
    "Stripe_live_key": r"\b[sr]k_live_[A-Za-z0-9]{16,}",
    "Anthropic_key": r"\bsk-ant-[\w-]{20,}",
    "OpenAI_key": r"\bsk-(?:proj|svcacct|admin)-[\w-]{20,}|\bsk-[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]{20}",
    # OpenRouter, DeepSeek and others. A part of at least eight characters has a digit in front of a letter, which the
    # name of a CSS class such as `sk-loading-spinner-2` has not.
    "API_key": r"(?<![\w-])sk-(?=(?:\w+-)*(?=\w{8})\w*\d[A-Za-z])[\w-]{20,}",
    "Sentry_address_with_a_secret": r"\bhttps?://[0-9a-f]{32}:[0-9a-f]{32}@[\w.-]+(?::\d+)?/",
    "Google_key": r"\bAIza[\w-]{35}|\bGOCSPX-[\w-]{28}",
    "Google_OAuth_token": r"\bya29\.[\w-]{20,}",
    "Docker_token": r"\bdckr_[a-z]{3}_[\w-]{20,}",
    "npm_token": r"\bnpm_[A-Za-z0-9]{36}\b",
    "PyPI_token": r"\bpypi-AgEIcHlwaS5vcmc[\w-]{40,}",
    "SendGrid_key": r"\bSG\.[\w-]{22}\.[\w-]{43}",
    "JWT": r"(?i:token|jwt|secret|bearer|authorization|api[_-]?key)"
    rf"{ASSIGNED}(?i:bearer )?eyJ[\w-]{{10,}}\.eyJ[\w-]{{10,}}\.[\w-]{{10,}}",
    "password_in_a_connection_string": r"\b(?:mongodb|postgres|postgresql|mysql|mariadb|rediss?|amqps?|smtps?|sftp)"
    rf"(?:\+\w{{1,20}})?://(?P<user>[^\s:/@]{{0,99}}):(?!{NO_PASSWORD}|(?P=user)@)[^\s:/@\"'`]{{3,200}}@",
    # The marker alone also appears in code that reads keys, so it has to end the line or be followed by a key.
    "private_key": r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----(?:\s*$|(?:\\+[rn])+[A-Za-z0-9+/=]{16})",
}
SECRET = re.compile("|".join(f"(?P<{kind}>{pattern})" for kind, pattern in SECRETS.items()))
PLACEHOLDER = re.compile(r"example|placeholder|your[-_]|[-_]here\b|x{6}|0{8}|1234567890|\.{3}|\*{3}", re.IGNORECASE)
# Behind the @ of a connection string: this machine, or a name without a dot, such as a service of docker compose. The
# password of a database for development is no secret.
LOCAL_HOST = re.compile(
    r"127(?:\.\d+){3}|0\.0\.0\.0|\[::1\]|host\.docker\.internal|[\w-]+(?![\w-]|\.\w|[^\s/\"']{0,99}@)", re.IGNORECASE
)  # an @ further on: the first one belongs to the password

ENV_FILE = re.compile(r"\.env(?:\..+)?")
ENV_TEMPLATE = re.compile(
    r"\.(?:example|sample|dist|template|tpl|defaults?|schema|test|testing|ci|vault|feature|demo)$"
)
KEY_FILE = re.compile(r"id_(?:rsa|dsa|ecdsa|ed25519)|.+\.(?:p12|pfx|jks|keystore|ppk)")
# These names also belong to files that hold no secret, so they count only outside of the folders below. A `*.pem` is
# mostly a public certificate: what counts there is a private key in its text, which SECRETS finds.
LOGIN_FILE = re.compile(
    r"(?:credentials|secrets)(?:\.(?:json|ya?ml|xml|ini|env))?|client_secret.*\.json|service-account.*\.json"
    r"|\.htpasswd|\.netrc|\.pgpass"
)
PROGRAMS = frozenset(("bin", "sbin", "scripts", "cmd"))
HARMLESS_FOLDERS = set("test tests __tests__ spec fixtures testdata mocks stubs examples samples templates".split())
HARMLESS_FOLDERS |= {"locale", "locales", "lang", "i18n", "translations"}  # en.key

DEFAULT_BRANCHES = ("main", "master")
CHECK = "toolkit hooks are active"  # the answer to the test of /toolkit:doctor
# Words that say that a text which cannot be read does something with git that matters
RISKY = re.compile(
    r"\bgit\b[^\n;&|]*\b(?:push|commit|reset|clean|branch)\b"
    r"|\bgh\b[^\n;&|]*\bstack\b[^\n;&|]*\b(?:add|push|sync|submit)\b"
    r"|\bglab\b[^\n;&|]*\bstacks?\b[^\n;&|]*\b(?:save|amend|sync)\b"
)
UNKNOWN = re.compile(rf"{VARIABLE}|\$\(\)|\{{\}}")  # {} is what xargs puts in
PATTERN = re.compile(r"[*?\[]|\{\}")  # in a path that stands for others: `for r in */; do git -C "$r" ...`


# --- Asking git ---


class Repo:
    roots = {}  # by directory and options, because every module of an event asks for the same one

    def __init__(self, directory, options=(), kept=None):
        """`kept` is a dict for the answers of git, for a caller that knows that nothing changes in the meantime."""
        self.directory = directory
        self.options = list(options)
        self.known_root = self.known_protected = None
        self.kept = kept

    @property
    def root(self):
        """The top directory of the working tree, or an empty string outside one."""
        if self.known_root is None:
            place = (self.directory, *self.options)
            self.known_root = Repo.roots.get(place) or self.line("rev-parse", "--show-toplevel")
            if self.known_root:
                Repo.roots[place] = self.known_root
        return self.known_root

    def git(self, *args, env=None, seconds=GIT_TIMEOUT):
        """Return the output, or None if git failed. Runs no program that the repository configures for diffs."""
        call = (self.directory, *self.options, *args)
        if self.kept is not None and call in self.kept:
            return self.kept[call]
        if not os.path.isdir(self.directory):
            return None
        safe = ["--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.quotePath=false"]
        done = subprocess.run(
            ["git", *self.options, *safe, *args],
            cwd=self.directory,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "LC_ALL": "C", "LANGUAGE": "C", **(env or {})},
            capture_output=True,
            timeout=common.time_left(seconds),
        )
        answer = done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None
        if self.kept is not None:
            self.kept[call] = answer
        return answer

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

    def changed(self, paths=(), unstaged_only=False, untracked=False):
        """Files with uncommitted changes. A failure in a repository is an error, so that it never looks clean."""
        which = ("--no-renames", f"--untracked-files={'normal' if untracked else 'no'}", "--ignore-submodules")
        output = self.git("status", "--porcelain", "-z", *which, "--", *paths)
        if output is None and self.root:
            raise RuntimeError("git status failed")
        items = [item for item in (output or "").split("\0") if item]
        return [item[3:] for item in items if not unstaged_only or item[1] != " "]

    def usual_remote(self, branch):
        """The remote that git takes for a push of this branch when nobody names one."""
        found = self.git("config", "--get-regexp", r"^(branch\..*\.(pushremote|remote)|remote\.pushdefault)$")
        settings = dict(line.partition(" ")[::2] for line in (found or "").splitlines())
        names = (f"branch.{branch}.pushremote", "remote.pushdefault", f"branch.{branch}.remote")
        return next(filter(None, map(settings.get, names)), "origin")

    def has_empty_remote(self, remote):
        """Whether this remote answers and has no branch at all. Everything else, such as no network, is a no.

        It asks the network only when no branch of the remote is known here, and never waits for somebody to type.
        """
        if not remote or remote.startswith("-") or UNKNOWN.search(remote):
            return False
        if self.line("for-each-ref", "--count=1", f"refs/remotes/{remote}"):
            return False
        # A push may go to another address than a fetch, or to several. An address instead of a name has no such list.
        addresses = (self.git("remote", "get-url", "--push", "--all", "--", remote) or remote).split("\n")
        addresses = [address for address in addresses if address]
        if len(addresses) != 1 or addresses[0].startswith("-"):
            return False
        ssh = os.environ.get("GIT_SSH_COMMAND") or self.line("config", "--get", "core.sshCommand") or "ssh"
        silent = {
            "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true", "GCM_INTERACTIVE": "never",
            "GIT_SSH_COMMAND": f"{ssh} -oBatchMode=yes -oConnectTimeout={REMOTE_TIMEOUT}",
        }
        try:
            answer = self.git(
                "ls-remote", "--heads", "--upload-pack=git-upload-pack", "--", addresses[0], env=silent,
                seconds=REMOTE_TIMEOUT,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return answer is not None and not answer.strip()


def protected_branches(repo):
    """The names and patterns of TOOLKIT_PROTECTED_BRANCHES, or else what is usually the main branch."""
    configured = os.environ.get("TOOLKIT_PROTECTED_BRANCHES")
    if configured is not None:
        return configured.replace(",", " ").split()
    if repo.known_protected is None:
        default = repo.line("symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD").partition("/")[2]
        found = (*DEFAULT_BRANCHES, default, repo.line("config", "--get", "init.defaultBranch"))
        repo.known_protected = [branch for branch in dict.fromkeys(found) if branch]
    return repo.known_protected


def is_protected(repo, branch):
    if branch in DEFAULT_BRANCHES and "TOOLKIT_PROTECTED_BRANCHES" not in os.environ:
        return True  # without starting git
    return any(fnmatch.fnmatchcase(branch, pattern) for pattern in protected_branches(repo))


def may_be_protected(repo, branch):
    """Whether a name with unknown parts can be that of a protected branch: `$NAME` and `ma$REST`, not `v$VERSION`."""
    parts = UNKNOWN.split(branch)
    name = re.compile(".*".join(map(re.escape, parts)))
    return len(parts) > 1 and any(
        name.fullmatch(pattern) or fnmatch.fnmatchcase("x".join(parts), pattern) for pattern in protected_branches(repo)
    )


# --- Secrets ---


def find_secrets(numbered_lines):
    for number, line in numbered_lines:
        if any(hint in line for hint in HINTS):
            for match in SECRET.finditer(line):
                if not is_harmless(match):
                    yield number, match.lastgroup.replace("_", " ")
                    break


def is_harmless(match):
    if match.lastgroup == "private_key":
        return False
    if match.lastgroup == "password_in_a_connection_string" and LOCAL_HOST.match(match.string, match.end()):
        return True
    return bool(PLACEHOLDER.search(match.group()))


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


def is_login_file(name, folders):
    """Whether a file with this name in small letters holds logins. Without an ending it can also be a program."""
    return bool(LOGIN_FILE.fullmatch(name)) and ("." in name or PROGRAMS.isdisjoint(folders))


def scan_names(paths):
    """Return the files whose name says that they are private."""
    found = []
    for path in paths:
        *folders, name = path.lower().split("/")
        if ENV_FILE.fullmatch(name) and not ENV_TEMPLATE.search(name):
            found.append((path, 0, "environment file"))
        elif KEY_FILE.fullmatch(name) and name != "debug.keystore":
            found.append((path, 0, "key file"))
        elif HARMLESS_FOLDERS.intersection(folders):
            continue
        elif is_login_file(name, folders):
            found.append((path, 0, "file with logins"))
        elif name.endswith(".key"):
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


# --- Judging one text ---


def missing(path):
    """Return the name of the first folder in this path that does not exist, or an empty string."""
    name = ""
    while not os.path.isdir(path) and os.path.basename(path):
        path, name = os.path.split(path)
    return name


class Guard:
    def __init__(self, directory):
        self.start = directory
        self.denied, self.asked, self.errors = [], [], []
        self.known = True  # whether the text says where the current command runs
        self.current = None  # its words
        self.empty = {}  # by repository and remote, whether that has no branch
        self.readdressed = False  # whether the text may change where a remote is
        self.kept = {}  # what git answered. Nothing changes while a hook runs, and a loop asks the same again and again
        # What earlier parts of the same text do: the words in them, and by the root of the repository the rest
        self.words = []
        self.branches, self.previous = {}, {}
        self.index_changes, self.stashed = {}, {}
        self.stashes = set()  # the repositories with a stash that the text makes

    def judge(self, text):
        until = min(time.monotonic() + TIME_LIMIT, common.until)
        try:
            for words in walk(text, self.start):
                stack = stacks.read(words)
                if words.program == "git" or stack:
                    self.guarded(words, stack)
                if words[0] not in ("cd", "pushd"):
                    self.words += [word for word in words if " " not in word]  # no text of `bash -c`
                if time.monotonic() > until:
                    raise CannotParse("it takes too long")
        except CannotParse as problem:
            if RISKY.search(text):
                self.asked.append(
                    f"This command could not be read completely ({problem}), so nothing checked what it does with git."
                )

    def guarded(self, words, stack=None):
        """Check a command of git, or one of a stack, which runs git itself."""
        name = f"{stack.tool} stack {stack.verb}" if stack else f"git {Git(words).name}"
        commits = stack.effect == "commit" if stack else name == "git commit"
        try:
            if stack:
                self.stack_command(words, stack)
            else:
                self.git_command(words)
        except subprocess.TimeoutExpired:
            self.asked.append("git did not answer in time, so this command was not checked completely.")
        except RuntimeError as error:
            missing = "searched for secrets" if commits else "checked completely"
            self.asked.append(f"This `{name}` could not be {missing}, because {error}.")
        except Exception as error:  # keep what the other commands gave
            self.errors.append(f"{type(error).__name__}: {error}")

    def place(self, words):
        """Return the directory to judge a command in, and whether it is the one it will run in."""
        directory, new = words.directory, missing(words.directory)
        if not new:
            return directory, not words.guessed
        if not words.guessed and not PATTERN.search(new):
            name = re.compile(rf"(?<![\w-]){re.escape(new)}(?![\w-])")
            if new == NEW or any(name.search(word) for word in self.words):
                # `git clone`, `mkdir`, `mktemp -d` or `git worktree add` create it, so nothing is in it yet
                return directory, True
        return self.start, False  # the text does not name it, or the `cd` is going to fail

    @staticmethod
    def named(path, directory):
        """Return the path of a folder that an argument names, or None if the text does not show which one it is."""
        there = resolve(path, directory)
        return None if there and PATTERN.search(missing(there)) else there

    def git_command(self, words):
        directory, self.known = self.place(words)
        self.current, git, options = words, Git(words), []
        for folder in git.folders:
            there = self.named(folder, directory)
            directory, self.known = there or directory, self.known and bool(there)
        for option, place in git.places.items():
            path = resolve(place, directory)
            self.known = self.known and bool(path)
            options += [f"{option}={path}"] if path else []
        if "--help" in git.args:
            return
        if git.name == "toolkit-hook-check":
            self.denied.append(CHECK)
        handler = getattr(self, f"on_{git.name.replace('-', '_')}", None)
        if handler:
            handler(Repo(directory, options, self.kept), git.args)
        address = re.compile(r"(?:remote|url|branch|push|include|includeif)(?:\.|$)|-e$|--edit$", re.IGNORECASE)
        if git.name == "remote" and not {"-v", "show", "get-url"}.issuperset(git.args[:1]) or (
            git.name == "config" and any(map(address.match, git.args))
        ):
            self.readdressed = True
        replaces_hooks = any(setting.lower().startswith("core.hookspath=") for setting in git.settings)
        if replaces_hooks and git.name in ("commit", "push"):
            self.asked.append(f"`core.hooksPath` replaces the git hooks this project uses for `git {git.name}`.")

    # Pushes

    def on_push(self, repo, words):
        options = Options(words, **PUSH)
        if options.has("n", "dry-run"):
            return
        if options.has("no-verify"):
            self.asked.append("`--no-verify` skips the checks this project runs before a push.")
        words = options.args + (options.paths or [])
        refspecs = words if options.value("repo") else words[1:]
        if options.has("f", "force") or any(ref.startswith("+") for ref in refspecs):
            self.denied.append(
                "A force push can delete commits that someone else pushed, so it needs the user's word first. If they"
                " agree, use `--force-with-lease` on your own branch: it stops when the remote branch has changed since"
                " the last fetch."
            )
            return
        everything = next((name for name in ("mirror", "all", "branches") if options.has(name)), "")
        if everything or ":" in refspecs:
            how = f"`--{everything}`" if everything else "The refspec `:`"
            more = ", and deletes those that do not exist here" if everything == "mirror" else ""
            self.denied.append(
                f"{how} pushes every branch, also protected and unfinished ones{more}. Push one branch by its name."
            )
            return
        targets = self.push_targets(repo, options, refspecs)
        protected = sorted({branch for branch in targets if is_protected(repo, branch)})
        if protected:
            deletes = options.has("d", "delete") or any(
                ref in (f":{branch}", f":refs/heads/{branch}") for ref in refspecs for branch in protected
            )
            if not deletes and self.is_first(repo, options.value("repo") or next(iter(words), "")):
                if common.is_off("confirm"):  # otherwise `approvals` asks about the push
                    self.asked.append(f"This is the first push to an empty remote, to {listed(protected)}. Push it?")
                return
            self.denied.append(
                f"This push {'deletes' if deletes else 'goes directly to'} the protected branch {listed(protected)}. "
                + ("Other work builds on it, so only the user can do that." if deletes else
                   "Push a branch of its own and open a pull request, or let the user push it.")
            )
            return
        unknown = [f"`{target}`" for target in targets if may_be_protected(repo, target)]
        nowhere = not self.known and "" in targets  # nor is there a current branch where the text starts
        if (unknown or nowhere or self.reads_names()) and not self.current.function:
            shown = f" ({listed(unknown)})" if unknown else ""
            self.asked.append(f"The command does not show which branch this push changes{shown}. It may be protected.")
        if options.has("force-with-lease") and common.is_off("confirm"):  # otherwise `approvals` asks about the push
            branches = listed(f"`{target}`" for target in targets if target) or "the branch"
            self.asked.append(
                f"This force push overwrites {branches} on the remote. The lease only makes sure that nobody has pushed"
                " there since the last fetch."
            )

    def is_first(self, repo, remote):
        """Whether this push gives its first branch to a remote that has none."""
        remote = remote or repo.usual_remote(self.current_branch(repo))
        if self.readdressed or any(re.match(r"(?:remote|url)\.", one, re.I) for one in Git(self.current).settings):
            return False
        place = (repo.root, remote)
        if place not in self.empty:  # a loop asks for every branch
            self.empty[place] = self.known and bool(repo.root) and repo.has_empty_remote(remote)
        return self.empty[place]

    def reads_names(self):
        """Whether xargs adds words to the command that the text does not show."""
        if "xargs" not in map(program, self.current.prefix):
            return False
        return not self.current.pipe or output(self.current.pipe[-1]) is None

    def push_targets(self, repo, options, refspecs):
        if not refspecs:
            if options.has("tags"):
                return []
            upstream = None if repo.root in self.branches else repo.line("rev-parse", "--abbrev-ref", "@{push}")
            return [upstream.partition("/")[2]] if upstream else [self.current_branch(repo)]
        targets, previous = [], None
        for ref in refspecs:
            if ref != "tag" and previous != "tag":
                source, colon, target = refspec(ref)
                target = target if colon else source
                if "*" in source:
                    start, _, end = source.partition("*")
                    local = repo.line("for-each-ref", "--format=%(refname)", "refs/heads").split("\n")
                    matching = [b for b in local if b.startswith(start) and b.endswith(end)]
                    targets += [target.replace("*", b[len(start) : len(b) - len(end)], 1) for b in matching]
                else:
                    targets.append(self.current_branch(repo) if target in ("HEAD", "@") else target)
            previous = ref
        return [re.sub(r"^(refs/)?heads/", "", target) for target in targets if not target.startswith("refs/tags/")]

    def current_branch(self, repo):
        return self.branches.get(repo.root) or repo.line("symbolic-ref", "--quiet", "--short", "HEAD")

    def switch_to(self, repo, branch):
        before = self.current_branch(repo)
        if branch == "-":
            branch = self.previous.get(repo.root) or repo.line("rev-parse", "--abbrev-ref", "@{-1}")
        self.branches[repo.root], self.previous[repo.root] = branch, before

    def on_branch(self, repo, words):
        options = Options(words, names=("move", "delete", "force", "remotes"))
        if options.has("D") or options.has("d", "delete") and options.has("f", "force"):
            branches = listed(f"`{name}`" for name in options.args + (options.paths or [])) or "branches"
            self.asked.append(f"This deletes {branches}, also when the commits there are on no other branch.")
        if options.has("m", "M", "move") and options.args and options.args[0] in (
            options.args[-1],
            self.current_branch(repo),
        ):
            self.branches[repo.root] = options.args[-1]

    # Uncommitted work

    def lost(self, files, what="throws away uncommitted changes in {}", refuse=False):
        """Report files that a command destroys. `what` says how, with their number in place of `{}`."""
        if files:
            what = what.format("1 file" if len(files) == 1 else f"{len(files)} files")
            it = "This" if self.known else "The command does not say where it runs. In the current directory it"
            text = f"{it} {what}, and git keeps no copy: {listed(files)}."
            if refuse:
                self.denied.append(
                    f"{text} Commit or copy them first, in a command of its own, or let the user run this one."
                )
            else:
                self.asked.append(text)
        elif not self.known:
            self.asked.append(
                "This can throw away work that is in no commit. The command does not say in which directory it runs, so"
                " that could not be checked."
            )

    def changed(self, repo, *args, **options):
        """The files with uncommitted changes, unless an earlier part of the text puts them on the stash."""
        if self.stashed and self.stashed.get(repo.root) in ("tracked", "untracked"):
            return []
        return repo.changed(*args, **options)

    @staticmethod
    def broad(repo, paths):
        """Paths that cover more than files named one by one."""
        return [
            path
            for path in paths
            if path.startswith(":") or "*" in path or os.path.isdir(os.path.join(repo.directory, path))
        ]

    def on_reset(self, repo, words):
        if not Options(words, names=("hard", "help")).has("hard"):
            return
        if self.stashed and self.stashed.get(repo.root) == "back":
            self.asked.append("An earlier part of this command brings back a stash, and the reset throws it away.")
        self.lost(self.changed(repo), refuse=True)

    def on_checkout(self, repo, words):
        options = Options(words, names=("force", "patch", "track"), values=("b", "B", "orphan", "conflict"))
        if options.has("p", "patch"):
            return
        if options.has("f", "force"):
            self.lost(self.changed(repo))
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
            os.path.lexists(os.path.join(repo.directory, args[0]))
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
                self.lost(self.changed(repo, broad, unstaged_only=not from_commit))

    def on_switch(self, repo, words):
        options = Options(
            words,
            names=("force", "discard-changes", "detach", "track"),
            values=("c", "C", "create", "force-create", "orphan", "conflict"),
        )
        if options.has("f", "force", "discard-changes"):
            self.lost(self.changed(repo))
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
            self.lost(self.changed(repo, broad, unstaged_only=not staged))

    def on_clean(self, repo, words):
        options = Options(words, names=("force", "dry-run", "interactive", "quiet", "exclude"), values=("e", "exclude"))
        if not options.has("f", "force") or options.has("n", "dry-run", "i", "interactive"):
            return
        if self.stashed and self.stashed.get(repo.root) == "untracked" and not options.has("x", "X"):
            return
        same = [f"-{letter}" for letter in "dxX" if options.has(letter)]
        if sum(word.count("f") for word in words if re.fullmatch(r"-\w+|--force", word)) > 1:
            same.append("-ff")  # also removes other repositories inside this one; --dry-run still only lists
        same += [f"--exclude={pattern}" for pattern in options.every("e", "exclude")]
        output = repo.git("clean", "--dry-run", *same, "--", *options.args, *(options.paths or []))
        files = [line.partition("Would remove ")[2] for line in (output or "").split("\n") if "Would remove " in line]
        self.lost(files, "deletes {} that git does not track", refuse=True)

    def on_worktree(self, repo, words):
        options = Options(words, names=("force",))
        if options.args[:1] != ["remove"] or not options.has("f", "force"):
            return
        for path in options.args[1:] + (options.paths or []):
            there = self.named(path, repo.directory)
            self.known = self.known and bool(there)
            files = Repo(there).changed(untracked=True) if there else []
            self.lost(files, "deletes a working tree with uncommitted changes in {}")

    def on_read_tree(self, repo, words):
        options = Options(words, names=("reset",))
        if options.has("u") and options.has("reset"):
            self.lost(self.changed(repo))

    def on_stash(self, repo, words):
        verb, rest = (words[0], words[1:]) if words and not words[0].startswith("-") else ("push", words)
        if verb in ("drop", "clear") and self.stashes and repo.root in self.stashes:
            self.asked.append("An earlier part of this command puts changes on the stash, and this deletes them.")
        elif verb == "clear":
            count = len(repo.line("stash", "list").splitlines())
            if count:
                self.asked.append(f"This deletes every stash ({count}), including those made in other worktrees.")
        elif verb in ("pop", "apply"):
            self.stashed[repo.root] = "back"
        elif verb in ("push", "save"):
            options = Options(
                rest,
                names=("all", "include-untracked", "keep-index", "patch", "staged"),
                values=("m", "message", "pathspec-from-file"),
            )
            self.stashes.add(repo.root)
            only_some = options.has("p", "patch", "S", "staged", "pathspec-from-file") or options.paths
            if not only_some and (verb == "save" or not options.args):
                everything = options.has("a", "all", "u", "include-untracked")
                self.stashed[repo.root] = "untracked" if everything else "tracked"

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
        options = Options(words, names=("cached", "force", "dry-run", "ignore-unmatch", "quiet"))
        paths = options.args + (options.paths or [])
        if options.has("f", "force") and not options.has("cached", "n", "dry-run"):
            self.lost(self.changed(repo, paths), "deletes {} with uncommitted changes")
        self.index_change(repo, paths, adds=False)

    def index_change(self, repo, paths, **change):
        if paths and repo.root:
            self.index_changes.setdefault(repo.root, []).append((repo, [path for path in paths if path], change))

    def on_commit(self, repo, words):
        options = Options(words, **COMMIT)
        if options.has("dry-run"):
            return
        if options.has("n", "no-verify"):
            self.asked.append("`--no-verify` skips the checks this project runs before a commit.")
        if not repo.root:
            return
        paths = options.args + (options.paths or [])
        changes = []
        if paths or options.has("a", "all"):
            changes.append((repo, paths or [":/"], {"adds": True, "untracked": False}))
        self.commit_secrets(repo, () if options.has("i", "include") else paths, changes)

    def commit_secrets(self, repo, only, changes):
        """Ask about secrets in what a commit takes. `only` limits the staged files, `changes` are what it adds."""
        found = scan_staged(repo, only)
        for where, changed_paths, change in [*self.index_changes.get(repo.root, []), *changes]:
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

    # Stacks

    def stack_command(self, words, stack):
        commits = stack.effect == "commit"
        if stack.options.has("no-verify") and stack.effect != "local":
            what = "commit" if commits else "push"
            self.asked.append(f"`--no-verify` skips the checks this project runs before a {what}.")
        if stack.effect in ("push", "both") and common.is_off("confirm"):  # otherwise `approvals` asks or refuses
            self.asked.append(
                f"`{stack.tool} stack {stack.verb}` overwrites branches of the stack on the remote. The lease only"
                " makes sure that nobody has pushed there since the last fetch."
            )
        if not commits or stack.takes == "nothing":
            return
        repo = Repo(self.place(words)[0], (), self.kept)
        if not repo.root:
            return
        changes = []
        if stack.takes != "staged":
            change = {"adds": True, "untracked": stack.takes != "tracked"}
            changes.append((repo, list(stack.paths) or [":/"], change))
        self.commit_secrets(repo, (), changes)


# --- Entry points ---


def judge(event):
    command = (event.get("tool_input") or {}).get("command")
    if common.is_off("git") or not isinstance(command, str):
        return None
    return judge_command(command, event.get("cwd"))


def judge_command(command, cwd):
    """Return a list with at most one (decision, reason) for a shell command that would run in this directory."""
    if "git" not in command and "stack" not in command:
        return []
    usable = isinstance(cwd, str) and os.path.isabs(cwd) and os.path.isdir(cwd)
    guard = Guard(cwd if usable else os.getcwd())
    guard.judge(command)
    if guard.denied == [CHECK]:
        return [("deny", CHECK)]
    if guard.denied:
        return [("deny", " ".join([*dict.fromkeys(guard.denied), common.STOP]))]
    if guard.asked:
        return [("ask", " ".join(dict.fromkeys(guard.asked)))]
    if guard.errors:
        raise RuntimeError("; ".join(guard.errors))
    return []


def scan(args):
    repo, skipped = Repo(os.getcwd()), []
    if not repo.root:
        raise RuntimeError("not inside a git repository")
    if args[:1] == ["--commits"]:
        if len(args) != 2 or args[1].startswith("-"):
            raise RuntimeError("--commits needs one range, such as origin/main..HEAD")
        # remerge shows what someone changed by hand while resolving the conflicts of a merge. Before git 2.35 there is
        # only `-m`, which also shows what the merge brought in from the other branch.
        for merges in ("--diff-merges=remerge", "-m"):
            log = ("log", "--no-show-signature", merges)
            diff = repo.git(*log, "--patch", "--format=", *DIFF, args[1], "--")
            if diff is not None:
                break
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
        if sys.argv[1:2] != ["scan"]:
            raise RuntimeError("usage: git_guard.py scan [path...] or git_guard.py scan --commits RANGE")
        return scan(sys.argv[2:])
    except Exception as error:
        print(f"git_guard: {type(error).__name__}: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
