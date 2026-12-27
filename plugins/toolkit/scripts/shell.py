"""Reads the text of a shell command and says which commands it runs.

  for words in walk(text, directory):     every command, with the directory it runs in. Those in a `for` come once for
                                          each of its values
  for item in commands(text):             the same commands, those in a `for` only once, and "(" and ")" around
                                          everything that runs in a shell of its own, so that a caller can follow `cd`

Both also yield what is inside $( ), `bash -c "..."`, `eval`, `trap`, a script on the standard input of a shell,
`su -c "..."`, `ssh host ...`, `git submodule foreach`, `git rebase --exec` and `find -exec`. The commands of a function
come where it is called, with the arguments of that call. A command is a `Words`. When a part of the text cannot be read
they first yield what could be, and then raise CannotParse: judge the commands inside the loop, and handle the error
behind it.

This is no complete shell. It resolves the variables that the text itself sets and a few substitutions whose result is
plain to see. What it does not know keeps a `$` in the word, and a pattern such as `*.zip` stays one, also as the value
of a `for`, because the files are not looked up. It protects against mistakes and not against disguise: an alias, a
script file or a variable that holds a command gets past it, and so does what a function prints into a pipe.

Needs Python 3.9 and only the standard library.
"""

import fnmatch
import os
import re
from collections import namedtuple
from itertools import islice

DEPTH = 4  # levels of commands inside commands, see `scripts`. A call of a function is none
REPEATED = 100_000  # characters that the rounds of all `for` loops and the calls of functions may read again
MANY = 1000  # words that braces may give
TOO_MUCH = "too many rounds of loops and functions"


class CannotParse(Exception):
    pass


class Words(list):
    """The words of one simple command, beginning with the program. Never empty: `> file` alone is [":"].

    prefix     what stood in front of the program: assignments, keywords and wrappers, ["GIT_TRACE=1", "sudo", "-n"]
    feeds      its output goes into the next command of a pipe
    pipe       the commands in front of it in the same pipe
    inner      the commands in its own $( ), backticks and <( )
    group      the commands that it ends, whose output goes where its own goes: `{ a; b; } > file`, `(a; b) > file`
    targets    the files it writes to with > and >>
    source     the file it reads with <, or None
    stdin      the text of its heredoc or here-string, or None
    known      the values of the variables at this place, as far as the text shows them
    filled     the variables that the text sets without showing the value, `read NAME` or `NAME=$(...)`, each with the
               commands that give it. It holds those of the whole text, also of what comes later
    certain    the variables that the text makes sure of: `[ -n "$NAME" ]`, `${NAME:?}`
    function   the function in whose body it stands, when the text does not call it, or None
    calls      it calls a function of the text, and the commands in there come next
    repeats    it can run any number of times: in a `while`, behind xargs, or in a `for` without a plain list
    directory  where it runs, set by `walk`
    guessed    the text does not say where it runs: on another machine, in every submodule, after `cd "$UNKNOWN"`.
               `directory` is then only a place to judge it in
    """

    def __init__(self, words=(), pipe=()):
        super().__init__(words)
        self.prefix, self.pipe, self.inner, self.group, self.targets = [], list(pipe), [], [], []
        self.feeds = self.guessed = self.calls = self.repeats = False
        self.source = self.stdin = self.directory = self.function = None
        self.known, self.filled, self.certain = {}, {}, set()

    @property
    def program(self):
        """The name of the program without its path."""
        return program(self[0])


def program(word):
    name = word.rsplit("/", 1)[-1]
    return name[:-4] if name.endswith(".exe") else name


# --- Reading the text ---

CURRENT_BRANCH = (
    ["git", "branch", "--show-current"],
    ["git", "rev-parse", "--abbrev-ref", "HEAD"],
    ["git", "symbolic-ref", "--short", "HEAD"],
)
ROOT = "$(root)"  # what `$(git rev-parse --show-toplevel)` becomes, see `resolve`
NEW = "mktemp.XXXXXX"  # the last part of what `$(mktemp -d)` becomes
UNKNOWN = "$()"  # what any other substitution becomes

REDIRECT = re.compile(r"<<<|<<-?|&>>?|[<>]+[&|]?")
OPERATOR = re.compile(r";;?&?|&&?|\|[|&]?")
PLAIN = re.compile(r"[^\s\"'\\$`<>()&|;]+|.", re.DOTALL)
SINGLE = re.compile(r"'([^']*)'")
ANSI_C = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.DOTALL)
TEXT = re.compile(r"[^\"\\$`]+|\"")
NAME = re.compile(r"\$(?:=?([A-Za-z_]\w*|\d)|\{=?([A-Za-z_]\w*|\d+)\})")  # zsh splits ${=NAME} into words
VARIABLE = r"\$(?:\w+|[@*]|\{(?:[^{}]|\{[^{}]*\})*\})"
MENTIONED = re.compile(r"\$\{?([A-Za-z_]\w*|\d+|[@*])")
LIST = re.compile(r"\$(?:[@*]|\{(?:[@*]|([A-Za-z_]\w*)\[[@*]\])\})")  # "$@", "${NAME[@]}": one word for each element
OPERATION = re.compile(r"\$\{([A-Za-z_]\w*|\d+)(:?[-=?+]|%%?|##?)(.*)\}", re.DOTALL)
BRACES = re.compile(r"(?<!\$)\{([^{}]*,[^{}]*)\}")
ASSIGNMENT = re.compile(r"([A-Za-z_]\w*)(?:\[[^\]]*\])?(\+?)=(.*)", re.DOTALL)
DECLARE = ("export", "readonly", "local", "declare", "typeset")
ESCAPE = re.compile(r"\\(?:x([0-9A-Fa-f]{1,2})|u([0-9A-Fa-f]{4})|([0-7]{1,3})|(.))", re.DOTALL)
ESCAPED = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "e": "\x1b", "f": "\f", "v": "\v"}
# What ends a group of commands. Its output goes on together: `{ a; b; } | c`, `for ...; done | c`.
ENDS = {"{": "}", "if": "fi", "while": "done", "until": "done", "for": "done", "select": "done", "case": "esac"}
ENDS["repeat"] = "done"  # of zsh: `repeat 3; do ...; done`
# `at` is where its commands begin in `Shell.out`, `start` where they begin in the text. A function has its name, and a
# `for` the name of its variable with the values that are still to come.
Block = namedtuple("Block", "end at start function name values repeats")


