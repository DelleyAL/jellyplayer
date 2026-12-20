from pathlib import Path

from jellyplayer import config


def test_load_creates_file_with_stable_device_id(tmp_path: Path) -> None:
    path = tmp_path / "JellyPlayer" / "config.json"
    first = config.load(path)
    assert path.exists()
    assert first.device_id
    assert config.load(path).device_id == first.device_id


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    cfg = config.load(path)
    cfg.server_url = "http://jellyfin.local"
    cfg.user_id = "u1"
    cfg.token = "secret-token"
    cfg.prefs["lang"] = "vo"
    cfg.save(path)

    loaded = config.load(path)
    assert loaded.server_url == "http://jellyfin.local"
    assert loaded.user_id == "u1"
    assert loaded.token == "secret-token"
    assert loaded.prefs == {**config.DEFAULT_PREFS, "lang": "vo"}
    assert loaded.is_logged_in


def test_repr_hides_token() -> None:
    cfg = config.Config(token="secret-token")
    assert "secret-token" not in repr(cfg)


def test_clear_auth(tmp_path: Path) -> None:
    cfg = config.Config(server_url="http://x", user_id="u", token="t")
    cfg.clear_auth()
    assert not cfg.is_logged_in
    assert cfg.server_url == "http://x"


def test_no_password_field() -> None:
    assert not any("pw" in f.lower() or "pass" in f.lower() for f in vars(config.Config()))


def test_default_path_is_under_appdata(monkeypatch) -> None:
    monkeypatch.setenv("APPDATA", r"C:\fake\Roaming")
    assert config.config_path().parts[-2:] == ("JellyPlayer", "config.json")


def test_theme_pref_defaults_to_system_for_old_config(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"prefs": {"lang": "vf"}}', encoding="utf-8")
    cfg = config.load(path)
    assert cfg.prefs["theme"] == "system"
    assert cfg.prefs["lang"] == "vf"
