"""Edit guard: judges a file before Claude writes to it.

  deny  private files, files on a protected branch, and files that a tool makes
  ask   lock files, settings of Claude and of package registries, samples among the tests that have a private name,
        a `.env` that git tracks, a secret in the new text, and a branch that nobody could check because git gave no
        answer

It runs before every edit. So it reads the files of git itself and starts git only where they do not give the answer.

Needs Python 3.9 and only the standard library.
"""

import os
import re
import shlex
import subprocess

import common
import git_guard
from common import read, within

# --- Private files ---

LIVE = ("local", "production", "prod", "staging", "live")  # .env.<name> with real values
TEMPLATES = (".env.example", ".env.dist", ".env.sample", ".env.template")
OWN_FILES = ("approvals", "reviews", "loops")  # what the user approved and the reviewers said, in the data directory
# `ios-dist.p12` is no template: for a certificate `dist` means distribution
TEMPLATE_NAME = re.compile(r"[._-](?:example|sample|template|tpl|stub)(?:[._-]|$)|\.dist(?:\.(?:json|ya?ml))?$")
CODE = tuple(
    ".go .java .kt .kts .scala .php .py .rb .rs .cs .swift .c .h .cpp .ex .dart .ts .tsx .mts .cts .js .jsx .mjs .cjs"
    " .vue .svelte .css .scss .twig .erb .sql .proto .graphql .snap .tf".split()
)
# In a directory called `secrets` these belong to a feature or a package with that name
SOURCES = CODE + (".md", ".mdx", ".rst", ".html", "/package.json", "/tsconfig.json", "/cargo.toml", "/go.mod")
SOURCES += ("/action.yml", "/action.yaml")
OF_SYMFONY = re.compile(r"(?:^|/)config/secrets/([^/]+)/\1\.[^/]*\.php$")  # encrypted values and the key to them
IN_SECRETS = "lies in a directory for secrets. Such files are the user's own."
# Among these a private name is that of a sample. The other harmless folders of git_guard hold translations.
FIXTURES = git_guard.HARMLESS_FOLDERS - {"locale", "locales", "lang", "i18n", "translations"}

# --- Protected branches ---

ROOT_TEXTS = ("readme", "changelog", "contributing", "license", "licence")  # with every ending but that of a program
# What Claude Code and this plugin write themselves, below the configuration directory of Claude Code
OF_CLAUDE = ("plans", "projects", "agent-memory", "CLAUDE.md", os.path.join("plugins", "data"))

# --- Files that a tool makes: the directory or the end of the name, what it is and what to do instead ---

