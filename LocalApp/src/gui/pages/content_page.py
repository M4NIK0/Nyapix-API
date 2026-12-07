import os
import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
                               QProgressBar, QPushButton, QScrollArea, QSplitter, QToolButton, QVBoxLayout, QWidget)

import src.utility.contents as contents_utils
from src.gui.session import Entity, credentials, session
from src.gui.widgets.content_form import ContentForm, ContentValues
from src.gui.widgets.flow_layout import FlowLayout
from src.gui.widgets.media_viewer import MediaViewer, _Progress, media_kind
from src.gui.workers import run_task
from src.models.contents import Content


def safe_filename(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip(" .")
    return name or "content"


def resolve_all(content: Content) -> dict[str, list[Entity]]:
    """Blocking: names of every tag, character, author and the source of a content."""
    return {
        "tag": session.resolve_names("tag", content.tags),
        "character": session.resolve_names("character", content.characters),
        "author": session.resolve_names("author", content.authors),
        "source": session.resolve_names("source", [content.source]),
    }


class EditDialog(QDialog):
    def __init__(self, content: Content, names: dict[str, list[Entity]], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle(f"Edit “{content.title}”")
        self.resize(640, 620)
        self.content = content
        self.form = ContentForm()
        self.form.set_values(ContentValues(content.title, content.description, (names["source"] or [None])[0],
                                           names["tag"], names["character"], names["author"], content.is_private))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.form)
        layout = QVBoxLayout(self)
        layout.addWidget(scroll, 1)
        layout.addWidget(buttons)

    def save(self) -> None:
        error = self.form.validation_error()
        if error:
            QMessageBox.warning(self, "Edit", error)
            return
        values = self.form.values()
        update = {
            "title": values.title,
            "description": values.description,
            "source_id": values.source.id,
            "tags": [e.id for e in values.tags],
            "characters": [e.id for e in values.characters],
            "authors": [e.id for e in values.authors],
            "is_private": values.is_private,
        }
        self.save_button.setEnabled(False)
        api_url, token = credentials()
        run_task(contents_utils.update_content, api_url, token, self.content.id, update,
                 on_done=lambda _: self.accept(),
                 on_error=self._failed)

    def _failed(self, message: str) -> None:
        self.save_button.setEnabled(True)
        QMessageBox.critical(self, "Edit failed", message)


class ContentPage(QWidget):
    back = Signal()
    deleted = Signal(int)
    updated = Signal()
    search_entity = Signal(str, object)  # kind, Entity

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.content: Content | None = None
        self.names: dict[str, list[Entity]] | None = None
        self._download: _Progress | None = None

        back = QPushButton("◀ Back")
        back.clicked.connect(self.close_content)
        self.title = QLabel()
        self.title.setObjectName("pageTitle")
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.fit_button = QToolButton()
        self.fit_button.setText("Fit to window")
        self.fit_button.setCheckable(True)
        self.fit_button.setChecked(True)
        self.fit_button.toggled.connect(lambda fit: self.viewer.set_image_fit(fit))
        self.download_progress = QProgressBar()
        self.download_progress.setMaximumWidth(180)
        self.download_progress.setVisible(False)
        self.download_button = QPushButton("Download")
        self.download_button.clicked.connect(self.download)
        self.edit_button = QPushButton("Edit")
        self.edit_button.clicked.connect(self.edit)
        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("danger")
        self.delete_button.clicked.connect(self.delete)
        top = QHBoxLayout()
        top.addWidget(back)
        top.addWidget(self.title, 1)
        top.addWidget(self.fit_button)
        top.addWidget(self.download_progress)
        top.addWidget(self.download_button)
        top.addWidget(self.edit_button)
        top.addWidget(self.delete_button)

        self.viewer = MediaViewer()
        self.viewer.stack.currentChanged.connect(lambda _: self.fit_button.setVisible(self.viewer.is_image()))

        self.info = QWidget()
        self.info_layout = QVBoxLayout(self.info)
        self.info_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        info_scroll = QScrollArea()
        info_scroll.setWidgetResizable(True)
        info_scroll.setWidget(self.info)
        info_scroll.setMinimumWidth(260)

        splitter = QSplitter()
        splitter.addWidget(self.viewer)
        splitter.addWidget(info_scroll)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([900, 320])

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(splitter, 1)
        session.owned_changed.connect(self._update_actions)

    # --- display ---------------------------------------------------------------------------------------------------

    def show_content(self, content: Content) -> None:
        self.content = content
        self.names = None
        self._show_info()
        self._update_actions()
        self.viewer.load(content)
        self._resolve()

    def close_content(self) -> None:
        self.viewer.stop()
        self.content = None
        self.back.emit()

    def _resolve(self) -> None:
        content = self.content
        run_task(resolve_all, content, on_done=lambda names: self._resolved(content, names))

    def _resolved(self, content: Content, names: dict[str, list[Entity]]) -> None:
        if content is self.content:
            self.names = names
            self._show_info()
            self._update_actions()

    def _update_actions(self) -> None:
        owned = self.content is not None and session.is_owned(self.content.id)
        self.edit_button.setVisible(owned)
        self.delete_button.setVisible(owned)
        self.edit_button.setEnabled(self.names is not None)
        self.fit_button.setVisible(self.viewer.is_image())

    def _show_info(self) -> None:
        content = self.content
        while self.info_layout.count():
            item = self.info_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()
                item.widget().deleteLater()
        self.title.setText(content.title or f"#{content.id}")

        def section(label: str, widget: QWidget) -> None:
            heading = QLabel(label)
            heading.setObjectName("sectionTitle")
            self.info_layout.addWidget(heading)
            self.info_layout.addWidget(widget)

        description = QLabel(content.description or "No description")
        description.setWordWrap(True)
        description.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        section("Description", description)

        kind = media_kind(content)
        details = QLabel(f"{kind[0].capitalize() if kind else 'Unknown'}  •  #{content.id}"
                         + ("  •  Private" if content.is_private else "  •  Public")
                         + ("  •  Uploaded by you" if session.is_owned(content.id) else ""))
        details.setObjectName("muted")
        section("Details", details)

        for key, label in (("source", "Source"), ("tag", "Tags"), ("character", "Characters"), ("author", "Authors")):
            section(label, self._entity_list(key))
        self.info_layout.addStretch()

    def _entity_list(self, kind: str) -> QWidget:
        if self.names is None:
            loading = QLabel("Loading…")
            loading.setObjectName("muted")
            return loading
        entities = self.names[kind]
        if not entities:
            empty = QLabel("None")
            empty.setObjectName("muted")
            return empty
        holder = QWidget()
        flow = FlowLayout(holder)
        for entity in entities:
            if kind == "source":  # the API cannot search by source: not clickable
                label = QLabel(entity.name)
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setObjectName("chipLabel")
                flow.addWidget(label)
                continue
            button = QToolButton()
            button.setObjectName("chipName")
            button.setText(entity.name.replace("&", "&&"))  # "&" marks shortcuts in buttons
            button.setToolTip(f"Search contents with this {kind}")
            button.clicked.connect(lambda _=False, k=kind, e=entity: self.search_entity.emit(k, e))
            flow.addWidget(button)
        return holder

    # --- actions ---------------------------------------------------------------------------------------------------

    def download(self) -> None:
        if self._download is not None:
            self._download.cancelled = True  # the button acts as "Cancel" while downloading
            return
        content = self.content
        folder = session.config().get("download_path") or "./downloads/"
        os.makedirs(folder, exist_ok=True)
        default = os.path.join(os.path.abspath(folder), safe_filename(content.title or f"content_{content.id}"))
        path, _ = QFileDialog.getSaveFileName(self, "Download as (the extension is added from the file type)", default)
        if not path:
            return
        progress = _Progress(self._download_progress)
        self._download = progress
        self.download_progress.setRange(0, 0)
        self.download_progress.setVisible(True)
        self.download_button.setText("Cancel download")
        _, token = credentials()
        # The utility appends the extension of the served type unless the name already ends with it
        run_task(contents_utils.download_content, content.url, token, path, progress,
                 on_done=lambda saved: self._download_finished(progress, f"Downloaded to {saved}"),
                 on_error=lambda message: self._download_finished(progress, "Download cancelled" if progress.cancelled else f"Download failed: {message}", not progress.cancelled))

    def _download_progress(self, received: int, total: int | None) -> None:
        if total:
            self.download_progress.setRange(0, 1000)
            self.download_progress.setValue(int(received * 1000 / total))
        self.download_progress.setFormat(f"{received / 1048576:.1f} MB")
        self.download_progress.setTextVisible(True)

    def _download_finished(self, progress: _Progress, message: str, error: bool = False) -> None:
        if self._download is progress:
            self._download = None
            self.download_progress.setVisible(False)
            self.download_button.setText("Download")
        session.notify(message, error)

    def edit(self) -> None:
        if self.content is None or self.names is None:
            return
        dialog = EditDialog(self.content, self.names, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        session.notify("Content updated")
        content_id = self.content.id
        api_url, token = credentials()
        run_task(contents_utils.get_content, api_url, token, content_id, on_done=self._reloaded)
        self.updated.emit()

    def _reloaded(self, content: Content) -> None:
        if self.content is not None and self.content.id == content.id:
            self.content = content  # media is unchanged: keep the player as it is
            self.names = None
            self._show_info()
            self._update_actions()
            self._resolve()

    def delete(self) -> None:
        content = self.content
        answer = QMessageBox.question(self, "Delete content", f"Delete “{content.title}”? This cannot be undone.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        api_url, token = credentials()
        run_task(contents_utils.delete_content, api_url, token, content.id,
                 on_done=lambda _: self._deleted(content),
                 on_error=lambda message: QMessageBox.critical(self, "Delete failed", message))

    def _deleted(self, content: Content) -> None:
        session.owned.discard(content.id)
        session.notify(f"“{content.title}” deleted")
        self.deleted.emit(content.id)
        if self.content is content:
            self.close_content()
