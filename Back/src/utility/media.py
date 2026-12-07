import os
import re
import subprocess
import json
from typing import Tuple, List

# Codecs that can be stored in a WebM container as-is (no re-encoding needed)
WEBM_VIDEO_CODECS = {"vp8", "vp9", "av1"}
WEBM_AUDIO_CODECS = {"opus", "vorbis"}

# Length (in seconds) of each streaming chunk
STREAM_SEGMENT_DURATION = 6


def _probe_streams(file_path: str) -> List[dict]:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name", "-of", "json", file_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True
    )
    return json.loads(result.stdout).get("streams", [])


def convert_video_to_webm(video_path: str) -> str:
    """
    Convert a video to the most compact WebM that is lossless from the original.
    - Streams already WebM compatible (VP8/VP9/AV1, Opus/Vorbis) are copied untouched.
    - Other video streams are re-encoded to lossless VP9 (bit-exact to the decoded original).
    - Other audio streams are re-encoded to high bitrate Opus (WebM has no lossless audio codec).
    Keyframes are forced every STREAM_SEGMENT_DURATION seconds on re-encode so the file can be chunked.
    """
    if not os.path.exists(video_path):
        raise FileNotFoundError(f"Video file {video_path} not found")

    streams = _probe_streams(video_path)
    video_codecs = [s.get("codec_name") for s in streams if s.get("codec_type") == "video"]
    audio_codecs = [s.get("codec_name") for s in streams if s.get("codec_type") == "audio"]

    if not video_codecs:
        raise ValueError(f"No video stream found in {video_path}")

    output_path = video_path + ".converted.webm"
    command = ["ffmpeg", "-y", "-i", video_path, "-map", "0:v:0", "-map", "0:a?", "-sn", "-dn"]

    if video_codecs[0] in WEBM_VIDEO_CODECS:
        command += ["-c:v", "copy"]
    else:
        command += [
            "-c:v", "libvpx-vp9", "-lossless", "1",
            "-row-mt", "1", "-deadline", "good", "-cpu-used", "1",
            "-g", "9999", "-force_key_frames", f"expr:gte(t,n_forced*{STREAM_SEGMENT_DURATION})",
        ]

    if audio_codecs:
        if all(codec in WEBM_AUDIO_CODECS for codec in audio_codecs):
            command += ["-c:a", "copy"]
        else:
            command += ["-c:a", "libopus", "-b:a", "256k"]

    command += ["-f", "webm", output_path]
    subprocess.run(command, check=True)
    return output_path


def split_video_to_dash(webm_path: str, output_path: str, duration: int = STREAM_SEGMENT_DURATION) -> Tuple[str, List[str]]:
    """
    Split a WebM file into DASH chunks (WebM segments, no re-encoding).
    Every init/media segment file is given a sequential chunk number and the manifest
    is rewritten so each segment points to "segments/{chunk_number}", relative to the manifest URL.
    :return: (rewritten manifest, ordered list of chunk file paths, index == chunk_number)
    """
    if not os.path.exists(webm_path):
        raise FileNotFoundError(f"Video file {webm_path} not found")
    os.makedirs(output_path, exist_ok=True)

    has_audio = any(s.get("codec_type") == "audio" for s in _probe_streams(webm_path))
    adaptation_sets = "id=0,streams=v id=1,streams=a" if has_audio else "id=0,streams=v"
    manifest_path = os.path.join(output_path, "manifest.mpd")

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", webm_path, "-map", "0", "-c", "copy",
            "-f", "dash", "-dash_segment_type", "webm",
            "-seg_duration", str(duration),
            "-use_template", "0", "-use_timeline", "0",
            "-adaptation_sets", adaptation_sets,
            manifest_path
        ],
        check=True
    )

    with open(manifest_path, "r") as file:
        manifest = file.read()

    chunk_paths: List[str] = []

    def _replace(match: re.Match) -> str:
        chunk_number = len(chunk_paths)
        chunk_paths.append(os.path.join(output_path, match.group(2)))
        return f'{match.group(1)}="segments/{chunk_number}"'

    manifest = re.sub(r'\b(sourceURL|media)="([^"]+)"', _replace, manifest)
    return manifest, chunk_paths


