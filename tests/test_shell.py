"""Tests of the shell reader. `git push` stands for any command a guard looks for: it has to be found wherever a shell
would run it, and nowhere else.

Nothing runs the commands in these tables.
"""

import ast
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "plugins/toolkit/scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    import shell
finally:
    sys.path.remove(str(SCRIPTS))

PUSH = ["git", "push"]


def read(text, **options):
    """Return the commands as plain lists."""
    return [item if isinstance(item, str) else list(item) for item in shell.commands(text, **options)]


def only(text):
    """Return the last command of a text, with its attributes."""
    return [item for item in shell.commands(text) if isinstance(item, shell.Words)][-1]


class ShellCase(unittest.TestCase):
    def check(self, table, function):
        for text, expected in table.items():
            with self.subTest(text=text):
                self.assertEqual(function(text), expected)

    def check_push(self, found, texts):
        for text in texts:
            with self.subTest(text=text):
                pushes = [item for item in read(text) if item[:2] == PUSH]
                self.assertEqual(bool(pushes), found, read(text))


class ReadingTest(ShellCase):
    def test_words(self):
        self.check(
            {
                "git  push\torigin": [["git", "push", "origin"]],
                "a; b & c && d || e | f\ng": [["a"], ["b"], ["c"], ["d"], ["e"], ["f"], ["g"]],
                "a 'b c' \"d e\"f \\g\\ h": [["a", "b c", "d ef", "g h"]],
                "a \\\n b": [["a", "b"]],
                "a # b; c\nd#e": [["a"], ["d#e"]],
                "a '' \"\"": [["a", "", ""]],
                'a "\\$b \\n \\" \\\\"': [["a", '$b \\n " \\']],
                "a $'b\\n\\tc\\'d' $'\\x41\\101\\u0142'": [["a", "b\n\tc'd", "AA\u0142"]],
                "a $B ${C} \"${D:-e f}\" $1 $? $": [["a", "$B", "${C}", "${D:-e f}", "$1", "$?", "$"]],
                "a ${B:-$(c)}": ["(", ["c"], ")", ["a", "${B:-$()}"]],
                "a >b 2>&1 <c 3>&- d": [["a", "d"]],
                "a `b` \"$(c)\" <(d)": ["(", ["b"], ")", "(", ["c"], ")", "(", ["d"], ")", ["a", "$()", "$()", "$()"]],
                "(a; b) && c": ["(", ["a"], ["b"], ")", ["c"]],
                "": [],
                " \n# only a comment\n": [],
                "a=(b c)\nd": [["d"]],
                "> file": [[":"]],
                "A=1": [],
            },
            read,
        )

    def test_arithmetic_is_no_heredoc(self):
        self.check(
            {
                "n=$((1 << 3))\na": [["a"]],
                "((x<<=2)); a": [["a"]],
                "a $(( (1+2) << 3 )) b": [["a", "$()", "b"]],
                "for ((i=0; i<3; i++)); do a; done": [["for"], ["a"], ["done"]],
                "((a); b)": ["(", "(", ["a"], ")", ["b"], ")"],
                "$((a); b)": ["(", "(", ["a"], ")", ["b"], ")", ["$()"]],
                "a <<3\nb\n3\nc": [["a"], ["c"]],
            },
            read,
        )

    def test_heredocs(self):
        self.check(
            {
                "a <<E\nx\nE": "x\n",
                "a <<-E\n\tx\n\tE": "x\n",
                "a <<'E F'\n$(b) `c` $D \\$\nE F": "$(b) `c` $D \\$\n",
                "a <<\\E\n$(b)\nE": "$(b)\n",
                "a <<E\n\\$B \"c\" \\\"\nE": '$B "c" \\"\n',
                "a <<E\nx\nE )\nE": "x\nE )\n",
                "a <<'E'\r\nx\r\nE\r\n": "x\n",
                "a <<E\nE": "",
                "a <<< 'x y'": "x y\n",
                "a <<< x <b": "x\n",
                "a < b": None,
                "a": None,
            },
            lambda text: only(text).stdin,
        )
        self.assertEqual([item.stdin for item in shell.commands("a <<A; b <<B\n1\nA\n2\nB\n")], ["1\n", "2\n"])
        self.assertEqual(read("cat <<E\n$(git push)\nE"), [["cat"], "(", PUSH, ")"])

    def test_a_heredoc_that_ends_with_the_substitution(self):
        body = "fix: it's (done)\n\nNo `git push` here)"
        self.check(
            {
                f"a -m \"$(cat <<'EOF'\n{body}\n{end}" + '" && b': [
                    "(", ["cat"], ")", ["a", "-m", body], ["b"],
                ]
                for end in ("EOF)", "EOF )", "EOF\n)")
            },
            read,
        )
        self.assertEqual(read("a=`cat <<'E'\nx\nE` ; b"), ["(", ["cat"], ")", ["b"]])
        self.assertEqual(read("a $( (cat <<'E'\nx\nE) )"), ["(", "(", ["cat"], ")", ")", ["a", "$()"]])
        self.assertEqual(read("(cat <<'E'\nE)\nb\nE\n)"), ["(", ["cat"], ")"])  # no substitution, so E) is text

    def test_what_a_command_carries(self):
        first, second, third = shell.commands("a 2>b >>'c d' | b 2>&1 |& c &>e >/dev/null")
        self.assertEqual([c.targets for c in (first, second, third)], [["b", "c d"], [], ["e", "/dev/null"]])
        self.assertEqual([c.feeds for c in (first, second, third)], [True, True, False])
        self.assertEqual([c.pipe for c in (first, second, third)], [[], [["a"]], [["a"], ["b"]]])
        self.assertEqual(only("a || b").pipe, [])
        self.assertEqual(only("a |\n b").pipe, [["a"]])
        self.assertEqual(only("(a; b) | c").pipe, [["a"], ["b"]])
        self.assertEqual(only("{ a; b; } | c").pipe, [["a"], ["b"], ["}"]])
        *_, last = shell.walk("d; for x in 1 2; do a $x; done 2>&1 | c", "/s")
        self.assertEqual(last.pipe, [["for", "x", "in", "1", "2"], ["a", "1"], ["a", "2"], ["done"]])
        self.assertEqual(only("if a; then { b; }; fi | c").pipe, [["a"], ["b"], ["}"], ["fi"]])
        self.assertEqual(only("a | (b; c)").pipe, [["a"]])
        for text in ("{ a; b; } > c", "(a; b) > c", "if a; then b; fi > c"):
            with self.subTest(text=text):
                self.assertEqual((only(text).targets, only(text).group), (["c"], [["a"], ["b"]]))
        *_, last = shell.walk("for x in 1 2; do a $x; done > c", "/s")
        self.assertEqual(last.group, [["for", "x", "in", "1", "2"], ["a", "1"], ["a", "2"]])
        self.assertEqual((only("(a; b) | c").group, only("(a) && c").group), ([], []))
        self.assertEqual(only("a < b").source, "b")
        self.assertEqual(only("a \"$(b | c)\" `d`").inner, [["b"], ["c"], ["d"]])
        self.assertEqual(only("A=1 sudo -u me /usr/bin/git.exe push").prefix, ["A=1", "sudo", "-u", "me"])
        self.assertEqual(only("A=1 sudo -u me /usr/bin/git.exe push").program, "git")
        self.assertEqual(only(">a").targets, ["a"])

    def test_values_that_the_text_shows(self):
        with mock.patch.dict(os.environ, TMPDIR="/tmp/t"):
            self.check(
                {
                    'D=/x; a "$D/y" ${D}': ["a", "/x/y", "/x"],
                    "export D=/x E=2; a $D$E": ["a", "/x2"],
                    "D=/x; D+=/y; a $D": ["a", "/x/y"],
                    "D=/x\nif b; then D=/y; fi; a $D": ["a", "/y"],
                    "D=$(mktemp -d) && a $D/b": ["a", "/tmp/t/mktemp.XXXXXX/b"],
                    "D=$(mktemp -d /x/b.XXX); a $D": ["a", "/x/b.XXX"],
                    "a \"$(echo b c)\"": ["a", "b c"],
                    "a \"$(printf '%s: %s\\n\\n%s' b c 'd e')\"": ["a", "b: c\n\nd e"],
                    "a $(git branch --show-current 2>/dev/null)": ["a", "HEAD"],
                    "a $(git rev-parse --show-toplevel)/b": ["a", "$(root)/b"],
                    'DB="c -u d"; $DB -e x': ["c", "-u", "d", "-e", "x"],
                    'DB="c d"; do time ${=DB}': ["c", "d"],
                    "D=$(realpath /x/b); a $D": ["a", "/x/b"],
                    "D=$(realpath -m b); a $D": ["a", "$PWD/b"],
                    'D=(b "c d"); D+=(e); a "${D[@]}" "${D[*]}"': ["a", "b", "c d", "e", "b", "c d", "e"],
                    'set -- b c d; shift; a $1 "$@" $3': ["a", "c", "c", "d", "$3"],
                    "D=/x/y/; a ${D%/} ${D%/*/} ${D%%/*} ${D#/} ${D##*/x} ${D%z}": [
                        "a", "/x/y", "/x", "", "x/y/", "/y/", "/x/y/",
                    ],
                    'D=/x; a ${D:?} ${D:?"is missing"} ${D:-b} ${D:=b} ${D:+b}': ["a", "/x", "/x", "/x", "/x", "b"],
                    'D=; a "${D:-b}" "${D:?}"': ["a", "b", "${D:?}"],
                    # one name for each archive, and not everything that is there
                    "D=b/*.zip; a ${D%.zip} ${D%.*} ${D##*/}": ["a", "b/?*", "b/?*", "*.zip"],
                    "D=b/*/; a ${D%/} ${D%%/*}": ["a", "b/*", "b"],
                    "a ${HOME:?}/b ${TMPDIR:-/x}": ["a", "$HOME/b", "$TMPDIR"],
                    # unknown, or no longer known
                    "D=/x b; a $D": ["a", "$D"],
                    "(D=/x); a $D": ["a", "$D"],
                    "D=/x; D=$(b); a $D": ["a", "$D"],
                    "D=/x; for D in $(b); do a $D": ["a", "$D"],
                    "D=/x; read -r D; a $D": ["a", "$D"],
                    "D=/x; unset D; a $D": ["a", "$D"],
                    "D=(/x /y); a $D": ["a", "$D"],
                    "D=(/x); (D=(/y)); D=$(b); a ${E[@]}": ["a", "${E[@]}"],
                    "D=$(realpath --relative-to=/x b); a $D": ["a", "$D"],
                    "D=/x; a '$D' \\$D ${D/x/y} ${D%$E}": ["a", "$D", "$D", "${D/x/y}", "${D%$E}"],
                    "a ${D:-b} ${D:?} ${D%/}": ["a", "${D:-b}", "${D:?}", "${D%/}"],
                    'M="b c"; a $M': ["a", "b c"],
                },
                lambda text: list(only(text)),
            )

    def test_what_is_known_about_other_variables(self):
        self.check(
            {
                "read -r D E; a": ["D", "E"],
                "D=$(b); a": ["D"],
                "for D in $(b); do a": ["D"],
                "for D in $E; do a": ["D"],
                "D=(b); a": ["D"],
                "a; D=$(b)": ["D"],  # also what comes later
                "D=b; a": [],
                "D=$(b); unset D; a": [],
                "D=$E; a": [],
            },
            lambda text: sorted(only(text).filled),
        )
        self.assertEqual(only('D="$(b | c)"; a').filled, {"D": [["b"], ["c"]]})
        self.assertEqual(only("b | while read D; do a").filled["D"], [["b"]])
        self.check(
            {'[ -n "$D" ] && a': {"D"}, "[[ -d ${D} && $E ]]; a": {"D", "E"}, ': "${D:?}"; a': {"D"}, "b $D; a": set()},
            lambda text: only(text).certain,
        )

    def test_loops(self):
        """`walk` gives the commands of a `for` once for every value."""
        def runs(text):
            keywords = ("for", "select", "done", "fi")
            return [list(words) for words in shell.walk(text, "/s") if words[0] not in keywords]

        self.check(
            {
                "for x in b c; do a $x; done; d $x": [["a", "b"], ["a", "c"], ["d", "c"]],
                "for x in b c\ndo\n  a $x\n  d\ndone": [["a", "b"], ["d"], ["a", "c"], ["d"]],
                "for x in {b,c}/d; do a $x; done": [["a", "b/d"], ["a", "c/d"]],
                "for x in */ c; do a $x; done": [["a", "*/"], ["a", "c"]],
                'L="b c"; for x in $L; do a $x; done': [["a", "b"], ["a", "c"]],
                'L=(b c); for x in "${L[@]}"; do a $x; done': [["a", "b"], ["a", "c"]],
                "for x in b c; do for y in 1 2; do a $x$y; done; done": [
                    ["a", "b1"], ["a", "b2"], ["a", "c1"], ["a", "c2"],
                ],
                "for x in b c; do if d; then a $x; fi; done": [["d"], ["a", "b"], ["d"], ["a", "c"]],
                "for x in b c; do cat <<E\n$x\nE\ndone": [["cat"], ["cat"]],
                "for x in b c; do (cd $x; a); done": [["cd", "b"], ["a"], ["cd", "c"], ["a"]],
                "for x in; do a $x; done": [["a", "$x"]],
                "for x; do a $x; done": [["a", "$x"]],
                "for x in $(b) c; do a $x; done": [["b"], ["a", "$x"], ["a", "c"]],
                "for x in $HOME; do a $x; done": [["a", "$HOME"]],
                "select x in b c; do a $x; done": [["a", "$x"]],
                "while b; do a; done; c": [["b"], ["a"], ["c"]],
                "a done; b for x in y": [["a", "done"], ["b", "for", "x", "in", "y"]],
            },
            runs,
        )
        with self.assertRaises(shell.CannotParse):
            list(shell.walk("for a in {1,2,3,4,5,6,7,8,9}; do " * 6 + "b" + "; done" * 6, "/s"))
        self.assertEqual(read("for x in b c; do a $x; done")[1], ["a", "$x"])

    def test_braces(self):
        self.check({"a": ["a"], "a{b,c}d": ["abd", "acd"], "{a,b}{c,}": ["ac", "a", "bc", "b"], "{}": ["{}"],
                    "${a,b}": ["${a,b}"]}, shell.braces)
        self.assertEqual(set(shell.braces("{a,b{c,d}}")), {"a", "bc", "bd"})
        start = time.perf_counter()
        for text in ("{" + "a," * 1000 + "}", "{a,b,c,d,e,f,g,h,i,j}" * 6):
            with self.subTest(text=text[:20]), self.assertRaises(shell.CannotParse):
                shell.braces(text)
        self.assertLess(time.perf_counter() - start, 1)

    def test_functions(self):
        """The commands of a function are given where it is called, with the arguments of that call."""
        body = {"local", "a"}
        self.check(
            {
                'f() { a "$1"; }; f b; f c': [["a", "b"], ["a", "c"]],
                'f() { local x="$1"; a "$x/d"; }\nf b': [["local", "x=b"], ["a", "b/d"]],
                'f() { a "$@"; }; f b "c d"': [["a", "b", "c d"]],
                'f() { x=$1; shift; a $x "$@"; }; f b c d': [["a", "b", "c", "d"]],
                "f() { a $1; }; f": [["a", "$1"]],
                "function f { a $1; }; f b": [["a", "b"]],
                "function f() { a $1; }; f b": [["a", "b"]],
                "f () { a $1; }; f b": [["a", "b"]],
                "f()\n{\n  a $1\n}\nf b": [["a", "b"]],
                "f() ( a $1 ); f b": [["a", "b"]],
                "f() { for x in $1 c; do a $x $1; done; }; f b": [["a", "$x", "b"]],
                "g() { a $1; }; f() { g $1; }; f b": [["a", "b"]],
                "f() { a $1; }; bash -c 'f b'": [["a", "b"]],
                "f() { a $1; f; }; f b": [["a", "b"]],  # it calls itself
                "f() { a $1; }": [["a", "$1"]],  # nothing calls it
                'f() { a "$x"; }; x=$(mktemp /x/b.XXX); trap f EXIT': [["a", "/x/b.XXX"]],
            },
            lambda text: [item for item in read(text) if item[0] in body],
        )
        found = [(words[0], words.function) for words in shell.walk("f() { (a); b; }; c", "/s")]
        self.assertEqual(found, [("a", "f"), ("b", "f"), ("}", None), ("c", None)])
        found = [words.directory for words in shell.walk("f() { cd /b; }; a; f; a", "/s") if words == ["a"]]
        self.assertEqual(found, ["/s", "/b"])
        found = [words[0] for words in shell.walk("f() { a; }; f; b", "/s") if words.calls]
        self.assertEqual(found, ["f"])

    def test_functions_that_call_others(self):
        chain = "; ".join(f"f{number}() {{ f{number + 1} $1; }}" for number in range(20)) + "; f20() { a $1; }"
        self.assertEqual(read(f"{chain}; f0 b")[-1], ["a", "b"])
        self.assertIn(["a", "$1"], read(f"{chain}; b"))  # nothing calls f0
        found = [(words[0], words.function) for words in shell.walk("f() { a; }; g() { f; }", "/s") if words[0] != "}"]
        self.assertEqual(found, [("f", "g"), ("a", "g")])
        start = time.perf_counter()
        twice = "; ".join(f"f{number}() {{ f{number + 1}; f{number + 1}; }}" for number in range(20))
        with self.assertRaises(shell.CannotParse):
            read(f"{twice}; f0")
        self.assertLess(time.perf_counter() - start, 5)

    def test_text_that_cannot_be_read(self):
        for text in ("a 'b", 'a "b', "a $(b", "a `b", "a ${b", "(a", "a <<E\nb", "bash -c \"a 'b\"", "(" * 3000 + "a"):
            with self.subTest(text=text[:20]), self.assertRaises(shell.CannotParse):
                read(text)

    def test_what_stands_before_an_error_is_given_first(self):
        found = []
        with self.assertRaises(shell.CannotParse):
            for words in shell.walk("cd /x; (cd y && git push\necho 'b", "/start"):
                found.append((words.directory, list(words)))
        self.assertIn(("/x/y", PUSH), found)
        found = []
        with self.assertRaises(shell.CannotParse):
            for words in shell.walk("bash -c \"cd /x; (b; 'c\"; git push", "/start"):
                found.append((words.directory, list(words)))
        self.assertIn(("/start", PUSH), found)

    def test_long_texts(self):
        start = time.perf_counter()
        self.assertEqual(len(read("cat > f <<'E'\n" + "it's a line\n" * 50_000 + "E\ngit push")), 2)
        self.assertEqual(len(read('echo "' + "it's $HOME\n" * 30_000 + '"; git push')), 2)
        self.assertEqual(len(read("git push && " * 5_000 + "ls")), 5_001)
        self.assertLess(time.perf_counter() - start, 3)


