"""
Thumbnail cache stored in a small SQLite database (config "db_path"), so search grids do not hit the API
for every thumbnail again. Holds at most config "max_thumbs" entries: when full, storing a new thumbnail
removes the least recently used ones.
"""
import logging
import os
import sqlite3
import threading
import time

logger = logging.getLogger(__name__)

DEFAULT_MAX_THUMBS = 100


class ThumbnailCache:
    def __init__(self, db_path: str, max_items: int = DEFAULT_MAX_THUMBS):
        self.db_path = db_path
        self.max_items = max(1, max_items)
        self._lock = threading.Lock()
        directory = os.path.dirname(os.path.abspath(db_path))
        os.makedirs(directory, exist_ok=True)
        # One connection shared by worker threads, serialized by the lock
        self._db = sqlite3.connect(db_path, check_same_thread=False)
        with self._lock, self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS thumbnails ("
                " api_url TEXT NOT NULL,"
                " content_id INTEGER NOT NULL,"
                " data BLOB NOT NULL,"
                " fetched_at REAL NOT NULL,"
                " last_used REAL NOT NULL,"
                " PRIMARY KEY (api_url, content_id))"
            )
            self._db.execute("CREATE INDEX IF NOT EXISTS thumbnails_last_used ON thumbnails (last_used)")

    def get(self, api_url: str, content_id: int) -> bytes | None:
        """Cached thumbnail or None; marks it as recently used."""
        with self._lock, self._db:
            row = self._db.execute("SELECT data FROM thumbnails WHERE api_url = ? AND content_id = ?",
                                   (api_url, content_id)).fetchone()
            if row is None:
                return None
            self._db.execute("UPDATE thumbnails SET last_used = ? WHERE api_url = ? AND content_id = ?",
                             (time.time(), api_url, content_id))
            return bytes(row[0])

    def put(self, api_url: str, content_id: int, data: bytes) -> None:
        """Store a thumbnail, removing the least recently used ones beyond the maximum."""
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO thumbnails (api_url, content_id, data, fetched_at, last_used) VALUES (?, ?, ?, ?, ?)",
                (api_url, content_id, sqlite3.Binary(data), now, now))
            self._evict()

    def remove(self, api_url: str, content_id: int) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM thumbnails WHERE api_url = ? AND content_id = ?", (api_url, content_id))

    def set_max_items(self, max_items: int) -> None:
        with self._lock, self._db:
            self.max_items = max(1, max_items)
            self._evict()

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM thumbnails").fetchone()[0]

    def clear(self) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM thumbnails")
        with self._lock:
            self._db.execute("VACUUM")

    def _evict(self) -> None:
        # Caller holds the lock and the transaction
        self._db.execute(
            "DELETE FROM thumbnails WHERE rowid IN ("
            " SELECT rowid FROM thumbnails ORDER BY last_used DESC LIMIT -1 OFFSET ?)",
            (self.max_items,))

    def close(self) -> None:
        with self._lock:
            self._db.close()
