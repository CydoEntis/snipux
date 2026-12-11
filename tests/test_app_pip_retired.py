"""A Snipux that pip installed is told, once, to switch to the installer."""

from unittest.mock import Mock

from snipux.app.updating import arrival
from snipux.platform import package


def _confirm(monkeypatch, *, pip: bool) -> Mock:
    monkeypatch.setattr(package, "is_pip_install", lambda: pip)
    status = Mock()
    arrival.confirm(status)
    return status


def test_a_pip_install_is_told_to_download_the_installer(monkeypatch):
    status = _confirm(monkeypatch, pip=True)

    stage = status.show.call_args.args[0]
    assert "no longer updates through pip" in stage.notice
    status.open.assert_called_once()


def test_it_is_only_told_once(monkeypatch):
    _confirm(monkeypatch, pip=True)

    assert not _confirm(monkeypatch, pip=True).show.called


def test_anything_else_is_told_nothing(monkeypatch):
    assert not _confirm(monkeypatch, pip=False).show.called
