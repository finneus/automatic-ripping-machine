"""The preferred_audio_languages setting through the config API."""

from fastapi.testclient import TestClient

from tests._fakes import FakeSession
from tests.test_config_min_title_length import _config, _config_app


def test_config_view_shows_the_languages_cleaned_and_in_order() -> None:
    db = FakeSession()
    db.rows["config"] = [_config(preferred_audio_languages=["ger", "eng", "nope"])]
    app, auth = _config_app(db)
    with TestClient(app) as client:
        r = client.get("/api/config", headers=auth)
    assert r.json()["preferred_audio_languages"] == ["deu", "eng"]


def test_patch_stores_the_languages() -> None:
    db = FakeSession()
    db.rows["config"] = [_config()]
    app, auth = _config_app(db)
    with TestClient(app) as client:
        r = client.patch("/api/config", headers=auth, json={"preferred_audio_languages": ["eng", "deu"]})
    assert r.status_code == 200, r.text
    assert db.rows["config"][0].preferred_audio_languages == ["eng", "deu"]
