"""Command guard: stops commands other than git that are hard to take back. `hook.py` asks it before every Bash call.

  deny  deleting home and system directories, rights for everybody, a download that runs in a shell, writing to a disk,
        SQL and tools that empty a database, volumes, namespaces, infrastructure, publishing, deleting a repository,
        the metadata address of a cloud, and every command that names a host of TOOLKIT_PROD_HOSTS
  ask   deleting a directory deeper in the home directory, outside of the project, temporary directories and caches,
        code on the command line of an interpreter with SQL that empties a table, changes of infrastructure, of the
        Terraform state, of clusters, of a swarm and of servers with ansible-playbook, pushes of images unless to a
        registry on this machine, migrations, force-removing containers, deleting a release, a repository on this
        machine or everything in a project with uncommitted changes, running what the same command downloads, and
        emptying a database that the command itself names as one for tests

It judges the commands in the text, not the text, see `shell.py`. So a command that only prints, searches or writes a
text about these things passes. It protects against mistakes and is not a security boundary: a script gets past it.

Known limits, because these cases are rare and would take much code. It does not see SQL files that a client reads by a
command of its own (`mysql -e 'source x.sql'`), what a function prints into a shell or a client, SQL that code puts
together from pieces, and code that an interpreter reads from its input (`python3 <<EOF`). It refuses too much
when a file with SQL is written twice with `>` in the same text, because the first content still counts, and when a
service has the name of a client: `docker compose run mysql grep 'DROP TABLE' x`. It does not know the command lines of
aws, gcloud and other clouds, and tools for databases other than those in WIPES and RULES. It does not ask before ad hoc
`ansible`, and of Pulumi it judges only what `up` and `destroy` do, not its other verbs.

Needs Python 3.9 and only the standard library.
"""

import os
import re
import time
from fnmatch import fnmatchcase
from subprocess import TimeoutExpired

import common
from git_guard import Repo, listed
from shell import MENTIONED, SHELLS, STDIN, VARIABLE, CannotParse, Git, Options, after_options, braces, code, executed
from shell import output, program, quote, resolve, top, walk

TIME_LIMIT = 5  # seconds for one text

# --- Files and disks ---

SCRATCH = ("/tmp", "/var/tmp")
SYSTEM = set("usr etc var bin sbin lib lib64 opt root boot private System Library Applications".split())
# Below the home directory these hold what a tool loads or builds again. A plain `cache` is one only where tools keep
# their files, because it is also the name of ordinary directories.
CACHE = re.compile(
    r"(?:^|/)(?:\.caches?|_cacache|go/pkg/mod|\.cargo/registry|\.m2/repository|\.?pnpm(?:-store|/store)|DerivedData)"
    r"(?:/|$)|^/(?:Library|\.[^/]+)/(?:.*/)?caches?(?:/|$)",
    re.IGNORECASE,
)
RM = ("recursive", "force", "dir", "verbose", "interactive", "one-file-system", "preserve-root", "no-preserve-root")
FIRST = re.compile(rf"(?:{VARIABLE}|[^/])*")  # the first part of a path
UNKNOWN = re.compile(rf"{VARIABLE}|\$\(\)")
MAYBE_EMPTY = re.compile(rf"(?:{UNKNOWN.pattern})+")
STOPS = re.compile(r"\$\{\w+:?\?")  # ${NAME:?} stops the shell
DEFAULT = re.compile(r"\$\{\w+:?[-=](.+)\}", re.DOTALL)
EVERYTHING = re.compile(r"[.{,}]*\*[*.{,}]*")  # `*` and `{*,.*}`: all of what is in a directory
# What `find` accepts in front of -delete that leaves out few files
NO_TEST = {"-depth", "-xdev", "-mount", "-follow", "-maxdepth", "-mindepth", "-type", "-print", "-print0", "-ls"}
FOR_ALL = re.compile(r"0*777|(?:a|ugo)[+=]rwx")
DISK = re.compile(
    r"/dev/(?!(?:null|zero|full|u?random|stdin|stdout|stderr|ptmx|tty\w*|cu\..+|(?:fd|pts|shm|tcp|udp)/.*)$).+"
)

# --- Databases ---

CLIENTS = "psql mysql mariadb sqlite3 sqlite sqlcmd sqlplus duckdb clickhouse clickhouse-client mysqlsh pgcli mycli"
CLIENTS += " snowsql"
MYSQL = ("mysql", "mariadb", "mysqlsh", "mycli")
# The options that name a file with SQL
SCRIPTS = {"psql": ("f", "file"), "sqlcmd": ("i",), "snowsql": ("f", "filename")}
# Strings and comments are gone. What stands in "..." can be a name and stays as such: a string in MySQL, where a
# backslash escapes and `#` begins a comment, a name elsewhere, where $$ ... $$ is a string too.
QUOTED = {
    True: re.compile(
        r"(?P<gone>'(?:[^'\\]|\\.|'')*'|(?:--|\#)[^\n]*|/\*.*?\*/)|\"(?:[^\"\\]|\\.|\"\")*\"|`[^`]*`", re.DOTALL
    ),
    False: re.compile(
        r"(?P<gone>\b[eE]'(?:[^'\\]|\\.|'')*'|'(?:[^']|'')*'|--[^\n]*|/\*.*?\*/|\$(?P<tag>\w*)\$.*?\$(?P=tag)\$)"
        r"|\"(?:[^\"]|\"\")*\"", re.DOTALL
    ),
}
RUNS = re.compile(r"\bdo\s+(?:language\s+\w+\s+)?\$(\w*)\$(.*?)\$\1\$", re.IGNORECASE | re.DOTALL)  # DO $$ ... $$
EXECUTES = re.compile(r"\bexecute\s+(?:format\s*\(\s*)?'((?:[^']|'')*)'", re.IGNORECASE)  # a string that DO runs
TEMPORARY = re.compile(
    r"\bcreate\s+(?:(?:global|local)\s+)?temp(?:orary)?\s+table\s+(?:if\s+not\s+exists\s+)?([\w.]+)", re.IGNORECASE
)
DROP = re.compile(r"\bdrop\s+(?:table|database|schema)\b", re.IGNORECASE)
# At the beginning of a statement, because it is also a right and a kind of trigger: GRANT SELECT, TRUNCATE ON users
TRUNCATE = re.compile(
    r"(?:^|\b(?:begin|then|else|loop)\b)\s*truncate\s+(?!on\b)(?:table\s+)?(?=[\w\"`\[$:])",
    re.IGNORECASE | re.MULTILINE,
)
DELETE = re.compile(r"\bdelete\s+from\b(?!.*\bwhere\b)", re.IGNORECASE | re.DOTALL)
# In front of its value: --execute=DROP ..., -eDROP ..., -NeDROP ...
OPTION = re.compile(r"--[\w-]+=|-\w+?\s*(?=(?:drop|truncate|delete)\s)", re.IGNORECASE)
MONGO = re.compile(r"\bdropDatabase\b(?=\s*\()|\.drop\s*\(\s*\)|\.deleteMany\s*\(\s*\{\s*\}\s*\)")
# The strings of PHP, Python, JavaScript and Ruby. SQL stands in one of them.
STRINGS = re.compile(
    r"\"\"\"(.*?)\"\"\"|\'\'\'(.*?)\'\'\'|\"((?:[^\"\\]|\\.)*)\"|'((?:[^'\\]|\\.)*)'|`((?:[^`\\]|\\.)*)`", re.DOTALL
)
PROSE = re.compile(r"\btruncate\s+(?=(?:the|an?|this|that|it|to|long|text|strings?)\b)", re.IGNORECASE)
# The options that give an interpreter its code
CODE = {"php": ("r",), "python": ("c",), "node": ("e", "p", "pe", "eval", "print"), "ruby": ("e",)}
CODE_VALUES = {"php": ("-d", "-c", "-z"), "python": ("-W", "-X"), "node": ("-r", "-C"), "ruby": ("-r", "-I", "-C")}
TINKER = re.compile(r"(?:->|::)truncate\s*\(\s*\)|\bSchema::drop\w*\s*\(")
# The commands of bq. The first of them in the words is the one that runs, behind the values of global options.
BQ = frozenset("cancel cp extract head insert load ls mk mkdef partition query rm show undelete update wait".split())
# What empties a whole database: the arguments of a program without their options, which stand behind them. If a pattern
# has a group, only that is shown.
WIPES = {
    "prisma": r"migrate reset|db push .*--force-reset",
    **dict.fromkeys(("manage.py", "django-admin"), r"flush|reset_db"),
    **dict.fromkeys(
        ("rails", "rake"), r"(?:.* )?(db:(?:drop|reset|purge|truncate_all|migrate:reset|seed:replant)(?::\w+)?)"
    ),
    **dict.fromkeys(("typeorm", "typeorm-ts-node-commonjs", "typeorm-ts-node-esm"), r"schema:drop"),
    **dict.fromkeys(("sequelize", "sequelize-cli"), r"db:drop|db:migrate:undo:all"),
    "supabase": r"db reset",
    "alembic": r"(?:.* )?(downgrade base)(?!.* --sql)",
    "migrate": r"(?!(?:.* )?create )(?:.* )?(drop|down(?= .*-all))",
    "goose": r"(?!(?:.* )?create )(?:.* )?(reset|down-to 0)",
    **dict.fromkeys(("redis-cli", "valkey-cli"), r"(?i:flushall|flushdb)"),
}
WIPE_VALUES = "a d h i n p r s u schema config user pass workdir profile settings".split()

