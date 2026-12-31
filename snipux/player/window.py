"""The player's window: its parts, put together."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImage
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from ..annotate import AnnotationTools
from ..design import tokens
from ..history import cached_thumbnail
from ..marks import MarkStore
from ..shapes import CloseUp
from ..winchrome import EmptyState, WinWindow
from .canvas import VideoCanvas
from .closeups.adding import AddingCloseUps
from .drawingbar import DrawingBar
from .edit import Edit
from .effects import Effects
from .effects.wiring import EffectsWiring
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
from .tracks.wiring import TracksWiring
from .filmstrip import picture_of
from .readouts import say_where, status_text, title_detail, unplayable_reason
from .shortening import Shortening
from .silence import CuttingSilence
from .timeline import TimelinePanel
from .timeline.split import PictureSplit
from .trimming import Trimming
from .trimsteps import TrimHistory
from ..i18n import tr

_M = tokens.PlayerMetric


class PlayerWindow(DrawingBar, AnnotationTools, WinWindow):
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
    # `document_thumbnail` has one to give, or a better one.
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
        self.footer_bar = PlayerFooter(self)
        self.status = self.footer_bar.status
        self._build_tools()
        self._build_parts()
        self._build_effects()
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

        self.overlays = Overlays(self.canvas)
        self.panel = TimelinePanel(self.state)
        self.transport = self.panel.transport
        self.rail = self.panel.rail
        # The picture over the timeline, with the divider between them.
        self._editor = self.split = PictureSplit(self.canvas, self.panel)
        self._pages.addWidget(self._editor)

    def _build_parts(self) -> None:
        self.playback = Playback(self.state, self.canvas, self)
        self.probes = Probes(self.rail, self.edit, self.playback, self)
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
            self.edit, self.exporting, self.close_ups,
            export_button=self.footer_bar.export_button,
            show_in_folder=self.show_in_folder, parent=self,
        )
        self.shortening = Shortening(
            self.trimming, self.silence, self.menus, self.panel, self.close_ups,
            self.hiding, self,
        )
        self.opening = Opening(
            self, self._empty, self.edit, self.exporting, self.status
        )

    def _build_effects(self) -> None:
        self.effects = Effects(
            self.edit, self.canvas, self.trim_history, self.close_ups, self.mark_times, self
        )
        self.effects_ui = EffectsWiring(
            self.effects, self.panel, self.overlays.shelf, self.playback, self
        )
        self.tracks_ui = TracksWiring(
            self.edit, self.panel, self.effects, self.exporting, self
        )
        self.effects.trimmed.connect(self._on_trim_changed)
        self.effects.said.connect(self._on_effect_added)
        self.effects.refused.connect(self._refuse)
        # The picture's overlays move with the shelf.
        self.transport.effects_toggled.connect(self._place_overlays)
        self.panel.headers.add_button.clicked.connect(self._place_overlays)
        self.overlays.shelf.closed.connect(self._place_overlays)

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
        transport.loop_toggled.connect(playback.toggle_loop)
        transport.speed_requested.connect(playback.cycle_speed)
        transport.draw_toggled.connect(self.toggle_drawing)
        self.panel.headers.mute_button.clicked.connect(self.toggle_mute)
        self.hiding.busyChanged.connect(self.panel.show_checking)
        self.rail.scrubbed.connect(self._on_scrubbed)
        playback.lengthChanged.connect(self._sync_all)
        playback.sizeChanged.connect(self._on_size)
        playback.moved.connect(self._on_moved)
        playback.stateChanged.connect(self._sync_transport)
        playback.pictureReady.connect(self.pictureReady)
        self.probes.filmed.connect(self.pictureReady)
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
        self.close_ups.said.connect(self._say_done)
        self.crop_mode.changed.connect(self.edit.touch)
        self.exporting.starting.connect(self.menus.close)
        self.exporting.written.connect(self._sync_chrome)
        self.exporting.exported.connect(self.exported)

    def _connect_footer(self) -> None:
        footer = self.footer_bar
        self.status.expired.connect(self._sync_chrome)
        self.status.pathClicked.connect(self.show_in_folder)
        self.status.stopClicked.connect(self._stop_export)
        footer.open_button.clicked.connect(self.choose_file)
        footer.copy_button.clicked.connect(self.exporting.copy_file)
        footer.export_button.triggered.connect(self.exporting.run)
        footer.export_button.menu_requested.connect(self.menus.open_export)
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
        self.effects.select(None)
        self.tracks_ui.reset()
        self.effects_ui.close_shelf()
        self._clear_picture()
        self.edit.start_over()
        self.exporting.forget_copy()
        self.set_title(path.name)
        self._show_video_page(True)
        self.canvas.show_meanwhile(cached_thumbnail(path))
        self.playback.load(path, autoplay=autoplay)
        self.status.show_path(self.edit.shown_path)
        self._sync_all()

    def _clear_picture(self) -> None:
        self._put_tools_away()
        self.canvas.clear()
        self._store.reset()
        self.canvas.set_tool(None)
        self._bar.set_active_tool(None)

    def _show_video_page(self, has_video: bool) -> None:
        self._pages.setCurrentWidget(self._editor if has_video else self._empty)
        self.footer_bar.offer(has_video)
        self._set_annotating(has_video)

    def _on_unplayable(self, message: str) -> None:
        # Without this a file Qt cannot play is a black frame and silence,
        # which reads as a broken window rather than a broken file.
        self.status.say(unplayable_reason(self.edit, message), ok=False)
        self._put_tools_away()
        # An export or a copy would only hand on the same broken file. The
        # path in the footer stays, to go and delete it.
        self.footer_bar.offer(False)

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

    def _stop_export(self) -> None:
        self.cancel_export()
        self._sync_chrome()

    @property
    def document_path(self) -> Path | None:
        return self.path

    def document_thumbnail(self) -> QImage | None:
        """The frame on screen, once one has been decoded, or one from
        further on while that is black."""
        return picture_of(self.canvas.current_frame(), self.rail.film)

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
        where = self.status.outcome
        folder = (where.path if where else self.edit.shown_path).parent
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def close_up_here(self) -> None:
        self.playback.pause()
        self.close_ups.add_here()

    def _on_effect_added(self, what: str) -> None:
        self._sync_effects()
        self._show_toast("check", what)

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
        self._sync_effects()

    def _follow_selection(self) -> None:
        super()._follow_selection()
        if self.canvas.selected is not None:
            # When it shows is told by the frame on screen.
            self.playback.pause()
            self.effects.let_go_of_trim()
        self._sync_effects()

    def _on_size(self) -> None:
        self._sync_chrome()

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
        self._sync_effects()

    # -- keeping every readout saying the same thing ---------------------

    def _sync_all(self) -> None:
        self._sync_chrome()
        self._sync_transport()
        self.rail.sync()
        self.panel.sync()
        self._sync_effects()
        self._place_overlays()

    def _sync_chrome(self) -> None:
        if self.path is None:
            self.set_detail("")
            self.status.say_plainly(tr("No recording open"))
            return
        self.set_detail(title_detail(self.edit, self.canvas.kept_size))
        self.status.say(status_text(self.edit), ok=self.edit.saved)
        say_where(self.status, self.edit, self.exporting.format)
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
        transport.show_looping(self.playback.looping)
        transport.show_speed(self.playback.speed)
        self.panel.headers.show_muted(self.edit.muted)

    def _sync_effects(self) -> None:
        # The store reports a change while the window is still being built.
        if hasattr(self, "effects_ui"):
            self.effects_ui.sync()

    # -- drawing on it ---------------------------------------------------

    def _copy_document(self) -> None:
        self.exporting.copy_file()

    def _save_document(self) -> None:
        self.exporting.run()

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
