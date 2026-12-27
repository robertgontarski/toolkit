"""Tells what a dialog is about, in whatever language Claude asks.

The hooks have to know which dialog starts a loop, approves a commit or accepts blockers, and the user has to read it in
the language of the conversation. So a skill names the kind of each question in `metadata.source` of the call, which
Claude Code does not show: `toolkit: start, mode` for two questions, in their order. Without that the header tells, in
English or as one of the translations below. What the user can see wins: a header that names one kind is never taken for
another. A dialog that neither tells is nothing to the hooks: then they ask themselves, or remind once more, and nothing
goes through.

Needs Python 3.9 and only the standard library.
"""

import re

SOURCE = re.compile(r"\s*toolkit\s*:\s*(.+)", re.IGNORECASE | re.DOTALL)
# The kinds that a hook asks about, by their first word. Any other name says nothing, and the header stays.
KINDS = re.compile(
    r"[\W\d]*(start|mode|next|plan|step|check|blocker|commit|push|pull request|merge request|pr|mr|comment|issue"
    r"|release|tag|run|rerun|workflow|pipeline)s?\b",
    re.IGNORECASE,
)

# What a header can say anywhere about the kind, such as "Zrobić commit?", also with the other words of approvals.py
VISIBLE = re.compile(
    r"\b(start|mode|next|plan|step|check|blocker|commit|push|pull request|merge request|pr|mr|comment|issue|release|tag|run"
    r"|rerun|workflow|pipeline|approve|close|reopen|create|update|merge|review|reply|post|publish|delete)s?\b",
    re.IGNORECASE,
)
REQUEST = dict.fromkeys(("pull request", "merge request", "pr", "mr"), "pull request")

# Whole headers and no beginnings: "Startseite", "Kontrolle" and "Krok po kroku" are about something else. Commit, push
# and pull request are called so everywhere.
TRANSLATED = {
    "mode": "tryb, tryb pracy, modus, arbeitsmodus, mode de travail, modo, modo de trabajo, modalità, modo de trabalho,"
    " werkwijze, režim, режим",
    "start": "zaczynamy, zaczynać, zacząć, rozpocząć, beginnen, anfangen, starten, commencer, démarrer, empezar, comenzar,"
    " iniziare, iniziamo, começar, začít, začneme, почати, починаємо",
    "next": "dalej, co dalej, weiter, wie weiter, suite, la suite, ensuite, siguiente, avanti, e ora, próximo, e agora,"
    " verder, hoe verder, další, co dál, далі, що далі",
    "step": "krok nieudany, schritt fehlgeschlagen, étape échouée, paso fallido, passo fallito, stap mislukt",
    "check": "czerwony test, czerwone testy, prüfung rot, test rouge, prueba roja, test rosso",
    "blockers": "blokady, blokery, blockaden, bloquants, blocages, bloqueos, blocchi, bloqueios, blokkades, blokátory,"
    " блокери",
    "comment": "komentarz, kommentar, commentaire, comentario, commento, comentário, opmerking, komentář, коментар",
}
TRANSLATED = {word.strip(): kind for kind, words in TRANSLATED.items() for word in words.split(",")}
NUMBERED = re.compile(r"(?:krok|schritt|étape|paso|passo|stap|крок) \d+")


def headers(call):
    """Return for every question of the call its header as the hooks read it: the kind, or what the user sees."""
    questions = call.get("questions") if isinstance(call, dict) else None
    questions = questions if isinstance(questions, list) else []
    metadata = call.get("metadata") if questions else None
    found = SOURCE.fullmatch(str(metadata.get("source") or "")) if isinstance(metadata, dict) else None
    named = [" ".join(kind.split()) for kind in found[1].split(",")] if found else []
    if len(named) != len(questions):
        named = [""] * len(questions)  # nobody can tell which kind belongs to which question
    return [kind_of(seen(question), name) for question, name in zip(questions, named)]


def seen(question):
    header = question.get("header") if isinstance(question, dict) else None
    header = header if isinstance(header, str) else ""
    words = re.sub(r"^[\W\d_]+|[^\w]+$", "", " ".join(header.lower().split()))
    return "step" if NUMBERED.fullmatch(words) else TRANSLATED.get(words, header)


def kind_of(header, name):
    given = KINDS.match(name)
    visible = {REQUEST.get(word.lower(), word.lower()) for word in VISIBLE.findall(header)}
    if not given or visible and REQUEST.get(given[1].lower(), given[1].lower()) not in visible:
        return header
    return name