class NestedTest(ShellCase):
    """Commands that another command runs."""

    def test_shells(self):
        self.check_push(
            True,
            (
                "bash -c 'git push'",
                "sh -c \"cd x && git push\"",
                "/bin/zsh -lc 'git push'",
                "dash -c 'git push' name arg",
                "bash -eo pipefail -c 'git push'",
                "bash -xO extglob -c 'git push'",
                "bash -oc pipefail 'git push'",
                "bash --norc -c 'git push'",
                "bash --rcfile f -c 'git push'",
                "fish --command='git push'",
                "bash -c $'ls\\ngit push'",
                "bash -c \"$(cat <<'E'\ngit push\nE\n)\"",
                "sudo -iu root bash -c 'git push'",
                "bash -c \"sh -c 'git push'\"",
                "eval 'git push'",
                "eval git push",
                'eval "$(echo git push)"',
                "f() { git push; }; f",
                "f () { git push; }",
                "function f { git push; }",
                "if a; then git push; fi",
                "while a; do git push; done",
                "case $a in b) git push;; esac",
                "{ git push; }",
                "a=$(git push)",
            ),
        )
        self.check_push(
            False,
            (
                "echo 'git push'",
                "bash script.sh 'git push'",
                "bash -o pipefail script.sh 'git push'",
                "bash -c 'echo \"$1\"' _ 'git push'",
                "bash -c \"echo 'git push'\"",
                "bash -c '# git push'",
                "a=(git push)",
                "python3 -c 'git push'",
                "eval 'echo git push'",
                "grep -c 'git push' f",
            ),
        )

    def test_a_script_on_the_standard_input(self):
        self.check_push(
            True,
            (
                "bash <<'E'\ngit push\nE",
                "bash -s arg <<E\ngit push\nE",
                "bash /dev/stdin <<< 'git push'",
                "sudo sh <<< 'git push'",
                "source /dev/stdin <<< 'git push'",
                "echo 'git push' | bash",
                "echo -e 'ls\\ngit push' | sh",
                "printf '%s\\n' ls 'git push' | sh -",
                "cat <<'E' | bash\ngit push\nE",
                "echo 'git push' | cat | bash",
                "(echo 'git push') | bash",
                "echo 'git push' | (cd x && bash)",
                "bash <(echo 'git push')",
                "bash < <(echo 'git push')",
                ". <(printf 'git push')",
            ),
        )
        self.check_push(
            False,
            (
                "cat <<'E'\ngit push\nE",
                "bash <<'E'\nbash\nE",  # the inner one has nothing left to read
                "bash script.sh <<< 'git push'",
                "echo 'git push' | bash script.sh",
                "echo 'git push' | bash -c 'cat'",
                "echo 'git push' | grep push",
                "echo 'git push' > notes; bash",
                "cat <(echo 'git push')",
                "echo 'git push' || bash",
                "source env.sh <<< 'git push'",
            ),
        )

    def test_ssh(self):
        self.check_push(
            True,
            (
                "ssh host git push",
                "ssh -p 22 host 'cd /x && git push'",
                "ssh -tp 2222 host git push",
                "ssh -tp2222 host -t 'git push'",
                "ssh host -- git push",
                "ssh -- host git push",
                "ssh host -o BatchMode=yes git push",
                "ssh host \"bash -c 'git push'\"",
                "ssh host <<'E'\ngit push\nE",
                "ssh host bash <<'E'\ngit push\nE",
                "echo 'git push' | ssh host",
                "echo 'git push' | ssh jump ssh host sudo bash",
            ),
        )
        self.check_push(
            False,
            (
                "ssh host",
                "ssh git push",
                "ssh -p git host push",
                "ssh host 'echo git push'",
                "ssh host 'cat > f' <<'E'\ngit push\nE",
                "echo 'git push' | ssh host cat",
            ),
        )
        self.assertTrue(only("ssh host git push").guessed)

    def test_other_users(self):
        self.check_push(
            True,
            (
                "su -c 'git push' me",
                "su - me -c 'git push'",
                "sudo su - me --command='git push'",
                "su me <<'E'\ngit push\nE",
                "echo 'git push' | su me",
                "runuser -u me -- git push",
                "runuser -l me -c 'git push'",
            ),
        )
        self.check_push(False, ("su git push", "su -c 'echo git push' me", "runuser -u git push", "su - me"))
        self.assertEqual([only(f"su {login}me -c a").guessed for login in ("", "- ", "-l ")], [False, True, True])

    def test_commands_that_take_a_command(self):
        self.check_push(
            True,
            (
                "git submodule foreach git push",
                "git -C sub submodule --quiet foreach --recursive 'git push || :'",
                "git rebase --exec 'git push' main",
                "git rebase -i --exec='git push' main",
                "git rebase -x 'make test' -x 'git push' main",
                "git bisect run git push",
                "find . -name .git -exec git push \\;",
                "find . -type d -execdir git push ';' -print",
                "find . -exec ls {} + -exec sh -c 'git push' _ {} +",
                "watch -n 2 git push",
                "watch 'git push'",
                "direnv exec . git push",
                "git --namespace x submodule foreach git push",
                "trap 'git push' EXIT",
                "trap -- 'git push' EXIT INT",
            ),
        )
        self.check_push(
            False,
            (
                "git submodule foreach git status",
                "git submodule add git push",
                "git rebase --onto git push",
                "git commit -m \"git rebase --exec 'git push'\"",
                "find . -name '*.log' -exec grep -l 'git push' {} +",
                "find git push",
                "watch -n 2 echo git push",
                "trap - EXIT",
                "trap 'git push'",
                "bash -n -c 'git push'",
                "sh -en <<< 'git push'",
            ),
        )

    def test_where_they_run(self):
        self.check(
            {
                "bash -c 'cd /b'; a": [("/s", ["bash", "-c", "cd /b"]), ("/s", ["cd", "/b"]), ("/s", ["a"])],
                "eval 'cd /b'; a": [("/s", ["eval", "cd /b"]), ("/s", ["cd", "/b"]), ("/b", ["a"])],
            },
            lambda text: [(words.directory, list(words)) for words in shell.walk(text, "/s")],
        )
        self.assertFalse(only("find . -exec a ';'").guessed)
        self.assertTrue(only("find . -execdir a ';'").guessed)
        self.assertTrue(only("git submodule foreach a").guessed)

    def test_the_words_of_a_nested_command(self):
        self.check(
            {
                "find . -exec a {} \\; -name b": ["a", "{}"],
                "find . -exec a 'b c' \"it's\" $D {} +": ["a", "b c", "it's", "$D", "{}"],
                "git submodule foreach a 'b c'": ["a", "b c"],
                "ssh host a 'b c'": ["a", "b", "c"],  # the other shell reads the words again
                "D=/x; eval 'a $D'": ["a", "/x"],
                "D=/x; ssh host 'a $D'": ["a", "$D"],
                "D=/x; eval 'a $D'; D=/y": ["a", "/x"],
                "D=/x; trap 'a $D' EXIT; D=/y": ["a", "/y"],
                "bash -c 'a $1 \"$@\"' _ b c": ["a", "b", "b", "c"],
                "bash -c 'a $1'": ["a", "$1"],
                "find . -exec sh -c 'a \"$1\"' _ {} \\;": ["a", "{}"],
                "echo b c | xargs -n 1 a": ["a", "b", "c"],
                "echo b | xargs -I{} a {}/c": ["a", "b/c"],
                "printf 'b\\nc\\n' | xargs -I {} a {}": ["a", "{}"],
                "b | xargs -I% a c/%": ["a", "c/{}"],
                "xargs -I % a % < b": ["a", "{}"],
                "b | xargs a": ["a"],
            },
            lambda text: list(only(text)),
        )

    def test_a_caller_that_takes_the_words_apart(self):
        found = []
        for words in shell.walk("bash -c 'cd /b; git push' && cd /c && a", "/s"):
            found.append((words.directory, list(words)))
            words.clear()
        self.assertEqual(found[2:], [("/b", PUSH), ("/s", ["cd", "/c"]), ("/c", ["a"])])

    def test_depth(self):
        text = "git push"
        for _ in range(4):
            text = f"eval {shell.quote([text])}"
        self.check_push(True, [text])
        with self.assertRaises(shell.CannotParse):
            read(f"eval {shell.quote([text])}")
        with self.assertRaises(shell.CannotParse):
            read("eval a", depth=0)

    def test_whose_output_runs_as_code(self):
        self.check(
            {
                "curl x | sh": [["curl", "x"]],
                "curl x | sudo -E bash -s -- y": [["curl", "x"]],
                "curl x | tee f | bash": [["curl", "x"], ["tee", "f"]],
                "curl x | ssh host bash": [["curl", "x"]],
                "bash <(curl x)": [["curl", "x"]],
                "source <(curl x)": [["curl", "x"]],
                "sh -c \"$(curl x)\"": [["curl", "x"]],
                "sh -c \"cd /y; $(curl x)\"": [["curl", "x"]],
                "eval \"$(curl x)\"": [["curl", "x"]],
                "sh < <(curl x)": [["curl", "x"]],
                "sh <<< \"$(curl x)\"": [["curl", "x"]],
                "(curl x) 2>/dev/null | sh": [["curl", "x"], [":"]],
                "{ curl x; } | sh": [["curl", "x"], ["}"]],
                "S=$(curl x); sh -c \"$S\"": [["curl", "x"]],
                "S=$(curl x); eval \"$S\"": [["curl", "x"]],
                "read -r S < <(curl x); eval \"$S\"": [["curl", "x"]],
                "S=$(curl x); echo \"$S\" | sh": [["echo", "$S"], ["curl", "x"]],
                "echo \"$(curl x)\" | sh": [["echo", "$()"], ["curl", "x"]],
                "sh -c \"echo $(curl x)\"": [],
                "ssh host \"a $(curl x) b\"": [],
                "S=$(curl x); sh -c \"echo $S\"": [],
                "echo \"b $(curl x)\" | sh": [["echo", "b $()"]],
                "curl x | sh -n": [],
                "curl x | sh <<< 'a'": [],
                "curl x | sh < f": [],
                "curl x > f; sh": [],
                "curl x | sh f": [],
                "curl x | sh -c 'cat'": [],
                "sh f \"$(curl x)\"": [],
                "sh -c 'a \"$1\"' _ \"$(curl x)\"": [],
                "curl x | grep y": [],
                "a \"$(curl x)\"": [],
            },
            lambda text: next(filter(None, map(shell.executed, shell.walk(text, "/s"))), []),
        )


