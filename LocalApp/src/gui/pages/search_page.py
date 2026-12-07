import time

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QListView,
                               QPushButton, QVBoxLayout, QWidget)

import src.utility.contents as contents_utils
from src.gui.session import Entity, credentials, session
from src.gui.thumbs import ThumbnailLoader
from src.gui.widgets.entity_picker import EntityPicker
from src.gui.workers import run_task
from src.models.contents import Content, ContentListModel

THUMB_SIZE = 180
CONTENT_ROLE = Qt.ItemDataRole.UserRole + 1


def placeholder_icon(text: str) -> QIcon:
    pixmap = QPixmap(THUMB_SIZE, THUMB_SIZE)
    pixmap.fill(QColor("#2b2d33"))
    painter = QPainter(pixmap)
    painter.setPen(QColor("#8a8f98"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return QIcon(pixmap)


def square_icon(image: QImage) -> QIcon:
    """Thumbnail scaled into a square tile so the grid stays aligned."""
    scaled = QPixmap.fromImage(image).scaled(THUMB_SIZE, THUMB_SIZE, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation)
    tile = QPixmap(THUMB_SIZE, THUMB_SIZE)
    tile.fill(QColor("#1e1f24"))
    painter = QPainter(tile)
    painter.drawPixmap((THUMB_SIZE - scaled.width()) // 2, (THUMB_SIZE - scaled.height()) // 2, scaled)
    painter.end()
    return QIcon(tile)


class SearchPage(QWidget):
    open_content = Signal(object)  # Content

    def __init__(self, thumbs: ThumbnailLoader, parent: QWidget | None = None):
        super().__init__(parent)
        self.thumbs = thumbs
        self.page = 1
        self.total_pages = 1
        self._generation = 0
        self._items: dict[int, QStandardItem] = {}
        self._last_open: tuple[int, float] = (0, 0.0)
        self._loading_icon = placeholder_icon("Loading…")
        self._broken_icon = placeholder_icon("No preview")
        thumbs.loaded.connect(self._thumbnail_loaded)

        self.tags = EntityPicker("tag", allow_exclude=True)
        self.characters = EntityPicker("character", allow_exclude=True)
        self.authors = EntityPicker("author", allow_exclude=True)
        filters = QGroupBox("Filters")
        grid = QGridLayout(filters)
        for column, (label, picker) in enumerate((("Tags", self.tags), ("Characters", self.characters), ("Authors", self.authors))):
            grid.addWidget(QLabel(f"<b>{label}</b>"), 0, column)
            grid.addWidget(picker, 1, column, Qt.AlignmentFlag.AlignTop)
            grid.setColumnStretch(column, 1)

        self.mine = QCheckBox("Only my uploads")
        self.mine.setToolTip("List your uploads (filters do not apply)")
        self.mine.toggled.connect(lambda checked: filters.setEnabled(not checked))
        self.page_size = QComboBox()
        for size in (20, 40, 60, 100):
            self.page_size.addItem(f"{size} per page", size)
        self.search_button = QPushButton("Search")
        self.search_button.setDefault(True)
        self.search_button.clicked.connect(lambda: self.search(1))
        clear_button = QPushButton("Clear filters")
        clear_button.clicked.connect(self.clear_filters)
        actions = QHBoxLayout()
        actions.addWidget(self.mine)
        actions.addStretch()
        actions.addWidget(self.page_size)
        actions.addWidget(clear_button)
        actions.addWidget(self.search_button)

        self.model = QStandardItemModel(self)
        self.grid = QListView()
        self.grid.setModel(self.model)
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setIconSize(QSize(THUMB_SIZE, THUMB_SIZE))
        self.grid.setGridSize(QSize(THUMB_SIZE + 24, THUMB_SIZE + 48))
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setWordWrap(True)
        self.grid.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.grid.setSpacing(8)
        self.grid.setEditTriggers(QListView.EditTrigger.NoEditTriggers)
        self.grid.activated.connect(self._activated)
        self.grid.clicked.connect(self._activated)

        self.prev_button = QPushButton("◀ Previous")
        self.prev_button.clicked.connect(lambda: self.search(self.page - 1))
        self.next_button = QPushButton("Next ▶")
        self.next_button.clicked.connect(lambda: self.search(self.page + 1))
        self.page_label = QLabel()
        pagination = QHBoxLayout()
        pagination.addWidget(self.prev_button)
        pagination.addStretch()
        pagination.addWidget(self.page_label)
        pagination.addStretch()
        pagination.addWidget(self.next_button)

        layout = QVBoxLayout(self)
        layout.addWidget(filters)
        layout.addLayout(actions)
        layout.addWidget(self.grid, 1)
        layout.addLayout(pagination)
        self._update_pagination(None)

    def clear_filters(self) -> None:
        for picker in (self.tags, self.characters, self.authors):
            picker.clear()

    def search_with(self, kind: str, entity: Entity) -> None:
        """Run a search on a single tag/character/author (clicked from a content page)."""
        self.mine.setChecked(False)
        self.clear_filters()
        {"tag": self.tags, "character": self.characters, "author": self.authors}[kind].set_entities([entity])
        self.search(1)

    def refresh(self) -> None:
        self.search(self.page)

    def search(self, page: int) -> None:
        self._generation += 1
        generation = self._generation
        self.page = max(page, 1)
        self.thumbs.cancel_pending()
        self.model.clear()
        self._items.clear()
        self.page_label.setText("Searching…")
        self.search_button.setEnabled(False)
        api_url, token = credentials()
        size = self.page_size.currentData()
        if self.mine.isChecked():
            fn, args, kwargs = contents_utils.get_my_contents, (api_url, token, self.page, size), {}
        else:
            fn, args = contents_utils.search_contents, (api_url, token)
            kwargs = dict(needed_tags=self.tags.ids(), tags_to_exclude=self.tags.ids(True),
                          needed_characters=self.characters.ids(), characters_to_exclude=self.characters.ids(True),
                          needed_authors=self.authors.ids(), authors_to_exclude=self.authors.ids(True),
                          page=self.page, max_results=size)
        run_task(fn, *args, **kwargs,
                 on_done=lambda result: self._show(generation, result),
                 on_error=lambda message: self._failed(generation, message))

    def _failed(self, generation: int, message: str) -> None:
        if generation != self._generation:
            return
        self.search_button.setEnabled(True)
        self._update_pagination(None)
        self.page_label.setText("Search failed")
        session.notify(f"Search failed: {message}", True)

    def _show(self, generation: int, result: ContentListModel) -> None:
        if generation != self._generation:
            return
        self.search_button.setEnabled(True)
        self.total_pages = max(result.total_pages, 1)
        for content in result.contents:
            item = QStandardItem(self._loading_icon, content.title or f"#{content.id}")
            item.setData(content, CONTENT_ROLE)
            item.setToolTip(f"{content.title}\n#{content.id}" + ("  •  private" if content.is_private else ""))
            item.setSizeHint(QSize(THUMB_SIZE + 24, THUMB_SIZE + 48))
            self.model.appendRow(item)
            self._items[content.id] = item
            self.thumbs.request(content.id)
        self._update_pagination(result)

    def _update_pagination(self, result: ContentListModel | None) -> None:
        if result is None:
            self.page_label.setText("")
            self.prev_button.setEnabled(False)
            self.next_button.setEnabled(False)
            return
        if result.total_contents == 0:
            self.page_label.setText("No content found")
        else:
            self.page_label.setText(f"Page {self.page} / {self.total_pages}  •  {result.total_contents} result(s)")
        self.prev_button.setEnabled(self.page > 1)
        self.next_button.setEnabled(self.page < self.total_pages)

    def _thumbnail_loaded(self, content_id: int, image: QImage) -> None:
        item = self._items.get(content_id)
        if item is not None:
            item.setIcon(self._broken_icon if image.isNull() else square_icon(image))

    def _activated(self, index) -> None:
        # clicked and activated both fire on styles activating items with a single click
        content: Content | None = index.data(CONTENT_ROLE)
        now = time.monotonic()
        if content is None or (content.id, ) == self._last_open[:1] and now - self._last_open[1] < 0.5:
            return
        self._last_open = (content.id, now)
        self.open_content.emit(content)

    def remove_content(self, content_id: int) -> None:
        item = self._items.pop(content_id, None)
        if item is not None:
            self.model.removeRow(item.row())
