"""IDE guard: the MCP tools of the JetBrains IDEs go through the same guards as Bash, Edit and Write, and so does the
output file of a local model.

  terminal commands   git_guard, command_guard and approvals
  files and patches   edit_guard
  SQL                 deny  DROP, TRUNCATE, DELETE without WHERE, a connection to a host of TOOLKIT_PROD_HOSTS
                      ask   every other statement that does not only read
  other tools         ask   when they run code or change settings
  output of a model   edit_guard, for `ask_model` of the server `models` of the plugin toolkit-local-models

A tool is known by the last part of its name and by its fields, whatever the server is called. `ask_model` is the
exception: it is judged only under its full names.

Needs Python 3.9 and only the standard library.
"""

import glob
import importlib
import json
import os
import re

import common
import edit_guard

# The fields that name files. A tool of another server with the same name has other fields.
FILES = {
    "create_new_file": ("pathInProject",),
    "replace_text_in_file": ("pathInProject",),
    "rename_refactoring": ("pathInProject",),
    "reformat_file": ("files", "path"),
    "apply_quick_fix": ("filePath",),
    "ask_model": ("output",),
}
# Other servers can have a tool of this name, and their `output` can be anything, such as a format. The second name is
# the one until the plugin got its own: users update it apart from `toolkit`, so both have to be judged.
MODELS_ASK = ("mcp__plugin_toolkit-local-models_models__ask_model", "mcp__plugin_toolkit_models__ask_model")
MOST_FILES = 50  # in one call
RUNS = {
    "invoke_ide_action": "runs an action of the IDE, which can change files or settings",
    "execute_run_configuration": "starts code of the project",
    "xdebug_start_debugger_session": "starts code of the project in the debugger",
    "xdebug_evaluate_expression": "runs an expression inside the debugged program, which can change its data",
    "xdebug_set_variable": "changes a variable of the debugged program",
    "xdebug_set_breakpoint": "sets a breakpoint with an expression that runs in the debugged program at every stop",
    "create_database_connection": "adds a database connection to the IDE",
    "edit_database_connection": "changes a database connection of the IDE",
    "build_project": "builds the project, which runs its build scripts",
    "run_inspection_kts": "compiles a script and runs it inside the IDE",
    "laravel_idea_generate_helper_code": "writes generated helper files into the project",
}
# Every tool that this guard judges. The matcher in hooks.json has to name each of them, or it is never asked.
TOOLS = {"execute_terminal_command", "execute_tool", "execute_sql_query", "preview_table_data", "apply_patch"}
TOOLS |= {*FILES, *RUNS}
# Tools behind execute_tool that only look at something, which nobody guards when they are called directly either. With
# `and` or `or` in its name a tool does something else too.
READER = re.compile(
    r"(?!\w*_(?:and|or|write|replace|delete|remove|rename|fix)(?:_|$))(?:get|list|find|search|read)_\w+"
)
NAMES = ("actionId", "configurationName", "expression", "condition", "logExpression", "name")  # what is worth showing

SQL_LIMIT = 64_000  # characters
READS = {"select", "with", "show", "describe", "desc", "explain", "table", "values"}
# Chooses a database and changes nothing. SQL Server needs no semicolon behind it, so it must not hide what follows.
USE = re.compile(r"(^|;)\s*use\s+(?:\[[^\]]*\]|[^\s;]+)")
SETTING = re.compile(  # changes nothing but where this session looks, or only asks SQLite for a fact
    r"set\s+(?:session\s+|local\s+)?search_path\b"
    r"|pragma\s+(?:\w+\.)?(?:(?:table_x?info|table_list|index_x?info|index_list"
    r"|foreign_key_list|foreign_key_check|integrity_check|quick_check)\b[^=]*$"
    r"|(?!optimize|wal_checkpoint|incremental_vacuum|shrink_memory)\w+\s*$)"
)
WORD_START = r"(?<![\w'\]]\.)\b"  # directly after a dot it is the name of a column
# In a statement that starts like a read: another statement inside, a lock, a function that changes something
CHANGES = re.compile(
    WORD_START + r"(?:(?:insert|update|delete|merge|truncate|drop|alter|create|grant|revoke|into)\b(?!\s*\()"
    r"|exec(?:ute)?\b(?=\s*[\w\[@(])|(?:backup|restore)\s+(?:database|log)\b)"
    r"|\bfor\s+(?:key\s+)?share\b|\block\s+in\s+share\b"
    r"|\b(?:nextval|setval|set_config|get_lock|release_(?:all_)?locks?|dblink\w*|lo_\w+|query_to_xml\w*"
    r"|pg_(?:terminate|cancel)_backend|pg_reload_conf|pg_\w*(?:advisory|replication|file|reset|switch|promote)\w*)\s*\("
)
# Strings, names in quotes and comments, first as in the SQL standard and PostgreSQL, then as in MySQL. `open` is one
# without an end, or a comment that MySQL runs.
QUOTED = (
    re.compile(
        r"""(?P<text>'(?:''|[^'])*'|"(?:""|[^"])*"|`[^`]*`|\$(?P<tag>(?:[a-z_]\w*)?)\$.*?\$(?P=tag)\$)"""
        r"""|(?P<comment>--[^\n]*|/\*.*?\*/)|(?P<open>['"`]|/\*|\$(?:[a-z_]\w*)?\$)""",
        re.DOTALL | re.IGNORECASE,
    ),
    re.compile(
        r"""(?P<text>'(?:\\.|''|[^'\\])*'|"(?:\\.|""|[^"\\])*"|`[^`]*`)"""
        r"""|(?P<comment>--(?=\s|$)[^\n]*|\#[^\n]*|/\*(?!!).*?\*/)|(?P<open>['"`]|/\*)""",
        re.DOTALL,
    ),
)

