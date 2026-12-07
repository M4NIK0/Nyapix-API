"""
Shows a content in full: image at full resolution, video streamed by chunks, audio (or videos uploaded before
streaming support) downloaded to a temporary file then played.
"""
import atexit
import logging
import os
import re
import shutil
import tempfile

from PySide6.QtCore import QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QProgressBar, QScrollArea, QSizePolicy, QSlider, QStackedWidget,
                               QStyle, QToolButton, QVBoxLayout, QWidget)

import src.utility.contents as contents_utils
from src.gui.dash_mux import DashManifest, parse_manifest
from src.gui.media_stream import StreamDevice, start_dash_stream
from src.gui.session import credentials
from src.gui.workers import run_task
from src.models.contents import Content

logger = logging.getLogger(__name__)

_temp_dir: str | None = None


def temp_dir() -> str:
    """Session temporary folder for viewed media, removed when the app exits."""
    global _temp_dir
    if _temp_dir is None:
        _temp_dir = tempfile.mkdtemp(prefix="nyapix-")
        atexit.register(shutil.rmtree, _temp_dir, True)
    return _temp_dir


def media_kind(content: Content) -> tuple[str, int] | None:
    """("video" | "image" | "audio", media ID) from the content URL."""
    match = re.search(r"/content/(video|image|audio)/(\d+)", content.url)
    return (match.group(1), int(match.group(2))) if match else None


def format_time(ms: int) -> str:
    seconds = max(ms, 0) // 1000
    hours, rest = divmod(seconds, 3600)
    return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"


class _Progress(QObject):
    """Forwards download progress from a worker thread to the UI thread."""
    changed = Signal(int, object)

    def __init__(self, slot):
        super().__init__()
        self._slot = slot
        self.cancelled = False
        self.changed.connect(self._forward)

    @Slot(int, object)
    def _forward(self, received: int, total: int | None) -> None:
        if not self.cancelled:
            self._slot(received, total)

    def __call__(self, received: int, total: int | None) -> bool:
        self.changed.emit(received, total)
        return not self.cancelled


