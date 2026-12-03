"""MakeMKV keeps the audio and subtitle tracks in the preferred languages (`app_DefaultSelectionString`)."""

import logging
from pathlib import Path

import pytest

import arm_ripper.makemkv_languages as languages_module
from arm_ripper.makemkv_languages import (
    SELECTION_SETTING,
    selection_string,
    settings_file,
    with_selection,
    write_track_languages,
)

ENG_DEU = "-sel:all,+sel:audio&(eng|deu|ger|nolang|single),+sel:subtitle&(eng|deu|ger),-sel:mvcvideo,=100:all,-10:(eng)"
KEY_LINE = 'app_Key = "T-key"\n'


def test_the_selection_keeps_both_codes_of_each_language_and_puts_the_first_first() -> None:
    assert selection_string(["eng", "deu"]) == ENG_DEU
    assert selection_string(["deu"]) == (
        "-sel:all,+sel:audio&(deu|ger|nolang|single),+sel:subtitle&(deu|ger),-sel:mvcvideo,=100:all,-10:(deu|ger)"
    )


def test_no_languages_is_no_selection() -> None:
    assert selection_string([]) is None


def test_with_selection_replaces_the_line_and_keeps_the_rest() -> None:
    old = f'{KEY_LINE}{SELECTION_SETTING} = "-sel:all"\napp_ExpertMode = "1"'
    assert with_selection(old, "X") == f'{KEY_LINE}app_ExpertMode = "1"\n{SELECTION_SETTING} = "X"\n'


def test_with_selection_none_removes_the_line() -> None:
    assert with_selection(f'{KEY_LINE}{SELECTION_SETTING} = "X"\n', None) == KEY_LINE


def test_the_settings_file_is_makemkvs_in_the_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert settings_file() == tmp_path / ".MakeMKV" / "settings.conf"


def test_write_adds_the_selection_next_to_the_key(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    target = tmp_path / "settings.conf"
    target.write_text(KEY_LINE, encoding="utf-8")
    with caplog.at_level(logging.INFO, logger="arm_ripper.makemkv_languages"):
        write_track_languages(["eng", "deu"], target)
    assert target.read_text(encoding="utf-8") == f'{KEY_LINE}{SELECTION_SETTING} = "{ENG_DEU}"\n'
    assert not (tmp_path / "settings.conf.tmp").exists()
    assert caplog.messages == [f"makemkv track selection: {ENG_DEU}"]


def test_write_creates_the_file_when_makemkv_has_none_yet(tmp_path: Path) -> None:
    target = tmp_path / ".MakeMKV" / "settings.conf"
    write_track_languages(["eng"], target)
    assert target.read_text(encoding="utf-8").startswith(f"{SELECTION_SETTING} = ")


def test_no_languages_remove_the_selection(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    target = tmp_path / "settings.conf"
    target.write_text(f'{KEY_LINE}{SELECTION_SETTING} = "{ENG_DEU}"\n', encoding="utf-8")
    with caplog.at_level(logging.INFO, logger="arm_ripper.makemkv_languages"):
        write_track_languages([], target)
    assert target.read_text(encoding="utf-8") == KEY_LINE
    assert caplog.messages == ["makemkv track selection: MakeMKV default"]


def test_no_languages_and_no_file_write_nothing(tmp_path: Path) -> None:
    target = tmp_path / "settings.conf"
    write_track_languages([], target)
    assert not target.exists()


def test_an_unchanged_selection_is_not_rewritten(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    target = tmp_path / "settings.conf"
    target.write_text(f'{KEY_LINE}{SELECTION_SETTING} = "{ENG_DEU}"\n', encoding="utf-8")
    with caplog.at_level(logging.INFO, logger="arm_ripper.makemkv_languages"):
        write_track_languages(["eng", "deu"], target)
    assert caplog.messages == []


def test_a_failed_write_keeps_the_previous_selection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    target = tmp_path / "settings.conf"
    target.write_text(KEY_LINE, encoding="utf-8")

    def _refuse(*_args: object) -> None:
        raise PermissionError("read-only")

    monkeypatch.setattr(languages_module.os, "replace", _refuse)
    with caplog.at_level(logging.WARNING, logger="arm_ripper.makemkv_languages"):
        write_track_languages(["eng"], target)
    assert target.read_text(encoding="utf-8") == KEY_LINE
    assert caplog.messages == ["makemkv track languages not written (read-only); keeping the previous selection"]


def test_without_a_path_the_home_settings_file_is_written(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    write_track_languages(["eng"])
    assert (tmp_path / ".MakeMKV" / "settings.conf").exists()
