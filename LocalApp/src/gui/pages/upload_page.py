import mimetypes
import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QPixmap
from PySide6.QtWidgets import (QFileDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

import src.utility.contents as contents_utils
from src.gui.session import credentials, session
from src.gui.widgets.content_form import ContentForm
from src.gui.workers import run_task

MAX_UPLOAD_BYTES = 1000 * 1024 * 1024  # same limit as the CLI

# MIME types accepted by the API (Back/src/endpoints/content.py), by extension
UPLOAD_TYPES = {
    ".mp4": "video/mp4", ".ogv": "video/ogg", ".mkv": "video/x-matroska", ".avi": "video/avi", ".webm": "video/webm",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".bmp": "image/bmp", ".webp": "image/webp",
    ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".oga": "audio/ogg", ".wav": "audio/wav",
}


def upload_mime_type(path: str) -> str | None:
    return UPLOAD_TYPES.get(os.path.splitext(path)[1].lower())


def upload_file(api_url: str, token: str, path: str, values) -> bool:
    """Blocking: upload a file with its metadata through the CLI utility."""
    with open(path, "rb") as f:
        return contents_utils.create_content(
            api_url, token, values.title, values.description, values.source.id,
            [e.id for e in values.tags], [e.id for e in values.characters], [e.id for e in values.authors],
            values.is_private, {"file": (os.path.basename(path), f, upload_mime_type(path) or mimetypes.guess_type(path)[0])},
        )


class UploadPage(QWidget):
    uploaded = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAcceptDrops(True)

        self.file_path = QLineEdit()
        self.file_path.setPlaceholderText("Choose a file or drop it on this page")
        self.file_path.setReadOnly(True)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse)
        self.preview = QLabel("No file selected")
        self.preview.setObjectName("muted")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(220)
        self.file_info = QLabel()
        self.file_info.setObjectName("muted")

        file_box = QGroupBox("File")
        file_row = QHBoxLayout()
        file_row.addWidget(self.file_path, 1)
        file_row.addWidget(browse)
        file_layout = QVBoxLayout(file_box)
        file_layout.addLayout(file_row)
        file_layout.addWidget(self.preview, 1)
        file_layout.addWidget(self.file_info)

        self.form = ContentForm()
        form_box = QGroupBox("Description")
        form_layout = QVBoxLayout(form_box)
        form_layout.addWidget(self.form)
        form_layout.addStretch()

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        self.upload_button = QPushButton("Upload")
        self.upload_button.setObjectName("primary")
        self.upload_button.clicked.connect(self.upload)
        reset = QPushButton("Reset")
        reset.clicked.connect(self.reset)
        actions = QHBoxLayout()
        actions.addWidget(self.progress, 1)
        actions.addStretch()
        actions.addWidget(reset)
        actions.addWidget(self.upload_button)

        columns = QHBoxLayout()
        columns.addWidget(file_box, 2)
        columns.addWidget(form_box, 3)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.addLayout(columns, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(body)

        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)
        layout.addLayout(actions)

    # --- file selection --------------------------------------------------------------------------------------------

    def browse(self) -> None:
        patterns = " ".join(f"*{ext}" for ext in UPLOAD_TYPES)
        path, _ = QFileDialog.getOpenFileName(self, "Choose a file to upload", "", f"Media ({patterns});;All files (*)")
        if path:
            self.set_file(path)

    def set_file(self, path: str) -> None:
        self.file_path.setText(path)
        size = os.path.getsize(path)
        mime = upload_mime_type(path)
        readable = f"{size / 1048576:.1f} MB" if size >= 1048576 else f"{size / 1024:.0f} KB"
        self.file_info.setText(f"{os.path.basename(path)}  •  {readable}  •  {mime or 'unsupported type'}")
        pixmap = QPixmap(path) if mime and mime.startswith("image/") else QPixmap()
        if pixmap.isNull():
            self.preview.setPixmap(QPixmap())
            kind = mime.split("/")[0].capitalize() if mime else "Unsupported"
            self.preview.setText(f"{kind} file")
        else:
            self.preview.setPixmap(pixmap.scaled(360, 360, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        if self.form.title.text().strip() == "":
            self.form.title.setText(os.path.splitext(os.path.basename(path))[0])

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        files = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if files and os.path.isfile(files[0]):
            self.set_file(files[0])

    # --- upload ----------------------------------------------------------------------------------------------------

    def reset(self) -> None:
        self.file_path.clear()
        self.preview.setPixmap(QPixmap())
        self.preview.setText("No file selected")
        self.file_info.clear()
        self.form.clear()

    def upload(self) -> None:
        path = self.file_path.text()
        error = None
        if path == "" or not os.path.isfile(path):
            error = "Choose a file to upload"
        elif upload_mime_type(path) is None:
            error = "This file type is not accepted by the API (" + ", ".join(UPLOAD_TYPES) + ")"
        elif os.path.getsize(path) > MAX_UPLOAD_BYTES:
            error = "The file is larger than 1000 MB"
        else:
            error = self.form.validation_error()
        if error:
            QMessageBox.warning(self, "Upload", error)
            return

        values = self.form.values()
        self._set_busy(True)
        api_url, token = credentials()
        run_task(upload_file, api_url, token, path, values, on_done=self._done, on_error=self._failed)

    def _set_busy(self, busy: bool) -> None:
        self.progress.setVisible(busy)
        self.upload_button.setEnabled(not busy)
        self.upload_button.setText("Uploading…" if busy else "Upload")

    def _done(self, _result) -> None:
        self._set_busy(False)
        session.notify(f"“{self.form.title.text().strip()}” uploaded")
        self.reset()
        self.uploaded.emit()

    def _failed(self, message: str) -> None:
        self._set_busy(False)
        QMessageBox.critical(self, "Upload failed", message)