class Shell:
    """Splits a text into simple commands. `out` holds them as `Words`, with "(" and ")" around a subshell."""

    def __init__(self, text, known=(), outer=None, rounds=False):
        """`outer` reads the text around this one, and they share what is known about functions and variables.

        With `rounds` the commands of a `for` are read once for each value.
        """
        self.text = text
        self.at = 0
        self.out = []
        self.current = Words()
        # Values of the variables that the text sets. "@" is the list of the arguments, and "NAME[@]" that of an array.
        # Every command refers to it, so a change makes a new one.
        self.known = dict(known)
        self.functions = dict(outer.functions) if outer else {}  # the text of their bodies
        self.filled, self.certain = (outer.filled, outer.certain) if outer else ({}, set())  # see `Words`
        self.rounds, self.left = (outer.rounds, outer.left) if outer else (rounds, [REPEATED])
        self.function = None  # whose body this is
        self.repeats = outer.repeats if outer else False  # whether this place is in a loop, see `Words`
        self.problems = []  # what was left out, although the text could be read
        self.heredocs = []  # (command, delimiter, indented, quoted), their text begins on the next line
        self.closing = None  # what ends the innermost $( ) or backticks
        self.shifts = {}  # where `((` was tried, see `arithmetic`

    def parse(self):
        self.commands(None)
        return self.out

    def peek(self, length=1):
        return self.text[self.at : self.at + length]

    def commands(self, end, fed=()):
        """Read commands up to `end`: a closing parenthesis, a backtick, or None for the end of the text.

        `fed` are the commands whose output these commands can read.
        """
        self.current = Words(pipe=fed)
        word, redirect, quoted, group, blocks = None, None, False, [], []
        began, named = self.at, None  # where this command began, and the function that it is the body of
        around = self.repeats

        def end_word():
            nonlocal word, redirect, quoted, named
            command = self.current
            if word is None:
                return
            if redirect is None:
                if command == ["function"]:
                    named = self.function = word
                command += self.elements(word)
            elif redirect in ("<<", "<<-"):
                self.heredocs.append((command, word, redirect == "<<-", quoted))
            elif redirect == "<<<":
                command.stdin = word + "\n"
            elif redirect == "<":
                command.source = word
            elif ">" in redirect and not (redirect.endswith("&") and re.fullmatch(r"\d*-?", word)):
                command.targets.append(word)
            word, redirect, quoted = None, None, False

        def end_command(feeds=False):
            nonlocal redirect, group, named
            end_word()
            redirect, command = None, self.current
            if not (command or command.targets or group):
                return  # an empty line, also the one after a `|`
            strip_prefix(command)
            take_input(command)
            self.remember(command)
            if command.targets and not command:
                command.append(":")
            group, at = self.close(blocks, command, began) + group, len(self.out)
            command.known, command.function, command.group = self.known, self.function, list(group)
            command.filled, command.certain = self.filled, self.certain
            command.repeats = self.repeats or any(program(word) in REPEATS for word in command.prefix)
            if command:
                self.out.append(command)
                group.append(command)
            self.open(blocks, command, at, began, named)
            self.repeats = around or any(block.repeats for block in blocks)
            if named and not any(block.function for block in blocks):
                self.function = None  # the body is a single command
            named = None
            for source in group:
                source.feeds |= feeds
            self.current, group = Words(pipe=[*command.pipe, *group] if feeds else fed), []

        while self.at < len(self.text):
            char = self.peek()
            if word is redirect is None and not self.current and not self.current.targets:
                began = self.at
            if char == end:
                self.at += 1
                end_command()
                self.repeats = around
                return
            if char in " \t\r":
                end_word()
                self.at += 1
            elif self.peek(2) == "\\\n":
                self.at += 2
            elif char == "\n":
                end_command()
                self.at += 1
                self.read_heredocs()
            elif char == "#" and word is None:
                stop = self.text.find("\n", self.at)
                self.at = len(self.text) if stop < 0 else stop
            elif self.peek(2) in ("<(", ">("):
                self.substitution(2, ")")
                word = (word or "") + UNKNOWN
            elif char in "<>" or self.peek(2) == "&>":
                if word is not None and word.isdigit():
                    word = None  # the 2 of 2>file
                end_word()
                redirect = REDIRECT.match(self.text, self.at).group()
                self.at += len(redirect)
            elif char in ";&|":
                operator = OPERATOR.match(self.text, self.at).group()
                end_command(feeds=operator in ("|", "|&"))
                self.at += len(operator)
            elif char == "(":
                if word is None and self.arithmetic():
                    continue
                if self.peek(2) == "()" and (len(self.current) == 1 if word is None else not self.current):
                    named = self.function = self.current.pop() if word is None else word  # name() { ...
                    word = None
                    self.at += 2
                    continue
                if word is None and self.current:
                    end_command()
                start = len(self.out)
                self.at += 1
                inside = self.nested(")", self.current.pipe)
                if word is None:
                    group = only_words(inside)
                    if named:
                        self.functions[named] = self.text[began + 1 : self.at - 1]
                elif word.endswith("="):
                    del self.out[start:]  # the elements of an array, nothing runs them
                    self.set_list(word, [each for item in only_words(inside) for each in (*item.prefix, *item)])
                    word += UNKNOWN
            elif char == ")":
                end_command()  # the pattern of a case branch
                self.at += 1
            else:
                quoted |= char in "\\'\""
                piece = self.piece()
                if (
                    char == "$" and word is redirect is None and len(piece.split()) > 1
                    and strip_prefix([*self.current])[:1] in ([], ["for"])
                ):
                    self.current += piece.split()  # DB="mysql -u root"; $DB ... and for NAME in $LIST
                else:
                    word = (word or "") + piece
        if end is not None:
            raise CannotParse(f"missing {end}")
        end_command()

    def open(self, blocks, command, at, began, function):
        """Note what this command begins: { ...; }, if, while, for. The variable of a `for` gets its first value."""
        for word in [*command.prefix, *command[:1]]:
            if word not in ENDS or word == "repeat" and command:
                continue
            name, values, start, repeats = None, [], self.at, word in REPEATS or word == "for"  # for ((...))
            if word == "{" and function:
                start, function = self.text.find("{", began) + 1, None
                blocks.append(Block(ENDS[word], at, start, self.function, name, values, False))
                continue
            if word in ("for", "select") and len(command) > 1:
                name = command[1]
                given = [one for each in command[3:] for one in braces(each)] if command[2:3] == ["in"] else []
                # An empty list has no round, so `for x in $LIST` has a value in each one
                values = [None if LIST.fullmatch(one) or is_open(one) else one for one in given] or [None]
                values = values if word == "for" and self.rounds else [None]
                repeats = any(one is None or UNKNOWN in one or re.search(r"[*?$]|\{.*\.\.", one) for one in values)
                self.set(name, values[0], command.inner)
            blocks.append(Block(ENDS[word], at, start, None, name, values[1:], repeats))

    def close(self, blocks, command, began):
        """Return the commands of the block that this command ends. Those of a `for` are read again for each value."""
        at = next((at for at in reversed(range(len(blocks))) if command[:1] == [blocks[at].end]), None)
        if at is None:
            return []
        block, body = blocks[at], self.text[blocks[at].start : began]
        del blocks[at:]
        if block.function:
            self.functions[block.function] = body
            self.function = next((outer.function for outer in reversed(blocks) if outer.function), None)
        for value in block.values:
            if not self.again(body):
                self.problems.append(TOO_MUCH)
                break
            self.set(block.name, value)
            again = Shell(body, self.known, self)
            again.function = self.function
            try:
                again.parse()
            except CannotParse as problem:
                self.problems.append(str(problem))
            self.out += balanced(again.out)
            self.functions, self.known = again.functions, again.known
            self.problems += again.problems
        return only_words(self.out[block.at :])

    def again(self, text):
        """Whether this part of the text may be read once more. Loops in loops and functions in functions add up."""
        self.left[0] -= len(text)
        return self.left[0] >= 0

    def nested(self, end, fed=(), closing=None):
        """Read commands inside this one and return them. The variables they set end with them."""
        start, outer = len(self.out), (self.current, self.known, self.closing, self.heredocs)
        self.known, self.closing, self.heredocs = dict(self.known), closing or self.closing, []
        self.out.append("(")
        self.commands(end, fed)
        self.out.append(")")
        waiting = self.heredocs
        self.current, self.known, self.closing, self.heredocs = outer
        self.heredocs += waiting
        return self.out[start + 1 : -1]

    def piece(self):
        """Read the next part of a word: a quoted string, an expansion or plain characters."""
        char = self.peek()
        if char == "\\":
            self.at += 2
            return self.text[self.at - 1 : self.at]
        if char == "'" or self.peek(2) == "$'":
            found = (SINGLE if char == "'" else ANSI_C).match(self.text, self.at)
            if not found:
                raise CannotParse("missing '")
            self.at = found.end()
            return found.group(1) if char == "'" else unescape(found.group(1))
        if char == '"':
            self.at += 1
            value = self.quoted('"')
            self.at += 1
            return value
        if char in "$`":
            return self.expansion()
        plain = PLAIN.match(self.text, self.at).group()
        self.at += len(plain)
        return plain

    def quoted(self, end):
        """Read up to `end` what only a backslash, `$` and backticks interrupt: "..." or the text of a heredoc."""
        parts = []
        while self.peek() != end:
            char = self.peek()
            if not char:
                raise CannotParse(f"missing {end}")
            if char == "\\":
                self.at += 2
                escaped = self.text[self.at - 1 : self.at]
                parts.append(escaped if escaped in "\\$`" + end else "" if escaped == "\n" else "\\" + escaped)
            elif char in "$`":
                parts.append(self.expansion())
            else:
                parts.append(TEXT.match(self.text, self.at).group())
                self.at += len(parts[-1])
        return "".join(parts)

    def expansion(self):
        """Read $(...), `...`, $((...)), ${...} or $NAME. If its value is unknown, the result keeps a `$`."""
        if self.peek() == "`":
            return self.substitution(1, "`")
        if self.peek(2) == "$(":
            self.at += 1
            if self.arithmetic():
                return UNKNOWN
            return self.substitution(1, ")")
        name = NAME.match(self.text, self.at)
        if name:
            self.at = name.end()
            value = self.value(name.group(1) or name.group(2))
            return name.group() if value is None else value
        self.at += 1
        if self.peek() != "{":
            return "$"
        value = "$"
        while self.peek() != "}":
            if not self.peek():
                raise CannotParse("missing }")
            if self.peek() in "$`":
                value += self.expansion()
            else:
                length = 2 if self.peek() == "\\" else 1
                value += self.peek(length)
                self.at += length
        self.at += 1
        return self.operation(value + "}")

    def value(self, name):
        """Return the value of a variable, or None if the text does not show it."""
        if not name.isdigit():
            return self.known.get(name)
        given, at = self.known.get("@", ()), int(name)
        return given[at - 1] if 0 < at <= len(given) else None

    def operation(self, text):
        """Return what ${NAME:?...}, ${NAME:-word}, ${NAME%word} and ${NAME#word} give, or the text itself."""
        found = OPERATION.fullmatch(text)
        if not found:
            return text
        name, operator, word = found.groups()
        value = self.value(name)
        if value is None and name in PLACES:
            cuts = operator[0] in "%#"
            value = os.path.expanduser("~") if name == "HOME" and cuts else f"${name}"
            if name == "TMPDIR" and not os.environ.get(name):
                value = ""
        if operator[-1] == "?":
            self.certain.add(name)
        value = None if value is None else operate(value, operator, word.replace('"', "").replace("'", ""))
        return text if value is None else value

    def substitution(self, length, end):
        """Read commands whose opening has this length, and return what they stand for in the word."""
        self.at += length
        inside = self.nested(end, closing=end)
        self.current.inner += only_words(inside)
        if len(inside) != 1:
            return UNKNOWN
        command = inside[0]
        if command in CURRENT_BRANCH:
            return "HEAD"
        if command == ["git", "rev-parse", "--show-toplevel"]:
            return ROOT
        if command == ["pwd"]:
            return "$PWD"
        if command.program == "mktemp":
            named = [word for word in command[1:] if "/" in word and not word.startswith("-")]
            return named[-1] if named else os.path.join(os.environ.get("TMPDIR") or "/tmp", NEW)
        if command.program in ("realpath", "readlink"):
            paths = after_options(command[1:])
            if len(paths) == 1 and all(re.fullmatch(r"-[efmqs]+", word) for word in command[1:-1]):
                return paths[0] if re.match(r"[/~$]", paths[0]) else f"$PWD/{paths[0]}"
        text = output(command)
        return UNKNOWN if text is None else text.rstrip("\n")

    def arithmetic(self):
        """Read ((...)), where << is a shift. Return False, and read nothing, when it is a subshell in another one."""
        if self.peek(2) != "((" or self.shifts.get(self.at) is False:
            return False
        start, found, depth = self.at, len(self.out), 0
        self.at += 2
        while self.peek():
            char = self.peek()
            if char in "$`":
                self.expansion()
                continue
            if char == ")" and depth == 0:
                if self.peek(2) != "))":
                    break
                self.at += 2
                return True
            depth += (char == "(") - (char == ")")
            self.at += 1
        self.at, self.shifts[start] = start, False
        del self.out[found:]
        return False

    def read_heredocs(self):
        waiting, self.heredocs = self.heredocs, []
        for command, delimiter, indented, quoted in waiting:
            lines = []
            while True:
                if self.at >= len(self.text):
                    raise CannotParse(f"missing {delimiter}")
                stop = self.text.find("\n", self.at)
                stop = len(self.text) if stop < 0 else stop
                line = self.text[self.at : stop].rstrip("\r")
                line = line.lstrip("\t") if indented else line
                if line == delimiter:
                    self.at = stop + 1
                    break
                if self.closing and line.startswith(delimiter):
                    if line[len(delimiter) :].lstrip().startswith(self.closing):  # EOF)
                        self.at = self.text.index(delimiter, self.at) + len(delimiter)
                        break
                lines.append(line + "\n")
                self.at = stop + 1
            text = "".join(lines)
            command.stdin = text if quoted else self.expanded(text)

    def expanded(self, text):
        """Return the text of a heredoc with its variables and substitutions read. The commands in it run as well."""
        if not re.search(r"[\\$`]", text):
            return text
        inside = Shell(text, self.known, self)
        inside.function = self.function
        try:
            value = inside.quoted("")
        except CannotParse:
            return text  # the shell refuses it too
        self.out += inside.out
        return value

    def remember(self, command):
        """Keep what plain assignments set, so that `D=/tmp/x; cd "$D"` is understood."""
        name = command[0] if command else ""
        if name in ("read", "mapfile", "readarray"):
            for word in command[1:]:
                if not word.startswith("-"):
                    self.set(word, None, [*command.inner, *command.pipe])
        elif name == "unset":
            for word in command[1:]:
                self.set(word, None)
                self.filled.pop(word, None)
        elif name in ("[", "[[", "test") or command[-1:] == ["]]"]:  # `[[ a && b ]]` is read as two commands
            self.certain.update(found for word in command for found in MENTIONED.findall(word))
        elif command[:2] == ["set", "--"]:
            self.known = {**self.known, "@": command[2:]}
        elif name == "shift" and "@" in self.known:
            count = int(command[1]) if command[1:] and command[1].isdigit() else 1
            self.known = {**self.known, "@": self.known["@"][count:]}
        if command and name not in DECLARE:
            return
        for word in command[1:] or command.prefix:
            assignment = ASSIGNMENT.fullmatch(word)
            if assignment:
                name, more, value = assignment.groups()
                value = self.known.get(name, UNKNOWN) + value if more else value
                self.set(name, None if "[" in word.partition("=")[0] else value, command.inner)

    def set(self, name, value, inner=()):
        """Set a variable. If the value is not known, remember only that it has one and which commands gave it."""
        if value is None or UNKNOWN in value:
            self.filled.setdefault(name, []).extend(inner)
            self.known = {other: kept for other, kept in self.known.items() if other != name}
        else:
            self.known = {**self.known, name: value}

    def set_list(self, word, elements):
        """Keep the elements of an array, from `NAME=(...)` or `NAME+=(...)`."""
        name = word.rstrip("+=")
        if word.endswith("+="):
            elements = [*self.known.get(f"{name}[@]", (UNKNOWN,)), *elements]
        self.known = {**self.known, f"{name}[@]": elements}

    def elements(self, word):
        """Return the words that this one stands for: "$@" and "${NAME[@]}" give one for each element."""
        found = LIST.fullmatch(word)
        return self.known.get(f"{found.group(1)}[@]" if found.group(1) else "@", [word]) if found else [word]


