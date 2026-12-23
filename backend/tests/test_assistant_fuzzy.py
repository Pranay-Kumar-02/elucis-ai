"""Close misspellings of workspace names in a question (IMP-81); no model, no database."""

from __future__ import annotations

from elucis.modules.assistant.fuzzy import apply, match, shared

NAMES = [
    "Login issues after update",
    "Account hacked and cannot recover",
    "Add biometric login",
    "Screenshot notifications for private chats",
    "Checkout",  # a metric area
]


def test_misspelt_words_are_read_as_the_names_they_are_close_to() -> None:
    found = match("hacked acount cant recovr?", NAMES)
    assert found.changes == [("acount", "account"), ("recovr", "recover")]
    assert found.corrected == "hacked account cant recover?"
    assert [NAMES[i] for i in found.matched] == ["Account hacked and cannot recover"]


def test_every_item_a_corrected_word_names_is_offered() -> None:
    found = match("biometrc loggin please", NAMES)
    assert dict(found.changes) == {"biometrc": "biometric", "loggin": "login"}
    assert set(found.matched) == {0, 2}


def test_correct_words_common_words_and_short_words_stay_as_typed() -> None:
    for question in (
        "What do customers say about login?",
        "whats up with chats",  # "whats" is not "chats": a typo keeps its first letter
        "Is the app ok",  # words under 4 letters are too short to guess
        "What do experts say about encryption?",  # nothing close enough
    ):
        assert match(question, NAMES).changes == [], question


def test_case_and_punctuation_are_kept_around_a_correction() -> None:
    found = match("Screenshot Notifcations, again!", NAMES)
    assert found.corrected == "Screenshot notifications, again!"


def test_no_names_means_nothing_to_match() -> None:
    assert match("chekout", []).changes == []


def test_apply_reads_typed_words_as_their_names_and_leaves_the_rest() -> None:
    changes = [("exprot", "export")]
    assert apply("Exprot to PDF, exprot!", changes) == "export to PDF, export!"
    assert apply("export to PDF", []) == "export to PDF"


def test_shared_counts_content_words_only() -> None:
    name = "Account suspension without clear reason"
    assert shared("account suspended no reason", name) == 2
    assert shared("what is the reason", name) == 1  # "what" is common, "the" is short
