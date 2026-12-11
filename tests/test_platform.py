"""SNX-85: the platform seam -- everything snipux needs from the OS, gathered
behind one interface (`snipux.platform.Platform`) and selected by
`sys.platform` at import time.

What each platform does behind it is in the `test_platform_*` files.
"""

import importlib
import pathlib
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtMultimedia import QMediaDevices

import snipux.platform as platform_pkg
from snipux import capture, ffmpeg, recording, setup_desktop
from snipux.platform import (
    darwin,
    linux,
    Platform,
    packages,
    tesseract_ocr,
    UnimplementedPlatformError,
    windows,
)
from snipux.platform.base.sound import SoundLost
from snipux.platform.windows import (
    editor_entry,
    launcher as launcher_module,
    loopback,
    microphone_sound,
    shell_link,
)

from platform_fakes import linux_platform


@pytest.fixture(autouse=True)
def _restore_the_real_platform():
    """Every test in `TestPlatformSelection` reloads `snipux.platform` with
    a fake `sys.platform` to exercise `_select()`'s branches -- reloading it
    once more here, after `monkeypatch` has already put the real
    `sys.platform` back, is what stops that fake selection from leaking into
    whatever test (in this file or another) runs next and reaches
    `snipux.platform.current`.
    """
    yield
    importlib.reload(platform_pkg)


class TestPlatformSelection:
    """AC: a platform package selects an implementation from sys.platform
    at import time.
    """

    def test_selects_linux_on_a_linux_sys_platform(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "linux")

        reloaded = importlib.reload(platform_pkg)

        assert isinstance(reloaded.current, linux.LinuxPlatform)

    def test_selects_linux_on_a_versioned_linux_sys_platform(self, monkeypatch):
        # Older interpreters reported "linux2"/"linux3" rather than the
        # bare "linux" every current CPython uses -- matched with a prefix
        # check for exactly that reason.
        monkeypatch.setattr(sys, "platform", "linux2")

        reloaded = importlib.reload(platform_pkg)

        assert isinstance(reloaded.current, linux.LinuxPlatform)

    def test_selects_windows_on_win32(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "win32")

        reloaded = importlib.reload(platform_pkg)

        assert isinstance(reloaded.current, windows.WindowsPlatform)

    def test_selects_darwin_on_darwin(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "darwin")

        reloaded = importlib.reload(platform_pkg)

        assert isinstance(reloaded.current, darwin.DarwinPlatform)

    def test_raises_plainly_on_an_unrecognised_platform(self, monkeypatch):
        monkeypatch.setattr(sys, "platform", "some-made-up-os")

        with pytest.raises(RuntimeError, match="some-made-up-os"):
            importlib.reload(platform_pkg)