# A command of execute_tool. An open quotation mark counts to the end, and only the mark itself can be escaped.
WORD = re.compile(r"""(?:[^\s"']+|"(?:\\"|[^"])*(?:"|$)|'(?:\\'|[^'])*(?:'|$))+""")
PIECE = re.compile(r"""(["'])((?:\\\1|(?!\1).)*)(?:\1|$)""", re.DOTALL)

HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def judge(event):
    if common.is_off("ide"):
        return None
    given = event.get("tool_input")
    name = event.get("tool_name") or ""
    tool = name.rpartition("__")[2]
    if tool == "ask_model" and name not in MODELS_ASK:
        return None
    return judge_tool(tool, given if isinstance(given, dict) else {}, event) or None


def judge_tool(tool, given, event):
    """Return a list of (decision, reason) for one tool of the IDE, empty for a tool that this guard does not know."""
    folder = given.get("projectPath")
    if not isinstance(folder, str) or not os.path.isabs(folder) or not os.path.isdir(folder):
        folder = event.get("cwd") or os.getcwd()
    here = {**event, "cwd": folder}
    if tool == "execute_terminal_command":
        return terminal(given["command"], here) if isinstance(given.get("command"), str) else []
    if tool == "execute_tool":
        return wrapped(given["command"], here) if isinstance(given.get("command"), str) else []
    if tool == "execute_sql_query" and isinstance(given.get("queryText"), str):
        return production(given, folder) + sql(given["queryText"])
    if tool == "preview_table_data" and "tableName" in given:
        return production(given, folder)
    if tool == "apply_patch":
        patch = "\n".join(given[name] for name in ("input", "patch") if isinstance(given.get(name), str))
        return files(tool, patched(patch), here) if patch else []
    if any(name in given for name in FILES.get(tool, ())):
        text = next((given[name] for name in ("text", "newText") if isinstance(given.get(name), str)), "")
        return files(tool, dict.fromkeys(paths(given, FILES[tool]), text), here)
    return other(tool, given, here) if tool in RUNS else []


# --- Terminal ---


def terminal(command, here):
    call = {**here, "tool_name": "Bash", "tool_input": {"command": command}}
    decisions, errors = [], []
    for name in ("git_guard", "command_guard", "approvals"):
        try:
            decisions += importlib.import_module(name).judge(call) or []
        except Exception as error:  # keep what the others say
            errors.append(f"{name}: {type(error).__name__}: {error}")
    # The user's yes to a commit is no permission for the terminal of the IDE.
    decisions = [(decision, reason) for decision, reason in decisions if decision != "allow"]
    if errors and not decisions:
        raise RuntimeError("; ".join(errors))
    return decisions


# --- Files ---


def paths(given, names):
    values = [given.get(name) for name in names]
    values = [item for value in values for item in (value if isinstance(value, list) else [value])]
    return [value for value in values if isinstance(value, str) and value]


