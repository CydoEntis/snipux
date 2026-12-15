"""The AI tools page: the command each AI app is given, connecting one by
its JSON file or by Claude Code's `claude`, and the page itself. Nothing
here runs the real `claude` or touches a real app's settings."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from snipux import platform
from snipux.settings.pages.ai import claudecode, colouring, command
from snipux.settings.pages.ai.claudecode import ClaudeCode
from snipux.settings.pages.ai.command import Launch
from snipux.settings.pages.ai.jsonfile import JsonFileApp
from snipux.settings.pages.ai.status import (
    CONNECTED,
    MISSING,
    NOT_CONNECTED,
    STALE,
    ConnectError,
)

pytestmark = pytest.mark.usefixtures("gnome_conflict_check")

APPIMAGE = Launch("/home/me/Apps/Snipux.AppImage", ("mcp",))


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _no_real_apps(monkeypatch, tmp_path):
    """No `claude` on this machine, and Claude Desktop's folder in the
    test's own home, whatever this computer has."""
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(claudecode.shutil, "which", lambda *_a, **_k: None)
    monkeypatch.setattr(
        platform.current, "app_settings_folder", lambda: tmp_path / "appsettings", raising=False
    )


class TestCommand:
    def test_the_json_names_the_launcher_and_keeps_args_on_one_line(self):
        path = r"C:\Users\me\AppData\Local\snipux\snipux.exe"
        text = command.config_json(Launch(path, ("mcp",)))

        assert json.loads(text)["mcpServers"]["snipux"] == {"command": path, "args": ["mcp"]}
        assert '"args": ["mcp"]' in text

    def test_a_path_with_a_space_is_quoted(self):
        assert command.command_line(Launch("/home/me/my apps/snipux", ("mcp",))) == (
            '"/home/me/my apps/snipux" mcp'
        )
        assert command.command_line(Launch("/usr/bin/snipux", ("mcp",))) == "/usr/bin/snipux mcp"

    def test_a_checkout_starts_the_package_with_itself_on_the_path(self, monkeypatch):
        monkeypatch.setattr(command.setup_desktop, "find_console_script", lambda: None)
        launch = command.launcher()

        assert launch.args == ("-m", "snipux", "mcp")
        assert (Path(dict(launch.env)["PYTHONPATH"]) / "snipux" / "__init__.py").is_file()
        assert json.loads(command.config_json(launch))["mcpServers"]["snipux"]["env"] == dict(
            launch.env
        )

    def test_claude_code_gets_the_name_before_its_env(self):
        launch = Launch("/usr/bin/python", ("-m", "snipux", "mcp"), (("PYTHONPATH", "/src"),))

        assert command.claude_code_line(launch) == (
            "claude mcp add --scope user snipux -e PYTHONPATH=/src -- /usr/bin/python -m snipux mcp"
        )


class TestJsonFileApp:
    def _app(self, tmp_path: Path) -> JsonFileApp:
        folder = tmp_path / ".cursor"
        folder.mkdir()
        return JsonFileApp(folder / "mcp.json", folder)

    def test_missing_until_the_app_has_a_folder(self, tmp_path):
        app = JsonFileApp(tmp_path / "nowhere" / "mcp.json", tmp_path / "nowhere")
        assert app.status(APPIMAGE) == MISSING

    def test_connecting_writes_a_new_file(self, tmp_path):
        app = self._app(tmp_path)
        assert app.status(APPIMAGE) == NOT_CONNECTED

        app.connect(APPIMAGE)

        assert json.loads(app.path.read_text())["mcpServers"]["snipux"] == APPIMAGE.as_entry()
        assert app.status(APPIMAGE) == CONNECTED
        assert not app.path.with_name("mcp.json.bak").exists()

    def test_the_other_servers_and_settings_stay_and_the_old_file_is_kept(self, tmp_path):
        app = self._app(tmp_path)
        old = {"theme": "dark", "mcpServers": {"github": {"command": "gh"}}}
        app.path.write_text(json.dumps(old))

        app.connect(APPIMAGE)

        written = json.loads(app.path.read_text())
        assert written["theme"] == "dark"
        assert written["mcpServers"]["github"] == {"command": "gh"}
        assert json.loads(app.path.with_name("mcp.json.bak").read_text()) == old

    def test_an_entry_for_another_copy_is_stale_and_its_env_survives_an_update(self, tmp_path):
        app = self._app(tmp_path)
        entry = {"command": "/old/snipux", "args": ["mcp"], "env": {"A": "1"}}
        app.path.write_text(json.dumps({"mcpServers": {"snipux": entry}}))
        assert app.status(APPIMAGE) == STALE

        app.connect(APPIMAGE)

        assert json.loads(app.path.read_text())["mcpServers"]["snipux"] == {
            **APPIMAGE.as_entry(), "env": {"A": "1"},
        }

    def test_a_file_that_is_not_json_is_never_overwritten(self, tmp_path):
        app = self._app(tmp_path)
        app.path.write_text('{"mcpServers": {')

        with pytest.raises(ConnectError, match="not valid JSON"):
            app.connect(APPIMAGE)

        assert app.path.read_text() == '{"mcpServers": {'
        assert sorted(path.name for path in app.folder.iterdir()) == ["mcp.json"]

    def test_disconnecting_takes_out_only_snipux(self, tmp_path):
        app = self._app(tmp_path)
        app.path.write_text(json.dumps({"mcpServers": {"github": {}, "snipux": {}}}))

        app.disconnect()

        assert json.loads(app.path.read_text()) == {"mcpServers": {"github": {}}}