class ImageView(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWidgetResizable(True)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWidget(self.label)
        self.pixmap = QPixmap()
        self.fit = True

    def set_pixmap(self, pixmap: QPixmap) -> None:
        self.pixmap = pixmap
        self._update()

    def set_fit(self, fit: bool) -> None:
        self.fit = fit
        self.setWidgetResizable(fit)
        self._update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.fit:
            self._update()

    def _update(self) -> None:
        if self.pixmap.isNull():
            self.label.clear()
            return
        if self.fit:
            area = self.viewport().size()
            pixmap = self.pixmap
            if pixmap.width() > area.width() or pixmap.height() > area.height():
                pixmap = pixmap.scaled(area, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.label.setPixmap(pixmap)
        else:
            self.label.setPixmap(self.pixmap)
            self.label.adjustSize()


class MediaViewer(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._content: Content | None = None
        self._progress: _Progress | None = None
        self._temp_file: str | None = None
        # Streaming state (DASH videos)
        self._device: StreamDevice | None = None
        self._retired: list[StreamDevice] = []
        self._manifest: DashManifest | None = None
        self._video_id = 0
        self._offset_ms = 0
        self._seeking = False

        self.status = QLabel()
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(360)
        status_page = QWidget()
        status_layout = QVBoxLayout(status_page)
        status_layout.addStretch()
        status_layout.addWidget(self.status)
        status_layout.addWidget(self.progress, 0, Qt.AlignmentFlag.AlignHCenter)
        status_layout.addStretch()

        self.image = ImageView()

        self.video = QVideoWidget()
        self.video.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.audio_label = QLabel("♪")
        self.audio_label.setObjectName("audioPlaceholder")
        self.audio_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(lambda _: self._update_range())
        self.player.playbackStateChanged.connect(self._state_changed)
        self.player.mediaStatusChanged.connect(self._media_status_changed)
        self.player.errorOccurred.connect(lambda _e, message: self._show_status(f"Playback error: {message}"))

        self.play_button = QToolButton()
        self.play_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaPlay))
        self.play_button.clicked.connect(self.toggle_play)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.slider.sliderReleased.connect(self._seek)
        self.time_label = QLabel("0:00 / 0:00")
        self.mute_button = QToolButton()
        self.mute_button.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaVolume))
        self.mute_button.setCheckable(True)
        self.mute_button.toggled.connect(self._mute)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(80)
        self.volume.setMaximumWidth(100)
        self.volume.valueChanged.connect(lambda v: self.audio.setVolume(v / 100))
        self.audio.setVolume(0.8)

        controls = QHBoxLayout()
        controls.addWidget(self.play_button)
        controls.addWidget(self.slider, 1)
        controls.addWidget(self.time_label)
        controls.addWidget(self.mute_button)
        controls.addWidget(self.volume)
        player_page = QWidget()
        player_layout = QVBoxLayout(player_page)
        player_layout.setContentsMargins(0, 0, 0, 0)
        self.screens = QStackedWidget()
        self.screens.addWidget(self.video)
        self.screens.addWidget(self.audio_label)
        player_layout.addWidget(self.screens, 1)
        player_layout.addLayout(controls)

        self.stack = QStackedWidget()
        self.stack.addWidget(status_page)
        self.stack.addWidget(self.image)
        self.stack.addWidget(player_page)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)

    # --- loading ---------------------------------------------------------------------------------------------------

    def load(self, content: Content) -> None:
        self.stop()
        self._content = content
        kind = media_kind(content)
        if kind is None:
            self._show_status("Unknown media type")
            return
        media, media_id = kind
        if media == "video":
            self._show_status("Loading video…", busy=True)
            api_url, token = credentials()
            run_task(contents_utils.get_video_manifest, api_url, token, media_id,
                     on_done=lambda manifest: self._start_stream(content, media_id, manifest),
                     on_error=lambda _: self._download_then_show(content, media) if self._content is content else None)  # uploaded before streaming
        else:
            self._download_then_show(content, media)

    def stop(self) -> None:
        """Stop playback, downloads and streams of the current content."""
        if self._progress is not None:
            self._progress.cancelled = True
            self._progress = None
        self._unload_player()
        self._retired.clear()
        self._manifest = None
        self.image.set_pixmap(QPixmap())
        if self._temp_file and os.path.exists(self._temp_file):
            try:
                os.remove(self._temp_file)
            except OSError:
                pass
        self._temp_file = None
        self._content = None

    def toggle_play(self) -> None:
        if self.stack.currentIndex() != 2:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        elif self.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia and self._manifest is not None:
            self._restart_stream(0)
        else:
            self.player.play()

    def set_image_fit(self, fit: bool) -> None:
        self.image.set_fit(fit)

    def is_image(self) -> bool:
        return self.stack.currentIndex() == 1

    def _show_status(self, text: str, busy: bool = False) -> None:
        self.status.setText(text)
        self.progress.setVisible(busy)
        self.progress.setRange(0, 0)
        self.stack.setCurrentIndex(0)

    def _download_then_show(self, content: Content, media: str) -> None:
        self._show_status(f"Loading {media}…", busy=True)
        progress = _Progress(self._download_progress)
        self._progress = progress
        api_url, token = credentials()
        target = os.path.join(temp_dir(), f"content_{content.id}")
        run_task(contents_utils.download_content, content.url, token, target, progress,
                 on_done=lambda path: self._downloaded(content, media, path, progress),
                 on_error=lambda message: self._show_status(f"Could not load the {media}:\n{message}") if not progress.cancelled else None)

    def _download_progress(self, received: int, total: int | None) -> None:
        if total:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(received * 1000 / total))
        self.status.setText(f"Loading… {received / 1048576:.1f} MB" + (f" / {total / 1048576:.1f} MB" if total else ""))

    def _downloaded(self, content: Content, media: str, path: str, progress: _Progress) -> None:
        if progress.cancelled or self._content is not content:
            if os.path.exists(path):
                os.remove(path)
            return
        self._progress = None
        self._temp_file = path
        if media == "image":
            pixmap = QPixmap(path)
            if pixmap.isNull():
                self._show_status("This image format cannot be displayed")
                return
            self.image.set_pixmap(pixmap)
            self.stack.setCurrentIndex(1)
            return
        self.screens.setCurrentIndex(0 if media == "video" else 1)
        self.stack.setCurrentIndex(2)
        self.player.setSource(QUrl.fromLocalFile(path))
        self.player.play()

    # --- streaming -------------------------------------------------------------------------------------------------

    def _start_stream(self, content: Content, video_id: int, manifest_xml: str) -> None:
        if self._content is not content:
            return
        try:
            self._manifest = parse_manifest(manifest_xml)
        except Exception as e:
            logger.warning("Invalid manifest (%s), downloading the full video", e)
            self._download_then_show(content, "video")
            return
        self._video_id = video_id
        self.screens.setCurrentIndex(0)
        self.stack.setCurrentIndex(2)
        self._restart_stream(0)

    def _unload_player(self) -> None:
        """
        Release the current source. Qt's demuxer thread reads StreamDevice through Python, so it needs the GIL:
        setSource(QUrl()) is the teardown PySide runs without holding it. Calling setSourceDevice (or other blocking
        calls) while a stream is still loaded deadlocks, so always unload first.
        """
        if self._device is not None:
            self._device.cancel()  # pending reads return (end of stream)
            self._retired.append(self._device)  # never freed while the player may still use it
            self._device = None
        self.player.setSource(QUrl())

    def _restart_stream(self, segment: int) -> None:
        self._unload_player()
        api_url, token = credentials()
        self._offset_ms = int(segment * self._manifest.segment_duration * 1000)
        self._device = start_dash_stream(api_url, token, self._video_id, self._manifest, segment)
        self.player.setSourceDevice(self._device, QUrl("stream.webm"))
        self.player.play()
        self._update_range()

    # --- controls --------------------------------------------------------------------------------------------------

    def _total_ms(self) -> int:
        if self._manifest is not None:
            return int(self._manifest.duration * 1000)
        return self.player.duration()

    def _update_range(self) -> None:
        self.slider.setRange(0, max(self._total_ms(), 0))

    def _position_changed(self, position: int) -> None:
        current = position + (self._offset_ms if self._manifest is not None else 0)
        if not self._seeking:
            self.slider.setValue(current)
        self.time_label.setText(f"{format_time(current)} / {format_time(self._total_ms())}")

    def _seek(self) -> None:
        self._seeking = False
        target = self.slider.value()
        if self._manifest is not None:
            # The stream can only restart at a chunk boundary
            segment = int(target / 1000 // self._manifest.segment_duration)
            segment = max(0, min(segment, self._manifest.segment_count - 1))
            self._restart_stream(segment)
        else:
            self.player.setPosition(target)

    def _mute(self, muted: bool) -> None:
        self.audio.setMuted(muted)
        icon = QStyle.StandardPixmap.SP_MediaVolumeMuted if muted else QStyle.StandardPixmap.SP_MediaVolume
        self.mute_button.setIcon(self.style().standardIcon(icon))

    def _state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        icon = QStyle.StandardPixmap.SP_MediaPause if playing else QStyle.StandardPixmap.SP_MediaPlay
        self.play_button.setIcon(self.style().standardIcon(icon))

    def _media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia and self._device is not None and self._device.error:
            self._show_status(f"Streaming stopped: {self._device.error}")
