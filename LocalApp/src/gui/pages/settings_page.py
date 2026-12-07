from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QSpinBox, QVBoxLayout, QWidget)

import src.utility.login as login_utils
from src.gui.session import credentials, session
from src.gui.thumbs import ThumbnailLoader
from src.gui.workers import run_task
from src.models.users import USER_TYPES


class SettingsPage(QWidget):
    account_changed = Signal()  # token or API URL changed: reload user, ownership, names

    def __init__(self, thumbs: ThumbnailLoader, parent: QWidget | None = None):
        super().__init__(parent)
        self.thumbs = thumbs
        config = session.config()

        # Server
        self.api_url = QLineEdit(config.get("api_url") or "")
        self.api_url.setPlaceholderText("https://api.example.com")
        save_url = QPushButton("Save")
        save_url.clicked.connect(self.save_api_url)
        url_row = QHBoxLayout()
        url_row.addWidget(self.api_url, 1)
        url_row.addWidget(save_url)
        server = QGroupBox("Server")
        QFormLayout(server).addRow("API URL", url_row)

        # Account
        self.account_status = QLabel()
        self.account_status.setWordWrap(True)
        self.username = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.returnPressed.connect(self.login)
        self.login_button = QPushButton("Log in")
        self.login_button.clicked.connect(self.login)
        self.token = QLineEdit()
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        self.token.setPlaceholderText("Paste an API token")
        self.token_button = QPushButton("Use token")
        self.token_button.clicked.connect(self.use_token)
        self.logout_button = QPushButton("Log out")
        self.logout_button.clicked.connect(self.logout)
        token_row = QHBoxLayout()
        token_row.addWidget(self.token, 1)
        token_row.addWidget(self.token_button)
        account = QGroupBox("Account")
        account_form = QFormLayout(account)
        account_form.addRow(self.account_status)
        account_form.addRow("Username", self.username)
        account_form.addRow("Password", self.password)
        account_form.addRow("", self._left(self.login_button))
        account_form.addRow("Or token", token_row)
        account_form.addRow("", self._left(self.logout_button))

        # Thumbnails
        self.max_thumbs = QSpinBox()
        self.max_thumbs.setRange(1, 1_000_000)
        self.max_thumbs.setValue(thumbs.cache.max_items)
        self.max_thumbs.setSuffix(" thumbnails")
        save_thumbs = QPushButton("Apply")
        save_thumbs.clicked.connect(self.save_max_thumbs)
        thumbs_row = QHBoxLayout()
        thumbs_row.addWidget(self.max_thumbs)
        thumbs_row.addWidget(save_thumbs)
        thumbs_row.addStretch()
        self.cache_count = QLabel()
        clear_cache = QPushButton("Clear thumbnail cache")
        clear_cache.clicked.connect(self.clear_cache)
        cache_row = QHBoxLayout()
        cache_row.addWidget(self.cache_count)
        cache_row.addStretch()
        cache_row.addWidget(clear_cache)
        db_label = QLabel(thumbs.cache.db_path)
        db_label.setObjectName("muted")
        cache = QGroupBox("Thumbnail cache")
        cache_form = QFormLayout(cache)
        cache_form.addRow("Keep at most", thumbs_row)
        cache_form.addRow("Stored", cache_row)
        cache_form.addRow("Database", db_label)

        # Downloads
        self.download_path = QLineEdit(config.get("download_path") or "")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.browse_download_path)
        save_path = QPushButton("Save")
        save_path.clicked.connect(self.save_download_path)
        path_row = QHBoxLayout()
        path_row.addWidget(self.download_path, 1)
        path_row.addWidget(browse)
        path_row.addWidget(save_path)
        downloads = QGroupBox("Downloads")
        QFormLayout(downloads).addRow("Folder", path_row)

        layout = QVBoxLayout(self)
        for box in (server, account, cache, downloads):
            layout.addWidget(box)
        layout.addStretch()

        session.user_changed.connect(self._user_changed)
        self._user_changed(session.user)

    @staticmethod
    def _left(widget: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        row.addWidget(widget)
        row.addStretch()
        return row

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refresh_cache_count()

    # --- server ----------------------------------------------------------------------------------------------------

    def save_api_url(self) -> None:
        url = self.api_url.text().strip().rstrip("/")
        if not url.startswith(("http://", "https://")):
            QMessageBox.warning(self, "API URL", "The API URL must start with http:// or https://")
            return
        session.config()["api_url"] = url
        session.save_config()
        self.api_url.setText(url)
        session.notify("API URL saved")
        self.account_changed.emit()

    # --- account ---------------------------------------------------------------------------------------------------

    def _user_changed(self, user) -> None:
        _, token = credentials()
        if user is not None:
            self.account_status.setText(f"Logged in as <b>{user.nickname}</b> ({user.username}, {USER_TYPES.get(user.type, user.type)})"
                                        f" — {user.content} upload(s), {user.tags} tag(s), {user.albums} album(s)")
        elif token:
            self.account_status.setText("The saved token is not valid for this API: log in again or paste a new token.")
        else:
            self.account_status.setText("Not logged in.")
        self.logout_button.setEnabled(bool(token))

    def login(self) -> None:
        username, password = self.username.text().strip(), self.password.text()
        if not username or not password:
            QMessageBox.warning(self, "Log in", "Enter a username and a password")
            return
        api_url, _ = credentials()
        self.login_button.setEnabled(False)
        run_task(login_utils.login, api_url, username, password,
                 on_done=self._logged_in, on_error=self._login_failed)

    def _logged_in(self, token: str) -> None:
        self.login_button.setEnabled(True)
        self.password.clear()
        self._save_token(token)
        session.notify("Logged in")

    def _login_failed(self, message: str) -> None:
        self.login_button.setEnabled(True)
        QMessageBox.critical(self, "Login failed", message)

    def use_token(self) -> None:
        token = self.token.text().strip()
        if not token:
            return
        api_url, _ = credentials()
        self.token_button.setEnabled(False)

        def checked(_):
            self.token_button.setEnabled(True)
            self.token.clear()
            self._save_token(token)
            session.notify("Token saved")

        def failed(message: str):
            self.token_button.setEnabled(True)
            QMessageBox.critical(self, "Invalid token", message)

        run_task(login_utils.check_token, api_url, token, on_done=checked, on_error=failed)

    def logout(self) -> None:
        api_url, token = credentials()

        def done(_=None):
            self._save_token("")
            session.notify("Logged out")

        # Forget the token locally even if the API could not invalidate it
        run_task(login_utils.logout, api_url, token, on_done=done, on_error=lambda _: done())

    def _save_token(self, token: str) -> None:
        session.config()["token"] = token
        session.save_config()
        self.account_changed.emit()

    # --- thumbnails ------------------------------------------------------------------------------------------------

    def save_max_thumbs(self) -> None:
        value = self.max_thumbs.value()
        session.config()["max_thumbs"] = value
        session.save_config()
        run_task(lambda: self.thumbs.cache.set_max_items(value) or True,
                 on_done=lambda _: (self._refresh_cache_count(), session.notify(f"Keeping at most {value} thumbnails")))

    def clear_cache(self) -> None:
        run_task(lambda: self.thumbs.cache.clear() or True,
                 on_done=lambda _: (self._refresh_cache_count(), session.notify("Thumbnail cache cleared")))

    def _refresh_cache_count(self) -> None:
        run_task(self.thumbs.cache.count, on_done=lambda count: self.cache_count.setText(f"{count} thumbnail(s)"))

    # --- downloads -------------------------------------------------------------------------------------------------

    def browse_download_path(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Download folder", self.download_path.text())
        if path:
            self.download_path.setText(path)
            self.save_download_path()

    def save_download_path(self) -> None:
        path = self.download_path.text().strip()
        if not path:
            return
        if not path.endswith("/"):
            path += "/"  # the CLI builds download paths by concatenation
        session.config()["download_path"] = path
        session.save_config()
        self.download_path.setText(path)
        session.notify("Download folder saved")
