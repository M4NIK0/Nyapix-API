from dataclasses import dataclass

from PySide6.QtWidgets import QCheckBox, QFormLayout, QLineEdit, QPlainTextEdit, QWidget

from src.gui.session import Entity
from src.gui.widgets.entity_picker import EntityPicker


@dataclass
class ContentValues:
    title: str
    description: str
    source: Entity | None
    tags: list[Entity]
    characters: list[Entity]
    authors: list[Entity]
    is_private: bool


class ContentForm(QWidget):
    """Title, description, privacy, source, tags, characters and authors of a content, chosen by name."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.title = QLineEdit()
        self.title.setPlaceholderText("Title")
        self.description = QPlainTextEdit()
        self.description.setPlaceholderText("Description")
        self.description.setMaximumHeight(110)
        self.private = QCheckBox("Private (only visible to you)")
        self.source = EntityPicker("source", multi=False, allow_create=True)
        self.tags = EntityPicker("tag", allow_create=True)
        self.characters = EntityPicker("character", allow_create=True)
        self.authors = EntityPicker("author", allow_create=True)

        layout = QFormLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addRow("Title", self.title)
        layout.addRow("Description", self.description)
        layout.addRow("", self.private)
        layout.addRow("Source", self.source)
        layout.addRow("Tags", self.tags)
        layout.addRow("Characters", self.characters)
        layout.addRow("Authors", self.authors)

    def values(self) -> ContentValues:
        return ContentValues(
            title=self.title.text().strip(),
            description=self.description.toPlainText().strip(),
            source=self.source.entity(),
            tags=self.tags.entities(),
            characters=self.characters.entities(),
            authors=self.authors.entities(),
            is_private=self.private.isChecked(),
        )

    def set_values(self, values: ContentValues) -> None:
        self.title.setText(values.title)
        self.description.setPlainText(values.description)
        self.private.setChecked(values.is_private)
        self.source.set_entities([values.source] if values.source else [])
        self.tags.set_entities(values.tags)
        self.characters.set_entities(values.characters)
        self.authors.set_entities(values.authors)

    def clear(self) -> None:
        self.set_values(ContentValues("", "", None, [], [], [], False))

    def validation_error(self) -> str | None:
        values = self.values()
        if values.title == "":
            return "A title is required"
        if values.source is None:
            return "A source is required"
        return None