def only_words(items):
    return [item for item in items if isinstance(item, Words)]


def balanced(items):
    """Return the commands with a ")" for each "(" that an error left open."""
    return items + [")"] * (items.count("(") - items.count(")"))


def is_open(word):
    """Whether this is a variable and nothing else, and the text does not show its value."""
    return bool(re.fullmatch(VARIABLE, word)) and resolve(word, "") is None


def braces(word):
    """Return the words that a shell makes of one with braces: `a{b,c}` gives ab and ac."""
    words = list(islice(without_braces(word), MANY + 1)) if word.count("{") < 7 else [word]
    if len(words) > MANY:
        raise CannotParse("too many words in braces")
    return words


def without_braces(word):
    found = BRACES.search(word)
    if not found:
        yield word
        return
    before, after = word[: found.start()], word[found.end() :]
    for part in found.group(1).split(","):
        yield from without_braces(before + part + after)


def operate(value, operator, word):
    """Return what ${NAME<operator><word>} is for this value of NAME, or None if the text does not show it."""
    if operator[-1] in "-=":
        return value or word
    if operator[-1] == "?":
        return value or None  # the shell stops
    if operator[-1] == "+":
        return word if value else ""
    if "$" in value + word or len(value) > 1000:
        return None
    ends = operator[0] == "%"
    cuts = range(len(value) + 1)  # the shortest part for `#` and `%%` comes first, for `##` and `%` last
    for cut in cuts if operator in ("#", "%%") else reversed(cuts):
        if fnmatch.fnmatchcase(value[cut:] if ends else value[:cut], word):
            left = value[:cut] if ends else value[cut:]
            # `*.zip` without its end is the name of each archive, and not everything that is there
            return f"{left[:-1]}?*" if ends and word != "/" and left.endswith("*") else left
    return value


