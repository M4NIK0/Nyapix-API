"""Nyapix desktop client (Qt 6), built on the CLI utilities."""
import logging
import os
import sys

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow,
                               QStackedWidget, QWidget)

from src.gui.pages.content_page import ContentPage
from src.gui.pages.metadata_page import MetadataPage
from src.gui.pages.search_page import SearchPage
from src.gui.pages.settings_page import SettingsPage
from src.gui.pages.upload_page import UploadPage
from src.gui.session import credentials, session
from src.gui.thumbs import create_loader
from src.gui.workers import install_error_capture, run_task

logger = logging.getLogger(__name__)

STYLE = """
QListWidget#nav { border: none; background: palette(alternate-base); font-size: 14px; padding-top: 8px; }
QListWidget#nav::item { padding: 10px 14px; }
QLabel#pageTitle { font-size: 20px; font-weight: 600; }
QLabel#sectionTitle { font-weight: 600; margin-top: 10px; }
QLabel#muted { color: palette(placeholder-text); }
QLabel#audioPlaceholder { font-size: 96px; color: palette(placeholder-text); }
QFrame#chip { border: 1px solid palette(mid); border-radius: 10px; background: palette(button); }
QFrame#chip[excluded="true"] { border-color: #c0392b; background: rgba(192, 57, 43, 40); }
QLabel#chipLabel { border: 1px solid palette(mid); border-radius: 10px; padding: 2px 8px; }
QToolButton#chipName { border: 1px solid palette(mid); border-radius: 10px; padding: 1px 8px; }
QFrame#chip QToolButton#chipName { border: none; padding: 0 2px; }
QPushButton#primary { font-weight: 600; padding: 6px 18px; }
QPushButton#danger { color: #c0392b; }
"""


class MainWindow(QMainWindow):
    NAV = ("Search", "Upload", "Tags & more", "Settings")

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Nyapix")
        self.resize(1280, 820)
        self.thumbs = create_loader(session.config())

        self.search_page = SearchPage(self.thumbs)
        self.upload_page = UploadPage()
        self.metadata_page = MetadataPage()
        self.settings_page = SettingsPage(self.thumbs)
        self.content_page = ContentPage()

        self.stack = QStackedWidget()
        for page in (self.search_page, self.upload_page, self.metadata_page, self.settings_page, self.content_page):
            self.stack.addWidget(page)

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(170)
        for name in self.NAV:
            item = QListWidgetItem(name)
            item.setSizeHint(QSize(160, 40))
            self.nav.addItem(item)
        self.nav.currentRowChanged.connect(self._navigate)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.nav)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        self.user_label = QLabel()
        self.statusBar().addPermanentWidget(self.user_label)

        self.search_page.open_content.connect(self.open_content)
        self.content_page.back.connect(self._back_to_search)
        self.content_page.deleted.connect(self._content_deleted)
        self.content_page.updated.connect(self.search_page.refresh)
        self.content_page.search_entity.connect(self._search_entity)
        self.upload_page.uploaded.connect(self._uploaded)
        self.settings_page.account_changed.connect(self.load_account)
        session.message.connect(self._message)
        session.user_changed.connect(self._user_changed)

        self.nav.setCurrentRow(0)
        QTimer.singleShot(0, self.load_account)

    # --- navigation ------------------------------------------------------------------------------------------------

    def _navigate(self, row: int) -> None:
        if row < 0:
            return
        if self.stack.currentWidget() is self.content_page:
            self.content_page.viewer.stop()
        self.stack.setCurrentIndex(row)

    def open_content(self, content) -> None:
        self.nav.blockSignals(True)
        self.nav.clearSelection()
        self.nav.setCurrentRow(-1)
        self.nav.blockSignals(False)
        self.stack.setCurrentWidget(self.content_page)
        self.content_page.show_content(content)

    def _back_to_search(self) -> None:
        self.nav.setCurrentRow(0)
        self.stack.setCurrentWidget(self.search_page)

    def _search_entity(self, kind: str, entity) -> None:
        self.content_page.viewer.stop()
        self.nav.setCurrentRow(0)
        self.stack.setCurrentWidget(self.search_page)
        self.search_page.search_with(kind, entity)

    def _content_deleted(self, content_id: int) -> None:
        self.thumbs.forget(content_id)
        self.search_page.remove_content(content_id)
        session.owned_changed.emit()

    def _uploaded(self) -> None:
        self._load_owned()
        self.search_page.refresh()

    # --- account ---------------------------------------------------------------------------------------------------

    def load_account(self) -> None:
        """(Re)load the logged user and what they own; opens settings when not logged in."""
        session.clear_caches()
        api_url, token = credentials()
        if not token:
            session.set_user(None)
            self._require_login("Log in or paste a token to start")
            return
        self.user_label.setText("Connecting…")
        run_task(session.fetch_user, on_done=self._account_loaded,
                 on_error=lambda message: (session.set_user(None), self._require_login(f"Cannot use the saved token: {message}")))

    def _account_loaded(self, user) -> None:
        session.set_user(user)
        self._load_owned()
        self.search_page.search(1)

    def _load_owned(self) -> None:
        run_task(session.fetch_owned_ids, on_done=session.set_owned)

    def _require_login(self, message: str) -> None:
        self.nav.setCurrentRow(self.NAV.index("Settings"))
        self._message(message, True)

    def _user_changed(self, user) -> None:
        self.user_label.setText(f"{user.nickname} @ {credentials()[0]}" if user else "Not logged in")

    def _message(self, text: str, error: bool) -> None:
        first_line = text.splitlines()[0] if text else ""
        self.statusBar().showMessage(("⚠ " if error else "") + first_line, 10000 if error else 5000)

    def closeEvent(self, event) -> None:
        self.content_page.viewer.stop()
        super().closeEvent(event)


def main() -> int:
    from src.utility.logger import setlogger
    os.makedirs("logs", exist_ok=True)
    setlogger(2)
    install_error_capture()

    app = QApplication(sys.argv)
    app.setApplicationName("Nyapix")
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    code = app.exec()
    window.thumbs.cache.close()
    return code
