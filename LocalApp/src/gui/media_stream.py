"""
Video streaming for QMediaPlayer.

The API needs a token and serves videos as DASH chunks, which Qt cannot request nor demux itself.
A background thread fetches the chunks with the CLI utilities, merges them into one WebM stream (dash_mux)
and feeds a sequential QIODevice that the player reads while the following chunks are still downloading.
"""
import logging
import threading

from PySide6.QtCore import QIODevice

import src.utility.contents as contents_utils
from src.gui.dash_mux import DashManifest, build_header, interleave

logger = logging.getLogger(__name__)

MAX_BUFFERED_BYTES = 32 * 1024 * 1024  # fetching pauses when the player is this far behind
READ_TIMEOUT = 60  # seconds the player may wait for the next chunk before giving up


class StreamDevice(QIODevice):
    """Sequential read-only device fed from another thread; reads block until data arrives or the stream ends."""

    def __init__(self):
        super().__init__()
        self._buffer = bytearray()
        self._finished = False
        self._cancelled = False
        self._cond = threading.Condition()
        self.error: str | None = None
        self.open(QIODevice.OpenModeFlag.ReadOnly)

    # --- producer side ---------------------------------------------------------------------------------------------

    def feed(self, data: bytes) -> bool:
        """Append data, waiting while the buffer is full. False once cancelled (producer must stop)."""
        with self._cond:
            self._cond.wait_for(lambda: self._cancelled or len(self._buffer) < MAX_BUFFERED_BYTES)
            if self._cancelled:
                return False
            self._buffer += data
            self._cond.notify_all()
        return True

    def finish(self, error: str | None = None) -> None:
        with self._cond:
            self.error = error
            self._finished = True
            self._cond.notify_all()

    def cancel(self) -> None:
        """Stop the producer and make pending reads return (end of stream)."""
        with self._cond:
            self._cancelled = True
            self._finished = True
            self._buffer.clear()
            self._cond.notify_all()

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    # --- QIODevice -------------------------------------------------------------------------------------------------

    def isSequential(self) -> bool:
        return True

    def bytesAvailable(self) -> int:
        with self._cond:
            return len(self._buffer) + super().bytesAvailable()

    def atEnd(self) -> bool:
        with self._cond:
            return self._finished and not self._buffer

    def readData(self, maxlen: int) -> bytes:
        with self._cond:
            self._cond.wait_for(lambda: self._buffer or self._finished, timeout=READ_TIMEOUT)
            data = bytes(self._buffer[:maxlen])
            del self._buffer[:maxlen]
            self._cond.notify_all()
        return data

    def writeData(self, data: bytes) -> int:
        return -1


def start_dash_stream(api_url: str, token: str, video_id: int, manifest: DashManifest, start_segment: int = 0) -> StreamDevice:
    """
    Start streaming a video from a segment.
    :param api_url: API base URL
    :param token: Token
    :param video_id: Video ID (as found in the content URL)
    :param manifest: Parsed manifest of the video
    :param start_segment: Index of the first media segment (seeking restarts the stream at a segment)
    :return: Device to give to QMediaPlayer.setSourceDevice
    """
    device = StreamDevice()

    def fetch(chunk: int) -> bytes:
        data = contents_utils.get_video_segment(api_url, token, video_id, chunk)
        if data is None:
            raise IOError(f"Could not get video chunk {chunk}")
        return data

    def produce() -> None:
        try:
            header = build_header([fetch(s.init_chunk) for s in manifest.streams], manifest.duration)
            if not device.feed(header):
                return
            for index in range(start_segment, manifest.segment_count):
                chunks = [fetch(s.media_chunks[index]) for s in manifest.streams if index < len(s.media_chunks)]
                if device.cancelled or not device.feed(interleave(chunks)):
                    return
            device.finish()
        except Exception as e:
            logger.error("Video streaming failed: %s", e)
            device.finish(str(e))

    threading.Thread(target=produce, name=f"stream-video-{video_id}", daemon=True).start()
    return device
