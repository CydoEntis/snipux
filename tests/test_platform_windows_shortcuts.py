"""Writing a Windows shortcut and its icon (SNX-92).

`create_shortcut` (the COM `IShellLinkW`/`IPersistFile` call) is faked at the
vtable itself (`_FakeShellLinkCom`), the COM counterpart of the hotkey tests'
`FakeUser32Hotkey`.
"""

import ctypes
from pathlib import Path
from types import SimpleNamespace

from snipux import setup_desktop
from snipux.platform import windows
from snipux.platform.windows import com, shell_link, shortcuts


class TestGuid:
    """`_guid()` -- the one piece of `create_shortcut` that has nothing to
    do with COM itself, exercised directly rather than only indirectly
    through a real/faked `CoCreateInstance` call.
    """

    def test_parses_a_clsid_literal_into_its_fields(self):
        # CLSID_ShellLink, byte for byte against shobjidl_core.h.
        guid = com.guid("{00021401-0000-0000-C000-000000000046}")

        assert guid.data1 == 0x00021401
        assert guid.data2 == 0x0000
        assert guid.data3 == 0x0000
        assert bytes(guid.data4) == bytes.fromhex("C000000000000046")


class _FakeShellLinkCom:
    """A COM object built as an actual vtable-shaped block of function
    pointers (`ctypes` callback trampolines into this object's own
    methods), not a plain Python double -- `create_shortcut` talks to it
    exactly the way it would talk to the real `IShellLinkW`/`IPersistFile`:
    by reading `interface[0][index]` and calling through it
    (`com.com_call`). Faking it at that level is what proves
    `create_shortcut`'s vtable slot indices are the real COM layout and
    not off by one, the same reason test_capture.py's `_FakeUser32Windows`
    replaces `EnumWindows` itself rather than mocking
    `WindowsWindowGeometryProvider.list_windows`.

    `fail_save` simulates `IPersistFile.Save` itself failing (e.g. a
    read-only Start Menu folder) -- every call up to that point still
    succeeds, matching what a real HRESULT failure there looks like.
    """

    _HRESULT = ctypes.c_long

    def __init__(self, fail_save=False, has_property_store=True):
        self.app_id = None
        self.committed = False
        self._has_property_store = has_property_store
        self.path = None
        self.description = None
        self.icon_location = None
        self.arguments = None
        self.saved_to = None
        self.released = []
        self._fail_save = fail_save
        self._keepalive = []  # ctypes callback trampolines must outlive the calls
        self.shell_link = self._build_shell_link_vtable()
        self.persist_file = self._build_persist_file_vtable()
        self.property_store = self._build_property_store_vtable()

    def _vtable(self, size, slots):
        entries = [0] * size
        for index, func in slots.items():
            self._keepalive.append(func)
            entries[index] = ctypes.cast(func, ctypes.c_void_p).value
        vtable_array = (ctypes.c_void_p * size)(*entries)
        instance = (ctypes.c_void_p * 1)(ctypes.cast(vtable_array, ctypes.c_void_p))
        self._keepalive.extend([vtable_array, instance])
        return ctypes.cast(instance, ctypes.c_void_p)

    def _build_shell_link_vtable(self):
        # ctypes.CFUNCTYPE, not the real stdcall ctypes.WINFUNCTYPE: the
        # latter is only defined under sys.platform == "win32" in the
        # stdlib itself, so building this vtable with it would blow up
        # constructing the fake before a test ever reaches
        # _patch_windows_com() to patch anything -- and _patch_windows_com()
        # already points ctypes.WINFUNCTYPE at ctypes.CFUNCTYPE for
        # every platform, so _create_shortcut() calls back into these slots
        # with the same convention they were built with either way.
        def query_interface(_this, riid, out):
            # Answer by IID, as the real object does: `create_shortcut`
            # asks for two different interfaces on it.
            guid = ctypes.cast(riid, ctypes.POINTER(com.GUID))[0]
            asked = bytes(guid)
            if asked == bytes(com.guid(shell_link._IID_IPERSISTFILE)):
                found = self.persist_file
            elif asked == bytes(com.guid(shell_link._IID_IPROPERTYSTORE)) and self._has_property_store:
                found = self.property_store
            else:
                return ctypes.c_long(0x80004002).value  # E_NOINTERFACE
            ctypes.cast(out, ctypes.POINTER(ctypes.c_void_p))[0] = found.value
            return 0

        def release(_this):
            self.released.append("shell_link")
            return 0

        def set_description(_this, text):
            self.description = text
            return 0

        def set_icon_location(_this, path, index):
            self.icon_location = (path, index)
            return 0

        def set_path(_this, path):
            self.path = path
            return 0

        def set_arguments(_this, text):
            self.arguments = text
            return 0

        return self._vtable(
            21,
            {
                0: ctypes.CFUNCTYPE(
                    self._HRESULT, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
                )(query_interface),
                2: ctypes.CFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(release),
                7: ctypes.CFUNCTYPE(self._HRESULT, ctypes.c_void_p, ctypes.c_wchar_p)(
                    set_description
                ),
                17: ctypes.CFUNCTYPE(
                    self._HRESULT, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int
                )(set_icon_location),
                11: ctypes.CFUNCTYPE(self._HRESULT, ctypes.c_void_p, ctypes.c_wchar_p)(
                    set_arguments
                ),
                20: ctypes.CFUNCTYPE(self._HRESULT, ctypes.c_void_p, ctypes.c_wchar_p)(set_path),
            },
        )

    def _build_persist_file_vtable(self):
        def release(_this):
            self.released.append("persist_file")
            return 0

        def save(_this, filename, _remember):
            if self._fail_save:
                return 1  # a failing HRESULT
            self.saved_to = filename
            return 0

        return self._vtable(
            9,
            {
                2: ctypes.CFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(release),
                6: ctypes.CFUNCTYPE(
                    self._HRESULT, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int
                )(save),
            },
        )


    def _build_property_store_vtable(self):
        def release(_this):
            self.released.append("property_store")
            return 0

        def set_value(_this, key_ptr, value_ptr):
            key = ctypes.cast(key_ptr, ctypes.POINTER(shell_link.PropertyKey))[0]
            value = ctypes.cast(value_ptr, ctypes.POINTER(shell_link.PropVariant))[0]
            fmtid, pid = shell_link._PKEY_APP_USER_MODEL_ID
            if bytes(key.fmtid) == bytes(com.guid(fmtid)) and key.pid == pid:
                assert value.vt == shell_link._VT_LPWSTR
                self.app_id = value.pwszVal
            return 0

        def commit(_this):
            self.committed = True
            return 0

        return self._vtable(
            8,
            {
                2: ctypes.CFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(release),
                6: ctypes.CFUNCTYPE(
                    self._HRESULT, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p
                )(set_value),
                7: ctypes.CFUNCTYPE(self._HRESULT, ctypes.c_void_p)(commit),
            },
        )


