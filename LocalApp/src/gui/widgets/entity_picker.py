"""
Pick tags, characters, authors or a source by name: type to search the API, click a suggestion to add it.
Selected entities are shown as chips; in pickers allowing exclusion (search filters) clicking a chip's name
switches it between "must have" and "must not have".
"""
from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QToolButton, QVBoxLayout, QWidget)

from src.gui.session import KINDS, Entity, session
from src.gui.widgets.flow_layout import FlowLayout
from src.gui.workers import run_task

_CREATE = "create"


class Chip(QFrame):
    remove_requested = Signal()
    toggle_requested = Signal()

    def __init__(self, entity: Entity, excluded: bool, toggleable: bool):
        super().__init__()
        self.setObjectName("chip")
        self.setProperty("excluded", excluded)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 1, 2, 1)
        layout.setSpacing(2)
        if toggleable:
            name = QToolButton()
            name.setObjectName("chipName")
            name.setText(("− " if excluded else "") + entity.name.replace("&", "&&"))  # "&" marks shortcuts in buttons
            name.setAutoRaise(True)
            name.setToolTip("Click to switch between must have / must not have")
            name.clicked.connect(self.toggle_requested)
        else:
            name = QLabel(entity.name)
            name.setTextFormat(Qt.TextFormat.PlainText)
        remove = QToolButton()
        remove.setText("✕")
        remove.setAutoRaise(True)
        remove.setToolTip("Remove")
        remove.clicked.connect(self.remove_requested)
        layout.addWidget(name)
        layout.addWidget(remove)