def unescape(text):
    def character(found):
        code = found.group(1) or found.group(2)
        if code:
            return chr(int(code, 16))
        return chr(int(found.group(3), 8) & 255) if found.group(3) else ESCAPED.get(found.group(4), found.group(4))

    return ESCAPE.sub(character, text)


def output(command):
    """Return what a command prints when its text says so: `cat` of a heredoc, `echo`, `printf`. Otherwise None."""
    name, args = command.program, command[1:]
    if name == "cat":
        return command.stdin if args in ([], ["-"]) else None
    if name == "echo":
        escapes = False
        while args and re.fullmatch(r"-[neE]+", args[0]):
            escapes |= "e" in args.pop(0)
        text = " ".join(args) + "\n"
        return unescape(text) if escapes else text
    if name == "printf":
        args = args[1:] if args[:1] == ["--"] else args
        if not args or args[0].startswith("-"):
            return None
        pattern, values, text = args[0], args[1:], ""

        def fill(found):
            if found.group().startswith("\\"):
                return unescape(found.group())
            return "%" if found.group() == "%%" else values.pop(0) if values else ""

        while True:  # it repeats the pattern until every value is used
            left = len(values)
            text += re.sub(rf"{ESCAPE.pattern}|%[-+ #0-9.]*[a-zA-Z%]", fill, pattern, flags=re.DOTALL)
            if not values or len(values) == left:
                return text
    return None


