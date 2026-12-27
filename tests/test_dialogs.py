"""Tests of dialogs.py: the hooks know what a dialog is about in every language."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "plugins/toolkit/scripts"))
import dialogs  # noqa: E402


def call(*headers, source=None):
    found = {"questions": [{"header": header, "question": "x"} for header in headers]}
    return {**found, "metadata": {"source": source}} if source is not None else found


class DialogsTest(unittest.TestCase):
    def test_the_kind_that_the_call_names(self):
        for headers, source, expected in (
            (["いつ?", "モード"], "toolkit: start, mode", ["start", "mode"]),
            (["Zapisać?"], "Toolkit:commit approved", ["commit approved"]),
            (["開始?"], "toolkit:  plan   open ", ["plan open"]),
            (["Zaczynamy?", "Tryb", "Gałąź"], "toolkit: start, mode, branch", ["start", "mode", "Gałąź"]),
            (["Commit"], "remember", ["Commit"]),
            (["Commit"], "", ["Commit"]),
            (["Start?", "Mode"], "toolkit: start", ["Start?", "Mode"]),
            (["Start?", "Mode"], "toolkit: start,", ["start", "Mode"]),
        ):
            with self.subTest(source, headers=headers):
                self.assertEqual(dialogs.headers(call(*headers, source=source)), expected)

    def test_what_the_user_sees_wins(self):
        for header, source, expected in (
            ("Commit", "toolkit: push", "Commit"), ("Commit", "toolkit: submit", "Commit"),
            ("Zrobić commit?", "toolkit: push", "Zrobić commit?"), ("Git push", "toolkit: commit none", "Git push"),
            ("Merge?", "toolkit: push", "Merge?"), ("PR", "toolkit: pull request", "pull request"),
            ("Komentarz", "toolkit: commit none", "comment"), ("Commit", "toolkit: commit none", "commit none"),
        ):
            with self.subTest(header, source=source):
                self.assertEqual(dialogs.headers(call(header, source=source)), [expected])

    def test_a_translated_header(self):
        for kind, headers in {
            "mode": ("Tryb", "Tryb pracy", "Modus", "Modalità", "Режим"),
            "start": ("Zaczynamy?", "Zacząć?", "Beginnen?", "Démarrer ?", "¿Empezar?", "Iniziare?", "Почати?"),
            "next": ("Dalej?", "Co dalej?", "Wie weiter?", "La suite ?", "¿Siguiente?", "Další?"),
            "step": ("Krok 4", "Schritt 4", "Étape 4", "Paso 4", "Krok nieudany"),
            "check": ("Czerwony test", "Prüfung rot"),
            "blockers": ("Blokady", "2. Blokery", "Blockaden", "Bloqueos", "Blocages"),
            "comment": ("Komentarz", "Kommentar", "Comentario"),
        }.items():
            for header in headers:
                with self.subTest(header):
                    self.assertEqual(dialogs.headers(call(header)), [kind])

    def test_every_other_header_stays_as_it_is(self):
        for header in (
            "Commit", "Push", "Pull request", "MR", "Start?", "Mode", "Plan open", "Blockers", "Zakres", "Model", "Modul",
            "Startseite", "Kontrolle", "Kontrola", "Blockchain", "Blok kodu", "Blokada konta", "Krok po kroku",
            "Schrittweise", "Komentarze", "Początek dnia", "Weiterleitung", "Nächster Release",
        ):
            with self.subTest(header):
                self.assertEqual(dialogs.headers(call(header)), [header])

    def test_odd_calls(self):
        for odd in (None, [], {}, {"questions": "x"}, {"questions": None, "metadata": {"source": "toolkit: a"}}):
            with self.subTest(odd):
                self.assertEqual(dialogs.headers(odd), [])
        self.assertEqual(dialogs.headers({"questions": [1, {"header": 2}], "metadata": "x"}), ["", ""])


if __name__ == "__main__":
    unittest.main()