class PrefixTest(ShellCase):
    def test_what_is_dropped(self):
        self.check_push(
            True,
            (
                "A=1 B='2 3' git push",
                "/usr/bin/env git push",
                "env -u A -C /x B=1 git push",
                "env -iu A git push",
                "env --unset A git push",
                "env -S 'git push'",
                "env --split-string='-i A=1 git push'",
                "sudo -iu root git push",
                "sudo -nEu root git push",
                "sudo --user root -- git push",
                "sudo /usr/bin/env git push",
                "doas -nu root git push",
                "xargs -0 -n 1 git push",
                "echo a | xargs -I{} git push {}",
                "xargs -I {} git push {}",
                "timeout --kill-after 5 -s KILL 60 git push",
                "timeout -vk 5 60 git push",
                "nice -n 5 nohup git push",
                "nice --adjustment 5 git push",
                "exec -a name git push",
                "stdbuf -oL git push",
                "time -p git push",
                "! git push",
                "gtimeout 60 git push",
                "arch -arm64 git push",
                "arch -arch arm64 git push",
                "cross-env A=1 B=2 git push",
                "aws-vault exec prod -- git push",
                "aws-vault exec --duration 1h prod -- git push",
                "aws-vault exec prod git push",
                "chamber exec prod -- git push",
                "doppler run -c prd -- git push",
                "doppler run --command 'git push'",
                "doppler run --command='git push'",
                "doppler run -p shop -c prd --command 'git push'",
                "doppler run -p shop -c prd git push",
                "infisical run --env dev --command='git push'",
                "mise x node@20 -c 'git push'",
                "mise exec node@20 --command 'git push'",
                "env-cmd -f .env.test git push",
                "gosu me git push",
                "su-exec me git push",
                "flock /tmp/lock bash -c 'git push'",
                "op run --env-file=.env -- git push",
                "infisical run --env=dev -- git push",
                "mise exec node@20 -- git push",
                "mise x -c 'git push'",
                "asdf exec git push",
                "dotenv -e .env.test -- git push",
                "dotenv -e .env.test git push",
                "dotenv -f .env run -- git push",
                "envchain aws git push",
                "flock -n /tmp/lock git push",
                "flock /tmp/lock -c 'git push'",
            ),
        )
        self.check_push(
            False,
            (
                "sudo -u git push",
                "env git=push",
                "timeout git push",
                "xargs -I git push",
                "/x/if git push",
                "env -S 'echo git push'",
                "sudo echo git push",
                "op item get -- git push",
                "aws-vault list",
                "flock git push",
                "gosu git push",
                "doppler run -- echo --command 'git push'",
                "dotenv -e .env echo --command 'git push'",
                "tool run -- git push",  # it may be the argument of any program
            ),
        )
        self.assertEqual(list(only("aws-vault exec prod")), ["aws-vault", "exec", "prod"])

    def test_it_can_be_called_on_a_list(self):
        words = ["sudo", "-u", "me", "git", "push"]
        self.assertEqual(shell.strip_prefix(words), PUSH)
        self.assertEqual(len(words), 5)
        self.assertEqual(shell.strip_prefix(["sudo"]), [])