# --- Databases for tests ---

# The name, address or file of one: app_test, ${APP}_test, postgres://localhost/app_test?sslmode=disable, app_test.db.
# The value of $APP_test is not known.
TEST_NAME = re.compile(r"(?!\w+://[^/]*$|.*\$\w+$)[^?=]*_test(?:\.(?:db|sqlite3?))?(?:\?.*)?", re.DOTALL)
# What else a script for a client works on: `use shop`, `\c shop`, `db.getSiblingDB("shop")`
SWITCH = re.compile(r"(?:\buse\s+|\\c(?:onnect)?\s+|\bgetSiblingDB\s*\(\s*)[`\"'\[]?([\w-]+)", re.IGNORECASE)
CLIENT_VALUES = (
    "c command d dbname D database e execute eval h host o output P port pset Q S socket u user U username v set"
    " variable password maintenance-db".split()
)
SNOWFLAKE_VALUES = (
    "q query f filename a accountname u username d dbname s schemaname r rolename w warehouse o option D variable h host"
    " p port c connection config private-key-path authenticator".split()
)
# --env=test, -e test, APP_ENV=test, -e RAILS_ENV=test
ENVIRONMENT = re.compile(
    r"(?<!\S)(?:(?:--env(?:ironment)?[= ]|-e[= ]?)(?:\w*ENV=)?|\w*ENV=)([\w-]+)(?!\S)", re.IGNORECASE
)
# .env.test, DATABASE_URL=postgres://localhost/app_test, --database app_test, --settings=app.settings.test
TEST_PLACE = re.compile(
    r"(?:\.env\.test(?:ing)?(?:\.local)?|(?:(?:database|db_?name|url|uri|dsn)[= ]|://[^\s/?]*/)[^\s?]*_test(?:\?\S*)?"
    r"|settings(?:_module)?[= ]\S*\.test(?:ing)?)(?!\S)",
    re.IGNORECASE,
)

# --- Downloads ---

LOADERS = {
    "curl": "o H d X u A e b c F T m w x E r K output output-dir header data request user".split(),
    "wget": "O P o a t T w e U i output-document directory-prefix header".split(),
}
INTERPRETER = re.compile(r"(?:python|pypy|php)[\d.]*|py|node|bun|ruby|perl")

# --- Hosts ---

METADATA = re.compile(r"(?<![\d.])169\.254\.169\.254(?!\.?\d)")
# Commands that only print, search or change text, and words in front of a block whose commands are judged on their own
QUIET = set(
    "for select case"
    " echo printf cat bat grep egrep fgrep rg ag ack head tail less more wc diff cmp ls tree stat file find fd sed awk"
    " jq yq sort uniq cut tr tee touch mkdir cd pushd popd test [ [[ true false : which type man basename dirname"
    " realpath readlink read".split()
)
REMOTE = ("push", "pull", "fetch", "clone", "ls-remote", "remote", "archive", "submodule")  # git, the rest is local
FILTERS = ("--filter", "--grep")  # the name of a test, not of a host
TESTS = {"pytest": "-k", "jest": "-t", "vitest": "-t", "playwright": "-g", "mocha": "-g"}  # and its short form
SHORT = (re.compile(r"-\w(?=.)"), re.compile(r"-[A-Za-z]{1,4}?h(?=.)"))  # in front of a host: -hHOST, -AthHOST
TEXTS = {"gh": ("t", "b", "n", "title", "body", "notes"), "glab": ("t", "m", "d", "title", "message", "description")}

# --- Which rule judges a program ---

RULES = {
    "rm": "delete",
    "chmod": "rights",
    "find": "find",
    **dict.fromkeys(("dd", "tee", "shred", "wipefs"), "disk"),
    **dict.fromkeys(CLIENTS.split(), "client"),
    "dropdb": "dropdb",
    **dict.fromkeys(("mysqladmin", "mariadb-admin"), "mysqladmin"),
    "artisan": "artisan",
    "wp": "wp",
    "bq": "bq",
    **dict.fromkeys(("console", "doctrine", "doctrine-migrations"), "doctrine"),
    "phinx": "phinx",
    **dict.fromkeys(WIPES, "wipe"),
    **dict.fromkeys(("mongosh", "mongo"), "mongo"),
    **dict.fromkeys(("docker", "podman", "docker-compose", "podman-compose"), "docker"),
    **dict.fromkeys(("kubectl", "oc"), "kubectl"),
    "helm": "helm",
    **dict.fromkeys(("terraform", "tofu", "terragrunt"), "terraform"),
    "pulumi": "pulumi",
    "helmfile": "helmfile",
    "argocd": "argocd",
    "ansible-playbook": "playbook",
    **dict.fromkeys(("npm", "yarn", "pnpm", "bun", "cargo", "poetry", "uv", "gem", "twine"), "publish"),
    **dict.fromkeys(("changeset", "lerna", "semantic-release"), "publish"),
    **dict.fromkeys(("gh", "glab"), "hosting"),
}
OUTSIDE = ("delete", "find", "rights", "disk")  # rules for the files of this machine, not for those in a container
# Programs that run another one in a container or from the packages of the project
CONTAINERS = ("docker", "podman", "docker-compose", "podman-compose", "kubectl", "oc")
RUNNERS = {
    *CONTAINERS,
    *"php herd valet frankenphp symfony sail ddev lando composer npx npm pnpm pnpx yarn bun bunx".split(),
    *"poetry uv uvx pipenv bundle".split(),
}
EXEC = "e env env-file u user w workdir detach-keys index n namespace c container".split()
VERSION = re.compile(r"(?<=\w)(?::[\w.-]+)?(?:@[\w.:^~-]+)?$")  # prisma@latest, hashicorp/terraform:1.9
MOST = 5  # commands that are looked for in the words of a runner
# The verbs of terraform. Terragrunt has other words in front of them: `run-all`, `stack run`, and values of options.
TERRAFORM = set(
    "apply console destroy fmt force-unlock get graph import init login logout metadata modules output plan providers"
    " refresh show stacks state taint test untaint validate version workspace".split()
)
# Those of them that change the state, apart from `apply` and `destroy`
STATE_CHANGES = ("force-unlock", "import", "refresh", "state mv", "state push", "state rm", "taint", "untaint")