class EntityPicker(QWidget):
    changed = Signal()

    def __init__(self, kind: str, multi: bool = True, allow_create: bool = False, allow_exclude: bool = False,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.kind = KINDS[kind]
        self.multi = multi
        self.allow_create = allow_create
        self.allow_exclude = allow_exclude
        self._selected: dict[int, tuple[Entity, bool]] = {}  # id -> (entity, excluded)
        self._generation = 0

        self.input = QLineEdit()
        self.input.setPlaceholderText(f"Search {self.kind.plural.lower()} by name…" if multi else f"Search a {self.kind.label.lower()}…")
        self.input.setClearButtonEnabled(True)
        self.input.installEventFilter(self)

        self.exclude_mode = QToolButton()
        self.exclude_mode.setCheckable(True)
        self.exclude_mode.setText("Exclude")
        self.exclude_mode.setToolTip("When checked, picked entries are excluded from results")
        self.exclude_mode.setVisible(allow_exclude)

        self.suggestions = QListWidget()
        self.suggestions.setMaximumHeight(150)
        self.suggestions.setVisible(False)
        self.suggestions.itemClicked.connect(self._pick)
        self.suggestions.installEventFilter(self)

        self.chips = QWidget()
        self.chips_layout = FlowLayout(self.chips)

        self.empty_label = QLabel("None" if multi else "Not set")
        self.empty_label.setObjectName("muted")

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.input, 1)
        row.addWidget(self.exclude_mode)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(row)
        layout.addWidget(self.suggestions)
        layout.addWidget(self.empty_label)
        layout.addWidget(self.chips)

        self._debounce = QTimer(self, singleShot=True, interval=250)
        self._debounce.timeout.connect(self._search)
        self.input.textEdited.connect(lambda: self._debounce.start())
        self.input.returnPressed.connect(self._pick_first)
        QApplication.instance().focusChanged.connect(self._focus_changed)
        session.entities_changed.connect(self._entities_changed)
        self._refresh_chips()

    # --- public API ------------------------------------------------------------------------------------------------

    def entities(self, excluded: bool = False) -> list[Entity]:
        return [e for e, ex in self._selected.values() if ex == excluded]

    def ids(self, excluded: bool = False) -> list[int]:
        return [e.id for e in self.entities(excluded)]

    def entity(self) -> Entity | None:
        """Single mode: the selected entity."""
        return next(iter(self.entities()), None)

    def set_entities(self, entities: list[Entity], excluded: list[Entity] | None = None) -> None:
        self._selected = {e.id: (e, False) for e in entities}
        self._selected.update({e.id: (e, True) for e in excluded or []})
        self._refresh_chips()
        self.changed.emit()

    def add(self, entity: Entity, excluded: bool = False) -> None:
        if not self.multi:
            self._selected.clear()
        self._selected[entity.id] = (entity, excluded)
        self._refresh_chips()
        self.changed.emit()

    def clear(self) -> None:
        self.set_entities([])
        self.input.clear()

    # --- suggestions -----------------------------------------------------------------------------------------------

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.input:
            if event.type() == QEvent.Type.FocusIn:
                self.suggestions.setVisible(True)
                if self.suggestions.count() == 0:
                    self._search()
            elif event.type() == QEvent.Type.KeyPress:
                if event.key() == Qt.Key.Key_Down and self.suggestions.count():
                    self.suggestions.setFocus()
                    self.suggestions.setCurrentRow(0)
                    return True
                if event.key() == Qt.Key.Key_Escape:
                    self.suggestions.setVisible(False)
                    return True
        elif watched is self.suggestions and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.suggestions.currentItem() is not None:
                self._pick(self.suggestions.currentItem())
                return True
        return super().eventFilter(watched, event)

    def _focus_changed(self, _old: QWidget | None, new: QWidget | None) -> None:
        if new is None or not self.isAncestorOf(new):
            self.suggestions.setVisible(False)

    def _entities_changed(self, kind: str) -> None:
        if kind == self.kind.key:
            self.suggestions.clear()

    def _search(self) -> None:
        self._generation += 1
        generation = self._generation
        query = self.input.text().strip()
        self.suggestions.clear()
        loading = QListWidgetItem("Searching…")
        loading.setFlags(Qt.ItemFlag.NoItemFlags)
        self.suggestions.addItem(loading)
        run_task(session.search_entities, self.kind.key, query,
                 on_done=lambda result: self._show_suggestions(generation, query, result),
                 on_error=lambda message: self._show_suggestions(generation, query, [], message))

    def _show_suggestions(self, generation: int, query: str, entities: list[Entity], error: str | None = None) -> None:
        if generation != self._generation:
            return  # a newer search was started
        self.suggestions.clear()
        if error:
            item = QListWidgetItem(f"Search failed: {error}")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.suggestions.addItem(item)
            return
        for entity in entities:
            selected = entity.id in self._selected
            item = QListWidgetItem(("✓ " if selected else "") + entity.name)
            item.setData(Qt.ItemDataRole.UserRole, entity)
            item.setToolTip(f"{self.kind.label} #{entity.id}" + (" (selected, click to remove)" if selected else ""))
            self.suggestions.addItem(item)
        if self.allow_create and query and not any(e.name.lower() == query.lower() for e in entities):
            item = QListWidgetItem(f"＋ Create {self.kind.label.lower()} “{query}”")
            item.setData(Qt.ItemDataRole.UserRole, _CREATE)
            self.suggestions.addItem(item)
        if self.suggestions.count() == 0:
            item = QListWidgetItem(f"No {self.kind.plural.lower()} found")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.suggestions.addItem(item)

    def _pick_first(self) -> None:
        self._debounce.stop()
        for row in range(self.suggestions.count()):
            item = self.suggestions.item(row)
            if item.data(Qt.ItemDataRole.UserRole) is not None:
                self._pick(item)
                return
        self._search()

    def _pick(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if data is None:
            return
        if data == _CREATE:
            name = self.input.text().strip()
            item.setText(f"Creating “{name}”…")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            run_task(session.create_entity, self.kind.key, name, on_done=self._created,
                     on_error=lambda message: session.notify(f"Could not create {self.kind.label.lower()} “{name}”: {message}", True))
            return
        if data.id in self._selected and self.multi:
            del self._selected[data.id]
            self._refresh_chips()
            self.changed.emit()
        else:
            self.add(data, self.exclude_mode.isChecked())
        self._after_pick()

    def _created(self, entity: Entity) -> None:
        session.notify(f"{self.kind.label} “{entity.name}” created")
        session.entities_changed.emit(self.kind.key)
        self.add(entity, self.exclude_mode.isChecked())
        self._after_pick()

    def _after_pick(self) -> None:
        self.input.clear()
        if self.multi:
            self.input.setFocus()
            self._search()
        else:
            self.suggestions.setVisible(False)

    # --- chips -----------------------------------------------------------------------------------------------------

    def _refresh_chips(self) -> None:
        while self.chips_layout.count():
            widget = self.chips_layout.takeAt(0).widget()
            if widget is not None:
                widget.hide()  # deleteLater only runs at the next event loop pass
                widget.deleteLater()
        for entity, excluded in sorted(self._selected.values(), key=lambda s: (s[1], s[0].name.lower())):
            chip = Chip(entity, excluded, self.allow_exclude)
            chip.remove_requested.connect(lambda e=entity: self._remove(e.id))
            chip.toggle_requested.connect(lambda e=entity: self._toggle(e.id))
            self.chips_layout.addWidget(chip)
        self.empty_label.setVisible(not self._selected)
        self.chips.setVisible(bool(self._selected))
        self.chips.updateGeometry()

    def _remove(self, entity_id: int) -> None:
        self._selected.pop(entity_id, None)
        self._refresh_chips()
        self.changed.emit()

    def _toggle(self, entity_id: int) -> None:
        entity, excluded = self._selected[entity_id]
        self._selected[entity_id] = (entity, not excluded)
        self._refresh_chips()
        self.changed.emit()