def get_video_length(file_path: str) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", file_path],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT
    )
    try:
        return float(result.stdout)
    except ValueError:
        return 0.0


def convert_image_to_webp(image_path: str) -> str:
    """
    Convert an image to lossless WebP. Pixels are forced to BGRA so that YUV sources (JPEG...)
    are not chroma subsampled by the encoder, keeping the result bit-exact to the decoded original.
    """
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Image file {image_path} not found")
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", image_path, "-frames:v", "1", "-pix_fmt", "bgra",
            "-c:v", "libwebp", "-lossless", "1", "-compression_level", "6", "-quality", "100",
            f"{image_path}.webp"
        ],
        check=True
    )

    return f"{image_path}.webp"

def convert_audio_to_wav(file_path: str) -> str:
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Audio file {file_path} not found")
    subprocess.run(
        [
            "ffmpeg", "-i", file_path, "-acodec", "pcm_s16le", "-ar", "48000", file_path + ".wav"
        ],
        check=True
    )
    return file_path + ".wav"

def get_video_definition(video_path: str) -> dict:
    if not os.path.exists(video_path):
        raise FileNotFoundError(f"Video file {video_path} not found")
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", video_path
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT
    )
    # Parse the JSON output
    data = json.loads(result.stdout)
    return data["streams"][0]

def get_image_definition(image_path: str) -> dict:
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Image file {image_path} not found")
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", image_path
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT
    )
    # Parse the JSON output
    data = json.loads(result.stdout)
    return data["streams"][0]

# Miniatures are only previews: lossy WebP keeps them small
MINIATURE_WEBP_ARGS = ["-c:v", "libwebp", "-lossless", "0", "-quality", "80", "-compression_level", "6"]

def generate_video_miniature(video_path: str, time: int = 15, max_size: int = 480) -> str:
    if not os.path.exists(video_path):
        raise FileNotFoundError(f"Video file {video_path} not found")

    size = get_video_definition(video_path)

    if size["width"] > size["height"]:
        width_ratio = max_size / size["width"]
        height_ratio = width_ratio
    else:
        height_ratio = max_size / size["height"]
        width_ratio = height_ratio

    subprocess.run(
        [
            "ffmpeg", "-y", "-ss", str(time), "-i", video_path, "-frames:v", "1",
            "-vf", f"scale={int(size['width'] * width_ratio)}:{int(size['height'] * height_ratio)}",
            *MINIATURE_WEBP_ARGS, f"{video_path}.thumb.webp"
        ],
        check=True
    )

    return f"{video_path}.thumb.webp"

def generate_image_miniature(image_path: str, max_size: int = 480) -> str:
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Image file {image_path} not found")

    size = get_image_definition(image_path)

    if size["width"] > size["height"]:
        width_ratio = max_size / size["width"]
        height_ratio = width_ratio
    else:
        height_ratio = max_size / size["height"]
        width_ratio = height_ratio

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", image_path, "-frames:v", "1",
            "-vf", f"scale={int(size['width'] * width_ratio)}:{int(size['height'] * height_ratio)}",
            *MINIATURE_WEBP_ARGS, f"{image_path}.thumb.webp"
        ],
        check=True
    )

    return f"{image_path}.thumb.webp"

def guess_media_type(data: bytes, default: str) -> str:
    """
    Detect the media type from the file signature, so content stored before
    the WebM/WebP migration (MP4/PNG) is still served with the right type.
    """
    head = bytes(data[:64])
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if head[:4] == b"\x1aE\xdf\xa3":
        # EBML header: WebM or Matroska
        return "video/x-matroska" if b"matroska" in head else "video/webm"
    if head[4:8] == b"ftyp":
        return "video/mp4"
    return default
