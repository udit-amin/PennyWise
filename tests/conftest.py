import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Tests must never read or write the developer's real broker logins."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("PENNYWISE_SNAPSHOT", raising=False)
    # Nor open a real browser.
    monkeypatch.setattr("webbrowser.open", lambda link: True)