# --- In front of the program ---

REPEATS = {"while", "until", "repeat", "xargs", "parallel", "watch"}
KEYWORDS = {"if", "then", "elif", "else", "do", "while", "until", "!", "{", "coproc"}
# Programs that run the command after them, with their options that take the next word.
WRAPPERS = {
    "sudo": "C D R T U g h p r t u user group host prompt chdir chroot role type other-user command-timeout close-from",
    "doas": "C u",
    "env": "C P u unset chdir",
    "xargs": "E I J L P R S a d n s arg-file delimiter max-args max-procs max-lines max-chars process-slot-var",
    "nice": "n adjustment",
    "ionice": "c n p class classdata",
    "stdbuf": "e i o input output error",
    **dict.fromkeys(("timeout", "gtimeout"), "k s kill-after signal"),
    "time": "f o format output",
    "exec": "a",
    "caffeinate": "t w",
    "runuser": "u g G user group supp-group",  # only with `-u`, otherwise it is like `su`
    "arch": "h",  # -arch arm64, where the h is the last letter, and -arm64
    "env-cmd": "e f r environments file rc-file",
    **dict.fromkeys(("command", "builtin", "nohup", "noglob", "setsid", "cross-env", "gosu", "su-exec", "repeat"), ""),
}
WRAPPERS = {name: frozenset(options.split()) for name, options in WRAPPERS.items()}
AFTER_ONE = ("timeout", "gtimeout", "gosu", "su-exec", "repeat")  # those with a time, a user or a number in front
# Programs that run a command with the logins or settings of a project. The command begins after `--`, or else after the
# verb, the options and this number of names. An empty verb: it may be missing. Some also take a script in an option.
LAUNCHERS = {
    **dict.fromkeys(("aws-vault", "aws-okta", "chamber"), (("exec",), 1, ())),
    **dict.fromkeys(("mise", "rtx"), (("exec", "x"), 0, ("-c", "--command"))),
    **dict.fromkeys(("asdf", "saml2aws", "op"), (("exec", "run"), 0, ())),
    **dict.fromkeys(("doppler", "infisical"), (("run",), 0, ("--command",))),
    "dotenv": (("run", ""), 0, ()),
    **dict.fromkeys(("envchain", "flock"), (("",), 1, ())),
}
# Their options that take the next word
LAUNCHED = frozenset(("c", "e", "f", "p", "v", "w", "E", "config", "env", "env-file", "project", "timeout"))
SPLIT = re.compile(r"(?:-[i0v]*S|--split-string(?:=|$))(.*)", re.DOTALL)  # env -S "command with arguments"