# The verbs of kubectl and oc that change a cluster, apart from `delete`. An unknown verb passes.
CHANGES = frozenset(
    "annotate apply autoscale cordon create drain edit expose label patch replace run scale set taint uncordon".split()
)
ROLLOUTS = ("pause", "restart", "resume", "undo")

# What changes a swarm
SWARM = {
    "stack": ("deploy", "up", "rm", "remove", "down"),
    "service": ("create", "update", "scale", "rollback", "rm", "remove"),
}
# A registry on this machine. `localhost:5000` without a `/` is the image `localhost` on Docker Hub.
LOCAL = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[^/]+)?/")
# The options of a push and of a build that take the next word, so that it is not read as the image
PUSH_VALUES = (
    "add-compression authfile cert-dir compression-format compression-level creds digestfile encrypt-layer"
    " encryption-key f format platform retry retry-delay sign-by sign-by-sigstore sign-by-sigstore-private-key"
    " sign-by-sq-fingerprint sign-passphrase-file".split()
)
BUILD_VALUES = ("t", "tag", "o", "output", "f", "file")
PUSH_FLAG = re.compile(r"--push(?:=(?!false|0).*)?")

# A playbook by its name: a file, or three or more parts as in a collection
PLAYBOOK = re.compile(r".*\.ya?ml|[A-Za-z_]\w*(?:\.[A-Za-z_]\w*){2,}")
# The options of ansible-playbook that only check or list, and those that take the next word
PLAYBOOK_READS = ("check", "syntax-check", "list-hosts", "list-tasks", "list-tags", "version", "help")
PLAYBOOK_VALUES = (
    "u user c connection T timeout t tags i inventory inventory-file l limit e extra-vars f forks M module-path"
    " private-key key-file ssh-common-args sftp-extra-args scp-extra-args ssh-extra-args connection-password-file"
    " conn-pass-file become-method become-user become-password-file become-pass-file skip-tags vault-id"
    " vault-password-file vault-pass-file start-at-task".split()
)

# What a text that cannot be read must not contain
HAZARD = re.compile(
    r"\brm\s+(?:-\S+\s+)*-\w*[rR]\w*|\bdrop\s+(?:table|database|schema)\b|\btruncate\s+\w+|\bdelete\s+from\b"
    r"|\bmkfs\b|\bof=/dev/\w+|\bmigrate:(?:fresh|refresh|reset)\b|\bdb:(?:wipe|drop|reset)\b"
    r"|\b(?:schema|database):drop\b|\bmigrate\s+reset\b|--force-reset\b|\bflush(?:all|db)\b|\bdropDatabase\b"
    r"|\bvolume\s+(?:rm|prune)\b|\b(?:terraform|tofu|pulumi)\b.*\b(?:destroy|apply|up)\b|\bkubectl\b.*\bdelete\b"
    r"|\brepo\s+delete\b|\bdropdb\b|\bmysqladmin\b.*\bdrop\b"
    r"|\b(?:npm|yarn|pnpm|bun|cargo)\s+publish\b|\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b",
    re.IGNORECASE,
)


def plain(path):
    """Return the path with `/` between its parts, and without the /private that macOS puts in front of some."""
    path = re.sub(r"^/+", "/", os.path.normpath(path).replace(os.sep, "/"))
    return re.sub(r"^/private(?=/(?:tmp|var|etc)(?:/|$))", "", path)


def inside(path, folder):
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def is_repository(folder):
    return os.path.lexists(f"{folder}/.git")


def short(text):
    return text if len(text) <= 80 else text[:80] + "..."


def given(words):
    """Return the text that a command reads from its input, as far as the command line shows it."""
    if words.stdin is not None:
        return words.stdin
    return "\n".join(filter(None, map(output, words.pipe)))


def destroys(text, client=""):
    """Yield what this SQL does to whole tables and databases, each with their names."""
    def runs(found):
        return " ; " + EXECUTES.sub(r" ; \1 ; ", found.group(2)) + " ; "

    def bare(found):
        """A name in quotes stays, and any other text does not."""
        name = found.group()[1:-1]
        return " " if found.group("gone") else name if re.fullmatch(r"\w+", name) else '"x"'

    for in_mysql in (client in MYSQL,) if client else (True, False):
        plain_text = QUOTED[in_mysql].sub(bare, text if in_mysql else RUNS.sub(runs, text))
        temporary = set()  # tables that the text itself creates, and that end with it
        for statement in plain_text.split(";"):
            temporary.update(name.lower() for name in TEMPORARY.findall(statement))
            for rule, what in ((DROP, ""), (TRUNCATE, "TRUNCATE"), (DELETE, "DELETE without WHERE")):
                found = rule.search(statement)
                names = tables(statement[found.end() :]) if found else set()
                if not names <= temporary:
                    yield what or " ".join(found.group().upper().split()), names


def destroys_in_code(text):
    """Yield the same for the strings in a piece of code. A string that names no table only talks about SQL."""
    text = PROSE.sub(" ", text)
    for found in STRINGS.finditer(text):
        for what, names in destroys(next(filter(None, found.groups()), "")):
            has_condition = what.startswith("DELETE") and re.search(r"\bwhere\b", text[found.end() :], re.IGNORECASE)
            if any(names) and not has_condition:  # "DELETE FROM a " + "WHERE id = 1"
                yield what, names


def inline_code(words):
    """Return the code on the command line of an interpreter: `php -r '...'`, `python3 -c '...'`, or an empty string."""
    kind = next((kind for kind in CODE if re.fullmatch(rf"{kind}[\d.]*", words.program)), None)
    kind = kind or ("python" if re.fullmatch(r"py|pypy[\d.]*", words.program) else None)
    for at, word in enumerate(words[1:], 1) if kind else ():
        if words[at - 1] in CODE_VALUES[kind]:
            continue
        if not word.startswith("-"):
            break  # a script, whose arguments follow
        name, equals, value = word.lstrip("-").partition("=")
        if word.startswith("--"):
            if name in CODE[kind]:
                return value if equals else " ".join(words[at + 1 : at + 2])
        elif name in CODE[kind] or re.fullmatch(r"[a-zA-Z]+", name) and name[-1] in CODE[kind]:
            return " ".join(words[at + 1 : at + 2])
        elif name[:1] in CODE[kind]:
            return word[2:]  # -r'...'
    return ""


def are_tests(names):
    """Whether these are databases for tests. Without a name nobody knows."""
    return bool(names) and all(map(TEST_NAME.fullmatch, names))


def in_test(words):
    """Whether these words name a test environment or a test database, and no other environment."""
    # Without SQL and scripts, which name other things, and without $APP_test, whose value is not known
    text = " ".join(word for word in words if not re.search(r"\s|\$\w+_test\b", word))
    named = ENVIRONMENT.findall(text)
    return {name.lower() for name in named} <= {"test", "testing"} and bool(named or TEST_PLACE.search(text))


def connection(words):
    """Return the database that the command line of a client names, or an empty string."""
    in_mysql = words.program in MYSQL
    values = CLIENT_VALUES if in_mysql else [*CLIENT_VALUES, "f", "file", "p"]
    values = SNOWFLAKE_VALUES if words.program == "snowsql" else values
    options = Options(words[1:], values=values, attached=("p",) if in_mysql else ())
    return options.value("d", "dbname", "D", "database") or next(iter(options.args), "")


