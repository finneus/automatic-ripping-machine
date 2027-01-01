"""The operator's preferred audio languages, read for the main-feature pick (`track_selection`) and the audio and
subtitle tracks a rip keeps."""

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

from arm_backend.constants import CONFIG_SINGLETON_ID
from arm_common import Config, DiscType, RipPreset, TrackSelection
from arm_common.enums import VIDEO_DISC_TYPES
from arm_common.languages import preferred_languages


async def preferred_audio_languages(db: AsyncSession) -> list[str]:
    """The `preferred_audio_languages` setting as `preferred_languages` cleans it; empty without a config row."""
    cfg = (await db.execute(select(Config).where(col(Config.id) == CONFIG_SINGLETON_ID))).scalar_one_or_none()
    return preferred_languages(cfg.preferred_audio_languages) if cfg is not None else []


async def rip_track_languages(db: AsyncSession, preset_id: str, disc_type: DiscType | None) -> list[str]:
    """The languages whose audio and subtitle tracks a rip keeps: the preferred audio languages for a video disc,
    none (MakeMKV's default selection) for an archive preset, which keeps every track, and for anything else."""
    if disc_type not in VIDEO_DISC_TYPES:
        return []
    preset = (await db.execute(select(RipPreset).where(col(RipPreset.id) == preset_id))).scalar_one_or_none()
    if preset is not None and preset.track_selection == TrackSelection.ARCHIVE:
        return []
    return await preferred_audio_languages(db)