class OptionsTest(unittest.TestCase):
    def test_options(self):
        options = shell.Options(
            ["-am", "one", "--mess", "two", "--message=three", "x", "-S1m", "--no-edit", "--", "-y"],
            names=("no-edit",), values=("m", "message"), attached=("S",),
        )
        self.assertEqual((options.args, options.paths), (["x"], ["-y"]))
        self.assertEqual(options.every("m", "message"), ["one", "two", "three"])
        self.assertEqual(options.value("m", "message"), "three")
        self.assertEqual((options.value("F"), options.every("F")), (None, []))
        self.assertTrue(options.has("a") and options.has("S") and options.has("no-edit"))
        self.assertFalse(options.has("1", "y"))

    def test_git(self):
        text = "GIT_DIR=/a git -C b --work-tree /c -c d.e=f --config-env g.h=I --namespace x --attr-source y push -f z"
        git = shell.Git(only(text))
        self.assertEqual((git.name, git.args), ("push", ["-f", "z"]))
        self.assertEqual((git.folders, git.settings), (["b"], ["d.e=f"]))
        self.assertEqual(git.places, {"--git-dir": "/a", "--work-tree": "/c"})
        git = shell.Git(only("git --no-pager -P --git-dir=/a"))
        self.assertEqual((git.name, git.args, git.places), ("", [], {"--git-dir": "/a"}))

    def test_refspec(self):
        for text, expected in {
            "a": ("a", "", ""),
            "+a:refs/heads/b": ("a", ":", "refs/heads/b"),
            ":b": ("", ":", "b"),
            ":": ("", ":", ""),
            "${A:-b}": ("${A:-b}", "", ""),
            "${A:-b}:${C:?}": ("${A:-b}", ":", "${C:?}"),
            "$A:x${B:-${C:-d}}": ("$A", ":", "x${B:-${C:-d}}"),
            "${A:b": ("${A", ":", "b"),
        }.items():
            with self.subTest(text=text):
                self.assertEqual(shell.refspec(text), expected)