def _patch_windows_com(monkeypatch, fake=None, *, cocreate_hresult=0):
    """Points `ctypes.windll.ole32` at a fake `CoCreateInstance`
    that hands back `fake.shell_link` (a real vtable-shaped COM double --
    see `_FakeShellLinkCom`) -- the COM counterpart of
    `patch_windows_hotkey_dll`. Also stands `ctypes.WINFUNCTYPE` in for
    `ctypes.WINFUNCTYPE` off Windows, the same substitution
    test_capture.py's `_patch_windows_geometry_dll` already makes for the
    same reason: the real one only exists under `sys.platform == "win32"`,
    and `ctypes.CFUNCTYPE` builds the same kind of callable trampoline
    without ever crossing into real Win32 code.
    """

    def co_create_instance(_clsid, _outer, _clsctx, _iid, out):
        if cocreate_hresult != 0:
            return cocreate_hresult
        ctypes.cast(out, ctypes.POINTER(ctypes.c_void_p))[0] = fake.shell_link.value
        return 0

    ole32 = SimpleNamespace(
        CoInitialize=lambda _reserved: 0,
        CoUninitialize=lambda: None,
        CoCreateInstance=co_create_instance,
    )
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(ole32=ole32), raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)


class TestShortcutAppId:
    """The shortcuts carry the process's AppUserModelID, so the taskbar
    shows one Snipux with its own icon, not a Python one beside it."""

    def test_the_shortcut_is_stamped_with_snipuxs_app_id(self, monkeypatch):
        fake = _FakeShellLinkCom()
        _patch_windows_com(monkeypatch, fake)

        shell_link.create_shortcut(Path("C:/x/snipux.lnk"), Path("C:/x/snipux.exe"))

        assert fake.app_id == shell_link.APP_USER_MODEL_ID
        assert fake.committed
        assert "property_store" in fake.released

    def test_a_shell_without_a_property_store_still_saves_the_shortcut(self, monkeypatch):
        fake = _FakeShellLinkCom(has_property_store=False)
        _patch_windows_com(monkeypatch, fake)

        result = shell_link.create_shortcut(Path("C:/x/snipux.lnk"), Path("C:/x/snipux.exe"))

        assert result is True
        assert fake.app_id is None
        assert fake.saved_to is not None


class TestAppIdentity:
    def test_windows_names_the_process_before_any_window(self, monkeypatch):
        calls = []
        shell32 = SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=lambda app_id: calls.append(app_id))
        monkeypatch.setattr(ctypes, "windll", SimpleNamespace(shell32=shell32), raising=False)

        windows.WindowsPlatform().set_app_identity()

        assert calls == [shell_link.APP_USER_MODEL_ID]

    def test_a_refused_identity_is_not_an_error(self, monkeypatch):
        monkeypatch.setattr(ctypes, "windll", SimpleNamespace(), raising=False)

        windows.WindowsPlatform().set_app_identity()


