"""Configuration contract: bind guard (F7), scan policy, secret handling."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import AXE_VERSION, Settings


def make_settings(**overrides) -> Settings:  # type: ignore[no-untyped-def]
    return Settings(_env_file=None, **overrides)


def test_non_loopback_bind_without_token_is_refused() -> None:
    with pytest.raises(ValidationError) as error:
        make_settings(host="0.0.0.0")
    assert "ACCESSLENS_API_TOKEN" in str(error.value)


def test_non_loopback_bind_with_token_is_allowed() -> None:
    settings = make_settings(host="0.0.0.0", api_token="s3cret-token")
    assert settings.is_loopback_bind is False
    assert settings.bearer_token == "s3cret-token"


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "[::1]"])
def test_loopback_hosts_are_recognised(host: str) -> None:
    assert make_settings(host=host).is_loopback_bind is True


def test_arbitrary_url_scans_follow_environment_by_default() -> None:
    assert make_settings(env="development").arbitrary_url_scans_enabled is True
    assert make_settings(env="production").arbitrary_url_scans_enabled is False
    assert make_settings(env="test").arbitrary_url_scans_enabled is False


def test_explicit_scan_policy_overrides_environment() -> None:
    enabled = make_settings(env="production", allow_arbitrary_url_scans=True)
    assert enabled.arbitrary_url_scans_enabled is True
    disabled = make_settings(env="development", allow_arbitrary_url_scans=False)
    assert disabled.arbitrary_url_scans_enabled is False


def test_cors_origins_are_split_and_trimmed() -> None:
    settings = make_settings(cors_origins="http://127.0.0.1:5173, http://localhost:5173")
    assert settings.cors_origin_list == ["http://127.0.0.1:5173", "http://localhost:5173"]


def test_secrets_are_masked_in_repr() -> None:
    settings = make_settings(api_token="super-secret", gemini_api_key="AIza-not-real")
    rendered = repr(settings)
    assert "super-secret" not in rendered
    assert "AIza-not-real" not in rendered


def test_database_url_must_be_async_sqlite() -> None:
    with pytest.raises(ValidationError):
        make_settings(database_url="postgresql://localhost/accesslens")


def test_ambient_unprefixed_variables_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    # A shell or CI image exporting PORT=0 must not change our bind port.
    monkeypatch.setenv("PORT", "0")
    monkeypatch.setenv("HOST", "0.0.0.0")
    settings = make_settings()
    assert settings.port == 8000
    assert settings.host == "127.0.0.1"


def test_prefixed_environment_variables_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACCESSLENS_PORT", "9123")
    monkeypatch.setenv("ACCESSLENS_HOST", "127.0.0.2")
    settings = make_settings()
    assert settings.port == 9123
    assert settings.host == "127.0.0.2"


def test_axe_version_is_pinned_exactly() -> None:
    # Dotted numeric version, no range syntax: the vendored bundle must be traceable.
    assert AXE_VERSION == "4.14.1"
    assert AXE_VERSION.count(".") == 2


def test_relative_storage_paths_are_anchored_to_stable_folders(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from app.core.config import BACKEND_DIR, PROJECT_ROOT

    # Same settings string, independent of the directory the server starts in.
    settings = make_settings(
        database_url="sqlite+aiosqlite:///./data/accesslens.db",
        evidence_dir="./data/evidence",
        frontend_dist="frontend/dist",
    )
    assert settings.sqlite_path == (BACKEND_DIR / "data" / "accesslens.db").resolve()
    assert settings.evidence_dir == (BACKEND_DIR / "data" / "evidence").resolve()
    assert settings.frontend_dist == (PROJECT_ROOT / "frontend" / "dist").resolve()


def test_absolute_storage_paths_are_kept_and_in_memory_is_allowed(tmp_path) -> None:  # type: ignore[no-untyped-def]
    absolute = tmp_path / "custom.db"
    settings = make_settings(
        database_url=f"sqlite+aiosqlite:///{absolute.as_posix()}",
        evidence_dir=tmp_path / "custom-evidence",
        frontend_dist=tmp_path / "custom-dist",
    )
    assert settings.sqlite_path == absolute
    assert settings.evidence_dir == tmp_path / "custom-evidence"
    assert settings.frontend_dist == tmp_path / "custom-dist"

    memory = make_settings(database_url="sqlite+aiosqlite:///:memory:")
    assert memory.sqlite_path is None


def test_env_file_is_loaded_from_the_project_root() -> None:
    from app.core.config import ENV_FILE, PROJECT_ROOT

    assert Settings.model_config["env_file"] == str(ENV_FILE)
    assert ENV_FILE == PROJECT_ROOT / ".env"