def files(tool, texts, here):
    """Judge the files of one call. `texts` maps each path to the text that is added to it."""
    if not texts:
        return [("ask", f"The call of the IDE tool `{tool}` does not show which files it changes. Allow it?")]
    asked = []
    for path, text in list(texts.items())[:MOST_FILES]:
        for decision, reason in edit_guard.judge_file(path, text, here["cwd"], here.get("agent_type")):
            if decision == "deny":
                return [(decision, reason)]
            asked.append((decision, reason))
    if len(texts) > MOST_FILES:
        reason = f"The IDE tool `{tool}` changes {len(texts)} files, and only the first {MOST_FILES} were checked."
        asked.insert(0, ("ask", f"{reason} Allow it?"))
    return asked[:5]


def patched(patch):
    """Return the text that a patch adds to each file it names, also to those it deletes or renames.

    It reads both formats: `*** Update File: path`, and the one of git with `--- a/path` and `+++ b/path`.
    """
    added, current, marked, old, new = {}, None, False, 0, 0

    def touch(name, prefix=False):
        name = name.partition("\t")[0].strip().strip('"')
        name = re.sub(r"^[ab]/", "", name) if prefix else name
        if name in ("", "/dev/null"):
            return None
        added.setdefault(name, [])
        return name

    for line in patch.split("\n"):
        line = line.rstrip("\r")
        header = re.match(r"\*\*\* (?:(?:Add|Update|Delete) File|Move to): (.+)", line)
        if header:
            current, marked, old, new = touch(header.group(1)), True, 0, 0
        elif line.startswith("+") and current and (marked or new > 0 or not line.startswith("+++ ")):
            added[current].append(line[1:])
            new -= 1
        elif marked and not line.startswith("*** End Patch"):
            continue
        elif line.startswith("-") and old > 0:
            old -= 1
        elif line[:1] in (" ", "") and (old > 0 or new > 0):
            old, new = old - 1, new - 1
        elif line.startswith("diff --git "):
            names = re.match(r'"?a/(.+?)"? "?b/(.+?)"?$', line[11:])
            current = [touch(name) for name in names.groups()][1] if names else None
        elif re.match(r"(?:rename|copy) (?:from|to) ", line):
            current = touch(line.split(" ", 2)[2])
        elif line.startswith(("--- ", "+++ ")):
            current = touch(line[4:], prefix=True) or current
        elif HUNK.match(line):
            old, new = (int(count or 1) for count in HUNK.match(line).groups())
        else:
            marked = False
    return {name: "\n".join(lines) for name, lines in added.items()}


# --- Databases ---


def production(given, folder):
    """Judge the database connection of a call, for users who named their production hosts."""
    if not os.environ.get("TOOLKIT_PROD_HOSTS", "").strip(" ,") or common.is_off("commands"):
        return []
    from command_guard import production_host

    others = ("queryText", "projectPath", "tableName")
    shown = [value for name, value in given.items() if isinstance(value, str) and name not in others]
    known = data_source(given.get("connectionId"), folder)
    host = production_host("\n".join(shown + known))
    if host:
        what = f"This database connection leads to `{host}`, a production host in TOOLKIT_PROD_HOSTS."
        if os.environ.get("TOOLKIT_PROD_HOSTS_MODE", "").strip().lower() == "ask":
            return [("ask", f"{what} Allow it?")]
        return [("deny", f"{what} Use a local or a test database, or let the user run the query. {common.STOP}")]
    unknown = "The settings of the IDE do not show where this database connection leads, so it may be production."
    return [] if known else [("ask", f"{unknown} Allow it?")]


def data_source(name, folder):
    """Return the name and the address of a connection, from the settings of the project and of the user's IDEs."""
    from xml.etree import ElementTree

    home = os.path.expanduser("~")
    projects = {folder, common.project({"cwd": folder})}
    places = [os.path.join(project, ".idea", "dataSources.xml") for project in projects]
    for settings in (("Library", "Application Support"), (".config",), ("AppData", "Roaming")):
        places += glob.glob(os.path.join(glob.escape(home), *settings, "JetBrains", "*", "options", "dataSources.xml"))
    found = []
    for place in places:
        try:
            tree = ElementTree.fromstring(common.read(place) or "<none/>")
        except ElementTree.ParseError:
            continue
        for source in tree.iter("data-source"):
            address = source.findtext("jdbc-url")
            if name and address and name in (source.get("uuid"), source.get("name")):
                found += [source.get("name") or "", address]
    return found


