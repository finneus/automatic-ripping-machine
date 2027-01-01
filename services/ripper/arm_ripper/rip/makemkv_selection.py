"""MakeMKV's track selection for a rip that keeps a 3D title's MVC dependent view, or only some languages' tracks.

makemkvcon decides which streams of a title it saves from `app_DefaultSelectionString`, a setting read from
`$HOME/.MakeMKV/settings.conf`. The built-in default is
`-sel:all,+sel:(favlang|nolang),-sel:mvcvideo,=100:all,-10:favlang` (read from the makemkvcon binary the ripper image
ships), and its `-sel:mvcvideo` drops the dependent view of a 3D Blu-ray: the output holds only the base view. A rip
that keeps 3D flips that clause to `+sel:mvcvideo` in the operator's own selection string (or adds it), in a throwaway
HOME so the shared settings are never touched and every other rip keeps the operator's selection as it is.

Without a preferred language of its own MakeMKV's default keeps nearly every track: a UHD with six dubs ripped with 12
audio and 24 subtitle tracks. A rip that names track languages (the operator's preferred audio languages) replaces the
selection, in the same throwaway HOME, with one that keeps audio and subtitles in those languages only, plus audio
without a language tag and a disc's only audio track, and orders the first language first. MakeMKV names a language by
its bibliographic code (`ger`), the settings by its terminological one (`deu`), so both are listed.
"""

import contextlib
import os
import tempfile
from collections.abc import Iterator, Sequence
from pathlib import Path

from arm_common.languages import language_codes

SETTINGS_DIR = ".MakeMKV"
SETTINGS_FILE = "settings.conf"
SELECTION_KEY = "app_DefaultSelectionString"
# makemkvcon's built-in selection, used when the settings file has none.
DEFAULT_SELECTION = "-sel:all,+sel:(favlang|nolang),-sel:mvcvideo,=100:all,-10:favlang"
_MVC_OFF = "-sel:mvcvideo"
_MVC_ON = "+sel:mvcvideo"


def keep_mvc_selection(selection: str) -> str:
    """`selection` with MVC video kept: its `-sel:mvcvideo` flipped, else `+sel:mvcvideo` added when it has neither;
    the rest of the operator's string (languages, codec weights) stands."""
    if _MVC_OFF in selection:
        return selection.replace(_MVC_OFF, _MVC_ON)
    if _MVC_ON in selection or not selection:
        return selection or _MVC_ON
    return f"{selection},{_MVC_ON}"


KEEP_MVC_SELECTION = keep_mvc_selection(DEFAULT_SELECTION)


def language_selection(languages: Sequence[str]) -> str:
    """The selection that keeps audio and subtitles in `languages` (at least one), the first one's first."""
    wanted = "|".join(code for language in languages for code in language_codes(language))
    first = "|".join(language_codes(languages[0]))
    return f"-sel:all,+sel:audio&({wanted}|nolang|single),+sel:subtitle&({wanted}),-sel:mvcvideo,=100:all,-10:({first})"


def rip_selection(selection: str, languages: Sequence[str], keep_3d: bool) -> str:
    """The selection string a rip uses in place of `selection`: the languages' own when there are any, with MVC video
    kept for a 3D rip."""
    chosen = language_selection(languages) if languages else selection
    return keep_mvc_selection(chosen) if keep_3d else chosen


def _settings_with_selection(text: str, languages: Sequence[str], keep_3d: bool) -> str:
    """`settings.conf` text with its selection string replaced by the rip's (`rip_selection`); a file without one gets
    the rip's variant of MakeMKV's default."""
    lines: list[str] = []
    found = False
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == SELECTION_KEY:
            found = True
            line = f'{SELECTION_KEY} = "{rip_selection(value.strip().strip(chr(34)), languages, keep_3d)}"'
        lines.append(line)
    if not found:
        lines.append(f'{SELECTION_KEY} = "{rip_selection(DEFAULT_SELECTION, languages, keep_3d)}"')
    return "\n".join(lines) + "\n"


def write_selection_home(home: Path, shared_home: Path, languages: Sequence[str] = (), keep_3d: bool = False) -> None:
    """Build `home/.MakeMKV`: the shared settings dir's files linked in (key database, SDF, caches), and a
    `settings.conf` copy with the rip's selection."""
    shared = shared_home / SETTINGS_DIR
    target = home / SETTINGS_DIR
    target.mkdir(parents=True)
    if shared.is_dir():
        for entry in shared.iterdir():
            if entry.name != SETTINGS_FILE:
                (target / entry.name).symlink_to(entry)
    source = shared / SETTINGS_FILE
    text = source.read_text() if source.is_file() else ""
    (target / SETTINGS_FILE).write_text(_settings_with_selection(text, languages, keep_3d))


@contextlib.contextmanager
def selection_environment(languages: Sequence[str], keep_3d: bool) -> Iterator[dict[str, str] | None]:
    """The environment of a makemkvcon run: this process's with HOME at a throwaway dir when the rip has a selection of
    its own, else None (inherited, MakeMKV's shared settings)."""
    if not languages and not keep_3d:
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="arm-makemkv-") as scratch:
        write_selection_home(Path(scratch), Path(os.environ.get("HOME", "~")).expanduser(), languages, keep_3d)
        yield {**os.environ, "HOME": scratch}