class DirectoryTest(ShellCase):
    def where(self, text):
        """The directory of the last command, with a ? if it is guessed."""
        words = list(shell.walk(text, "/s"))[-1]
        return words.directory + "?" * words.guessed

    def test_cd(self):
        self.check(
            {
                "a": "/s",
                "cd b && a": "/s/b",
                "cd b/../c; cd ./d; a": "/s/c/d",
                "cd -- /b; a": "/b",
                "cd -P /b; a": "/b",
                "cd; a": os.path.expanduser("~"),
                "cd ~/b; a": os.path.expanduser("~/b"),
                'cd "$HOME/b"; a': os.path.expanduser("~/b"),
                'cd "$PWD/b"; cd $(pwd)/c; a': "/s/b/c",
                "D=/b; cd $D/c; a": "/b/c",
                "cd /b; cd /c; cd -; a": "/b",
                "(cd /b; a); a": "/s",
                "(cd /b; a)": "/b",
                "cd /b; (cd /c); a": "/b",
                "a $(cd /b)": "/s",
                "pushd /b; pushd /c; popd; a": "/b",
                "pushd /b; popd; a": "/s",
                "pushd /b; (popd); popd; a": "/s",
                "builtin cd /b; a": "/b",
                "/usr/bin/cd /b; a": "/s",
                "echo cd /b; a": "/s",
                # what the text does not say
                'cd "$B"; a': "/s?",
                "cd b c; a": "/s?",
                "cd -; a": "/s?",
                "popd; a": "/s?",
                "cd /b; cd $(c); a": "/s?",
                'cd "$B"; cd c; a': "/s?",
                'cd "$B"; cd /c; a': "/c",
                '(cd "$B"); a': "/s",
                "cd /b; cd $(c); cd -; a": "/b",
            },
            self.where,
        )

    def test_the_root_of_the_repository(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "b/c").mkdir(parents=True)
            text = 'cd "$(git rev-parse --show-toplevel)/d" && a'
            inside = os.path.join(folder, "b/c")
            self.assertTrue(list(shell.walk(text, inside))[-1].guessed)
            self.assertIsNone(shell.resolve("$(root)/d", inside))
            Path(folder, ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")  # as in a worktree
            self.assertEqual(shell.top(inside), folder)
            self.assertEqual(list(shell.walk(text, inside))[-1].directory, os.path.join(folder, "d"))

    def test_resolve(self):
        known = {"b": "/s/b", "../b": "/b", "/b/": "/b", ".": "/s", "$TMPDIR/b": "/t/b", "${PWD}": "/s"}
        unknown = dict.fromkeys(("$B", "/b/$C", "$()", "${B:-c}", "$1"))
        with mock.patch.dict(os.environ, TMPDIR="/t/"):
            self.check({**known, **unknown}, lambda word: shell.resolve(word, "/s"))
        with mock.patch.dict(os.environ):
            os.environ.pop("TMPDIR", None)
            self.assertIsNone(shell.resolve("$TMPDIR/b", "/s"))


class ScriptTest(unittest.TestCase):
    def test_python_3_9_can_read_the_script(self):
        ast.parse((SCRIPTS / "shell.py").read_text(encoding="utf-8"), feature_version=(3, 9))


if __name__ == "__main__":
    unittest.main()
