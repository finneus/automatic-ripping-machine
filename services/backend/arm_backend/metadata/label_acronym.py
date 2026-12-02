"""Read a disc label that shortens the film's subtitle to its initials.

Studios shorten long titles on the volume label: `THE_HOBBIT_DOS_EXT` is "The Hobbit: The Desolation of Smaug
(Extended)". A movie search for "the hobbit dos ext" finds another film of the series, because no title holds "dos".
The words before the initials ("the hobbit") do find the whole series, and the initials then pick the one film whose
remaining title words start with those letters.
"""

import re

# Edition words a label carries after the title. They name a cut, not a film, so they are skipped to reach the
# initials before them.
EDITION_WORDS = frozenset({"ext", "extended", "ee", "se", "dc", "uncut", "unrated", "theatrical", "imax", "remastered"})
# Initials are two to five letters; a single letter is too weak to pick a film.
MIN_INITIALS = 2
MAX_INITIALS = 5
# A leading article of the subtitle can be left out of the initials ("The Desolation of Smaug" is "DOS").
_ARTICLES = frozenset({"the", "a", "an"})
# How many films the words before the initials may list; the series a label shortens sits at the top (each
# candidate costs the provider a detail call).
INITIALS_CANDIDATES = 5
_WORD = re.compile(r"[0-9a-z]+")


def _words(text: str) -> list[str]:
    """The lowercase letter-and-digit words of `text`; punctuation separates words."""
    return _WORD.findall(text.casefold())


def split_initials(title: str) -> tuple[str, str] | None:
    """Split a search title into the words before its initials and the initials ("the hobbit", "dos"), skipping
    trailing edition words; None when the last word is not two to five letters or nothing comes before it."""
    words = _words(title)
    while words and words[-1] in EDITION_WORDS:
        words.pop()
    if len(words) < 2:
        return None
    initials = words[-1]
    if not (initials.isalpha() and MIN_INITIALS <= len(initials) <= MAX_INITIALS):
        return None
    return " ".join(words[:-1]), initials


def unexplained_initials(title: str, hit_title: str | None) -> tuple[str, str] | None:
    """`split_initials(title)` when the title search found another film of the same series: the hit starts with
    the words before the initials but does not carry the initials as a word ("the hobbit dos" found "The Hobbit:
    The Battle of the Five Armies"). None when there are no initials, no hit, or the hit explains them ("kill bill"
    found "Kill Bill: Vol. 1"), so an ordinary title costs no second search."""
    split = split_initials(title)
    if split is None or hit_title is None:
        return None
    base, initials = split
    words = _words(hit_title)
    if not _starts_with(words, base) or initials in words:
        return None
    return split


def _starts_with(words: list[str], base: str) -> bool:
    """Whether `words` begin with the words of `base`."""
    base_words = base.split()
    return words[: len(base_words)] == base_words


def spells_initials(candidate_title: str, base: str, initials: str) -> bool:
    """Whether `candidate_title` starts with the words of `base` and the rest of its words start with `initials`,
    with or without a leading article ("The Hobbit: The Desolation of Smaug" spells "dos" after "the hobbit")."""
    words = _words(candidate_title)
    if not _starts_with(words, base):
        return False
    rest = words[len(base.split()) :]
    if rest and rest[0] in _ARTICLES and "".join(w[0] for w in rest[1:]) == initials:
        return True
    return "".join(w[0] for w in rest) == initials