def tables(text):
    """Return the names at the beginning of this text: `if exists a, b cascade`."""
    text = re.sub(r"^\s*(?:(?:if\s+exists|only)\s+)*", "", text, flags=re.IGNORECASE)
    return {re.split(r"[\s(]", part.strip(), maxsplit=1)[0].lower() for part in text.split(",")}


def saved(words):
    """Return the files in which curl or wget keeps what it loads."""
    options = Options(words[1:], values=LOADERS[words.program])
    last = [re.sub(r"[?#].*", "", url).rstrip("/").rpartition("/")[2] for url in options.args if "/" in url]
    if words.program == "curl":
        named = options.every("o", "output") + (last if options.has("O", "remote-name", "remote-name-all") else [])
    else:
        named = options.every("O", "output-document") or last
    folder = options.value("P", "directory-prefix", "output-dir") or ""
    return [os.path.join(folder, name) for name in named if name != "-"]


def program_file(words):
    """Return the file whose code this command runs, "-" for its standard input, or None if it names no file.

    For `python3 -c "$(...)"` and `python3 <(...)` that is "$()".
    """
    kind, script = code(words)
    if kind:
        return {"file": script, "stdin": words.source or "-"}.get(kind)
    if not INTERPRETER.fullmatch(words.program):
        return words[0] if "/" in words[0] else None
    args = words[1:]
    while args and re.fullmatch(r"-[uBIEsSqcer]+", args[0]):
        del args[0]
    if not args or args[0] in (*STDIN, "--"):
        return words.source or "-"
    return None if args[0].startswith("-") else args[0]


def after_container(words):
    """Return where the command of `docker exec` begins: the container in front is often called like a program."""
    if "exec" not in words:
        return 1
    if words.program in ("kubectl", "oc") and "--" in words:
        return words.index("--") + 1
    return len(words) - len(after_options(words[words.index("exec") + 1 :], EXEC)) + 1


def means(word, name):
    """Whether a console of Symfony or Laravel takes this for `name`: `d:d:d` is `doctrine:database:drop`."""
    given_parts, parts = word.split(":"), name.split(":")
    return len(given_parts) == len(parts) and all(
        part and full.startswith(part) for part, full in zip(given_parts, parts)
    )


def own_words(words):
    """Return the words that kubectl reads itself. Those behind `--` belong to the program in the container."""
    if words.program in ("kubectl", "oc") and "--" in words:
        return words[: words.index("--")]
    return words


def docker_args(words):
    """Return the words of `docker` or `podman` from the command on, behind the options of the program itself."""
    values = "H host c context config l log-level tlscacert tlscert tlskey connection url identity".split()
    return after_options(words[1:], values)


def pushed(program, args):
    """Return the command of `docker` or `podman` here that pushes to a registry on another machine, or ""."""
    group, rest = [], args
    if rest[:1] and rest[0] in ("image", "manifest", "builder", "buildx"):
        group, rest = rest[:1], after_options(rest[1:], ("builder",))
    if rest[:1] == ["imagetools"]:
        group, rest = [*group, "imagetools"], after_options(rest[1:], ("builder",))
    if not rest:
        return ""
    command, rest = " ".join([*group, rest[0]]), rest[1:]
    if command in ("push", "image push", "manifest push"):
        names = Options(rest, values=PUSH_VALUES).args
        image = names[-1].removeprefix("docker://") if names else ""  # podman takes a destination behind the image
        # podman calls every image that it built `localhost/<name>`, which says nothing about where it goes
        built = program.startswith("podman") and len(names) == 1 and names[0].startswith("localhost/")
        return "" if LOCAL.match(image) and not built else command
    options = Options(rest, values=BUILD_VALUES)
    images = [tag.lstrip("=") for tag in options.every("t", "tag")]
    push = any(map(PUSH_FLAG.fullmatch, rest))
    if command in ("bake", "buildx bake", "buildx f", "builder bake"):  # the names of the images are in its file
        return command if push and "--print" not in rest else ""
    if command in ("build", "image build", "builder build", "buildx build", "buildx b"):
        for spec in options.every("o", "output"):
            # type=image,"name=a,b",push=true
            fields = re.findall(r'"[^"]*"|[^,]+', spec.lstrip("="))
            output_of = dict(field.strip('"').partition("=")[::2] for field in fields)
            push |= output_of.get("type") == "registry" or output_of.get("push", "").lower() in ("true", "1")
            images += filter(None, output_of.get("name", "").split(","))
    elif command == "buildx imagetools create":
        push = True
    local = images and all(map(LOCAL.match, images))
    return command if push and not local else ""


def is_dry(words):
    if RULES.get(words.program) == "docker" and docker_args(words)[:1] in (["service"], ["stack"]):
        return False  # they have no dry run, so such a word belongs to the program in the container
    words = own_words(words)
    return any(re.fullmatch(r"--dry-run(?:=(?!none|false).*)?", word) for word in words)


def production_host(text):
    """Return the host of TOOLKIT_PROD_HOSTS that a text names, or an empty string.

    A host covers its subdomains, but not names that only look like it: notprod.example.com, prod.example.com.evil.org.
    """
    for host in os.environ.get("TOOLKIT_PROD_HOSTS", "").lower().replace(",", " ").split():
        host = host.lstrip(".")
        if host and re.search(rf"(?<![\w-]){re.escape(host)}(?![\w-]|\.\w)", text.lower()):
            return host
    return ""


def addressed(words):
    """Return the words in which the name of a host means that host, and not a text about it."""
    name, args = words.program, words[1:]
    if name in QUIET:
        return []
    if name in SHELLS or name in ("eval", "trap", "su", "runuser") or words.calls:
        if code(words)[0] != "file":
            return words.prefix  # the commands in the text are judged on their own
    elif name == "git":
        git = Git(words)
        if git.name and git.name not in REMOTE:
            return []
        args = git.args
    elif name in TEXTS:
        options = Options(args, values=(*TEXTS[name], "R", "repo", "hostname", "F", "f", "X", "H", "B", "base", "head"))
        return [*words.prefix, *options.args, *(value for key, value in options.given if key not in TEXTS[name])]
    filters = {*FILTERS, *(TESTS[tool] for tool in map(program, words) if tool in TESTS)}
    args = [word for before, word in zip(["", *args], args) if not {before, word.partition("=")[0]} & filters]
    found = [*words.prefix, *args, given(words)]
    found += [begin.sub("", word, 1) for word in args for begin in SHORT if begin.match(word)]
    return [word for word in found if not word.lower().startswith("no_proxy=")]


# --- Judging one text ---


