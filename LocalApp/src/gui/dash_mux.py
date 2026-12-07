"""
Client-side DASH playback support.

The API splits each video into WebM DASH chunks: one adaptation set per stream (video, and audio if any),
each made of an init segment followed by media segments holding Matroska Clusters. Qt's bundled FFmpeg has
no DASH demuxer, so this module rebuilds a single playable WebM stream from those chunks:
EBML header + Segment (unknown size) + Info + merged Tracks, then the clusters of every stream interleaved by time.
"""
import re
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass

_MPD_NS = {"mpd": "urn:mpeg:dash:schema:mpd:2011"}

_ID_EBML = 0x1A45DFA3
_ID_SEGMENT = 0x18538067
_ID_INFO = 0x1549A966
_ID_TRACKS = 0x1654AE6B
_ID_TRACK_ENTRY = 0xAE
_ID_CLUSTER = 0x1F43B675
_ID_TIMECODE = 0xE7
_ID_TIMECODE_SCALE = 0x2AD7B1
_ID_DURATION = 0x4489

_UNKNOWN_SIZE = b"\x01\xff\xff\xff\xff\xff\xff\xff"


@dataclass
class DashStream:
    init_chunk: int
    media_chunks: list[int]


@dataclass
class DashManifest:
    duration: float  # seconds
    segment_duration: float  # seconds
    streams: list[DashStream]

    @property
    def segment_count(self) -> int:
        return max((len(s.media_chunks) for s in self.streams), default=0)