class TestStartingAtLogin:
    def test_linux_reads_and_writes_the_autostart_entry(self, monkeypatch, tmp_path):
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        monkeypatch.setattr(
            setup_desktop.autostart, "find_console_script", lambda name="snipux": Path("/opt/snipux")
        )
        current = linux.LinuxPlatform()

        assert current.starts_at_login() is False
        assert current.set_start_at_login(True) is True
        assert current.starts_at_login() is True
        assert current.set_start_at_login(False) is True
        assert current.starts_at_login() is False
        assert list((tmp_path / "autostart").iterdir()) == []

    @pytest.mark.parametrize("line", ["Hidden=true", "X-GNOME-Autostart-enabled = false"])
    def test_an_entry_the_desktop_switched_off_does_not_count(self, monkeypatch, tmp_path, line):
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        (tmp_path / "autostart").mkdir()
        (tmp_path / "autostart" / "snipux.desktop").write_text(f"[Desktop Entry]\n{line}\n")

        assert linux.LinuxPlatform().starts_at_login() is False

    def test_windows_reads_and_writes_the_startup_shortcut(self, monkeypatch, tmp_path):
        monkeypatch.setenv("APPDATA", str(tmp_path))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        monkeypatch.setattr(launcher_module, "launcher_for_integration", lambda: Path("C:/snipuxw.exe"))
        monkeypatch.setattr(
            shell_link, "create_shortcut", lambda lnk, target, **kw: bool(lnk.write_bytes(b"l"))
        )
        current = windows.WindowsPlatform()

        assert current.starts_at_login() is False
        assert current.set_start_at_login(True) is True
        assert current.starts_at_login() is True
        assert current.set_start_at_login(False) is True
        assert current.starts_at_login() is False

    def test_darwin_says_it_cannot(self):
        with pytest.raises(UnimplementedPlatformError):
            darwin.DarwinPlatform().set_start_at_login(True)

    def test_setup_on_windows_leaves_startup_off(self, monkeypatch, tmp_path):
        monkeypatch.setenv("APPDATA", str(tmp_path))
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
        setup_desktop.save_tray_toggles({"startup": False})
        monkeypatch.setattr(launcher_module, "launcher_for_integration", lambda: Path("C:/snipuxw.exe"))
        monkeypatch.setattr(editor_entry, "write_editor_integration", lambda *args: None)
        written = []
        monkeypatch.setattr(
            shell_link, "create_shortcut", lambda lnk, target, **kw: written.append(lnk) or True
        )

        windows.WindowsPlatform().install_desktop_integration()

        assert [lnk.parent.name for lnk in written] == ["Programs"]


class TestStubPlatforms:
    """AC: macOS's implementation exists and raises a clear error naming the
    platform and the operation that isn't implemented yet. Windows'
    `bind_shortcut`/`unbind_shortcut` (SNX-91) and
    `install_desktop_integration`/`remove_desktop_integration` (SNX-92) are
    real now -- see `TestWindowsPlatform`/`TestWindowsDesktopIntegration`
    below -- so it keeps only the operation still unimplemented there.
    """

    DARWIN_OPERATIONS = (
        "install_desktop_integration",
        "install_editor_integration",
        "remove_desktop_integration",
        "starts_at_login",
        "bind_shortcut",
        "unbind_shortcut",
        "bind_record_shortcut",
        "unbind_record_shortcut",
        "holds_record_shortcut",
        "default_save_folder",
        "build_recording_registry",
    )

    WINDOWS_UNIMPLEMENTED_OPERATIONS = ("default_save_folder",)

    def test_every_darwin_operation_raises_naming_the_platform_and_the_operation(self):
        stub = darwin.DarwinPlatform()

        for operation in self.DARWIN_OPERATIONS:
            with pytest.raises(UnimplementedPlatformError) as excinfo:
                getattr(stub, operation)()
            message = str(excinfo.value)
            assert "macOS" in message
            assert operation in message

    def test_every_unimplemented_windows_operation_raises_naming_the_platform_and_the_operation(
        self,
    ):
        stub = windows.WindowsPlatform()

        for operation in self.WINDOWS_UNIMPLEMENTED_OPERATIONS:
            with pytest.raises(UnimplementedPlatformError) as excinfo:
                getattr(stub, operation)()
            message = str(excinfo.value)
            assert "Windows" in message
            assert operation in message

    def test_stubs_still_satisfy_the_platform_interface(self):
        # Neither stub can be constructed at all unless every abstract
        # method of Platform is implemented -- proves the stub is a real,
        # complete implementation of the seam rather than a partial one
        # that just happens not to be exercised yet.
        assert isinstance(windows.WindowsPlatform(), Platform)
        assert isinstance(darwin.DarwinPlatform(), Platform)


