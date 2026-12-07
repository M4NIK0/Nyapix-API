from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from src.gui.session import KINDS, Entity, session
from src.gui.workers import run_task


class EntityManager(QWidget):
    """Search, create, rename and delete one kind of entity."""

    def __init__(self, kind: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.kind = KINDS[kind]
        self.page = 1
        self.total_pages = 1
        self._generation = 0
        self._loaded = False

        self.query = QLineEdit()
        self.query.setPlaceholderText(f"Search {self.kind.plural.lower()}…")
        self.query.setClearButtonEnabled(True)
        self._debounce = QTimer(self, singleShot=True, interval=300)
        self._debounce.timeout.connect(lambda: self.load(1))
        self.query.textEdited.connect(lambda: self._debounce.start())
        create = QPushButton(f"New {self.kind.label.lower()}…")
        create.clicked.connect(self.create)
        top = QHBoxLayout()
        top.addWidget(self.query, 1)
        top.addWidget(create)

        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.list.itemDoubleClicked.connect(lambda _: self.rename())
        self.list.itemSelectionChanged.connect(self._selection_changed)

        self.rename_button = QPushButton("Rename…")
        self.rename_button.clicked.connect(self.rename)
        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("danger")
        self.delete_button.clicked.connect(self.delete)
        self.prev_button = QPushButton("◀")
        self.prev_button.clicked.connect(lambda: self.load(self.page - 1))
        self.next_button = QPushButton("▶")
        self.next_button.clicked.connect(lambda: self.load(self.page + 1))
        self.page_label = QLabel()
        bottom = QHBoxLayout()
        bottom.addWidget(self.prev_button)
        bottom.addWidget(self.page_label)
        bottom.addWidget(self.next_button)
        bottom.addStretch()
        bottom.addWidget(self.rename_button)
        bottom.addWidget(self.delete_button)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.list, 1)
        layout.addLayout(bottom)
        self._selection_changed()
        session.entities_changed.connect(self._entities_changed)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._loaded:
            self.load(1)

    def _entities_changed(self, kind: str) -> None:
        if kind == self.kind.key and self._loaded:
            self.load(self.page)

    def load(self, page: int) -> None:
        self._loaded = True
        self._generation += 1
        generation = self._generation
        self.page = max(page, 1)
        query = self.query.text().strip()
        self.page_label.setText("Loading…")
        if query:
            # The API search returns a single page of matches
            run_task(session.search_entities, self.kind.key, query,
                     on_done=lambda result: self._show(generation, result, 1),
                     on_error=lambda message: self._failed(generation, message))
        else:
            run_task(session.list_entities, self.kind.key, self.page,
                     on_done=lambda result: self._show(generation, *result),
                     on_error=lambda message: self._failed(generation, message))

    def _show(self, generation: int, entities: list[Entity], total_pages: int) -> None:
        if generation != self._generation:
            return
        self.total_pages = max(total_pages, 1)
        self.list.clear()
        for entity in entities:
            item = QListWidgetItem(entity.name)
            item.setData(Qt.ItemDataRole.UserRole, entity)
            item.setToolTip(f"#{entity.id}")
            self.list.addItem(item)
        if not entities:
            self.page_label.setText(f"No {self.kind.plural.lower()} found")
        else:
            self.page_label.setText(f"Page {self.page} / {self.total_pages}")
        self.prev_button.setEnabled(self.page > 1)
        self.next_button.setEnabled(self.page < self.total_pages)
        self.prev_button.setVisible(self.kind.paginated)
        self.next_button.setVisible(self.kind.paginated)
        self.page_label.setVisible(self.kind.paginated or not entities)
        self._selection_changed()

    def _failed(self, generation: int, message: str) -> None:
        if generation == self._generation:
            self.page_label.setText("Loading failed")
            session.notify(f"Could not load {self.kind.plural.lower()}: {message}", True)

    def _selected(self) -> list[Entity]:
        return [item.data(Qt.ItemDataRole.UserRole) for item in self.list.selectedItems()]

    def _selection_changed(self) -> None:
        selected = self._selected()
        self.rename_button.setEnabled(len(selected) == 1)
        self.delete_button.setEnabled(len(selected) > 0)

    def create(self) -> None:
        name, ok = QInputDialog.getText(self, f"New {self.kind.label.lower()}", "Name:", text=self.query.text().strip())
        name = name.strip()
        if not ok or not name:
            return
        run_task(session.create_entity, self.kind.key, name,
                 on_done=lambda entity: self._changed(f"{self.kind.label} “{entity.name}” created"),
                 on_error=lambda message: QMessageBox.critical(self, "Creation failed", message))

    def rename(self) -> None:
        selected = self._selected()
        if len(selected) != 1:
            return
        entity = selected[0]
        name, ok = QInputDialog.getText(self, f"Rename {self.kind.label.lower()}", "New name:", text=entity.name)
        name = name.strip()
        if not ok or not name or name == entity.name:
            return
        run_task(session.rename_entity, self.kind.key, entity.id, name,
                 on_done=lambda _: self._changed(f"“{entity.name}” renamed to “{name}”"),
                 on_error=lambda message: QMessageBox.critical(self, "Rename failed", message))

    def delete(self) -> None:
        selected = self._selected()
        if not selected:
            return
        names = ", ".join(f"“{e.name}”" for e in selected[:5]) + (f" and {len(selected) - 5} more" if len(selected) > 5 else "")
        answer = QMessageBox.question(self, f"Delete {self.kind.plural.lower()}",
                                      f"Delete {names}?\nContents using them will lose them.")
        if answer != QMessageBox.StandardButton.Yes:
            return

        def delete_all() -> list[str]:
            return [e.name for e in selected if not session.delete_entity(self.kind.key, e.id)]

        def done(failed: list[str]) -> None:
            if failed:
                QMessageBox.critical(self, "Delete failed", "Could not delete: " + ", ".join(failed)
                                     + "\n(they may be in use, or you may lack the rights)")
            self._changed(f"{len(selected) - len(failed)} {self.kind.label.lower()}(s) deleted")

        run_task(delete_all, on_done=done)

    def _changed(self, message: str) -> None:
        session.notify(message)
        session.entities_changed.emit(self.kind.key)


class MetadataPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        tabs = QTabWidget()
        for key in ("tag", "character", "author", "source"):
            tabs.addTab(EntityManager(key), KINDS[key].plural)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
