"""The notification with buttons, with the bus faked."""

import time
from queue import SimpleQueue

import pytest
from PySide6.QtCore import QCoreApplication, QThread
from PySide6.QtGui import QColor, QImage

from snipux import dbus, log, platform
from snipux.platform import linux
from snipux.platform.linux import action_notifications
from app_support import qapp  # noqa: F401
from conftest import REAL_LINUX_NOTIFY_WITH_ACTIONS

jeepney = pytest.importorskip("jeepney")

_INTERFACE = "org.freedesktop.Notifications"


def until(condition, seconds=10.0):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        QCoreApplication.processEvents()
        time.sleep(0.002)


def signal(member, signature, body):
    emitter = jeepney.DBusAddress("/org/freedesktop/Notifications", interface=_INTERFACE)
    return jeepney.new_signal(emitter, member, signature, body)


def clicked(sent_id, key):
    return signal("ActionInvoked", "us", (sent_id, key))


def closed(sent_id):
    return signal("NotificationClosed", "uu", (sent_id, 2))


class Server:
    """A notification server: every connection is one of these talking."""

    def __init__(self, capabilities=("body", "actions"), refuses=False):
        self.capabilities = list(capabilities)
        self.refuses = refuses
        self.connections = []

    def connect(self):
        connection = Connection(self, len(self.connections) + 1)
        self.connections.append(connection)
        return connection


class Connection:
    def __init__(self, server, sent_id):
        self.server, self.sent_id = server, sent_id
        self.notified = None
        self.closed = False
        self.signals = SimpleQueue()
        self.sock = self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True
        return False

    def send_and_get_reply(self, message, timeout=None):
        assert timeout
        member = message.header.fields[jeepney.HeaderFields.member]
        message.header.serial = 1
        if member == "GetCapabilities":
            return jeepney.new_method_return(message, "as", (self.server.capabilities,))
        if member == "Notify":
            if self.server.refuses:
                return jeepney.new_error(message, "org.freedesktop.DBus.Error.ServiceUnknown")
            self.notified = message.body
            return jeepney.new_method_return(message, "u", (self.sent_id,))
        return jeepney.new_method_return(message)

    def receive(self):
        message = self.signals.get(timeout=10)
        if message is None:
            raise ConnectionResetError
        return message

    def shutdown(self, how):
        self.signals.put(None)


@pytest.fixture
def server(qapp, monkeypatch):
    server = Server()
    monkeypatch.setattr(dbus, "open_dbus_connection", server.connect)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/nowhere")
    yield server
    for connection in server.connections:
        connection.signals.put(None)
    until(lambda: not action_notifications._open)


def picture(width=800, height=400):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("#ff0000"))
    return image


def show(actions=(("default", "Edit"), ("save", "Save"))):
    chosen, failed = [], []

    def on_action(key):
        assert QThread.currentThread() is QCoreApplication.instance().thread()
        chosen.append(key)

    notification = platform.ActionNotification("Screenshot copied", "a<b>", picture(), actions)
    assert REAL_LINUX_NOTIFY_WITH_ACTIONS(
        linux.LinuxPlatform(), notification, on_action, lambda: failed.append(True)
    )
    return chosen, failed


def sent(server, index=0):
    until(lambda: len(server.connections) > index and server.connections[index].notified)
    return server.connections[index]


def finished(connection):
    until(lambda: connection.closed and not action_notifications._open)


def test_it_carries_the_buttons_and_the_picture(server):
    show()
    connection = sent(server)

    app, _, _, title, body, actions, hints, _ = connection.notified
    assert (app, title, body) == ("Snipux", "Screenshot copied", "a&lt;b&gt;")
    assert actions == ["default", "Edit", "save", "Save"]
    signature, (width, height, stride, alpha, bits, channels, pixels) = hints["image-data"]
    assert signature == "(iiibiiay)"
    assert (width, height, alpha, bits, channels) == (256, 128, True, 8, 4)
    assert len(pixels) == stride * height
    assert pixels[:4] == bytes((255, 0, 0, 255))


def test_what_is_clicked_arrives_on_the_ui_thread(server):
    chosen, failed = show()
    connection = sent(server)

    connection.signals.put(clicked(connection.sent_id, "save"))
    finished(connection)

    until(lambda: chosen)
    assert chosen == ["save"] and failed == []


def test_another_notifications_click_is_not_ours(server):
    chosen, _ = show()
    connection = sent(server)

    connection.signals.put(clicked(99, "save"))
    connection.signals.put(clicked(connection.sent_id, "default"))
    finished(connection)

    until(lambda: chosen)
    assert chosen == ["default"]


def test_closing_it_ends_the_listening(server):
    chosen, failed = show()
    connection = sent(server)

    connection.signals.put(closed(connection.sent_id))
    finished(connection)

    assert chosen == [] and failed == []


def test_a_server_without_buttons_just_gets_the_notification(server):
    server.capabilities = ["body"]

    chosen, failed = show()
    connection = sent(server)
    finished(connection)

    assert connection.notified[5] == []
    assert "image-data" in connection.notified[6]
    assert chosen == [] and failed == []


def test_one_that_cannot_be_shown_is_said_another_way(server, monkeypatch):
    noted = []
    monkeypatch.setattr(log, "note", noted.append)
    server.refuses = True

    chosen, failed = show()

    until(lambda: failed)
    assert chosen == [] and len(noted) == 1


def test_only_recent_ones_are_listened_to(server):
    shown = []
    for index in range(action_notifications._MOST_OPEN + 1):
        shown.append(show())
        sent(server, index)

    oldest = server.connections[0]
    until(lambda: oldest.closed)

    assert len(action_notifications._open) == action_notifications._MOST_OPEN
    assert not any(c.closed for c in server.connections[1:])
    assert shown[0] == ([], [])


def test_with_no_session_bus_it_says_so(qapp, monkeypatch):
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    notification = platform.ActionNotification("t", "b", picture(), ())

    assert not REAL_LINUX_NOTIFY_WITH_ACTIONS(
        linux.LinuxPlatform(), notification, print, print
    )
