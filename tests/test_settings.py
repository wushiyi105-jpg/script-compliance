"""SC-R2: live config resolution, env precedence and clear-key semantics."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from script_compliance.domain import ai_settings
from script_compliance.domain.ai_settings import SettingsStore, effective_config
from script_compliance.domain.model import ModelNotConfigured


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name in ai_settings.ENV_FIELDS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SCRIPT_COMPLIANCE_DB", str(tmp_path / "reviews.sqlite3"))
    return tmp_path


def test_saved_view_masks_key_and_reports_field_sources(clean_env: Path) -> None:
    saved = SettingsStore().save("http://saved/v1", "saved-model", "saved-key")
    assert saved["source"] == "database"
    assert saved["sources"]["LLM_BASE_URL"] == "database"
    assert saved["has_key"] is True
    assert saved["key_masked"] == "••••-key"
    assert "saved-key" not in str(saved)


def test_nonempty_environment_wins_per_field_and_clear_keeps_env(
    clean_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = SettingsStore()
    store.save("http://saved/v1", "saved-model", "saved-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://env/v1")
    monkeypatch.setenv("LLM_MODEL", "env-model")
    monkeypatch.setenv("LLM_API_KEY", "env-key")
    view = store.view()
    assert view["source"] == "environment"
    assert view["base_url"] == "http://env/v1"
    assert view["model"] == "env-model"
    assert view["key_masked"] == "••••-key"
    cleared = store.clear_key()
    assert cleared["source"] == "environment"
    assert cleared["has_key"] is True
    assert cleared["saved"]["has_key"] is False
    assert os.environ["LLM_API_KEY"] == "env-key"
    cfg = effective_config()
    assert cfg.base_url == "http://env/v1"
    assert cfg.api_key == "env-key"


def test_clear_key_stops_saved_bearer_without_deleting_base_model(clean_env: Path) -> None:
    store = SettingsStore()
    store.save("http://saved/v1", "saved-model", "saved-key")
    cleared = store.clear_key()
    assert cleared["source"] == "database"
    assert cleared["base_url"] == "http://saved/v1"
    assert cleared["model"] == "saved-model"
    assert cleared["has_key"] is False
    cfg = effective_config()
    assert cfg.base_url == "http://saved/v1"
    assert cfg.api_key == ""


def test_apply_env_is_noop(clean_env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "external-key")
    ai_settings.apply_env()
    assert os.environ["LLM_API_KEY"] == "external-key"


def test_probe_uses_live_environment_over_saved(
    clean_env: Path, monkeypatch: pytest.MonkeyPatch, server_factory: Any
) -> None:
    saved_server = server_factory()
    env_server = server_factory()
    saved_server.answer({"ok": True})
    env_server.answer({"ok": True})
    SettingsStore().save(saved_server.base_url, "saved-model", "saved-key")
    monkeypatch.setenv("LLM_BASE_URL", env_server.base_url)
    monkeypatch.setenv("LLM_MODEL", "env-model")
    monkeypatch.setenv("LLM_API_KEY", "env-key")
    result = ai_settings.probe_saved()
    assert result["status"] == "ok"
    assert env_server.requests == 1
    assert saved_server.requests == 0
    assert env_server.authorizations[-1] == "Bearer env-key"


def test_probe_without_any_config_is_explicit(clean_env: Path) -> None:
    with pytest.raises(ModelNotConfigured):
        ai_settings.probe_saved()