"""MakeMKV's track selection from the preferred audio languages.

MakeMKV keeps the audio and subtitle tracks its selection string picks. Without one in `~/.MakeMKV/settings.conf`
it uses its default, which without a preferred language of its own keeps nearly every track: a UHD with six dubs
ripped with 12 audio and 24 subtitle tracks. When rip-start names track languages (the operator's preferred audio
languages; none for an archive preset), the ripper writes a selection string that keeps audio and subtitles in those
languages only, plus audio without a language tag and a disc's only audio track, and orders the first language
first. MakeMKV names a language by its bibliographic code (`ger`), the settings by its terminological one (`deu`),
so both are listed.
"""

import logging
import os
from collections.abc import Sequence
from pathlib import Path

from arm_common.languages import language_codes

logger = logging.getLogger("arm_ripper.makemkv_languages")

SELECTION_SETTING = "app_DefaultSelectionString"


def settings_file() -> Path:
    """MakeMKV's settings file for the user the ripper runs as."""
    return Path.home() / ".MakeMKV" / "settings.conf"


def selection_string(languages: Sequence[str]) -> str | None:
    """The MakeMKV selection string that keeps audio and subtitles in `languages`; None when there are none."""
    codes = [code for language in languages for code in language_codes(language)]
    if not codes:
        return None
    wanted = "|".join(codes)
    first = "|".join(language_codes(languages[0]))
    return f"-sel:all,+sel:audio&({wanted}|nolang|single),+sel:subtitle&({wanted}),-sel:mvcvideo,=100:all,-10:({first})"


def with_selection(settings: str, selection: str | None) -> str:
    """`settings` (settings.conf text) with its selection line replaced by `selection`, or removed when None."""
    lines = [line for line in settings.splitlines() if line.split("=", 1)[0].strip() != SELECTION_SETTING]
    if selection is not None:
        lines.append(f'{SELECTION_SETTING} = "{selection}"')
    return "".join(f"{line}\n" for line in lines)


def write_track_languages(languages: Sequence[str], path: Path | None = None) -> None:
    """Write the selection for `languages` into MakeMKV's settings file before makemkvcon reads it.

    No languages remove the line, so MakeMKV's default applies again; a missing file then stays missing. Non-fatal:
    a write that fails leaves the previous selection, and the rip goes on.
    """
    target = path or settings_file()
    selection = selection_string(languages)
    try:
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        if selection is None and not current:
            return
        updated = with_selection(current, selection)
        if updated == current:
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.name}.tmp")
        tmp.write_text(updated, encoding="utf-8")
        os.replace(tmp, target)
    except OSError as exc:
        logger.warning("makemkv track languages not written (%s); keeping the previous selection", exc)
        return
    logger.info("makemkv track selection: %s", selection or "MakeMKV default")