def strip_prefix(words):
    """Drop assignments, shell keywords and wrappers in front of the program, and keep them in `prefix`.

    It changes a `Words` in place and returns it. What `commands` and `walk` yield is stripped already.
    """
    words = words if isinstance(words, Words) else Words(words)

    def drop(count):
        words.prefix += words[:count]
        del words[:count]

    while words:
        name = program(words[0])
        if words[0] in KEYWORDS or ASSIGNMENT.fullmatch(words[0]):
            drop(1)
        elif words[0] == "function":
            drop(2)
        elif name in LAUNCHERS and launched(words):
            drop(launched(words))
            option, equals, script = words[0].partition("=")
            if option in ("-c", "--command"):
                words[:1] = ["sh", "-c", script] if equals else ["sh", "-c"]
        elif name in WRAPPERS and (name != "runuser" or {"-u", "--user"} & set(words)):
            drop(1)
            while words and words[0].startswith("-"):
                split = SPLIT.fullmatch(words[0]) if name == "env" else None
                if split:
                    count = 1 if split.group(1) else 2
                    text = split.group(1) or " ".join(words[1:2])
                    drop(count)
                    words[:0] = [word for item in Shell(text).parse() for word in getattr(item, "prefix", []) + [*item]]
                    continue
                drop(2 if takes_next(words[0], WRAPPERS[name]) else 1)
            if name in AFTER_ONE:
                drop(1)
        else:
            break
    return words


def launched(words):
    """Return how many words stand in front of the command that one of LAUNCHERS runs, or 0 if it runs none."""
    verbs, names, scripted = LAUNCHERS[program(words[0])]
    at = next((at for at, word in enumerate(words[:5]) if at and word in verbs), 0) + 1
    if at == 1 and "" not in verbs:
        return 0
    for index, word in enumerate(words[at:], at):
        if word == "--":
            return index + 1 if words[index + 1 :] else 0
        if word.partition("=")[0] in scripted:
            return index
    while words[at:] and words[at].startswith("-"):
        at += 2 if takes_next(words[at], LAUNCHED) else 1
    at += names
    return at if at < len(words) else 0


def take_input(words):
    """Put in what xargs reads, if the text shows it: `echo main | xargs git push origin`.

    What it puts in the place of a name is `{}` if the text does not show it, also with `-I%`.
    """
    at = next((at for at, word in enumerate(words.prefix) if program(word) == "xargs"), None)
    if at is None:
        return
    given = output(words.pipe[-1]) if words.pipe else None
    mark = Options(words.prefix[at + 1 :], values=WRAPPERS["xargs"]).value("I")
    if mark:
        value = given.strip() if given and len(given.splitlines()) == 1 else "{}"
        words[:] = [word.replace(mark, value) for word in words]
    elif given:
        words += given.split()


def takes_next(option, valued):
    """Whether the value of this option is the next word: `-u root`, `-iu root` and `--user root`, not `-uroot`."""
    if option.startswith("--"):
        return option[2:] in valued
    return next((at for at, letter in enumerate(option) if letter in valued), 0) == len(option) - 1 > 0


class Options:
    """Options of one command: `flags` by name without dashes, `args`, and `paths` after `--` or None."""

    def __init__(self, words, names=(), values=(), attached=()):
        """Read `words`.

        `names` are the long options the caller asks about, `values` the options that take the next word, and
        `attached` the short options whose value, if any, is in the same word.
        """
        self.flags, self.args, self.paths = set(), [], None
        self.given = []  # (name, value) in their order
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
                    self.give(name, value if equals else words.pop(0))
            elif word.startswith("-") and len(word) > 1:
                for index, letter in enumerate(word[1:], 2):
                    self.flags.add(letter)
                    if letter in values:
                        self.give(letter, word[index:] or (words.pop(0) if words else ""))
                    if letter in values or letter in attached:
                        break
            else:
                self.args.append(word)

    def give(self, name, value):
        self.flags.add(f"{name}={value}")
        self.given.append((name, value))

    def has(self, *names):
        return any(name in self.flags for name in names)

    def value(self, *names):
        """The value of the option with one of these names, the last one if it is repeated, or None."""
        return next(iter(reversed(self.every(*names))), None)

    def every(self, *names):
        """All values, in the order they were given: `-m title -m body`."""
        return [value for name, value in self.given if name in names]


# --- Commands inside commands ---

SHELLS = ("sh", "bash", "zsh", "dash", "ksh", "ash", "fish")
STDIN = ("-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0")
SSH = frozenset("BbcDEeFIiJLlmOoPpQRSWw")
GIT = frozenset(("C", "c", "git-dir", "work-tree", "namespace", "super-prefix", "config-env", "attr-source"))
# Where a command runs that another one starts
HERE, CHILD, ELSEWHERE = "in the same shell", "in a shell of its own", "in a place that the text does not name"


def commands(text, depth=DEPTH, rounds=False):
    """Yield every command as `Words`, and "(" and ")" around those that run in a shell of their own.

    After ")" the directory is again what it was at "(". `depth` is how many levels of `bash -c` and the like are read.
    A command comes before the commands it runs itself, and after those in its $( ). Do not change what you get: later
    commands refer to it in `pipe` and `inner`.
    """
    problems = []
    yield from read(Shell(text, rounds=rounds), depth, problems)
    if problems:
        raise CannotParse("; ".join(dict.fromkeys(problems)))