class TestPlacesWindows:
    """Whether a window of snipux's own lands where snipux puts it -- what
    decides if the recording chrome may be windows of their own."""

    def test_x11_does(self, monkeypatch):
        monkeypatch.setattr(capture, "detect_session_type", lambda: "x11")
        assert linux.LinuxPlatform().places_windows() is True

    def test_wayland_does_not(self, monkeypatch):
        monkeypatch.setattr(capture, "detect_session_type", lambda: "wayland")
        assert linux.LinuxPlatform().places_windows() is False

    def test_windows_does(self):
        assert windows.WindowsPlatform().places_windows() is True

    def test_a_platform_that_has_not_said_does_not(self):
        assert darwin.DarwinPlatform().places_windows() is False

    def test_hyprland_wayland_uses_one_recording_frame_window(self, monkeypatch):
        monkeypatch.setattr(capture, "detect_session_type", lambda: "wayland")
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)

        assert linux.LinuxPlatform().uses_single_recording_frame_window() is True

    def test_x11_keeps_the_portable_four_edge_frame(self, monkeypatch):
        monkeypatch.setattr(capture, "detect_session_type", lambda: "x11")
        monkeypatch.setattr(setup_desktop, "is_hyprland_session", lambda: True)

        assert linux.LinuxPlatform().uses_single_recording_frame_window() is False


class TestAudioSourceAvailability:
    """Which of the recording bar's audio sources each platform lets the
    user pick. The UI greys a source with this reason instead of hiding it.
    """

    def test_linux_without_ffmpeg_greys_both_sources_but_never_muted(self, monkeypatch):
        # conftest's machine has no system ffmpeg.
        monkeypatch.setattr(capture, "detect_session_type", lambda: "x11")
        linux_platform = linux.LinuxPlatform()
        reason = linux_platform.audio_unavailable_reason()

        assert "ffmpeg" in reason
        assert linux_platform.records_audio() is False
        assert linux_platform.audio_source_unavailable_reason("system") == reason
        assert linux_platform.audio_source_unavailable_reason("mic") == reason
        assert linux_platform.audio_source_unavailable_reason("off") == ""

    def test_linux_with_an_ffmpeg_that_records_sound_offers_both(self, monkeypatch):
        monkeypatch.setattr(capture, "detect_session_type", lambda: "x11")
        monkeypatch.setattr(
            ffmpeg, "probe",
            lambda: ffmpeg.Capabilities("/usr/bin/ffmpeg", pulse_input=True, opus=True),
        )
        linux_platform = linux.LinuxPlatform()

        assert linux_platform.records_audio() is True
        assert linux_platform.audio_source_unavailable_reason("system") == ""
        assert linux_platform.audio_source_unavailable_reason("mic") == ""

    def test_linux_with_an_ffmpeg_that_cannot_says_what_it_lacks(self, monkeypatch):
        monkeypatch.setattr(capture, "detect_session_type", lambda: "x11")
        monkeypatch.setattr(
            ffmpeg, "probe",
            lambda: ffmpeg.Capabilities("/usr/bin/ffmpeg", pulse_input=False, opus=True),
        )
        linux_platform = linux.LinuxPlatform()

        assert linux_platform.records_audio() is False
        assert "PulseAudio" in linux_platform.audio_source_unavailable_reason("mic")

    def test_gpu_screen_recorder_offers_both_sources_without_ffmpeg(self, monkeypatch):
        monkeypatch.setattr(capture, "detect_session_type", lambda: "wayland")
        monkeypatch.setattr(
            shutil, "which", lambda name: "/usr/bin/gpu-screen-recorder"
        )
        monkeypatch.setattr(ffmpeg, "probe", lambda: None)

        linux_platform = linux.LinuxPlatform()

        assert linux_platform.records_audio() is True
        assert linux_platform.audio_source_unavailable_reason("system") == ""
        assert linux_platform.audio_source_unavailable_reason("mic") == ""

    @pytest.mark.parametrize("missing", [True, False])
    def test_windows_offers_its_own_sound_when_there_is_an_output(self, monkeypatch, missing):
        monkeypatch.setattr(
            QMediaDevices, "defaultAudioOutput",
            staticmethod(lambda: SimpleNamespace(isNull=lambda: missing)),
        )

        reason = windows.WindowsPlatform().audio_source_unavailable_reason(
            recording.AUDIO_SYSTEM
        )

        assert bool(reason) is missing

    def test_windows_listens_through_loopback(self, monkeypatch):
        opened = object()
        monkeypatch.setattr(loopback, "LoopbackSource", lambda: opened)

        assert windows.WindowsPlatform().open_computer_sound() is opened

    def test_elsewhere_there_is_no_sound_to_open(self):
        with pytest.raises(SoundLost):
            linux.LinuxPlatform().open_computer_sound()
        with pytest.raises(SoundLost):
            linux.LinuxPlatform().open_microphone("")

    def test_windows_hears_the_microphone_it_is_asked_for(self, monkeypatch):
        monkeypatch.setattr(microphone_sound, "MicrophoneSource", lambda device: device)

        assert windows.WindowsPlatform().open_microphone("{0.0.1}.{usb}") == "{0.0.1}.{usb}"

    def test_windows_offers_the_mic_when_there_is_an_input_device(self, monkeypatch):
        monkeypatch.setattr(
            QMediaDevices, "defaultAudioInput",
            staticmethod(lambda: SimpleNamespace(isNull=lambda: False)),
        )

        assert windows.WindowsPlatform().audio_source_unavailable_reason(
            recording.AUDIO_MIC
        ) == ""

    def test_windows_greys_the_mic_when_there_is_none(self, monkeypatch):
        monkeypatch.setattr(
            QMediaDevices, "defaultAudioInput",
            staticmethod(lambda: SimpleNamespace(isNull=lambda: True)),
        )

        assert "microphone" in windows.WindowsPlatform().audio_source_unavailable_reason(
            recording.AUDIO_MIC
        )

    def test_muted_is_always_available_on_windows(self):
        assert windows.WindowsPlatform().audio_source_unavailable_reason(
            recording.AUDIO_OFF
        ) == ""