def sql(query):
    if len(query) > SQL_LIMIT:
        return [("ask", "This SQL is too long to check whether it only reads. Run it?")]
    readings = [statements(query, quoted) for quoted in QUOTED]  # nothing says which database this is
    whole = [[judge_statement(one) for one in found] for found, closed in readings if closed]
    # Where a string stays open the database refuses the rest, but what stands in front of it can have run by then.
    cut = [[judge_statement(one) for one in found] for found, closed in readings if closed is False]
    if len(whole) + len(cut) < len(readings) or not whole:
        return [("ask", "This SQL could not be read completely, so it may change data. Run it?")]
    if all(any(kind == "destroys" for kind, _ in reading) for reading in whole):
        what = next(what for kind, what in whole[0] if kind == "destroys")
        return [(
            "deny",
            f"`{what}` deletes data that cannot be brought back. If it is meant, the user can run it in the IDE."
            f" {common.STOP}",
        )]
    found = dict.fromkeys(what for reading in whole + cut for kind, what in reading if kind != "reads")
    return [("ask", f"This SQL does not only read: {', '.join(found)}. Run it?")] if found else []


def statements(query, quoted):
    """Return the statements in lower case, with empty strings and no comments, and whether every string has an end.

    Without an end only the statements in front of that string are returned. None says that nobody can tell.
    """
    parts, at, closed = [], 0, True
    for match in quoted.finditer(query):
        if match.group("open") == "/*":  # no end, or a comment that MySQL runs
            return [], None
        parts.append(query[at : match.start()])
        if match.group("open"):
            closed = False
            break
        parts.append(" " if match.group("comment") else "''")
        at = match.end()
    if closed:
        parts.append(query[at:])
    found = USE.sub(r"\1", "".join(parts).lower()).split(";")
    return [one.strip() for one in (found if closed else found[:-1]) if one.strip()], closed


def judge_statement(statement):
    """Return whether a statement "reads", "changes" or "destroys", and the word that says so."""
    first = re.match(r"[\s(]*([a-z]*)", statement).group(1)
    shown = first.upper() or "an unknown statement"
    if SETTING.match(statement):
        return "reads", shown
    if first in ("drop", "truncate"):
        return "destroys", shown
    analyzes = first in ("explain", "describe", "desc") and re.search(r"\banaly[sz]e\b", statement)
    if first in ("delete", "with") or analyzes:
        words = re.findall(WORD_START + r"(?:delete|where)\b", statement)
        if words[-1:] == ["delete"]:
            return "destroys", "DELETE without WHERE"
    if first not in READS or analyzes:
        return "changes", f"{shown} ANALYZE" if analyzes else shown
    change = CHANGES.search(statement) if first in ("select", "with", "table", "values") else None
    return ("changes", f"{shown} with {change.group().upper().rstrip('( ')}") if change else ("reads", shown)


# --- Tools that run other things ---


def other(tool, given, here):
    if tool == "xdebug_set_breakpoint" and not (given.get("condition") or given.get("logExpression")):
        return []
    named = paths(given, ("filePaths",)) if tool == "invoke_ide_action" else []
    judged = files(tool, dict.fromkeys(named, ""), here) if named else []
    if any(decision == "deny" for decision, _ in judged):
        return judged
    name = next((given[name] for name in NAMES if isinstance(given.get(name), str) and given[name]), "")
    shown = f" (`{name[:200]}`)" if name else ""
    return [("ask", f"The IDE tool `{tool}`{shown} {RUNS[tool]}. Allow it?"), *judged]


def wrapped(command, here):
    """Judge the tool that execute_tool runs: `<tool> --name value ...`, where the last of two equal names counts."""
    def plain(word):
        return PIECE.sub(lambda match: match.group(2).replace("\\" + match.group(1), match.group(1)), word)

    words = [plain(word) for word in WORD.findall(command)]
    names, values = words[1::2], words[2::2]
    if not words or len(names) != len(values) or not all(re.fullmatch(r"--[A-Za-z_]\w*", name) for name in names):
        return [("ask", "The command of the IDE tool `execute_tool` could not be read. Allow it?")]
    tool = words[0].rpartition("__")[2].lower()
    given = {name[2:]: value for name, value in zip(names, values)}
    for name in ("files", "filePaths"):
        if given.get(name, "").startswith("["):
            try:
                given[name] = json.loads(given[name])
            except ValueError:
                pass  # then it counts as one path
    if READER.fullmatch(tool):
        return []
    # The server of local-models is none of the IDE, so an `ask_model` that the IDE runs is a tool that nobody knows.
    if tool not in TOOLS - {"execute_tool", "ask_model"}:
        return [("ask", f"`execute_tool` runs the IDE tool `{tool[:100]}`, which this guard does not know. Allow it?")]
    return judge_tool(tool, given, here)
