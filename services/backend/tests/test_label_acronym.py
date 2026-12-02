"""A disc label that shortens the film's subtitle to its initials (`THE_HOBBIT_DOS_EXT`)."""

import httpx
import pytest

from arm_backend.metadata.base import LookupError, MetadataResult
from arm_backend.metadata.dispatcher import MetadataDispatcher
from arm_backend.metadata.label_acronym import (
    INITIALS_CANDIDATES,
    spells_initials,
    split_initials,
    unexplained_initials,
)
from arm_common import Config, DiscType
from arm_common.schemas import ScanResult

HOBBITS = [
    "The Hobbit: An Unexpected Journey",
    "The Hobbit: The Battle of the Five Armies",
    "The Hobbit: The Desolation of Smaug",
    "The Hobbit",
]


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("THE HOBBIT DOS EXT", ("the hobbit", "dos")),
        ("the hobbit dos", ("the hobbit", "dos")),
        ("Star Wars ROTJ Extended IMAX", ("star wars", "rotj")),
        ("LOTR TTT EXT", ("lotr", "ttt")),
    ],
)
def test_split_initials_skips_edition_words(title: str, expected: tuple[str, str]) -> None:
    assert split_initials(title) == expected


@pytest.mark.parametrize(
    "title",
    [
        "HEAT",  # one word: nothing before the initials
        "EXT",  # only an edition word
        "",
        "THE MATRIX",  # six letters are a word, not initials
        "ALIEN 3",  # a number is no initials
        "THE HOBBIT D",  # one letter is too weak
        "THE HOBBIT EXT",  # six letters before the edition word are a word
    ],
)
def test_split_initials_finds_none(title: str) -> None:
    assert split_initials(title) is None


def test_unexplained_initials_when_the_hit_is_another_film_of_the_series() -> None:
    assert unexplained_initials("THE HOBBIT DOS EXT", "The Hobbit: The Battle of the Five Armies") == (
        "the hobbit",
        "dos",
    )


@pytest.mark.parametrize(
    ("title", "hit_title"),
    [
        ("KILL BILL", "Kill Bill: Vol. 1"),  # the hit holds "bill" as a word: a title, not initials
        ("THE HOBBIT DOS", None),  # no hit: nothing says the words before the initials name a series
        ("THE WEST WING", "Westworld"),  # the hit does not start with "the west"
        ("HEAT", "Heat"),  # no initials at all
    ],
)
def test_unexplained_initials_none(title: str, hit_title: str | None) -> None:
    assert unexplained_initials(title, hit_title) is None


@pytest.mark.parametrize(
    ("candidate", "spells"),
    [
        ("The Hobbit: The Desolation of Smaug", True),  # leading article left out
        ("The Hobbit: The Battle of the Five Armies", False),
        ("The Hobbit: An Unexpected Journey", False),
        ("The Hobbit", False),  # nothing after the base
        ("The Lord of the Rings: The Return of the King", False),  # another base
    ],
)
def test_spells_initials_after_the_base(candidate: str, spells: bool) -> None:
    assert spells_initials(candidate, "the hobbit", "dos") is spells


def test_spells_initials_with_the_article_counted() -> None:
    assert spells_initials("Star Wars: Return of the Jedi", "star wars", "rotj")
    assert spells_initials("The Hobbit: The Desolation of Smaug", "the hobbit", "tdos")


# --- dispatcher ----------------------------------------------------------------------------------------------------


def _config() -> Config:
    return Config(id=1, movie_sources=["tmdb"], episode_sources=["tmdb"], disc_hint_sources=["label"])


class _Source:
    """A movie source whose title search answers `title_hit` and whose candidate list is `listed`."""

    id = "tmdb"
    media_types = frozenset({"movie", "tv"})
    requires_key = None

    def __init__(self, title_hit: str | None, listed: list[str] | Exception) -> None:
        self.title_hit = title_hit
        self.listed = listed
        self.calls: list[str] = []

    def configured(self, cfg: Config) -> None:
        return None

    async def search_title(self, cfg: Config, kind: str, title: str, year: int | None) -> MetadataResult | None:
        self.calls.append(f"title:{kind}:{title}")
        if kind != "movie" or self.title_hit is None:
            return None
        return MetadataResult(title=self.title_hit, year=None, kind="movie")

    async def search_candidates(self, cfg: Config, kind: str, title: str, limit: int = 10) -> list[MetadataResult]:
        self.calls.append(f"candidates:{kind}:{title}:{limit}")
        if isinstance(self.listed, Exception):
            raise self.listed
        return [MetadataResult(title=t, year=None, kind="movie") for t in self.listed]


