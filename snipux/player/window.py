"""The player's window: its parts, put together."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImage
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from ..annotate import AnnotationTools
from ..design import tokens
from ..marks import MarkStore
from ..shapes import CloseUp
from ..winchrome import EmptyState, WinWindow
from .canvas import VideoCanvas
from .closeups.adding import AddingCloseUps
from .edit import Edit
from .exporting import Exporting
from .footer import PlayerFooter
from .hiding import HidingSensitive
from .keys import handle_key
from .marktimes import MarkTimes
from .menus import PlayerMenus
from .opening import Opening
from .overlays import Overlays
from .playback import Playback
from .probes import Probes
from .readouts import PendingLabel, status_text, title_detail, unplayable_reason
from .shortening import Shortening
from .silence import CuttingSilence
from .timeline import TimelinePanel
from .trimming import Trimming
from .trimsteps import TrimHistory
from ..i18n import tr

_M = tokens.PlayerMetric


class PlayerWindow(AnnotationTools, WinWindow):
    """The window a recording opens into.

    With no `path` it is the video editor opened on its own (`snipux
    --video-editor`): an empty state where the picture and timeline go,
    until Open… or a dropped file gives it a recording.
    """

    exported = Signal(str)
    # Anything but a recording dropped on this window -- an image, most
    # likely: the controller decides where it goes. Unconnected, the drop
    # is refused here.
    otherEditorRequested = Signal(object)
    # The first frame of a recording is on screen.
    pictureReady = Signal()

    def __init__(
        self,
        path: str | Path | None = None,
        parent: QWidget | None = None,
        *,
        autoplay: bool = False,
    ):
        path = Path(path) if path is not None else None
        super().__init__(
            path.name if path is not None else tr("Video Editor"),
            size=_M.WINDOW_MIN,
            parent=parent,
        )
        self.setMinimumSize(*_M.WINDOW_MIN)
        self._store = MarkStore(self)
        self.canvas = self._canvas = VideoCanvas(self._store)
        self.edit = Edit(path, self._store, self.canvas.crop, self)
        self.state = self.edit.trim
        self._build_body()
        self._build_player()
        self._build_tools()
        self._build_parts()
        self._connect_parts()
        self._store.changed.connect(self._on_marks_changed)
        # A recording dropped anywhere on the window opens in it.
        self.setAcceptDrops(True)
        if path is not None:
            self._load(path, autoplay=autoplay)
        else:
            self._show_video_page(False)
            self._sync_all()

    # -- construction ---------------------------------------------------

    def _build_body(self) -> None:
        outer = QVBoxLayout(self.body)
        outer.setContentsMargins(0, 0, 0, 0)
        self._pages = QStackedWidget()
        outer.addWidget(self._pages)
        self._empty = EmptyState(
            "camcorder",
            tr("Open a recording to trim"),
            tr("Play it back, cut the start and the end, drop the sound, and export it."),
        )
        self._empty.openRequested.connect(self.choose_file)
        self._pages.addWidget(self._empty)

        self._editor = QWidget()
        self._pages.addWidget(self._editor)
        column = QVBoxLayout(self._editor)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.canvas, 1)
        self.overlays = Overlays(self.canvas)
        self.transport = self.overlays.transport
        self.panel = TimelinePanel(self.state)
        self.rail = self.panel.rail
        column.addWidget(self.panel)

    def _build_player(self) -> None:
        row = self.title_bar.layout()
        self.pending_label = PendingLabel()
        row.insertWidget(row.count() - 4, self.pending_label)
        self.footer_bar = PlayerFooter(self)
        self.status = self.footer_bar.status

    def _build_parts(self) -> None:
        self.playback = Playback(self.state, self.canvas, self)
        self.probes = Probes(self.rail, self)
        self.trim_history = TrimHistory(self.state, self._store, self)
        self.trimming = Trimming(
            self.state, self.canvas, self.panel, self.trim_history, self
        )
        self.silence = CuttingSilence(self.edit, self.playback, self.trim_history, self)
        self.mark_times = MarkTimes(self.edit, self.canvas, self.panel, self)
        self.close_ups = AddingCloseUps(self.edit, self.canvas, self)
        self.hiding = HidingSensitive(
            self.edit, self.canvas, self.panel.hide_button, self.status, self
        )
        self.exporting = Exporting(
            self.edit, self.canvas, self.playback, self.crop_mode, self.status,
            self.close_ups, self.hiding, self
        )
        self.menus = PlayerMenus(
            self.edit, self.playback, self.exporting, self.close_ups,
            clicks_button=self.panel.clicks_button,
            speed_button=self.transport.speed_button,
            export_button=self.footer_bar.export_button,
            parent=self,
        )
        self.shortening = Shortening(
            self.trimming, self.silence, self.menus, self.panel, self
        )
        self.opening = Opening(
            self, self._empty, self.edit, self.exporting, self.status
        )

    def _connect_parts(self) -> None:
        self._connect_playback()
        self._connect_edit()
        self._connect_footer()

    def _connect_playback(self) -> None:
        self.canvas.clicked.connect(self.toggle_play)
        self.canvas.drawingStarted.connect(self.playback.pause)
        self.canvas.resized.connect(self._place_overlays)
        transport, playback = self.transport, self.playback
        transport.play_toggled.connect(self.toggle_play)
        transport.stepped.connect(playback.step)
        transport.mute_toggled.connect(self.toggle_mute)
        transport.loop_toggled.connect(playback.toggle_loop)
        transport.speed_requested.connect(self.menus.open_speed)
        self.rail.scrubbed.connect(self._on_scrubbed)
        playback.opened.connect(self._start_probes)
        playback.lengthChanged.connect(self._sync_all)
        playback.sizeChanged.connect(self._on_size)
        playback.moved.connect(self._on_moved)
        playback.stateChanged.connect(self._sync_transport)
        playback.pictureReady.connect(self.pictureReady)
        playback.failed.connect(self._on_unplayable)

    def _connect_edit(self) -> None:
        self.edit.changed.connect(self._on_edit_changed)
        self.rail.trim_changed.connect(self._on_trim_changed)
        self.trimming.changed.connect(self._on_trim_changed)
        self.trimming.refused.connect(self._refuse)
        self.trimming.said.connect(self._say_done)
        self.silence.changed.connect(self._on_trim_changed)
        self.silence.said.connect(self._say_done)
        self.silence.refused.connect(self._refuse)
        self.trim_history.restored.connect(self._on_trim_changed)
        self.panel.close_up_button.clicked.connect(self.close_up_here)
        self.panel.clicks_button.clicked.connect(self.menus.open_clicks)
        self.close_ups.said.connect(self._say_done)
        self.crop_mode.changed.connect(self.edit.touch)
        self.exporting.starting.connect(self.menus.close)
        self.exporting.written.connect(self._sync_chrome)
        self.exporting.exported.connect(self.exported)

    def _connect_footer(self) -> None:
        footer = self.footer_bar
        self.status.expired.connect(self._sync_chrome)
        self.status.pathClicked.connect(self.show_in_folder)
        footer.open_button.clicked.connect(self.choose_file)
        footer.copy_button.clicked.connect(self.exporting.copy_file)
        footer.folder_button.clicked.connect(self.show_in_folder)
        footer.export_button.triggered.connect(self.exporting.run)
        footer.export_button.menu_requested.connect(self.menus.open_export)
        self.menus.formatChosen.connect(self._sync_chrome)
        self.opening.accepted.connect(self._on_accepted)

    # -- the recording ---------------------------------------------------

    def _load(self, path: Path, *, autoplay: bool = False) -> None:
        """Point the whole window at `path`, from a clean slate: no trim,
        sound on, no thumbnails or waveform left from the last file. Loop
        and speed are how the user likes to watch, so they stay.
        """
        self.playback.stop()
        self.probes.drop()
        self.hiding.cancel()
        self.hiding.offer()
        self.edit.open(path)
        self.trimming.cancel_cut()
        self.silence.forget()
        self.playback.set_muted(False)
        self.rail.clear()
        self._clear_picture()
        self.edit.start_over()
        self.exporting.forget_copy()
        self.set_title(path.name)
        self._show_video_page(True)
        self.playback.load(path, autoplay=autoplay)
        self.status.show_path(self.edit.shown_path)
        self._sync_all()

    def _clear_picture(self) -> None:
        self._put_tools_away()
        self.canvas.clear()
        self._store.reset()
        self.canvas.set_tool(None)
        self._bar.set_active_tool(None)
        self.overlays.zoom_badge.set_zoom(100)

    def _start_probes(self) -> None:
        self.probes.start(self.edit, has_sound=self.playback.has_sound())

    def _show_video_page(self, has_video: bool) -> None:
        self._pages.setCurrentWidget(self._editor if has_video else self._empty)
        self.footer_bar.offer(has_video, has_file=has_video)
        self.pending_label.setVisible(has_video)
        # Before the bars are placed, for it takes its height from the canvas
        # they are over.
        self.rail.set_lane(has_video)
        self._set_annotating(has_video)

    def _on_unplayable(self, message: str) -> None:
        # Without this a file Qt cannot play is a black frame and silence,
        # which reads as a broken window rather than a broken file.
        self.status.say(unplayable_reason(self.edit, message), ok=False)
        self._put_tools_away()
        # An export or a copy would only hand on the same broken file. Show
        # in Folder stays, to go and delete it.
        self.footer_bar.offer(False, has_file=True)

    # -- for whoever opened it -------------------------------------------

    @property
    def path(self) -> Path | None:
        return self.edit.path

    @property
    def is_empty(self) -> bool:
        """Opened on its own, with no recording loaded into it yet."""
        return self.path is None

    @property
    def has_unsaved_work(self) -> bool:
        """An edit that was never exported, or one still being exported."""
        return self.path is not None and (not self.edit.saved or self.is_exporting)

    @property
    def is_exporting(self) -> bool:
        return self.exporting.busy

    def discard_unsaved_work(self) -> None:
        self.edit.saved = True
        self.cancel_export()

    def cancel_export(self) -> None:
        self.exporting.cancel()

    @property
    def document_path(self) -> Path | None:
        return self.path

    def document_thumbnail(self) -> QImage | None:
        """The frame on screen, once one has been decoded."""
        return self.canvas.current_frame()

    def embed(self, parent: QWidget) -> None:
        super().embed(parent)
        # The host has the one Open….
        self.footer_bar.open_button.hide()

    def pause(self) -> None:
        self.playback.pause()

    # -- commands --------------------------------------------------------

    def toggle_play(self) -> None:
        self.menus.close()
        if isinstance(self.canvas.selected, CloseUp):
            # Its frame is of a picture that is about to fill the canvas.
            self.canvas.selection.select(None)
        self.playback.toggle()

    def toggle_mute(self) -> None:
        self.edit.muted = muted = not self.edit.muted
        # The monitor follows the export decision so what you hear matches
        # what you would get -- but the *decision* is about the track, and
        # that is what the exporter reads.
        self.playback.set_muted(muted)
        self.rail.set_muted(muted)
        self.edit.touch()
        self._sync_transport()

    def show_in_folder(self) -> None:
        folder = self.edit.shown_path.parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def close_up_here(self) -> None:
        self.playback.pause()
        self.close_ups.add_here()

    def _say_done(self, what: str) -> None:
        self.status.report(what, ok=True)

    def _refuse(self, why: str) -> None:
        self.status.report(why, ok=False)

    # -- what has happened -----------------------------------------------

    def _on_edit_changed(self) -> None:
        self.status.show_path(self.edit.shown_path)
        self._sync_chrome()

    def _on_trim_changed(self) -> None:
        self.edit.touch()
        self.rail.sync()
        self._sync_all()

    def _on_marks_changed(self) -> None:
        self.edit.touch()
        self._sync_mark_times()

    def _follow_selection(self) -> None:
        super()._follow_selection()
        if self.canvas.selected is not None:
            # When it shows is told by the frame on screen.
            self.playback.pause()
        self._sync_mark_times()

    def _on_size(self) -> None:
        self._sync_chrome()
        self._sync_readout()

    def _on_moved(self) -> None:
        self.rail.sync()
        self._sync_transport()

    def _on_scrubbed(self, seconds: float) -> None:
        self.playback.scrub(seconds)
        self._sync_transport()

    def _make_way_for_crop(self) -> None:
        super()._make_way_for_crop()
        self.menus.close()
        self.trimming.cancel_cut()
        self.playback.pause()

    def _on_crop_switched(self) -> None:
        super()._on_crop_switched()
        self._sync_mark_times()

    # -- keeping every readout saying the same thing ---------------------

    def _sync_all(self) -> None:
        self._sync_chrome()
        self._sync_transport()
        self._sync_readout()
        # Those past its end are not in it, and only now is its end known.
        self.panel.clicks_button.offer(bool(self.close_ups.taps))
        self.rail.sync()
        self._place_overlays()

    def _sync_chrome(self) -> None:
        if self.path is None:
            self.set_detail("")
            self.status.say_plainly(tr("No recording open"))
            return
        self.set_detail(title_detail(self.edit, self.canvas.kept_size))
        self.pending_label.show_edit(self.edit)
        self.status.say(status_text(self.edit), ok=self.edit.saved)
        self.footer_bar.export_button.set_format(self.exporting.format)

    def _sync_transport(self) -> None:
        transport, trim = self.transport, self.state
        playing = self.playback.is_playing()
        transport.show_playing(playing)
        self.canvas.set_paused(not playing)
        # Position *within the trim range* over the trimmed duration, both in
        # output time: what you see is what you will get, so the numbers
        # describe the clip being made rather than the file it came from.
        transport.show_time(trim.within(trim.position), trim.length)
        transport.show_muted(self.edit.muted)
        transport.show_looping(self.playback.looping)
        transport.show_speed(self.playback.speed)
        transport.adjustSize()
        self._place_overlays()

    def _sync_readout(self) -> None:
        self.panel.readout.set_state(self.state, self.canvas.selected)
        self.panel.reset_button.set_muted_look(not self.state.trimmed)

    def _sync_mark_times(self) -> None:
        self.mark_times.sync()
        self._sync_readout()

    # -- drawing on it ---------------------------------------------------

    def _copy_document(self) -> None:
        self.exporting.copy_file()

    def _save_document(self) -> None:
        self.exporting.run()

    def _tools_floor(self) -> float:
        return self.transport.y()

    def _place_overlays(self) -> None:
        self.overlays.place()
        if not hasattr(self, "_bar"):
            return              # a resize can arrive before the tools are built
        self._place_bar()
        self.hint.sync()
        for widget in (self._bar, self.crop_bar, self.hint.strip, self.styling.popover,
                       self._toast, *self.bar_menus.families.values()):
            widget.raise_()

    # -- opening another file ---------------------------------------------

    def choose_file(self) -> None:
        """Open… and Ctrl+O: pick a recording and load it into this window."""
        self.opening.choose()

    def open_path(self, path: Path) -> None:
        """Load `path` in place of the recording this window shows, unless
        there is something to lose by it."""
        self.opening.open(path)

    def _on_accepted(self, path: Path) -> None:
        self.menus.close()
        self._load(path)

    # -- events ----------------------------------------------------------

    def keyPressEvent(self, event) -> None:
        if handle_key(self, event):
            event.accept()
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._hide_menus()
        self._place_overlays()
        self.status.fit()

    def closeEvent(self, event) -> None:
        # The trim lives nowhere but this window, so closing over one that
        # was never exported asks first -- as opening another file does.
        if self.has_unsaved_work and not self.opening.confirm_discard():
            event.ignore()
            return
        self.cancel_export()
        self.hiding.cancel()
        # Stopped explicitly: a QMediaPlayer left playing keeps its decoder
        # and its audio device alive after the window is gone.
        self.playback.stop()
        self.menus.close()
        super().closeEvent(event)

    def dragEnterEvent(self, event) -> None:
        self.opening.drag_enter(event)

    def dragLeaveEvent(self, event) -> None:
        self.opening.drag_leave()

    def dropEvent(self, event) -> None:
        self.opening.drop(event)
