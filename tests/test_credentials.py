"""Tests for the local credentials store."""
from __future__ import annotations

import pytest

import pennywise.credentials as creds_mod


# ── fixtures ──────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _isolated_creds(tmp_path, monkeypatch):
    """Redirect the credentials file into a temp dir for every test."""
    monkeypatch.setattr(
        creds_mod,
        "credentials_path",
        lambda: tmp_path / ".pennywise" / "credentials.json",
    )


# ── basic store operations ────────────────────────────────────────────


def test_load_returns_empty_dict_when_missing():
    assert creds_mod.load() == {}


def test_save_and_load_roundtrip():
    creds_mod.save({"foo": "bar", "n": 42})
    assert creds_mod.load() == {"foo": "bar", "n": 42}


def test_update_merges_fields():
    creds_mod.save({"a": 1})
    creds_mod.update(b=2)
    assert creds_mod.load() == {"a": 1, "b": 2}


def test_saved_file_is_private():
    creds_mod.save({"a": 1})
    assert creds_mod.credentials_path().stat().st_mode & 0o077 == 0