async def _identify(source: object, label: str) -> MetadataResult | None:
    async with httpx.AsyncClient() as client:
        dispatcher = MetadataDispatcher(client, sources={"tmdb": source})  # type: ignore[dict-item]
        return await dispatcher.identify(ScanResult(disc_type=DiscType.BLURAY, volume_label=label), _config())


async def test_label_initials_pick_the_film_they_spell() -> None:
    """TMDb answers "the hobbit dos ext" with The Battle of the Five Armies; the initials pick Smaug."""
    source = _Source("The Hobbit: The Battle of the Five Armies", HOBBITS)
    hit = await _identify(source, "THE_HOBBIT_DOS_EXT")
    assert hit is not None
    assert hit.title == "The Hobbit: The Desolation of Smaug"
    assert hit.provider == "tmdb"
    assert source.calls == ["title:movie:THE HOBBIT DOS EXT", f"candidates:movie:the hobbit:{INITIALS_CANDIDATES}"]


async def test_a_title_search_miss_costs_no_candidate_search() -> None:
    source = _Source(None, HOBBITS)
    assert await _identify(source, "THE_HOBBIT_DOS") is None
    assert source.calls == ["title:movie:THE HOBBIT DOS", "title:tv:THE HOBBIT DOS"]


async def test_title_hit_stays_when_no_candidate_spells_the_initials() -> None:
    source = _Source("The Hobbit: The Battle of the Five Armies", ["The Hobbit: An Unexpected Journey"])
    hit = await _identify(source, "THE_HOBBIT_DOS_EXT")
    assert hit is not None
    assert hit.title == "The Hobbit: The Battle of the Five Armies"


async def test_title_hit_stays_when_the_candidate_search_fails() -> None:
    source = _Source("The Hobbit: The Battle of the Five Armies", LookupError("tmdb down"))
    hit = await _identify(source, "THE_HOBBIT_DOS_EXT")
    assert hit is not None
    assert hit.title == "The Hobbit: The Battle of the Five Armies"


async def test_a_hit_that_holds_the_last_word_costs_no_candidate_search() -> None:
    source = _Source("Kill Bill: Vol. 1", HOBBITS)
    hit = await _identify(source, "KILL_BILL")
    assert hit is not None
    assert hit.title == "Kill Bill: Vol. 1"
    assert source.calls == ["title:movie:KILL BILL"]


async def test_tv_search_reads_no_initials() -> None:
    """Only a movie search reads initials: a TV hit of the series keeps its title."""

    class TvOnly(_Source):
        async def search_title(self, cfg: Config, kind: str, title: str, year: int | None) -> MetadataResult | None:
            self.calls.append(f"title:{kind}:{title}")
            return MetadataResult(title="The Hobbit: Fan Series", year=None, kind="tv") if kind == "tv" else None

    source = TvOnly(None, HOBBITS)
    hit = await _identify(source, "THE_HOBBIT_DOS")
    assert hit is not None
    assert hit.title == "The Hobbit: Fan Series"
    assert source.calls == ["title:movie:THE HOBBIT DOS", "title:tv:THE HOBBIT DOS"]


async def test_a_source_without_a_candidate_list_keeps_the_title_hit() -> None:
    class TitleOnly(_Source):
        search_candidates = None  # type: ignore[assignment]

    source = TitleOnly("The Hobbit: The Battle of the Five Armies", [])
    hit = await _identify(source, "THE_HOBBIT_DOS")
    assert hit is not None
    assert hit.title == "The Hobbit: The Battle of the Five Armies"
    assert source.calls == ["title:movie:THE HOBBIT DOS"]


async def test_a_source_without_a_title_search_is_skipped() -> None:
    class CandidatesOnly(_Source):
        search_title = None  # type: ignore[assignment]

    source = CandidatesOnly(None, HOBBITS)
    assert await _identify(source, "THE_HOBBIT_DOS") is None
    assert source.calls == []
