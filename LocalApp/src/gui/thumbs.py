import logging

from PySide6.QtCore import QObject, QThreadPool, Signal
from PySide6.QtGui import QImage

import src.utility.contents as contents_utils
from src.gui.session import credentials
from src.gui.thumb_cache import DEFAULT_MAX_THUMBS, ThumbnailCache
from src.gui.workers import run_task

logger = logging.getLogger(__name__)


class ThumbnailLoader(QObject):
    """Gives thumbnails from the SQLite cache, downloading (then caching) the missing ones."""
    loaded = Signal(int, QImage)  # content ID, image (null image when it could not be loaded)

    def __init__(self, cache: ThumbnailCache):
        super().__init__()
        self.cache = cache
        self._pool = QThreadPool()
        self._pool.setMaxThreadCount(4)
        self._pending: set[int] = set()

    def request(self, content_id: int) -> None:
        if content_id in self._pending:
            return
        self._pending.add(content_id)
        run_task(self._fetch, content_id, pool=self._pool,
                 on_done=lambda data: self._decoded(content_id, data),
                 on_error=lambda message: self._failed(content_id, message))

    def forget(self, content_id: int) -> None:
        api_url, _ = credentials()
        self.cache.remove(api_url, content_id)

    def cancel_pending(self) -> None:
        """Skip queued downloads (i.e. the user moved to another result page)."""
        self._pending.clear()

    def _fetch(self, content_id: int) -> bytes | None:
        if content_id not in self._pending:
            return b""  # not wanted anymore
        api_url, token = credentials()
        data = self.cache.get(api_url, content_id)
        if data is not None:
            return data
        data = contents_utils.get_content_thumb(api_url, token, content_id)
        if data is not None:
            self.cache.put(api_url, content_id, data)
        return data

    def _decoded(self, content_id: int, data: bytes) -> None:
        if not data:
            return
        self._pending.discard(content_id)
        image = QImage.fromData(data)
        if image.isNull():
            logger.warning("Thumbnail of content %s cannot be decoded", content_id)
        self.loaded.emit(content_id, image)

    def _failed(self, content_id: int, message: str) -> None:
        self._pending.discard(content_id)
        logger.warning("Thumbnail of content %s failed: %s", content_id, message)
        self.loaded.emit(content_id, QImage())


def create_loader(config: dict) -> ThumbnailLoader:
    try:
        max_thumbs = int(config.get("max_thumbs") or DEFAULT_MAX_THUMBS)
    except (TypeError, ValueError):
        max_thumbs = DEFAULT_MAX_THUMBS
    return ThumbnailLoader(ThumbnailCache(config.get("db_path") or "./database.db", max_thumbs))