def read(shell, depth, problems, outer=None, guessed=False):
    """Yield the commands of one text, and add to `problems` what could not be read.

    `outer` is the command that runs the text, if the commands in it can read its input.
    """
    try:
        shell.parse()
    except CannotParse as problem:
        problems.append(str(problem))
    except RecursionError:
        problems.append("too many parentheses")
    problems += shell.problems
    called = called_functions(shell) if shell.functions else ()
    for item in balanced(shell.out):
        if not isinstance(item, Words):
            yield item
            continue
        if item.function in called:
            continue  # it is read where the function is called, and there its arguments are known
        item.guessed = guessed
        if outer is not None and item.stdin is None and not item.pipe:
            item.stdin, item.pipe = outer.stdin, list(outer.pipe)
        inside, name = list(scripts(item)), item[0]  # before the caller can change the words
        body = shell.functions.get(name)
        item.calls = bool(body)
        if body and not shell.again(body):
            problems.append(TOO_MUCH)
            body = None
        known = shell.known if name == "trap" else item.known  # a trap runs at the end
        if body or inside and item.program in SHELLS:
            known = {**known, "@": item[1:] if body else parameters(item)}
        yield item
        if body:
            started = Shell(body, known, shell)
            started.function, started.repeats = item.function, item.repeats
            del started.functions[name]  # it can call itself, and this also ends the chain of functions
            yield from read(started, depth, problems, item, guessed)
        for text, place, reads_input in inside:
            if not depth:
                problems.append("too many commands inside commands")
                break
            if place != HERE:
                yield "("
            away = place == ELSEWHERE
            started = Shell(text, rounds=shell.rounds) if away else Shell(text, known, shell)
            started.function = item.function
            started.repeats = item.repeats or program(name) in ("find", "watch")
            yield from read(started, depth - 1, problems, item if reads_input else None, guessed or away)
            if place != HERE:
                yield ")"


def called_functions(shell):
    """Return the functions that a text calls, also from a `trap` or an `eval`."""
    commands = only_words(shell.out)
    texts = (text for item in commands for text, place, _ in scripts(item) if place != ELSEWHERE)
    words = {item[0] for item in commands}.union(*(re.findall(r"[\w-]+", text) for text in texts))
    return words & set(shell.functions)


def scripts(words):
    """Yield (text, place, whether its commands read the input of `words`) for what this command runs."""
    name, args = words.program, words[1:]
    kind, script = code(words)
    if kind:
        away = name == "ssh" or name in ("su", "runuser") and {"-", "-l", "--login"} & set(args)
        place = HERE if name in ("eval", "source", ".") else ELSEWHERE if away else CHILD
        if kind == "text":
            yield script, place, True
        elif kind == "stdin" and words.stdin is not None:
            yield words.stdin, place, False
        else:
            yield from ((text, place, False) for text in map(output, executed(words)) if text)
    elif name == "trap":
        args = after_options(args)
        if len(args) > 1:
            yield args[0], CHILD, False
    elif name == "git":
        git = Git(words)
        if git.name == "submodule" and "foreach" in git.args:
            args = after_options(git.args[git.args.index("foreach") + 1 :])
            yield args[0] if len(args) == 1 else quote(args), ELSEWHERE, True
        elif git.name == "rebase":
            for text in Options(git.args, values=("x", "exec")).every("x", "exec"):
                yield text, CHILD, True
        elif git.name == "bisect" and git.args[:1] == ["run"]:
            yield quote(git.args[1:]), CHILD, True
    elif name == "find":
        for at, word in enumerate(args):
            if word in ("-exec", "-ok", "-execdir", "-okdir"):
                rest = args[at + 1 :]
                stop = next((index for index, end in enumerate(rest) if end in (";", "+")), len(rest))
                yield quote(rest[:stop]), ELSEWHERE if word.endswith("dir") else CHILD, True
    elif name == "watch":
        yield " ".join(after_options(args, ("n", "interval"))), CHILD, True
    elif name == "direnv" and args[:1] == ["exec"]:
        yield quote(args[2:]), CHILD, True


def code(words):
    """Return what a shell, `eval`, `source`, `su` or `ssh` runs, and (None, None) for every other program.

    ("text", script), ("file", path) or ("stdin", None).
    """
    name, args = words.program, words[1:]
    if name in SHELLS:
        given = False
        while args and re.match(r"[-+].", args[0]):
            option = args.pop(0)
            if option.startswith("--"):
                if option == "--":
                    break
                if option.startswith("--command="):
                    return "text", option.partition("=")[2]
                given |= option == "--command"
                del args[: option in ("--rcfile", "--init-file")]
            else:
                given |= "c" in option
                if option[0] == "-" and "n" in option:
                    return None, None  # it only checks the syntax
                del args[: option.count("o") + option.count("O")]
                if "s" in option and not given:
                    return "stdin", None
        if given:
            return "text", args[0] if args else ""
    elif words[:1] == ["eval"]:
        return "text", " ".join(args[1:] if args[:1] == ["--"] else args)
    elif words[:1] in (["source"], ["."]):
        args = args[1:] if args[:1] == ["--"] else args
        if not args:
            return None, None
    elif name in ("su", "runuser"):
        values = ("c", "command", "session-command", "s", "shell", "g", "G", "group", "supp-group", "w")
        script = Options(args, names=("login",), values=values).value("c", "command", "session-command")
        return ("stdin", None) if script is None else ("text", script)
    elif name == "ssh":
        host = after_options(args, SSH)
        args = after_options(host[1:], SSH)
        if args:
            return "text", " ".join(args)
        return ("stdin", None) if host else (None, None)
    else:
        return None, None
    return ("file", args[0]) if args and args[0] not in STDIN else ("stdin", None)


def parameters(words):
    """Return what `$1`, `$2` ... are in `bash -c 'script' name one two`."""
    kind, script = code(words)
    return words[words.index(script) + 2 :] if kind == "text" and script in words else []