class _FakeClaude:
    def __init__(self, returncode: int = 0, stderr: str = ""):
        self.calls: list[list[str]] = []
        self.returncode = returncode
        self.stderr = stderr

    def __call__(self, words, **options):
        self.calls.append(words)
        assert options["stdin"] == subprocess.DEVNULL
        return subprocess.CompletedProcess(words, self.returncode, "", self.stderr)


class TestClaudeCode:
    def _claude(self, tmp_path, servers=None, *, found=True, run=None) -> ClaudeCode:
        config = tmp_path / ".claude.json"
        if servers is not None:
            config.write_text(json.dumps({"mcpServers": servers, "projects": {}}))
        return ClaudeCode(
            config, find=lambda *_a, **_k: "/bin/claude" if found else None, run=run or _FakeClaude()
        )

    def test_where_it_stands(self, tmp_path):
        assert self._claude(tmp_path, found=False).status(APPIMAGE) == MISSING
        assert self._claude(tmp_path).status(APPIMAGE) == NOT_CONNECTED
        entry = {"type": "stdio", **APPIMAGE.as_entry(), "env": {}}
        assert self._claude(tmp_path, {"snipux": entry}, found=False).status(APPIMAGE) == CONNECTED
        stale = {"command": "/old", "args": ["mcp"]}
        assert self._claude(tmp_path, {"snipux": stale}).status(APPIMAGE) == STALE

    def test_connecting_runs_claude_mcp_add_for_the_user(self, tmp_path):
        run = _FakeClaude()
        self._claude(tmp_path, run=run).connect(APPIMAGE)

        assert run.calls == [[
            "/bin/claude", "mcp", "add", "--scope", "user", "snipux", "--",
            "/home/me/Apps/Snipux.AppImage", "mcp",
        ]]

    def test_an_old_entry_is_removed_before_the_new_one_is_added(self, tmp_path):
        run = _FakeClaude()
        self._claude(tmp_path, {"snipux": {"command": "/old"}}, run=run).connect(APPIMAGE)

        assert [call[2] for call in run.calls] == ["remove", "add"]

    def test_what_claude_said_is_the_reason_given(self, tmp_path):
        run = _FakeClaude(1, "Something\nMCP server snipux already exists in user config\n")

        with pytest.raises(ConnectError, match="already exists"):
            self._claude(tmp_path, run=run).connect(APPIMAGE)

    def test_no_claude_is_said_rather_than_run(self, tmp_path):
        run = _FakeClaude()
        with pytest.raises(ConnectError, match="not found"):
            self._claude(tmp_path, found=False, run=run).connect(APPIMAGE)
        assert run.calls == []


class TestColouring:
    def test_values_take_the_accent_and_keys_do_not(self):
        shown = colouring.as_html('{"command": "/a"}', "json")

        assert f'color:{colouring.KEY};">&quot;command&quot;' in shown
        assert "&quot;/a&quot;</span>" in shown

    def test_a_quoted_program_is_picked_out_whole(self):
        assert "&quot;/my apps/snipux&quot;</span> mcp" in colouring.as_html(
            '"/my apps/snipux" mcp', "shell"
        )


class TestPage:
    def _page(self, tmp_path):
        from snipux.settings import SettingsWindow

        window = SettingsWindow(config_dir=tmp_path)
        return window, window.pages["ai"]

    def test_a_code_block_copies_what_it_shows(self, tmp_path):
        from PySide6.QtGui import QGuiApplication

        from snipux.settings.pages.ai.codeblock import CodeBlock

        window, page = self._page(tmp_path)
        block = page.panels["claude_code"].findChildren(CodeBlock)[0]

        block.button.click()

        assert QGuiApplication.clipboard().text() == block.text
        assert block.text.startswith("claude mcp add --scope user snipux ")
        window.close()

    def test_an_app_not_on_this_computer_cannot_be_connected(self, tmp_path):
        window, page = self._page(tmp_path)
        panel = page.panels["claude_desktop"]

        assert panel.status() == MISSING
        assert not panel.top.connect_button.isEnabled()
        window.close()

    def test_opens_on_an_app_this_computer_has(self, tmp_path):
        (Path.home() / ".cursor").mkdir()
        window, page = self._page(tmp_path)

        assert page.chooser.value() == "cursor"
        page.show_app("other")
        assert page.panels["other"].isVisibleTo(page)
        assert not page.panels["cursor"].isVisibleTo(page)
        window.close()

    def test_a_prompt_chip_copies_its_words(self, tmp_path):
        from PySide6.QtGui import QGuiApplication

        window, page = self._page(tmp_path)
        chip = page.prompts.chips[2]

        chip.click()

        assert QGuiApplication.clipboard().text() == chip.text()
        window.close()