class TestCanPin:
    """SNX-83: whether a pin can be placed at the selection's exact rect and
    kept on top here -- Pin's own capability on the platform seam.
    """

    def test_defaults_to_false_with_a_reason(self):
        # Darwin overrides none of this -- it inherits Platform's own
        # base answer, the same way TestReservedTop's Windows/Darwin cases
        # exercise the portable default rather than a platform-specific one.
        stub = darwin.DarwinPlatform()

        assert stub.can_pin() is False
        assert stub.pin_unavailable_reason() != ""

    def test_windows_can_pin(self):
        assert windows.WindowsPlatform().can_pin() is True
        assert windows.WindowsPlatform().pin_unavailable_reason() == ""

    def test_linux_can_pin_under_x11(self, monkeypatch):
        monkeypatch.setattr(capture, "detect_session_type", lambda: "x11")

        platform_impl = linux.LinuxPlatform()

        assert platform_impl.can_pin() is True
        assert platform_impl.pin_unavailable_reason() == ""

    def test_linux_cannot_pin_under_wayland(self, monkeypatch):
        # A Wayland client can neither place its own window nor ask to
        # stay on top -- the two things Pin's acceptance criteria need.
        monkeypatch.setattr(capture, "detect_session_type", lambda: "wayland")

        platform_impl = linux.LinuxPlatform()

        assert platform_impl.can_pin() is False
        assert platform_impl.pin_unavailable_reason() != ""


class TestTextRecognition:
    """Hide sensitive is live wherever the platform can read text, and
    greyed with what to do about it where it cannot."""

    def test_linux_reads_text_where_tesseract_is_installed(self, monkeypatch):
        monkeypatch.setattr(tesseract_ocr, "find_binary", lambda: "/usr/bin/tesseract")

        platform_impl = linux.LinuxPlatform()

        assert platform_impl.recognizes_text() is True
        assert platform_impl.text_recognition_unavailable_reason() == ""

    def test_linux_without_tesseract_says_what_to_install(self, monkeypatch):
        monkeypatch.setattr(tesseract_ocr, "find_binary", lambda: None)
        monkeypatch.setattr(packages, "_manager", "apt")

        platform_impl = linux.LinuxPlatform()

        assert platform_impl.recognizes_text() is False
        assert platform_impl.text_recognition_unavailable_reason() == (
            "Needs tesseract: sudo apt install tesseract-ocr"
        )

    def test_linux_hands_the_image_to_tesseract(self, monkeypatch):
        seen = []
        monkeypatch.setattr(
            tesseract_ocr, "recognize", lambda image: seen.append(image) or [["a line"]]
        )

        assert linux.LinuxPlatform().recognize_text("an image") == [["a line"]]
        assert seen == ["an image"]

    def test_a_platform_with_no_engine_does_not_blame_another_os(self):
        stub = darwin.DarwinPlatform()

        assert stub.recognizes_text() is False
        assert "Windows" not in stub.text_recognition_unavailable_reason()
        assert stub.text_recognition_unavailable_reason() != ""
        assert stub.recognize_text(None) == []