class Guard:
    def __init__(self, directory, project):
        self.start = directory
        self.home, self.project = plain(os.path.expanduser("~")), plain(project)
        self.around = plain(top(project) or project)  # the repository, when the session began in a part of it
        self.temporary = {plain(path) for path in (*SCRATCH, os.environ.get("TMPDIR")) if path}
        self.context = []  # the words of the current command, and what a runner in front of it says about it
        self.written, self.loaded = {}, set()  # the text of files that the command writes, and those it downloads
        self.denied, self.asked, self.errors = [], [], []
        self.personal = []  # what is deleted deeper in the home directory
        self.away = False  # whether a part of the text runs on another machine
        self.unsure = []  # also refused, but the command can be repeated in a better form

    def judge(self, text):
        until, problems = min(time.monotonic() + TIME_LIMIT, common.until), []
        try:
            for words in walk(text, self.start):
                try:
                    self.look(words)
                except CannotParse as problem:  # in a part of this command
                    problems.append(problem)
                except Exception as error:  # keep what the other commands gave
                    self.errors.append(f"{type(error).__name__}: {error}")
                if time.monotonic() > until:
                    raise CannotParse("it takes too long")
        except CannotParse as problem:
            problems.append(problem)
        if self.personal:
            where = "in the home directory, outside of this project"
            where += ", or in the one on the machine that `ssh` connects to" if self.away else ""
            self.asked.append(
                f"This deletes {listed(self.personal)} {where}. `rm` moves nothing to the trash, so everything in it would"
                " be gone."
            )
        found = HAZARD.search(text) if problems else None
        host = production_host(text) if problems else ""
        if found or host:
            self.asked.append(
                f"This command could not be read completely ({problems[0]}), and it contains"
                f" `{short(found.group()) if found else host}`."
            )

    def look(self, words):
        for target in words.targets:
            self.writes_to(target)
        if "--help" in words:
            return
        self.away |= words.program == "ssh"
        self.hosts(words)
        self.runs_download(words)
        self.apply(words)
        if words.targets or words.program == "tee" or words.program in LOADERS:
            self.note_files(words)

    def note_files(self, words):
        """Remember what this command writes to files, and which of them come from the network."""
        names, text = list(words.targets), output(words)
        if words.program == "tee":
            names, text = names + Options(words[1:]).args, self.reads(words)
        elif words.program in LOADERS:
            names += saved(words)
        elif words.group:
            text = "".join(filter(None, map(output, words.group)))
        loads = any(item.program in LOADERS for item in (words, *words.pipe, *words.group))
        for path in filter(None, (resolve(name, words.directory) for name in names)):
            if text:
                self.written[path] = self.written.get(path, "") + text
            if loads:
                self.loaded.add(path)

    def reads(self, words):
        """Return what a command reads from its input, also from files that the same text writes."""
        files = [words.source, *(name for item in words.pipe if item.program == "cat" for name in item[1:])]
        paths = [resolve(name, words.directory) for name in files if name]
        return "\n".join(filter(None, [given(words), *(self.written.get(path) for path in paths)]))

    def runs_download(self, words):
        if any(command.program in LOADERS for command in executed(words)):
            self.denied.append(
                "This runs code from the network that nobody has read. Download it to a file and read it, then run it."
            )
            return
        file, sources = program_file(words), []
        if INTERPRETER.fullmatch(words.program):
            sources = words.inner if file == "$()" else words.pipe if file == "-" and words.stdin is None else []
        if any(command.program in LOADERS for command in sources):
            self.asked.append(f"`{words.program}` runs a program from the network that nobody has read.")
        elif file and self.loaded and resolve(file, words.directory) in self.loaded:
            self.asked.append(f"This downloads `{short(file)}` and runs it, before anybody has read it.")

    def apply(self, words, depth=2, direct=True, before=()):
        """Use the rule for this program, and those for what a runner starts, such as `docker exec app psql ...`.

        `before` are the words in front of it. A container does not get the variables in front of `docker`.
        """
        name = words.program
        before = [*before, *(() if name in CONTAINERS else words.prefix)]
        self.context, self.direct = [*before, *words], direct
        rule = RULES.get(name) or ("disk" if name.startswith("mkfs") else "code" if inline_code(words) else None)
        if rule and (direct or rule not in OUTSIDE) and not is_dry(words):
            getattr(self, f"on_{rule}")(words)
        for at in self.starts(words) if depth else ():
            rest = words[at + 2 :] if words[at + 1 : at + 2] == ["--"] else words[at + 1 :]  # npm exec prisma -- ...
            text, read = quote([VERSION.sub("", words[at]), *rest]), self.reads(words)
            if read:
                text += f" <<'TOOLKIT-END'\n{read}{'' if read.endswith(chr(10)) else chr(10)}TOOLKIT-END\n"
            for started in walk(text, words.directory):
                self.apply(started, depth - 1, direct=False, before=[*before, *words[:at]])

    @staticmethod
    def starts(words):
        """Return where in the words another command may begin that this one runs."""
        def is_known(at, *names):
            return any(program(VERSION.sub("", words[at])) in known for known in names)

        name = words.program
        if re.match(r"python|py$", name) and words[1:2] == ["-m"]:
            return [2]
        if name in RUNNERS or re.fullmatch(r"php[\d.]+", name):
            first = after_container(words) if name in CONTAINERS else 1
            known = (
                at for at in range(first, len(words))
                if is_known(at, RULES, SHELLS) or INTERPRETER.fullmatch(program(words[at])) and words[at + 1 : at + 2]
                and words[at + 1].startswith("-") and program(words[at]) != "bun"
            )
            return [at for _, at in zip(range(MOST), known)]
        if INTERPRETER.fullmatch(name):  # python3 manage.py flush
            file = program_file(words)
            return [words.index(file)] if file in words and program(file) in RULES else []
        if "--" not in words[:-1] or name in QUIET or name in RULES or name == "git" or code(words)[0]:
            return []
        at = words.index("--") + 1  # some launcher: vault-run production -- terraform destroy
        return [at] if is_known(at, RULES, SHELLS, RUNNERS) else []

    # Files and disks

    def on_delete(self, words):
        options = Options(words[1:], names=RM)
        if options.has("r", "R", "recursive"):
            self.deletes(options.args + (options.paths or []), words)
            if "xargs" in map(program, words.prefix):
                for found in (item for item in words.pipe if item.program == "find"):
                    self.finds(*self.find_parts(found), found)

    @staticmethod
    def find_parts(words):
        """Return where `find` begins, and its tests and actions."""
        args = words[1:]
        while args and re.fullmatch(r"-[EHLPX]+|-O\d", args[0]):
            del args[0]
        at = next((at for at, word in enumerate(args) if word[:1] in ("-", "(", "!")), len(args))
        return args[:at] or ["."], args[at:]

    def finds(self, starts, tests, words):
        """Ask when a recursive delete gets what `find` finds in the home directory. Its tests may name what is made."""
        names = [name for test, name in zip(tests, tests[1:]) if test in ("-name", "-iname")]
        if not names or not {"!", "-not", "-o", "-or", ","}.isdisjoint(tests):
            names = ["?"]
        for start in starts:
            for name in names:
                path = resolve(f"{self.with_names(start, words)}/{name}", words.directory)
                path = path and plain(path)
                if not path or any(inside(path, folder) for folder in self.temporary) or not self.is_personal(path):
                    continue
                found = f"`{short(f'{start}/{name}')}`"
                self.personal.append(found if name != "?" else f"what it finds in `{short(start)}`")
                break

    def on_find(self, words):
        """Without a test in front of it, `find ~ -delete` is the same as `rm -r ~/*`."""
        (starts, rest), tested = self.find_parts(words), False
        for index, word in enumerate(rest):
            removes = word in ("-exec", "-execdir") and "rm" in map(program, rest[index + 1 : index + 3])
            if (word == "-delete" or removes) and not tested:
                self.deletes([f"{path}/{names}" for path in starts for names in ("*", ".*")], words)
                return
            if removes:
                command = rest[index + 1 :]
                command = command[: next((at for at, end in enumerate(command) if end in (";", "+")), len(command))]
                if Options(command, names=RM).has("r", "R", "recursive"):
                    self.finds(starts, rest[:index], words)
                return
            tested |= word.startswith("-") and word not in NO_TEST

    def deletes(self, targets, words):
        for target in (one for target in targets for one in braces(target)):
            begins = self.unknown_beginning(target, words)
            why = "" if begins else self.precious(target, words)
            what = f"This deletes `{short(target)}` with everything in it. That path"
            if why:
                self.denied.append(
                    f"{what} {why}. Name the exact directory inside the project, or let the user run it."
                )
                return
            if begins and not self.unsure:
                self.unsure.append(f"{what} begins with {begins} `${{NAME:?}}`, which stops the command in that case.")

    @staticmethod
    def certain(part, words):
        """Whether these variables have a value, or else the shell stops, takes another word, or the text tests it."""
        tested = words.certain.intersection(MENTIONED.findall(part))
        return bool(STOPS.search(part) or DEFAULT.fullmatch(part) or tested)

    @staticmethod
    def filled(part, words):
        """Whether these variables get their value from a command, which is mostly not empty."""
        names = MENTIONED.findall(part)
        if words.function and any(re.fullmatch(r"\d+|[@*]", name) for name in names):
            return True  # nothing in the text calls this function, so its arguments come from elsewhere
        return "$()" in part or any(name in words.filled for name in names)

    def unknown_beginning(self, target, words):
        """Say what is unknown at the beginning of this path, if it leads to another place when that is empty."""
        first = FIRST.match(target).group()
        if not MAYBE_EMPTY.fullmatch(first) or resolve(first, words.directory) is not None:
            return ""
        everything = re.fullmatch(rf"/+{EVERYTHING.pattern}", target[len(first) :])
        if self.certain(first, words) or self.filled(first, words) and not everything:
            return ""
        if "$()" in first:
            return "the output of a command, which may be empty. Put it into a variable and use"
        return "a variable that may be empty. Repeat it with"

    def with_names(self, target, words):
        """Put `?` for what has an unknown value, as for any name, and nothing for what may be empty."""
        def value(found):
            part = found.group()
            if resolve(part, words.directory) is not None:
                return part  # $HOME, $PWD and $TMPDIR
            return "?" if self.certain(part, words) or self.filled(part, words) else ""

        return UNKNOWN.sub(value, target)

    def precious(self, target, words):
        """Say why nobody deletes this directory by command, or return an empty string."""
        if not target or target.startswith("{}"):  # what `find -exec` and `xargs -I{}` put in is not known
            return ""
        first = FIRST.match(target).group()
        if first.startswith("$") and resolve(first, words.directory) is None:
            word = DEFAULT.fullmatch(first)
            return self.precious(re.sub("[\"']", "", word.group(1)) + target[len(first) :], words) if word else ""
        target = self.with_names(target, words)
        path = resolve(target, words.directory)
        if not path:
            return ""
        path, contents = plain(path), False
        folder, _, last = path.rpartition("/")
        history = last == ".git" or last.startswith(".") and fnmatchcase(".git", last) and is_repository(folder)
        while EVERYTHING.fullmatch(path.rpartition("/")[2]):
            path, contents = path.rpartition("/")[0] or "/", True
        relative = not os.path.isabs(resolve(target, "") or "/")
        if path == "/":
            return "is the whole disk"
        if inside(self.home, path):
            return "is or holds the home directory"
        if words.guessed and relative and (contents or path == plain(words.directory)):
            self.asked.append(
                f"`rm` deletes `{short(target)}`, and the command does not say in which directory it runs."
            )
            return ""
        if any(inside(path, folder) for folder in self.temporary) and not inside(self.project, path):
            return ""
        if history or not contents and is_repository(path):
            self.asked.append(
                f"`{short(target)}` holds a repository with its history. Commits, stashes and changes in it may be"
                " nowhere else."
            )
        elif contents and (path == self.project or is_repository(path)):
            self.uncommitted(target, path)
        if not inside(self.home, self.project) and inside(path, self.project) and (contents or path != self.project):
            return ""
        if inside(self.project, path):
            return "is or holds the directory of this project"
        if path.rpartition("/")[0] == self.home:
            return "lies directly in the home directory"
        parts = path.split("/")[1:]
        of_system = parts[0] in SYSTEM or re.search(r"[*?\[{]", parts[0])
        if of_system and (self.home == "/" or not inside(path, self.home)):
            return "belongs to the system"
        if parts[0] in ("Users", "home") and len(parts) < 3:
            return "holds the files of a user"
        if relative and plain(target).startswith("../.."):
            return "lies more than one level above the current directory"
        if not history and not is_repository(path) and self.is_personal(path):
            self.personal.append(f"`{short(target)}`")
        return ""

    def is_personal(self, path):
        """Whether this path in the home directory may hold what nobody can make again."""
        home = self.home.lower()  # macOS does not care for upper and lower case
        if home == "/" or not inside(path.lower(), home) or CACHE.search(path[len(home) :]):
            return False
        if inside(path, self.around) and not inside(self.home, self.around):
            return False
        return not self.is_made(path)

    @staticmethod
    def is_made(path):
        """Whether an installer or a build makes this directory again, also in another worktree."""
        from edit_guard import FOLDERS, OUTPUT

        if not FOLDERS.keys().isdisjoint(path.split("/")):
            return True
        root = top(path)
        if not root or {*OUTPUT, "vendor", "cache"}.isdisjoint(path[len(root) :].split("/")):
            return False
        try:  # in some projects these hold source code
            return Repo(root).git("check-ignore", "--quiet", "--", path) is not None
        except (OSError, TimeoutExpired):
            return False

    def uncommitted(self, target, path):
        """Ask before everything in a working tree goes, if some of it is in no commit."""
        try:
            files = Repo(path).changed(["."], untracked=True)
        except (RuntimeError, TimeoutExpired):
            files = ["git gave no answer"]
        if files:
            self.asked.append(f"`{short(target)}` includes work that is in no commit: {listed(files)}.")

    def on_rights(self, words):
        mode = next(iter(Options(words[1:]).args), "")
        if any(FOR_ALL.fullmatch(clause) for clause in mode.split(",")):
            self.denied.append(
                f"`chmod {mode}` lets every user of the machine change these files. Give only the rights that are"
                " needed, such as `u+x` or 755."
            )

    def on_disk(self, words):
        for word in words[1:]:
            self.writes_to(word[3:] if words.program == "dd" and word.startswith("of=") else word)

    def writes_to(self, path):
        if DISK.fullmatch(path):
            self.empties(f"Writing to the device `{short(path)}`", "destroys what is on it")

    # Databases

    def empties(self, what, does, tested=False):
        """Refuse it. `tested`: the command says that this is a database for tests, and then the user can say yes."""
        if tested:
            self.asked.append(f"{what} {does}. The command names a test environment or a test database.")
        else:
            self.denied.append(f"{what} {does}. If it is meant, the user can run it.")

    def sql(self, texts, client="", places=()):
        """`places` are the databases it runs in. DROP DATABASE names its own, and so can a table in MySQL."""
        places = [*filter(None, places), *SWITCH.findall("\n".join(texts))]
        for what, names in (each for text in texts for each in destroys(text, client)):
            if what == "DROP DATABASE" or client in MYSQL and what == "DROP SCHEMA":
                hit = names
            else:
                hit = places + [name.rpartition(".")[0] for name in names if client in MYSQL and "." in name]
            self.empties(f"`{what}`", "deletes data that cannot be brought back", are_tests(hit))

    def on_client(self, words):
        texts = [OPTION.sub("", word, 1) if word.startswith("-") else word for word in words[1:]]
        names = SCRIPTS.get(words.program, ())
        paths = [resolve(name, words.directory) for name in Options(words[1:], values=names).every(*names)]
        texts += [self.reads(words), *(self.written.get(path, "") for path in paths)]
        self.sql(texts, words.program, [connection(words)])

    def on_wp(self, words):
        """`wp db query` hands its SQL to the client of MySQL. The others empty the database themselves."""
        args = [word for word in words[1:] if not word.startswith("-")]
        if args[:2] in (["db", "reset"], ["db", "clean"], ["db", "drop"], ["site", "empty"]) and "--help" not in words:
            what = f"`wp {args[0]} {args[1]}`"
            self.empties(what, "deletes data that cannot be brought back", in_test(self.context))
        if args[:2] == ["db", "query"]:
            self.sql([*args[2:], self.reads(words)], "mysql", ["_test"] if in_test(self.context) else [])

    def on_bq(self, words):
        """`bq rm` only leads to a question, because BigQuery keeps what was deleted for some days."""
        if next((word for word in words[1:] if word in BQ), "") == "rm" and "--help" not in words:
            self.asked.append("`bq rm` deletes a table or a whole dataset.")
        if "query" in words[1:] and not any(re.fullmatch(r"--?dry_run(?:=true)?", word) for word in words):
            texts = [word for word in words[words.index("query", 1) + 1 :] if not word.startswith("-")]
            self.sql([*texts, self.reads(words)], "bq", ["_test"] if in_test(self.context) else [])

    def on_code(self, words):
        """Only a question: the code can also just mention the SQL."""
        text = inline_code(words)
        what = next((what for what, _ in destroys_in_code(text)), "")
        if what and ":memory:" not in text:
            self.asked.append(
                f"This code for `{words.program}` contains `{what}`, which deletes data that cannot be brought back."
            )

    def on_mongo(self, words):
        text = "\n".join([*words[1:], self.reads(words)])
        found = MONGO.search(text)
        if found:
            places = [connection(words), *SWITCH.findall(text)]
            self.empties(f"`{found.group()}`", "deletes data that cannot be brought back", are_tests(places))

    def on_wipe(self, words):
        options = Options(words[1:], values=WIPE_VALUES)
        given_words = [*options.args, *(options.paths or []), *(word for word in words[1:] if word.startswith("-"))]
        text = " ".join(re.sub(r"\s", "_", word) for word in given_words)
        found = re.match(rf"(?:{WIPES[words.program]})(?!\S)", text)
        if found:
            what = f"`{words.program} {found.group(found.lastindex or 0)}`"
            self.empties(what, "deletes everything in the configured database", in_test(self.context))

    def on_dropdb(self, words):
        if "--version" not in words:
            self.empties("`dropdb`", "deletes a database", are_tests([connection(words)]))

    def on_mysqladmin(self, words):
        values = ("u", "user", "h", "host", "P", "port", "S", "socket")
        args = Options(words[1:], values=values, attached=("p",)).args
        if "drop" in args:
            name = args[args.index("drop") + 1 :][:1]
            self.empties(f"`{words.program} drop`", "deletes a database", are_tests(name))

    def console(self, words):
        options = Options(
            words[1:],
            names=("force", "dry-run", "full-database", "if-exists", "dump-sql", "no-interaction"),
            values=("e", "env", "c", "connection", "em", "database", "path", "configuration", "db-configuration"),
        )
        return options, options.args[0] if options.args else ""

    def on_artisan(self, words):
        options, name = self.console(words)
        drops = ["migrate:fresh", "migrate:reset", "db:wipe"] + ["migrate:refresh"] * (not options.has("step"))
        if any(means(name, full) for full in drops) and not options.has("pretend"):
            self.empties(f"`artisan {name}`", "drops every table of the configured database", in_test(self.context))
        elif name == "tinker":
            text = "\n".join([*words, self.reads(words)])
            if TINKER.search(text) or any(destroys_in_code(text)):
                self.empties("This code for `artisan tinker`", "empties or drops whole tables", in_test(self.context))

    def on_doctrine(self, words):
        options, name = self.console(words)
        drops = ("doctrine:schema:drop", "doctrine:database:drop", "orm:schema-tool:drop")
        tested = in_test(self.context)
        if options.has("f", "force") and any(means(name, full) for full in drops):
            self.empties(f"`{name} --force`", "deletes the configured database or its tables", tested)
        elif means(name, "doctrine:query:sql") or means(name, "dbal:run-sql"):
            self.sql(options.args[1:], places=["_test"] if tested else [])
        elif means(name, "doctrine:fixtures:load") and not options.has("append"):
            self.asked.append(f"`{name}` empties every table before it loads the fixtures. `--append` keeps the data.")
        elif means(name, "doctrine:migrations:migrate") or (
            words.program != "console" and name in ("migrate", "migrations:migrate")
        ):
            more = ", and `first` takes back every migration" if "first" in options.args[1:] else ""
            self.asked.append(f"`{name}` changes the configured database{more}.")

    def on_phinx(self, words):
        values = ("t", "target", "e", "environment", "c", "configuration", "d", "date", "p", "parser")
        options = Options(words[1:], names=("dry-run",), values=values)
        if options.args[:1] == ["rollback"] and (options.value("t", "target") or "").lstrip("=") == "0":
            does = "takes back every migration with the data in those tables"
            self.empties("`phinx rollback` to 0", does, in_test(self.context))

    # Containers and infrastructure

    def on_docker(self, words):
        args = docker_args(words)
        composes = words.program.endswith("-compose")
        if composes or args[:1] == ["compose"]:
            before = "f file p project-name project-directory profile env-file ansi parallel progress".split()
            args = after_options(words[1:] if composes else args[1:], before)
            options = Options(args[1:], names=("volumes", "remove-orphans"), values=("rmi", "t", "timeout"))
            if args[:1] == ["down"] and options.has("v", "volumes"):
                self.empties("`compose down` with `-v`", "deletes the volumes of the project with the data in them")
            elif args[:1] == ["push"] or args[:1] == ["build"] and any(map(PUSH_FLAG.fullmatch, args)):
                compose = words.program if composes else f"{words.program} compose"
                self.asked.append(f"`{compose} {args[0]}` pushes to a registry.")
            return
        if args[1:2] and args[1] in SWARM.get(args[0], ()):
            self.asked.append(f"`{words.program} {args[0]} {args[1]}` changes the swarm.")
            return
        command = pushed(words.program, args)
        if command:
            self.asked.append(f"`{words.program} {command}` pushes to a registry.")
            return
        options = Options(args[1:], names=("force", "volumes", "all"), values=("filter",))
        verb = args[:1] + options.args[:1]
        if verb[:1] == ["volume"] and verb[1:] in (["rm"], ["remove"], ["prune"]):
            self.empties(f"`docker {' '.join(verb)}`", "deletes volumes with the data in them")
        elif verb == ["system", "prune"]:
            if options.has("volumes"):
                self.empties("`docker system prune --volumes`", "deletes volumes with the data in them")
            else:
                self.asked.append("`docker system prune` deletes stopped containers and images of all projects.")
        elif (verb[:1] in (["rm"], ["remove"]) or verb == ["container", "rm"]) and options.has("f", "force"):
            names = options.args if verb[0] != "container" else options.args[1:]
            shown = " ".join(f"`{short(name)}`" for name in names[:MOST]) or "containers"
            self.asked.append(f"This stops and deletes {shown}, also while running.")

    def on_kubectl(self, words):
        values = "n namespace context cluster user kubeconfig s server token as f filename l selector k kustomize o"
        values += " output grace-period timeout request-timeout field-selector v as-group as-uid as-user-extra cache-dir"
        values += " certificate-authority client-certificate client-key tls-server-name username password loglevel"
        verb, *rest = Options(words[1:], names=("all",), values=values.split()).args or [""]
        name = words.program
        if verb == "adm" and rest:  # oc adm drain
            name, verb, *rest = f"{name} adm", *rest
        spaces = ("ns", "namespace", "namespaces")
        if verb == "delete":
            if set(rest[0].split(",") if rest else ()) & set(spaces) or any(
                name.partition("/")[0] in spaces for name in rest if "/" in name
            ):
                self.empties("`kubectl delete namespace`", "deletes everything in the namespace")
            else:
                self.asked.append(f"`{short(' '.join(['kubectl delete', *rest]))}` deletes objects in the cluster.")
        elif verb == "rollout" and rest[:1] and rest[0] in ROLLOUTS:
            self.asked.append(f"`{name} rollout {rest[0]}` changes the cluster.")
        elif verb in CHANGES:
            local = verb in ("annotate", "label", "set") and any(
                re.fullmatch(r"--(?:local|list)(?:=(?!false).*)?", word) for word in own_words(words)
            )
            if not local:
                self.asked.append(f"`{name} {verb}` changes the cluster.")

    def on_helm(self, words):
        values = ("n", "namespace", "kube-context", "kubeconfig", "timeout")
        verb, *names = Options(words[1:], values=values).args or [""]
        if verb in ("uninstall", "delete", "del", "un"):
            self.asked.append(f"`helm {verb}` removes {short(' '.join(names)) or 'a release'} from the cluster.")
        elif verb in ("upgrade", "install", "rollback"):
            self.asked.append(f"`helm {verb}` changes the cluster.")

    def on_terraform(self, words):
        valued = re.compile(r"--(?:terragrunt-)?(?:working-dir|config|log-level|source|download-dir|iam-role)")
        pairs = zip(["", *words[1:]], words[1:])
        args = (word for before, word in pairs if not word.startswith("-") and not valued.fullmatch(before))
        args = (arg.replace("-all", "") for arg in args)
        verb = next((arg for arg in args if arg in TERRAFORM), "")
        if verb == "state":
            verb = f"state {next(args, '')}"
        if "-help" in words:
            return
        reverse = any(re.fullmatch(r"--?destroy(?:=(?!false|0).*)?", word) for word in words)
        if verb == "destroy" or verb == "apply" and reverse:
            how = f"{verb} -destroy" if verb == "apply" else verb
            self.empties(f"`{words.program} {how}`", "removes real infrastructure")
        elif verb == "apply":
            self.asked.append(f"`{words.program} apply` changes real infrastructure.")
        elif verb in STATE_CHANGES:
            # Terraform writes its dry run with one dash, which `is_dry` does not know
            dry = verb in ("state mv", "state rm") and any(
                re.fullmatch(r"-dry-run(?:=(?:true|1))?", word) for word in words
            )
            if not dry:
                self.asked.append(f"`{words.program} {verb}` changes the Terraform state.")

    def on_pulumi(self, words):
        values = ("C", "cwd", "s", "stack", "color", "v", "verbose", "p", "parallel", "m", "message")
        verb = next(iter(Options(words[1:], values=values).args), "")
        if verb in ("destroy", "down", "dn"):
            self.empties(f"`pulumi {verb}`", "removes real infrastructure")
        elif verb in ("up", "update"):
            self.asked.append(f"`pulumi {verb}` changes real infrastructure.")

    def on_helmfile(self, words):
        values = "e environment f file b helm-binary c chart k kustomize-binary n namespace l selector kube-context"
        values += " kubeconfig log-level state-values-file state-values-set state-values-set-string repo-retries"
        verb = next(iter(Options(words[1:], values=values.split()).args), "")
        if verb in ("apply", "sync", "destroy"):
            self.asked.append(f"`helmfile {verb}` changes the cluster.")

    def on_argocd(self, words):
        values = "argocd-context auth-token client-crt client-crt-key config controller-name core-namespace H header"
        values += " grpc-web-root-path http-retry-max kube-context logformat loglevel port-forward-namespace server"
        values += " redis-compress redis-haproxy-name redis-name repo-server-name server-crt server-name"
        values += " N app-namespace"
        # `names`: without them `--core` would be read as `--core-namespace` and take the next word
        args = Options(words[1:], names=("core", "grpc-web", "port-forward"), values=values.split()).args
        if args[:1] == ["app"] and args[1:2] and args[1] in ("sync", "set", "rollback", "delete"):
            self.asked.append(f"`argocd app {args[1]}` changes the cluster.")

    def on_playbook(self, words):
        options = Options(words[1:], names=(*PLAYBOOK_READS, "become"), values=PLAYBOOK_VALUES)
        if options.has("C", "h", *PLAYBOOK_READS):
            return
        args = [*options.args, *(options.paths or [])]
        if not self.direct:  # behind `docker` or `kubectl` the word may be the name of an image or a job
            args = [word for word in args if PLAYBOOK.fullmatch(word) or UNKNOWN.search(word)]
        if args:
            self.asked.append("`ansible-playbook` changes the servers.")

    # Packages and hosting

    def on_publish(self, words):
        values = "w workspace F filter C dir cwd prefix registry tag access otp p package manifest-path".split()
        name = words.program
        given_words = words[2:] if name == "cargo" and words[1:] and words[1].startswith("+") else words[1:]
        options = Options(given_words, values=values)
        args = options.args
        if name == "yarn" and args[:1] == ["workspace"]:
            args = args[2:]
        verb = {"gem": "push", "twine": "upload"}.get(name, "publish")
        if name == "semantic-release":
            if options.has("no-ci") and not options.has("d"):  # on this machine it only shows what it would do
                self.asked.append("`semantic-release --no-ci` tags a version, pushes it and publishes the package.")
        elif args[:1] == ["unpublish"]:
            self.denied.append(f"`{name} unpublish` takes away versions that others may use. Only the user can do it.")
        elif args[:1] == [verb] and not options.has("n"):
            self.denied.append(
                f"`{name} {verb}` publishes a package, and a published version cannot be fully taken back. If it has a"
                " dry run, try that, and let the release pipeline or the user publish it."
            )

    def on_hosting(self, words):
        options = Options(words[1:], values=("R", "repo", "hostname", "X", "method", "H", "F", "f", "field", "header"))
        what, *rest = options.args or [""]
        name = f"`{words.program} {what} delete`"
        if what == "api" and (options.value("X", "method") or "").upper() == "DELETE":
            if rest and re.fullmatch(r"/?(?:repos/[^/]+/[^/]+|projects/[^/]+)/?", rest[0]):
                self.empties(f"`{words.program} api -X DELETE`", "deletes the repository with its issues and history")
        elif rest[:1] == ["delete"] and what in ("repo", "project"):
            self.empties(name, "deletes the repository with its issues and history")
        elif rest[:1] == ["delete"] and what in ("release", "pr", "mr", "issue"):
            self.asked.append(f"{name} cannot be undone{': ' + short(' '.join(rest[1:])) if rest[1:] else ''}.")

    # Hosts

    def hosts(self, words):
        said = addressed(words)
        if any(map(METADATA.search, said)):
            self.denied.append(
                "169.254.169.254 gives out the access tokens of a cloud machine, and they must not get into this"
                " conversation. Ask the user for the value that is needed."
            )
        host = next(filter(None, map(production_host, said)), "") if os.environ.get("TOOLKIT_PROD_HOSTS") else ""
        if host:
            what = f"This command names `{host}`, a production host in TOOLKIT_PROD_HOSTS."
            if os.environ.get("TOOLKIT_PROD_HOSTS_MODE", "").strip().lower() == "ask":
                self.asked.append(what)
            else:
                self.denied.append(f"{what} Use a local or a test system, or let the user run it.")


# --- Entry points ---


def judge(event):
    command = (event.get("tool_input") or {}).get("command")
    if common.is_off("commands") or not isinstance(command, str):
        return None
    return judge_command(command, event.get("cwd"))


def judge_command(command, cwd):
    """Return a list with at most one (decision, reason) for a shell command that would run in this directory."""
    directory = cwd if isinstance(cwd, str) and os.path.isabs(cwd) else os.getcwd()
    guard = Guard(directory, common.project({"cwd": directory}))
    guard.judge(command)
    if guard.denied:
        return [("deny", " ".join([*dict.fromkeys(guard.denied), common.STOP]))]
    if guard.unsure:
        return [("deny", " ".join(dict.fromkeys(guard.unsure)))]
    if guard.asked:
        return [("ask", " ".join([*dict.fromkeys(guard.asked), "Allow it?"]))]
    if guard.errors:
        raise RuntimeError("; ".join(guard.errors))
    return []
