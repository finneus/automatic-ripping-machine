import pytest

from arm_backend.audio_preference import preferred_audio_languages, rip_track_languages
from arm_common import Config, DiscType, IdentificationMode, MediaType, OutputMode, RipPreset, TrackSelection

from tests._fakes import FakeSession


async def test_reads_the_cleaned_setting() -> None:
    db = FakeSession()
    db.rows["config"] = [Config(id=1, preferred_audio_languages=["ger", "eng", "nope"])]
    assert await preferred_audio_languages(db) == ["deu", "eng"]  # type: ignore[arg-type]


async def test_is_empty_without_a_config_row() -> None:
    db = FakeSession()
    db.rows["config"] = []
    assert await preferred_audio_languages(db) == []  # type: ignore[arg-type]


def _preset(selection: TrackSelection) -> RipPreset:
    return RipPreset(
        id="rpr_x",
        name="Movie",
        media_type=MediaType.MOVIE,
        is_builtin=True,
        track_selection=selection,
        identification_mode=IdentificationMode.REQUIRED,
        output_mode=OutputMode.TRACKS,
    )


def _db(*presets: RipPreset) -> FakeSession:
    db = FakeSession()
    db.rows["config"] = [Config(id=1, preferred_audio_languages=["eng", "ger"])]
    db.rows["rip_presets"] = list(presets)
    return db


@pytest.mark.parametrize("disc_type", [DiscType.BLURAY, DiscType.DVD])
async def test_a_video_rip_keeps_the_preferred_languages(disc_type: DiscType) -> None:
    db = _db(_preset(TrackSelection.MAIN_FEATURE))
    assert await rip_track_languages(db, "rpr_x", disc_type) == ["eng", "deu"]  # type: ignore[arg-type]


async def test_a_preset_the_database_lacks_still_keeps_the_preferred_languages() -> None:
    assert await rip_track_languages(_db(), "rpr_gone", DiscType.BLURAY) == ["eng", "deu"]  # type: ignore[arg-type]


async def test_an_archive_preset_keeps_makemkvs_default() -> None:
    db = _db(_preset(TrackSelection.ARCHIVE))
    assert await rip_track_languages(db, "rpr_x", DiscType.BLURAY) == []  # type: ignore[arg-type]


@pytest.mark.parametrize("disc_type", [DiscType.CD, DiscType.DATA, None])
async def test_anything_but_a_video_disc_names_no_languages(disc_type: DiscType | None) -> None:
    db = _db(_preset(TrackSelection.MAIN_FEATURE))
    assert await rip_track_languages(db, "rpr_x", disc_type) == []  # type: ignore[arg-type]