class TestCreateShortcut:
    """AC: the Start Menu/Startup entries are real `.lnk` shortcuts, built
    through COM (`IShellLinkW`/`IPersistFile`) rather than a `.cmd` or bare
    copy of the executable -- `create_shortcut` is the one place that
    happens.
    """

    def test_writes_the_target_description_and_icon_then_saves(self, monkeypatch):
        fake = _FakeShellLinkCom()
        _patch_windows_com(monkeypatch, fake)
        lnk_path = Path("C:/Users/x/snipux.lnk")
        target = Path("C:/Program Files/snipux/snipux.exe")
        icon_path = Path("C:/Users/x/AppData/Local/snipux/snipux.ico")

        result = shell_link.create_shortcut(
            lnk_path, target, icon_path=icon_path, description="snipux"
        )

        assert result is True
        # str(), not the forward-slash literal above: _create_shortcut hands
        # COM whatever str(Path(...)) gives it, which is backslash-separated
        # on the real Windows this suite sometimes runs directly on.
        assert fake.path == str(target)
        assert fake.description == "snipux"
        assert fake.icon_location == (str(icon_path), 0)
        assert fake.saved_to == str(lnk_path)
        # Every interface released, not just the one _create_shortcut asked
        # CoCreateInstance for -- a leaked COM reference on every --setup
        # run is exactly the kind of bug this fake exists to catch.
        assert fake.released == ["property_store", "persist_file", "shell_link"]

    def test_no_description_or_icon_skips_those_calls(self, monkeypatch):
        fake = _FakeShellLinkCom()
        _patch_windows_com(monkeypatch, fake)
        lnk_path = Path("C:/x/snipux.lnk")

        shell_link.create_shortcut(lnk_path, Path("C:/x/snipux.exe"))

        assert fake.description is None
        assert fake.icon_location is None
        assert fake.arguments is None
        assert fake.saved_to == str(lnk_path)

    def test_arguments_are_written_into_the_shortcut(self, monkeypatch):
        fake = _FakeShellLinkCom()
        _patch_windows_com(monkeypatch, fake)

        shell_link.create_shortcut(
            Path("C:/x/Snipux Editor.lnk"), Path("C:/x/snipuxw.exe"), arguments="--editor"
        )

        assert fake.arguments == "--editor"

    def test_a_cocreateinstance_failure_is_reported_as_false_not_raised(self, monkeypatch):
        _patch_windows_com(monkeypatch, cocreate_hresult=1)  # a failing HRESULT

        result = shell_link.create_shortcut(Path("C:/x/snipux.lnk"), Path("C:/x/snipux.exe"))

        assert result is False

    def test_a_save_failure_is_reported_as_false_not_raised(self, monkeypatch):
        fake = _FakeShellLinkCom(fail_save=True)
        _patch_windows_com(monkeypatch, fake)

        result = shell_link.create_shortcut(Path("C:/x/snipux.lnk"), Path("C:/x/snipux.exe"))

        assert result is False
        # Still released, even on failure -- a leak on the failure path
        # would be worse than one on the happy path, since a broken
        # shortcut is exactly when --setup is likely to be run again.
        assert fake.released == ["property_store", "persist_file", "shell_link"]


class TestWriteAndRemoveIcon:
    """`write_icon`/`_remove_icon` -- the Windows analogue of
    `setup_desktop.install_icons`/`remove_icons`, minus the multi-size
    hicolor layout: Windows gets one `.ico` file built from all the
    vendored sizes at once (`setup_desktop.render_ico`).
    """

    def test_writes_the_rendered_ico(self, monkeypatch, tmp_path):
        monkeypatch.setattr(setup_desktop, "render_ico", lambda: b"fake-ico-bytes")
        icon_path = tmp_path / "snipux" / "snipux.ico"

        result = shortcuts.write_icon(icon_path)

        assert result is True
        assert icon_path.read_bytes() == b"fake-ico-bytes"

    def test_no_vendored_icon_is_a_note_not_a_failure(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(setup_desktop, "render_ico", lambda: None)

        result = shortcuts.write_icon(tmp_path / "snipux.ico")

        assert result is False
        assert "generic icon" in capsys.readouterr().out

    def test_removing_a_written_icon(self, tmp_path):
        icon_path = tmp_path / "snipux.ico"
        icon_path.write_bytes(b"x")

        assert shortcuts.remove_icon(icon_path) is True
        assert not icon_path.exists()

    def test_removing_a_missing_icon_is_harmless(self, tmp_path, capsys):
        result = shortcuts.remove_icon(tmp_path / "snipux.ico")

        assert result is True
        assert "nothing to remove" in capsys.readouterr().out