def _parse_iso_duration(value: str) -> float:
    match = re.fullmatch(r"P(?:(\d+(?:\.\d+)?)D)?T?(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?", value or "")
    if match is None:
        return 0.0
    days, hours, minutes, seconds = (float(g) if g else 0.0 for g in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _chunk_number(url: str) -> int:
    match = re.search(r"segments/(\d+)$", url)
    if match is None:
        raise ValueError(f"Unexpected segment URL in manifest: {url}")
    return int(match.group(1))


def parse_manifest(xml: str) -> DashManifest:
    """
    Parse the manifest served by /v1/content/video/{id}/manifest.
    :param xml: MPD document
    :return: DashManifest (chunk numbers match /segments/{n})
    """
    root = ET.fromstring(xml)
    duration = _parse_iso_duration(root.get("mediaPresentationDuration", ""))
    segment_duration = _parse_iso_duration(root.get("maxSegmentDuration", ""))
    streams = []
    for representation in root.iterfind(".//mpd:AdaptationSet/mpd:Representation", _MPD_NS):
        segment_list = representation.find("mpd:SegmentList", _MPD_NS)
        if segment_list is None:
            continue
        init = segment_list.find("mpd:Initialization", _MPD_NS)
        if init is None:
            continue
        if segment_list.get("duration") and segment_list.get("timescale"):
            segment_duration = int(segment_list.get("duration")) / int(segment_list.get("timescale"))
        media = [_chunk_number(s.get("media", "")) for s in segment_list.iterfind("mpd:SegmentURL", _MPD_NS)]
        streams.append(DashStream(_chunk_number(init.get("sourceURL", "")), media))
    if not streams:
        raise ValueError("Manifest has no playable stream")
    return DashManifest(duration, segment_duration, streams)


# --- EBML helpers -------------------------------------------------------------------------------------------------

def _read_vint(buf: bytes, pos: int, keep_marker: bool) -> tuple[int, int]:
    first = buf[pos]
    length, mask = 1, 0x80
    while length <= 8 and not first & mask:
        mask >>= 1
        length += 1
    if length > 8:
        raise ValueError("Invalid EBML variable size integer")
    value = first if keep_marker else first & (mask - 1)
    for i in range(1, length):
        value = (value << 8) | buf[pos + i]
    return value, length


def _elements(buf: bytes, start: int, end: int):
    """Yield (element id, element start, data start, data end) for each element in buf[start:end]."""
    pos = start
    while pos < end:
        element_id, id_len = _read_vint(buf, pos, True)
        size, size_len = _read_vint(buf, pos + id_len, False)
        data_start = pos + id_len + size_len
        unknown = size == (1 << (7 * size_len)) - 1
        data_end = end if unknown else min(data_start + size, end)
        yield element_id, pos, data_start, data_end
        pos = data_end


def _encode_size(size: int) -> bytes:
    for length in range(1, 9):
        if size < (1 << (7 * length)) - 1:
            return (size | (1 << (7 * length))).to_bytes(length, "big")
    raise ValueError("Element too large")


def _element(element_id: int, payload: bytes) -> bytes:
    return element_id.to_bytes((element_id.bit_length() + 7) // 8, "big") + _encode_size(len(payload)) + payload


def _find(buf: bytes, start: int, end: int, element_id: int) -> tuple[int, int, int] | None:
    for eid, el_start, data_start, data_end in _elements(buf, start, end):
        if eid == element_id:
            return el_start, data_start, data_end
    return None


# --- Muxing -------------------------------------------------------------------------------------------------------

def build_header(init_segments: list[bytes], duration: float | None) -> bytes:
    """
    Merge the init segments of every stream into one WebM header.
    :param init_segments: Init segment of each stream, the first one gives EBML header and Info
    :param duration: Total duration in seconds written in Info (lets the player show the length), None to skip
    :return: Header bytes, to be followed by clusters
    """
    first = init_segments[0]
    ebml = _find(first, 0, len(first), _ID_EBML)
    segment = _find(first, 0, len(first), _ID_SEGMENT)
    if ebml is None or segment is None:
        raise ValueError("Init segment has no EBML header or Segment")
    info = _find(first, segment[1], segment[2], _ID_INFO)
    if info is None:
        raise ValueError("Init segment has no Info")

    timecode_scale = 1_000_000
    info_payload = b""
    for eid, el_start, data_start, data_end in _elements(first, info[1], info[2]):
        if eid == _ID_DURATION:
            continue
        if eid == _ID_TIMECODE_SCALE:
            timecode_scale = int.from_bytes(first[data_start:data_end], "big")
        info_payload += first[el_start:data_end]
    if duration:
        info_payload += _element(_ID_DURATION, struct.pack(">d", duration * 1e9 / timecode_scale))

    tracks_payload = b""
    for init in init_segments:
        init_segment = _find(init, 0, len(init), _ID_SEGMENT)
        tracks = _find(init, init_segment[1], init_segment[2], _ID_TRACKS) if init_segment else None
        if tracks is None:
            raise ValueError("Init segment has no Tracks")
        for eid, el_start, _, data_end in _elements(init, tracks[1], tracks[2]):
            if eid == _ID_TRACK_ENTRY:
                tracks_payload += init[el_start:data_end]

    return (first[ebml[0]:ebml[2]]
            + _ID_SEGMENT.to_bytes(4, "big") + _UNKNOWN_SIZE
            + _element(_ID_INFO, info_payload)
            + _element(_ID_TRACKS, tracks_payload))


def split_clusters(chunk: bytes) -> list[tuple[int, bytes]]:
    """
    Get the clusters of a media chunk.
    :param chunk: Media chunk bytes
    :return: List of (cluster timecode, raw cluster bytes)
    """
    clusters = []
    for eid, el_start, data_start, data_end in _elements(chunk, 0, len(chunk)):
        if eid != _ID_CLUSTER:
            continue
        timecode = _find(chunk, data_start, data_end, _ID_TIMECODE)
        value = int.from_bytes(chunk[timecode[1]:timecode[2]], "big") if timecode else 0
        clusters.append((value, chunk[el_start:data_end]))
    return clusters


def interleave(chunks: list[bytes]) -> bytes:
    """
    Merge the media chunks covering the same time range (one per stream) ordered by cluster timecode.
    :param chunks: Media chunks
    :return: Cluster bytes
    """
    clusters = [cluster for chunk in chunks for cluster in split_clusters(chunk)]
    clusters.sort(key=lambda c: c[0])
    return b"".join(raw for _, raw in clusters)