INSTALLED = "holds installed packages, and the next install overwrites it. Change or patch the dependency itself."
BUILT = "holds build output, and the next build overwrites it. Change the source and build again."
CACHED = "is the cache of a tool, which writes it again. Change the source instead."
FOLDERS = {
    **dict.fromkeys(("node_modules", "bower_components", "site-packages", ".venv", ".bundle", ".terraform"), INSTALLED),
    **dict.fromkeys((".next", ".nuxt", ".svelte-kit", ".output", ".astro", ".turbo", ".parcel-cache"), BUILT),
    **dict.fromkeys(("__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".phpunit.cache"), CACHED),
}
VENDORS = ("composer.json", "go.mod", "Gemfile")  # `vendor` next to one of these belongs to the package manager
OUTPUT = {"dist", "build", "out", "coverage", "target", ".cache"}  # in some projects these hold source code

GENERATED = "is generated code. Change what it is generated from and generate it again."
MINIFIED = "is minified or bundled. Change the source and build it again."
BINARY = "is a binary file, and writing text to it destroys it. Create it with the program it belongs to."
DATABASE = "is a database. Change it with SQL or a migration."
STATE = "is the state of the infrastructure. Change it with the commands of Terraform."
RUNNING = "is written by a running program. Leave it as it is."
HAND_WRITTEN = re.compile(r"buf\.gen(?:\..+)?\.ya?ml")  # settings of a generator
GENERATED_NAME = re.compile(r"\.gen\.|\.generated\.|\.pb\.\w+\.go$|^zz_generated\.|^wire_gen\.go$")
# What the tools of Go agreed on, in front of the package clause. Below it stands a program that writes such files.
GENERATED_CODE = re.compile(r"^// Code generated .*DO NOT EDIT", re.MULTILINE)
PACKAGE = re.compile(r"^package\s", re.MULTILINE)
ENDINGS = (
    ((".min.js", ".min.css", ".min.map", ".min.js.map", ".min.css.map", ".bundle.js", ".bundle.css"), MINIFIED),
    ((".pb.go", ".pb.ts", "_pb.js", "_pb.ts", "_pb.d.ts", "_pb2.py", "_pb2.pyi", "_pb2_grpc.py"), GENERATED),
    ((".pyc", ".pyo", ".class", ".o", ".a", ".obj", ".so", ".dylib", ".dll", ".exe", ".wasm", ".jar", ".war"), BINARY),
    ((".zip", ".tar", ".tgz", ".tbz2", ".txz", ".gz", ".bz2", ".xz", ".zst", ".rar", ".7z"), BINARY),
    ((".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".ico", ".tif", ".tiff", ".heic"), BINARY),
    ((".mp3", ".mp4", ".m4a", ".mov", ".avi", ".mkv", ".webm", ".wav", ".flac", ".ogg", ".aac"), BINARY),
    ((".woff", ".woff2", ".ttf", ".otf", ".eot", ".psd", ".ai", ".sketch", ".fig"), BINARY),
    ((".sqlite", ".sqlite3", ".db", ".mdb"), DATABASE),
    ((".tfstate", ".tfstate.backup", ".tfplan"), STATE),
    ((".log", ".pid", ".ds_store"), RUNNING),
    ((".phpunit.result.cache", ".eslintcache", ".tsbuildinfo"), CACHED),
)

# --- Files that need the user's word ---

LOCK_FILES = {"composer.lock", "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock"}
LOCK_FILES |= {"bun.lockb", "deno.lock", "cargo.lock", "gemfile.lock", "poetry.lock", "uv.lock", "pdm.lock"}
LOCK_FILES |= {"pipfile.lock", "go.sum", "go.work.sum", "mix.lock", "pubspec.lock", "podfile.lock", "flake.lock"}
LOCK_FILES |= {"packages.lock.json", "gradle.lockfile", ".terraform.lock.hcl", "symfony.lock", "chart.lock"}
LOCK_FILES |= {"pixi.lock"}
CLAUDE = re.compile(
    r"(?:^|/)\.claude/(?:settings[^/]*\.json|(?:hooks|agents|skills|commands|rules)/.+)$", re.IGNORECASE
)

# --- Secrets in the new text ---

MOST = 5  # secrets that a question names
# A name such as db_password, joined to a value in quotes. A type can stand in between: `password: str = "..."`,
# `KEY: &'static str = "..."`, `password string = "..."`, `password[] = "..."`.
ASSIGNED = re.compile(
    r"""(?:passw(?:or)?d|secret(?:[_-]?key)?|token|api[_-]?(?:key|secret))"""
    r"""(?:["']?\]?\s*(?:: ?(?:&(?:'\w+ )?)?[\w.<>\[\]| ?]{1,60}=|:=|=>|=|:)"""
    r"""|[ \t]+\*?[\w.]{0,40}string\w{0,20}\s*=|\[\w*\]\s*=)\s*[bfru@]{0,2}(["'`])([^\s"'`|]{8,})\1""",
    re.IGNORECASE,
)
PRIVATE_KEY = re.compile(r"BEGIN [A-Z0-9 ]*PRIVATE KEY.*?(?:-----END|\Z)", re.DOTALL)
PIECE = re.compile(r"[^\s\\\"'`]+")  # what stands between spaces, quotes and backslashes
# A variable, a template, an address, a version, a pattern such as [a-z0-9]+
REFERENCE = re.compile(
    r"\$[({]|^\$\w+$|\{\w[\w.]*\}|\{\{|^%.*%$|^<.*>$|://|\benv[(:.\[]|getenv|environ|^(?:vault|ssm|arn|file):"
    r"|^[\^~<>=v]*\d+\.\d+[\w.+-]*$|change_?me\d*\W*$|\[\^?(?:a-[fz]|0-9|\\)",
    re.IGNORECASE,
)
# No name, route or rule looks like that, but Admin@1234 does
UNUSUAL = re.compile(r"[!$^]|^[A-Za-z]+[@#%&*]+[A-Za-z]*\d+$")
WORD = re.compile(
    r"(?:[A-Z]?[a-z]{2,20}|(?i:oauth2?))(?:[A-Z][a-z]{2,20})*(?:Id|[A-Z]{2,4})?|[A-Z]{1,20}|[a-z]|v\d{1,2}"
    r"|[a-z]{1,20}V?\d{1,4}[a-z]?(?:[A-Z][a-z]{2,20})+"  # s3AccessToken, apiV2Token, k8sSecretName
)
NUMBERED = re.compile(  # S3, pg14, e2e, 4xl, 2024
    r"(?:[A-Z]?[a-z]{0,20}|[A-Z]{0,20})\d{1,4}[A-Za-z]?|\d{1,4}(?:[a-z]{2,3}|[A-Z]{2,3})"
)
LONG = re.compile(r"[a-z]{12,}|[A-Z]{12,}")
USUAL = re.compile(r"pass|secret|token|key|auth|admin|user|login|session|client|access|wor[dt]", re.IGNORECASE)
# In tests and templates nothing is looked for. In other samples a password is made up, but hardly a token whose format
# is known. One word in the name of a directory is enough: `web-e2e`, `App.Tests`, `__mocks__`.
TEST_FOLDERS = set("test tests spec specs testdata fixtures".split())
SAMPLE_FOLDERS = TEST_FOLDERS | set(
    "testutil testutils testfixtures integrationtest integrationtests androidtest e2e cypress playwright mocks stubs"
    " examples samples templates stories seeders seeds factories datafixtures".split()
)
TEST_NAME = re.compile(
    r"\.(?:test|spec|cy|e2e-spec|example|sample|template|dist|tpl|stub)(?:\.|$)|-(?:example|sample)\."
    r"|^(?:example|sample)\.|_(?:test|spec)\.\w+$|^test_|Tests?\.\w+$|[a-z]IT\.(?:java|kt)$"
    r"|^(?:tests\.py|conftest\.py|FeatureContext\.php)$"
)
SAMPLE_NAME = re.compile(r"\.(?:stories|mock|fixture)\.|^seeds?\.")


# --- Where a file lies ---


class Git(git_guard.Repo):
    """Asks git, and remembers when it gave no answer. It is not started again then, and what is empty says nothing."""

    def __init__(self, directory):
        super().__init__(directory)
        self.failed = False

    def git(self, *args, **options):
        if self.failed:
            return None
        try:
            return super().git(*args, **options)
        except (OSError, subprocess.SubprocessError):
            self.failed = True
            return None

    def works(self):
        """False also when git refuses this repository, for example because it belongs to another user."""
        self.failed = self.failed or not self.root
        return not self.failed


class File:
    """A file and the repository it belongs to, found without starting git."""

    repos = {}  # one call of an IDE can name many files

    def __init__(self, path, cwd):
        given = os.path.join(cwd, os.path.expanduser(path))
        self.given = os.path.normpath(given)
        self.path = os.path.realpath(given)  # where the text really goes, whatever links lie on the way
        self.root, self.git_folder = repository(self.path)
        project = os.path.realpath(common.project({"cwd": cwd}))
        # A package inside `vendor` can be a repository of its own, so the project counts when it is the outer one.
        base = project if within(self.root or self.path, project) else self.root
        self.base = base or os.path.splitdrive(self.path)[0] + os.sep
        self.below = below(self.path, self.base)  # rules for directories must not see what lies above
        self.name = os.path.basename(self.path)
        self.names = dict.fromkeys((self.name, os.path.basename(self.given)))  # the second can be a link to the first
        # Without a project nobody knows which directories belong to one, so none of them makes this file a sample.
        self.folders = self.below.lower().split("/")[:-1] if base else []
        self.known_ignored = None

    @property
    def all_folders(self):
        """The names of all directories on the way to the file, also of those that are links."""
        ways = [below(path, self.base) for path in (self.path, self.given) if within(path, self.base)]
        return {folder for way in ways for folder in way.lower().split("/")[:-1]}

    @property
    def repo(self):
        return self.repos.setdefault(self.root, Git(self.root))

    @property
    def ignored(self):
        """True if git ignores the file. Files in the index are not ignored, whatever the patterns say."""
        if self.known_ignored is None:
            asked = self.repo.git("check-ignore", "--quiet", "--", self.path) if self.root else None
            self.known_ignored = asked is not None
        return self.known_ignored

    @property
    def shared_defaults(self):
        """True for a `.env` that git tracks, as projects with Symfony have it. Starts git only for a `.env`."""
        if self.name != ".env" or not self.root:
            return False
        return self.repo.git("ls-files", "--error-unmatch", "--", f":(literal){self.path}") is not None

    def lies_in(self, folders):
        return not folders.isdisjoint(self.folders)

    def lies_among(self, words):
        return not words.isdisjoint(re.split(r"[-_.]", "-".join(self.folders)))


def below(path, folder):
    return os.path.relpath(path, folder).replace(os.sep, "/")


def repository(path):
    """Return the root of the repository that holds this path and its git directory, or two None."""
    folder = os.path.dirname(path)
    while True:
        entry = os.path.join(folder, ".git")
        if os.path.isdir(entry):
            return folder, entry
        if os.path.isfile(entry):  # a worktree or a submodule
            return folder, os.path.join(folder, read(entry).partition("gitdir:")[2].strip())
        if os.path.dirname(folder) == folder:
            return None, None
        folder = os.path.dirname(folder)


# --- 1. Private files ---


def private(file):
    """Say why nobody but the user changes this file, or return an empty string."""
    folders = file.all_folders
    if ".git" in folders or file.name.lower() == ".git":
        return "belongs to git itself. Use git commands instead."
    if ".secrets" in folders:
        return IN_SECRETS
    data = common.data_folder("")
    if data and any(within(file.path, os.path.realpath(os.path.join(data, name))) for name in OWN_FILES):
        return "is a record of this plugin, which only its hooks write."
    return "" if file.lies_in(FIXTURES) or file.shared_defaults else looks_private(file)


def looks_private(file):
    """Say what the name of this file, of the link to it or of a directory stands for, or return an empty string."""
    path = file.below.lower()
    if "secrets" in file.all_folders and (not f"/{path}".endswith(SOURCES) or OF_SYMFONY.search(path)):
        return IN_SECRETS
    for name in map(str.lower, file.names):
        if live_environment(name):
            beside = os.path.dirname(file.path)
            template = next((name for name in TEMPLATES if os.path.exists(os.path.join(beside, name))), "")
            instead = f"Edit the template `{template}` next to it" if template else "Give the user the lines to add"
            return f"holds real settings, often with passwords. {instead} instead."
        if TEMPLATE_NAME.search(name) or ".github" in file.folders and name.endswith((".yml", ".yaml")):
            continue  # a workflow with the name `secrets` holds none
        found = git_guard.scan_names(["/".join([*file.folders, name])])
        kinds = [kind for _, _, kind in found if kind != "environment file"]
        if name.endswith(".pem") and not file.lies_in(git_guard.HARMLESS_FOLDERS):
            kinds.append("key file")
        if kinds:
            return f"is private ({kinds[0]}). The user has to change it."
    return ""


def live_environment(name):
    if name == ".env":
        return True
    if not name.startswith(".env.") or git_guard.ENV_TEMPLATE.search(name):
        return False
    parts = name.split(".")[2:]
    return parts[0] in LIVE or (parts[-1] == "local" and parts[0] not in ("test", "testing"))


# --- 2. Protected branches ---


def protected_branch(file):
    """Return the protected branch that this edit would change, or an empty string.

    When git fails on the way, `file.repo.failed` is set. The answer is then only that the branch may be protected.
    """
    if not file.root or of_claude(file.path):
        return ""
    name = below(file.path, file.root).lower()
    if name.startswith("docs/plans/") or name in (".gitignore", ".gitattributes"):
        return ""
    if "/" not in name and name.startswith(ROOT_TEXTS) and not name.endswith((*CODE, ".sh")):
        return ""
    repo = file.repo
    branch = read(file.git_folder, "HEAD").partition("ref: refs/heads/")[2].strip()
    if branch == ".invalid":  # the newer format for references keeps the branch elsewhere
        branch = repo.line("symbolic-ref", "--quiet", "--short", "HEAD") or ("" if repo.works() else "HEAD")
    if not branch or surely_free(branch, file.git_folder) or is_bare(file.git_folder):
        return ""
    if not git_guard.is_protected(repo, branch) and ("TOOLKIT_PROTECTED_BRANCHES" in os.environ or repo.works()):
        return ""
    return branch if has_commits(file, branch) and not file.ignored else ""


def of_claude(path):
    """True for plans, memory and the like. No branch of a project is touched, also when `~` is a repository."""
    home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    folders = [*(os.path.join(home, name) for name in OF_CLAUDE), os.environ.get("CLAUDE_PLUGIN_DATA")]
    return any(within(path, os.path.realpath(folder)) for folder in folders if folder)


def shared_folder(git_folder):
    """Return the git directory that all worktrees of a repository share."""
    return os.path.join(git_folder, read(git_folder, "commondir").strip())


def is_bare(git_folder):
    """True for a repository without a working tree. The worktrees next to it have git directories of their own."""
    settings = read(git_folder, "config") + read(git_folder, "config.worktree")
    return bool(re.search(r"^\s*bare\s*=\s*true\b", settings, re.IGNORECASE | re.MULTILINE))


def has_commits(file, branch):
    """False in a new repository. The files of git say so, because git gives the same empty answer when it fails."""
    shared = shared_folder(file.git_folder)
    if os.path.isdir(os.path.join(shared, "reftable")):
        return bool(file.repo.line("rev-parse", "--verify", "--quiet", "HEAD")) or not file.repo.works()
    loose = os.path.join(shared, "refs", "heads", *branch.split("/"))
    return os.path.exists(loose) or f" refs/heads/{branch}\n" in read(shared, "packed-refs")


def surely_free(branch, git_folder):
    """True if nothing can protect this branch. That spares almost every edit the processes of git, 15 ms for each.

    It only looks for a reason to ask git_guard, which knows the rules.
    """
    if "TOOLKIT_PROTECTED_BRANCHES" in os.environ or branch in ("main", "master"):
        return False
    shared = shared_folder(git_folder)
    if os.path.isdir(os.path.join(shared, "reftable")):
        return False
    if read(shared, "refs", "remotes", "origin", "HEAD").strip().endswith(f"/{branch}"):
        return False
    home = os.path.expanduser("~")
    own = os.environ.get("GIT_CONFIG_GLOBAL") or os.path.join(home, ".gitconfig")
    folder = os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    paths = (own, os.path.join(folder, "git", "config"), "/etc/gitconfig", os.path.join(shared, "config"))
    settings = "\n".join(map(git_settings, paths))
    return branch not in re.findall(r'defaultbranch\s*=\s*"?([^\s"#;]+)', settings, re.IGNORECASE)


def git_settings(path, depth=3):
    """Return the text of a settings file of git and of the files it includes, under whatever condition."""
    text = read(path)
    if depth and "[include" in text.lower():
        for name in re.findall(r'^\s*path\s*=\s*"?([^"\n]+)', text, re.IGNORECASE | re.MULTILINE):
            included = os.path.join(os.path.dirname(path), os.path.expanduser(name.strip()))
            text += "\n" + git_settings(included, depth - 1)
    return text


def branch_reason(file, branch, cwd):
    where = "" if within(os.path.realpath(cwd), file.root) else f"-C {shlex.quote(file.root)} "
    return (
        f"`{file.below}` is on the protected branch `{branch}`, where nobody should work directly. Ask the user for the"
        f" name of a new branch with AskUserQuestion, run `git {where}switch -c <name>` and repeat the edit."
        " Uncommitted changes move along. An agent that cannot ask stops here and reports that a branch is needed."
    )


# --- 3. Files that a tool makes ---


def made(file):
    """Say which tool makes this file, or return an empty string for one that people write."""
    given = file.below.split("/")
    parts = [part.lower() for part in given]
    for index, folder in enumerate(parts[:-1]):
        beside = os.path.join(file.base, *given[:index])
        if folder in FOLDERS:
            return f"lies in `{given[index]}`, which {FOLDERS[folder]}"
        if folder == "vendor" and any(os.path.exists(os.path.join(beside, name)) for name in VENDORS):
            return f"lies in `vendor`, which {INSTALLED}"
        if os.path.exists(os.path.join(beside, given[index], "pyvenv.cfg")):
            return f"lies in the virtual environment `{given[index]}`, which {INSTALLED}"
    name = parts[-1]
    for endings, what in ENDINGS:
        if name.endswith(endings) and not (what == RUNNING and file.lies_among(SAMPLE_FOLDERS)):  # for a parser
            return what
    if GENERATED_NAME.search(name) and not HAND_WRITTEN.fullmatch(name):
        return GENERATED
    if name.endswith(".go") and "testdata" not in parts:
        if GENERATED_CODE.search(PACKAGE.split(read(file.path), maxsplit=1)[0]):
            return GENERATED
    folder = next((folder for folder in parts[:-1] if folder in OUTPUT), None)
    if folder and file.ignored:
        return f"lies in `{folder}`, which git ignores. That directory {BUILT}"
    return ""


# --- 4. Files that need the user's word ---


def sensitive(file):
    """Say why the user should decide about this file, or return an empty string."""
    names = {name.lower() for name in file.names}
    if names & LOCK_FILES:
        return "is a lock file. The package manager writes it, and a change by hand can leave wrong versions or hashes."
    if names & {".npmrc", ".pypirc"}:
        return "says where packages come from, and it often holds the token for that registry."
    if names & {"phinx.yml", "phinx.yaml"}:
        return "says on which database the migrations run."
    if ".mcp.json" in names:
        return "names the programs that Claude Code starts as MCP servers."
    found = [CLAUDE.search(path.replace(os.sep, "/")) for path in (file.given, file.path)]
    found = [match.group().lower() for match in found if match]
    if any("/settings" in path for path in found):
        return "decides what Claude may do here and which hooks run."
    if found:
        return "changes how Claude works in this project."
    if not looks_private(file):
        return ""
    if file.lies_in(FIXTURES):
        return "looks like a private file. A sample for a test can stand here, real values cannot."
    return "is tracked by git, so everybody with this repository can read it. It may hold defaults, but no real values."


# --- 5. Secrets ---


def harmless(value):
    """True for what only stands in the place of a secret: a variable, a placeholder, an address, a name, a type.

    Only the form can tell. So a password that looks like a name passes, such as `Summer-2024`, and so does one with a
    letter outside of ASCII, which is mostly a label. A name that ends in a number, such as `newPassword2`, asks.
    """
    if git_guard.PLACEHOLDER.search(value) or REFERENCE.search(value) or not value.isascii():
        return True
    value = value.strip("!$^")
    if UNUSUAL.search(value):
        return False
    parts = [part for part in re.split(r"[^A-Za-z0-9]+", value) if part]
    others = [part for part in parts if not WORD.fullmatch(part) or random(part)]
    return len(parts) - len(others) >= max(len(others), 1) and all(map(NUMBERED.fullmatch, others))


def random(part):
    """True for many letters in a row that nobody could say. A password for an app can have only small letters."""
    runs = [run.lower() for run in LONG.findall(part) if not USUAL.search(run)]
    return any(re.search(r"[^aeiouy]{5}", run) or 4 * len(re.findall(r"[aeiouy]", run)) < len(run) for run in runs)


def secrets(file, text):
    """Return [(line, kind)] for the first secrets that this text would add to the file, in the order of the lines."""
    if file.lies_among(TEST_FOLDERS) or TEST_NAME.search(file.name) or git_guard.ENV_TEMPLATE.search(file.name):
        return []
    # What is there already was somebody's decision. An edit can begin in the middle of a line, so the values count.
    before, text = read(file.path), text.replace("\r\n", "\n")
    lines, found = text.split("\n"), {}
    for number, kind in git_guard.find_secrets(enumerate(lines, 1)):
        line = lines[number - 1]
        values = [match.group().strip() for match in git_guard.SECRET.finditer(line)]
        if "PRIVATE KEY" in line:  # the match is only the marker, which is the same in every key
            values += PRIVATE_KEY.findall("\n".join(lines[number - 1 : number + 100]))[:1]
        if not all(value in before for value in values):
            found[number] = kind
        if len(found) > MOST:
            break
    if file.lies_among(SAMPLE_FOLDERS) or SAMPLE_NAME.search(file.name):
        return sorted(found.items())
    known = set(PIECE.findall(before))
    number, at, more = 1, 0, 0
    for match in ASSIGNED.finditer(text):
        value = match.group(2)
        if more > MOST:
            break
        if known.issuperset(PIECE.findall(value)) or harmless(value):
            continue
        number, at, more = number + text.count("\n", at, match.start(2)), match.start(2), more + 1
        found.setdefault(number, "hard-coded password or token")
    return sorted(found.items())


# --- Entry points ---


def judge(event):
    given = event.get("tool_input") or {}
    path = given.get("file_path") or given.get("notebook_path")
    if not path:
        return None
    texts = (given.get(name) for name in ("content", "new_string", "new_source"))
    text = next((text for text in texts if isinstance(text, str)), "")
    return judge_file(path, text, event.get("cwd") or os.getcwd(), event.get("agent_type"))


def judge_file(path, text, cwd, agent=None):
    """Return a list of (decision, reason) for writing `text` to `path`. Without a text only the path is judged."""
    if common.is_off("edit"):
        return []
    file = File(path, cwd)
    reason = private(file)
    if reason:
        return [("deny", f"`{file.below}` {reason} {common.STOP}")]
    decisions = []
    branch = protected_branch(file)
    if branch and file.repo.failed:
        decisions.append((
            "ask",
            f"git gave no answer, so nothing could check whether `{file.below}` is on a protected branch. Allow this"
            " edit?",
        ))
    elif branch:
        return [("deny", branch_reason(file, branch, cwd))]
    reason = made(file)
    if reason:
        return [("deny", f"`{file.below}` {reason} {common.STOP}")]
    reason = sensitive(file)
    if reason and (agent or "").startswith("toolkit:"):
        return [("deny", f"`{file.below}` {reason} Report it as a decision for the user. {common.STOP}")]
    if reason:
        decisions.append(("ask", f"`{file.below}` {reason} Allow this edit?"))
    found = secrets(file, text) if text else []
    if found:
        listed = ", ".join(f"{kind} in line {number}" for number, kind in found[:MOST])
        more = " and more" if len(found) > MOST else ""
        decisions.append((
            "ask",
            f"The new text for `{file.below}` seems to contain a secret: {listed}{more}. A real one belongs in the"
            " environment or a secret store, a sample one in a test or an example file. Write it anyway?",
        ))
    return decisions
