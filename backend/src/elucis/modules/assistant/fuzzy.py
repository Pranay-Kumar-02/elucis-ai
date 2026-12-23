"""Typos and loose wording in a question (IMP-81): close matches to the workspace's names.

A person types "chekout frezes" or "biometrc login". The model often copes, but two things
need the right words: the planner's choice of a theme or request group, and the search gate,
which compares the question's embedding with the workspace's records (IMP-68). A misspelt
subject can fall below the gate and turn an answerable question into "not enough evidence".

This module finds the question's words that are not in any name of this workspace (themes,
request groups, PRDs, metric areas) but are close to a word that is (``difflib``, ratio 0.8
or more, words of 4+ letters, same first letter). It returns:

* ``matched``: the named items those words point to, shown to the planner as "may refer
  to", never as a fact;
* ``corrected``: the question with those words replaced, used only as a second try at the
  search gate. The original question is what is stored, shown, checked for relevance and
  answered.

A wrong correction can therefore only let a search past the gate; the relevance check, which
reads the original question, and the citation and number checks still decide what is said.
Nothing here calls a model, so it adds no time to an answer.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

WORD = re.compile(r"[A-Za-z][A-Za-z'-]*")
MIN_LETTERS = 4
CUTOFF = 0.8
# Common words of questions, never corrected towards a name.
_COMMON_WORDS = """
about after again also among angry another anything asked asking because been before
being best between bigger both cannot compare could customers does doing done each else
even every feedback first from have having here into issue issues just know largest least
less like many more most much need needs only other over people problem problems ranked
rank record records request requests same says should show since some still such than
that their them then there these they thing things this those through very want wants
were what when where which while with without would your theme themes users user complain
complaints share percent whats thats dont cant wont isnt hows wheres lots
"""
COMMON = frozenset(_COMMON_WORDS.split())


@dataclass(frozen=True, slots=True)
class Fuzzy:
    corrected: str  # the question with close words replaced ("" when nothing changed)
    changes: list[tuple[str, str]]  # (typed, read as), for "How this answer was built"
    matched: list[int]  # positions in ``names`` of the names a corrected word points to


def _words(text: str) -> list[str]:
    return [w.lower().strip("'-") for w in WORD.findall(text)]


def match(question: str, names: list[str]) -> Fuzzy:
    """The question's close misspellings of words in ``names`` (theme, request group, PRD and
    metric area names of this workspace)."""
    vocabulary = {w for name in names for w in _words(name) if len(w) >= MIN_LETTERS}
    changes: dict[str, str] = {}
    for word in _words(question):
        if len(word) < MIN_LETTERS or word in vocabulary or word in COMMON or word in changes:
            continue
        close = difflib.get_close_matches(word, vocabulary, n=1, cutoff=CUTOFF)
        # A typo rarely changes the first letter; "whats" is not "chats".
        if close and close[0][0] == word[0]:
            changes[word] = close[0]
    if not changes:
        return Fuzzy("", [], [])
    targets = set(changes.values())
    matched = [i for i, name in enumerate(names) if targets & set(_words(name))]
    return Fuzzy(apply(question, list(changes.items())), list(changes.items()), matched)


def apply(text: str, changes: list[tuple[str, str]]) -> str:
    """``text`` with each typed word replaced by the name word it was read as."""
    read = dict(changes)

    def replace(m: re.Match[str]) -> str:
        word = m.group(0)
        return read.get(word.lower().strip("'-"), word)

    return WORD.sub(replace, text) if read else text


def shared(text: str, name: str) -> int:
    """Content words (4+ letters, not common) that ``text`` and ``name`` share."""
    words = {w for w in _words(text) if len(w) >= MIN_LETTERS and w not in COMMON}
    return len(words & set(_words(name)))