def executed(words):
    """Return the commands whose output `words` runs as shell code.

    For `curl ... | sh`, `bash <(curl ...)`, `sh -c "$(curl ...)"` and `eval "$(curl ...)"` that is [curl]. In a longer
    script only a substitution in the place of a command counts: `sh -c "echo $(curl ...)"` runs echo.
    """
    kind, script = code(words)
    if not kind:
        return []
    if kind == "stdin":
        script = words.source or words.stdin
        if script is None:
            return [found for item in words.pipe for found in (item, *begins(output(item), item))]
    if kind != "file" and not words.source:
        return begins(script, words)
    return words.inner if UNKNOWN in script else []


def begins(script, words):
    """Return the commands whose output gives this script a command, by a substitution or a variable of `words`."""
    if not script or "$" not in script:
        return []
    shell = Shell(script)
    try:
        shell.parse()
    except (CannotParse, RecursionError):
        pass  # `read` reports it
    found = []
    for item in only_words(shell.out):
        name = NAME.fullmatch(item[0])
        if item[0].startswith(UNKNOWN):
            found += words.inner
        elif name:
            found += words.filled.get(name.group(1) or name.group(2), [])
    return found


def after_options(args, valued=()):
    """Return the arguments from the first one that is no option."""
    args = list(args)
    while args and args[0].startswith("-"):
        option = args[0]
        del args[: 2 if takes_next(option, valued) else 1]
        if option == "--":
            break
    return args


def quote(words):
    """Return a text that is read as exactly these words."""
    return " ".join("'" + word.replace("'", "'\\''") + "'" for word in words)


# --- Commands of git ---

# The options of `git push` and `git commit`, for Options(words, **PUSH)
PUSH = {
    "names": ("force", "force-with-lease", "force-if-includes", "mirror", "delete", "all", "branches", "tags", "prune")
    + ("dry-run", "no-verify", "follow-tags", "set-upstream", "porcelain"),
    "values": ("o", "push-option", "receive-pack", "exec", "repo"),
}
COMMIT = {
    "names": ("all", "amend", "no-verify", "no-verbose", "dry-run", "include", "only", "patch", "edit", "no-edit"),
    "values": ("m", "F", "C", "c", "t", "message", "file", "author", "date", "fixup", "squash", "trailer", "template")
    + ("reuse-message", "reedit-message", "cleanup", "pathspec-from-file"),
    "attached": ("u", "S"),
}
REFSPEC = re.compile(rf"\+*((?:{VARIABLE}|[^:])*)(:?)(.*)", re.DOTALL)


def refspec(text):
    """Return (source, ":" or "", target) of what `git push` gets: `main:release`. The `:` of `${A:-b}` is none."""
    return REFSPEC.fullmatch(text).groups()


class Git:
    """A git command taken apart.

    name, args  "push" and what follows it. The name is empty if there is none
    folders     the directories of -C
    settings    those of -c, ["core.hooksPath=x"]
    places      {"--git-dir": path, "--work-tree": path}, also from GIT_DIR and GIT_WORK_TREE in front of the command
    """

    def __init__(self, words):
        self.folders, self.settings = [], []
        given = dict(word.split("=", 1) for word in words.prefix if ASSIGNMENT.fullmatch(word))
        names = {"--git-dir": "GIT_DIR", "--work-tree": "GIT_WORK_TREE"}
        self.places = {option: given[name] for option, name in names.items() if given.get(name)}
        args = list(words[1:])
        while args and args[0].startswith("-"):
            option, equals, value = args.pop(0).partition("=")
            if not equals and args and takes_next(option, GIT):
                value = args.pop(0)
            if option == "-C":
                self.folders.append(value)
            elif option == "-c":
                self.settings.append(value)
            elif option in names:
                self.places[option] = value
        self.name, self.args = args[0] if args else "", args[1:]


# --- Directories ---

PLACES = ("HOME", "PWD", "TMPDIR")  # variables that are known without the text


def walk(text, directory, depth=DEPTH):
    """Yield every command as `Words` with its `directory`. Like `commands`, but it follows `cd` and yields no "(".

    After a `cd` to an unknown place, the commands are taken to run in the directory the walk started in, and `guessed`
    is true. The directory need not exist: an earlier part of the text may create it.
    """
    here, guessed, before, pushed, outer = directory, False, None, [], []
    for item in commands(text, depth, rounds=True):
        if item == "(":
            outer.append((here, guessed, before, list(pushed)))
            continue
        if item == ")":
            here, guessed, before, pushed = outer.pop()
            continue
        item.directory, item.guessed = here, item.guessed or guessed
        name, args = item[0], [word for word in item[1:] if word not in ("--", "-P", "-L")]
        yield item
        if name not in ("cd", "pushd", "popd"):
            continue
        last = (here, guessed)
        if name == "popd" or (name == "pushd" and not args):
            there = pushed.pop() if pushed else None
        elif name == "cd" and args == ["-"]:
            there = before
        else:
            target = args[0] if len(args) == 1 else None if args else "~"
            path = resolve(target, here) if target is not None else None
            known = path and (not guessed or os.path.isabs(resolve(target, "") or ""))
            there = (path, False) if known else None
        if name == "pushd":
            pushed.append(last)
        before = last
        here, guessed = there or (directory, True)


def resolve(word, directory):
    """Return the path that a word stands for in `directory`, or None if a part of it is unknown."""
    if word.startswith(ROOT):
        root = top(directory)
        if not root:
            return None
        word = root + word[len(ROOT) :]
    places = {"HOME": os.path.expanduser("~"), "TMPDIR": os.environ.get("TMPDIR"), "PWD": directory or "."}
    word = NAME.sub(lambda found: places.get(found.group(1) or found.group(2)) or found.group(), word)
    if "$" in word:
        return None
    return os.path.normpath(os.path.join(directory, os.path.expanduser(word)))


def top(directory):
    """Return the root of the repository around a directory without starting git, or an empty string."""
    while directory and not os.path.exists(os.path.join(directory, ".git")):
        above = os.path.dirname(directory)
        if above == directory:
            return ""
        directory = above
    return directory
