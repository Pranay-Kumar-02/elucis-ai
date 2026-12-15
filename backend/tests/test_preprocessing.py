"""Preprocessing stages (SVC-05 to SVC-07): cleaning, noise, standardisation, PII masking
and exact-duplicate keys. Unit tests; the PII tests load the real Presidio + spaCy engine.

The sentences below are test inputs written for these checks (TST-14 seeded PII set), not
customer data. The card numbers are standard test numbers; the Aadhaar number is a
published checksum-valid sample.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from elucis.modules.preprocessing import duplicates
from elucis.modules.preprocessing.clean import clean_text
from elucis.modules.preprocessing.noise import is_noise
from elucis.modules.preprocessing.pii import PiiMasker, allow_set
from elucis.modules.preprocessing.standardise import (
    customer_key,
    detect_scale,
    product_version,
    rating_1_to_5,
)


# ---------------------------------------------------------------- cleaning: DR-11, DR-19
def test_cleaning_removes_markup_replies_signatures_and_control_characters() -> None:
    raw = (
        "<p>Checkout&nbsp;spins   forever</p><br>after I tap <b>Pay</b>\u200b\n"
        "> previous message quoted\n"
        "Thanks\n"
        "-- \n"
        "Riya, Head of Ops\n"
    )
    assert clean_text(raw) == "Checkout spins forever\n\nafter I tap Pay\nThanks"


def test_cleaning_cuts_the_quoted_reply_chain_and_normalises_unicode() -> None:
    raw = "Cafe\u0301 menu is slow\n\nOn Mon, 3 Oct 2026, Support <help@x.com> wrote:\nHello"
    assert clean_text(raw) == "Caf\u00e9 menu is slow"
    assert clean_text("Sent from my iPhone") == ""


@pytest.mark.parametrize(
    "title", ["Five Stars", "one star", "THREE STARS.", "Two Stars!!", "four stars "]
)
def test_cleaning_drops_auto_generated_rating_titles(title: str) -> None:
    # Amazon fills an empty review title with the rating; it is not customer feedback.
    assert clean_text(title) == ""
    assert clean_text(f"{title}\n\nLevels are too hard to beat") == "Levels are too hard to beat"
    # A sentence that merely starts with the words is real text and stays.
    assert (
        clean_text("Five stars because it never crashes") == "Five stars because it never crashes"
    )


# ---------------------------------------------------------------- noise (CR-02)
@pytest.mark.parametrize(
    ("text", "noise"),
    [
        ("app crashes", False),  # signal term kept (CR-02 example)
        ("login broken", False),
        ("nice", False),  # praise, low weight but kept
        ("ok", True),
        ("👍", True),
        ("N/A", True),
        ("12345", True),
        ("blue sky", True),  # two words, no signal term
        ("the colour scheme feels dated", False),  # three or more words
    ],
)
def test_noise_rule(text: str, noise: bool) -> None:
    assert is_noise(text) is noise


# ---------------------------------------------------------------- standardisation
def test_rating_scale_detection_and_mapping_to_five() -> None:
    assert detect_scale([1, 4, 5]) == 5
    assert detect_scale([2, 9]) == 10
    assert detect_scale([40, 80]) == 100
    assert detect_scale([]) is None
    assert rating_1_to_5(4, None, 5) == 4
    assert rating_1_to_5(8, None, 10) == 4
    assert rating_1_to_5(80, 100, None) == 4  # "80%"
    assert rating_1_to_5(3, 5, 100) == 3  # an explicit scale wins
    assert rating_1_to_5(0, None, 10) == 1  # clamped to the 1-5 range
    assert rating_1_to_5(7, None, 5) is None  # outside the scale: flagged, never guessed
    assert rating_1_to_5(None, None, 5) is None


def test_version_extraction() -> None:
    assert product_version("v3.2.1 (build 77)") == "3.2.1"
    assert product_version("Android 14") == "14"
    assert product_version("beta") is None


def test_customer_key_is_a_keyed_hash_of_the_normalised_identifier() -> None:
    secret = b"k" * 32
    key = customer_key(secret, "  Riya@Example.com ")
    assert key == customer_key(secret, "riya@example.com")
    assert key != customer_key(b"o" * 32, "riya@example.com")  # per-workspace secret
    assert key is not None and b"riya" not in key
    assert customer_key(secret, None) is None
    assert customer_key(secret, "   ") is None


# ---------------------------------------------------------------- exact duplicates (CR-16)
def _cand(
    text: str, customer: uuid.UUID | None, when: datetime | None, imp: uuid.UUID
) -> duplicates.Candidate:
    return duplicates.Candidate(
        uuid.uuid4(), duplicates.content_hash(text), customer, "review", when, imp
    )


def test_duplicate_key_ignores_case_punctuation_and_spacing() -> None:
    assert duplicates.content_hash("App CRASHES on login!!") == duplicates.content_hash(
        "app crashes   on login"
    )
    assert duplicates.content_hash("app crashes") != duplicates.content_hash("app crashed")


def test_duplicates_are_scoped_to_the_same_customer() -> None:
    imp = uuid.uuid4()
    a, b = uuid.uuid4(), uuid.uuid4()
    day = datetime(2026, 10, 2, tzinfo=UTC)
    first = _cand("Checkout fails", a, day, imp)
    assert duplicates.is_duplicate_of(_cand("checkout fails!", a, day, imp), first)
    # Different customers saying the same thing is corroboration, not duplication.
    assert not duplicates.is_duplicate_of(_cand("Checkout fails", b, day, imp), first)
    # Unknown identity: same source within 24 hours only.
    unknown = _cand("Checkout fails", None, day, imp)
    assert duplicates.is_duplicate_of(
        _cand("Checkout fails", None, day + timedelta(hours=23), uuid.uuid4()), unknown
    )
    assert not duplicates.is_duplicate_of(
        _cand("Checkout fails", None, day + timedelta(hours=25), imp), unknown
    )
    assert not duplicates.is_duplicate_of(_cand("Checkout fails", a, day, imp), unknown)


# ---------------------------------------------------------------- PII: DR-28, DR-29, TST-14
SEEDED_PII = [
    ("My name is Riya Sharma and the app keeps crashing", ["NAME"]),
    ("Email me at riya.sharma@example.com when it is fixed", ["EMAIL"]),
    ("Call me on +91 98765 43210 about the refund", ["PHONE"]),
    ("my number is 9876543210", ["PHONE"]),
    ("US office (415) 555-0132 never answers", ["PHONE"]),
    ("Charged twice on card 4111 1111 1111 1111", ["CARD"]),
    ("PAN ABCPE1234F was rejected at KYC", ["ID"]),
    ("Aadhaar 4991 1866 5246 verification fails", ["ID"]),
    ("Thanks Priya, the export is still slow", ["NAME"]),
    ("John from support was rude to me", ["NAME"]),
    # QA of v0.2.0: written phone formats Presidio scores below the threshold, and a name
    # before "from support" that the small NER model does not tag.
    ("Call me on 415-555-0142 after six", ["PHONE"]),
    ("My cell is 415 555 0142", ["PHONE"]),
    ("Contact me at the office or call 555-0142.", ["PHONE"]),
    ("UK office 020 7946 0958 never picks up", ["PHONE"]),
    ("Text me on 07700 900123", ["PHONE"]),
    ("Rahul from support was great", ["NAME"]),
]
CLEAN = [
    "Checkout spins forever after I tap Pay in version 3.2.1",
    "Order 4111 was delayed by 3 days",  # not a card number (fails the Luhn check)
    "Dark mode would be great, thanks team",
    # QA of v0.2.0: product words and emoji the NER model took for names.
    "Dashboard takes forever to load after the update.",
    "Café menu sync is broken again",
    "Dark mode please!!! 🌙🌙",
    # Numbers that are not phones: a date, and a 7-digit build number with no phone cue.
    "Version 2026-12-15 build 123-4567 crashed",
    "Reply from support took a week",
]


@pytest.fixture(scope="module")
def masker() -> PiiMasker:
    return PiiMasker()


def test_seeded_pii_is_masked_with_typed_placeholders(masker: PiiMasker) -> None:
    found = 0
    expected = 0
    misses = []
    for text, labels in SEEDED_PII:
        result = masker.mask(text)
        expected += len(labels)
        hit = sum(1 for label in labels if f"[{label}]" in result.text)
        found += hit
        if hit < len(labels):
            misses.append((text, result.text))
    recall = found / expected
    print(f"PII recall on the seeded set: {found}/{expected} = {recall:.2f}")  # noqa: T201
    assert misses == []
    assert recall == 1.0


def test_masking_leaves_ordinary_feedback_alone(masker: PiiMasker) -> None:
    for text in CLEAN:
        result = masker.mask(text)
        assert result.text == text, result.text
        assert result.counts == {}


def test_masking_counts_each_type(masker: PiiMasker) -> None:
    result = masker.mask("Riya Sharma here, riya@example.com or riya2@example.com")
    assert result.counts["EMAIL"] == 2
    assert "riya@example.com" not in result.text


# F-14: a workspace's never-masked names (its product name), exact and case-insensitive.
ALLOW = allow_set([" brindlewick "])


def test_an_allowed_product_name_is_not_masked_but_a_real_name_still_is(
    masker: PiiMasker,
) -> None:
    text = "I love Brindlewick, but Riya Sharma from support never replied."
    assert masker.mask(text).text == "I love [NAME], but [NAME] from support never replied."
    result = masker.mask(text, ALLOW)
    assert result.text == "I love Brindlewick, but [NAME] from support never replied."
    assert result.counts == {"NAME": 1}
    assert masker.mask("Brindlewick crashes on upload.", ALLOW).text == (
        "Brindlewick crashes on upload."
    )


def test_the_allow_list_matches_whole_names_only_and_never_other_types(
    masker: PiiMasker,
) -> None:
    # A longer name that contains the allowed word is still a name.
    assert masker.mask("Brindlewick Smith asked me to file this.", ALLOW).text == (
        "[NAME] asked me to file this."
    )
    assert masker.mask("My name is Brindlewick Jones.", ALLOW).text == "My name is [NAME]."
    # An e-mail address is masked whatever it contains.
    assert masker.mask(
        "Write to brindlewick@example.com, Brindlewick never answers.", ALLOW
    ).text == ("Write to [EMAIL], Brindlewick never answers.")


def test_allow_set_ignores_blank_entries_and_case() -> None:
    assert allow_set(["Brindlewick", "  ", "BRINDLEWICK", "Acme Cloud "]) == {
        "brindlewick",
        "acme cloud",
    }