class TestRecordingTheCursorIsACapability:
    """Whether a recording can be asked to include the pointer is a platform
    question, so it is a pair on the seam -- can it, and if not, why not --
    rather than a branch in the chooser. Settings had the switch on every
    platform and it only ever reached GNOME.
    """

    def test_the_base_platform_says_no_and_says_why(self):
        assert Platform.records_cursor(object()) is False
        assert Platform.cursor_toggle_unavailable_reason(object())

    def test_linux_can_because_gnome_takes_a_draw_cursor_option(self):
        assert linux.LinuxPlatform().records_cursor() is True

    def test_windows_cannot_and_says_what_it_does_instead(self):
        windows_platform = windows.WindowsPlatform()

        assert windows_platform.records_cursor() is False
        # A reason a user can act on, not "unsupported": the pointer still
        # appears, it just isn't a choice.
        assert "records" in windows_platform.cursor_toggle_unavailable_reason()


class TestUpdatingItself:
    """Which file a build updates from, and how it applies it. Default is
    "this build does not update itself", so a platform with no answer keeps
    pointing at the release page rather than guessing.
    """

    def test_the_base_platform_updates_nothing(self):
        assert Platform.update_asset_name(object(), "1.2.0") is None
        assert Platform.install_update(object(), pathlib.Path("x.exe")) is False

    def test_a_pip_install_has_no_asset(self, monkeypatch):
        # `snipux --update` already upgrades it, and there is no file on the
        # release that would.
        monkeypatch.setattr(sys, "frozen", False, raising=False)

        assert windows.WindowsPlatform().update_asset_name("1.2.0") is None

    def test_an_installed_build_updates_from_the_installer(self, monkeypatch, tmp_path):
        exe = tmp_path / "snipux.exe"
        exe.write_text("")
        (tmp_path / "unins000.exe").write_text("")   # what the installer leaves
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(exe))

        assert windows.WindowsPlatform().update_asset_name("1.2.0") == "snipux-setup-1.2.0.exe"

    def test_a_build_run_from_anywhere_else_does_not_update_itself(
        self, monkeypatch, tmp_path
    ):
        # What an update replaces is the install, which this is not.
        exe = tmp_path / "snipux.exe"
        exe.write_text("")
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(exe))

        assert windows.WindowsPlatform().update_asset_name("1.2.0") is None

    def test_applying_runs_the_installer_silently_and_asks_it_to_relaunch(
        self, monkeypatch, tmp_path
    ):
        started = []
        monkeypatch.setattr(
            subprocess, "Popen",
            lambda command, **kwargs: started.append(command),
        )
        setup = tmp_path / "snipux-setup-1.2.0.exe"

        assert windows.WindowsPlatform().install_update(setup) is True

        command = started[0]
        assert command[0] == str(setup)
        # Silent because the user already agreed by clicking Update.
        assert "/SILENT" in command

    def test_an_installer_that_will_not_start_is_reported(self, monkeypatch, tmp_path, capsys):
        def refuse(command, **kwargs):
            raise OSError("access is denied")

        monkeypatch.setattr(subprocess, "Popen", refuse)

        assert windows.WindowsPlatform().install_update(tmp_path / "setup.exe") is False
        assert "could not start the update installer" in capsys.readouterr().out
