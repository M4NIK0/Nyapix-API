import json
import logging
import os
from typing import Any, Callable, Optional

import requests

from src.models.contents import Content, ContentListModel, ContentPostModel

logger = logging.getLogger()


def get_my_contents(api_url: str, token: str, page: int, max_results: int = 10) -> ContentListModel | None:
    """
    Get authenticated user contents from server.
    :param api_url: API base URL
    :param token: Token
    :param page: Page number (starting from 1)
    :param max_results: Maximum results per page
    :return: ContentListModel or None
    """

    if api_url == "" or token == "" or page < 1 or max_results < 1:
        logger.error("API URL, token, page or max results is invalid")
        return None

    resp = requests.get(
        f"{api_url}/v1/content/my?page={page-1}&max_results={max_results}",
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        contents = ContentListModel.model_validate(resp.json())
        logger.info("My contents retrieved successfully (Page " + str(page) + ")")
        return contents

    logger.error("My contents retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def search_contents(
        api_url: str,
        token: str,
        needed_tags: list[int] | None = None,
        needed_characters: list[int] | None = None,
        needed_authors: list[int] | None = None,
        tags_to_exclude: list[int] | None = None,
        characters_to_exclude: list[int] | None = None,
        authors_to_exclude: list[int] | None = None,
        page: int = 1,
        max_results: int = 10,
) -> ContentListModel | None:
    """
    Search contents on server.
    :param api_url: API base URL
    :param token: Token
    :param needed_tags: Needed tag IDs
    :param needed_characters: Needed character IDs
    :param needed_authors: Needed author IDs
    :param tags_to_exclude: Excluded tag IDs
    :param characters_to_exclude: Excluded character IDs
    :param authors_to_exclude: Excluded author IDs
    :param page: Page number
    :param max_results: Maximum results per page
    :return: ContentListModel or None
    """

    if api_url == "" or token == "" or page < 1 or max_results < 1:
        logger.error("API URL, token, page or max results is invalid")
        return None

    params: dict[str, Any] = {
        "page": page,
        "max_results": max_results,
    }

    if needed_tags:
        params["needed_tags"] = needed_tags
    if needed_characters:
        params["needed_characters"] = needed_characters
    if needed_authors:
        params["needed_authors"] = needed_authors
    if tags_to_exclude:
        params["tags_to_exclude"] = tags_to_exclude
    if characters_to_exclude:
        params["characters_to_exclude"] = characters_to_exclude
    if authors_to_exclude:
        params["authors_to_exclude"] = authors_to_exclude

    resp = requests.get(
        f"{api_url}/v1/content/search",
        params=params,
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        contents = ContentListModel.model_validate(resp.json())
        logger.info("Contents search succeeded (Page " + str(page) + ")")
        return contents

    logger.error("Contents search failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def get_content(api_url: str, token: str, content_id: int) -> Content | None:
    """
    Get content by ID.
    :param api_url: API base URL
    :param token: Token
    :param content_id: Content ID
    :return: Content or None
    """

    if api_url == "" or token == "" or content_id < 1:
        logger.error("API URL, token or content ID is invalid")
        return None

    resp = requests.get(
        f"{api_url}/v1/content/{content_id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        content = Content.model_validate(resp.json())
        logger.info("Content retrieved successfully")
        return content

    logger.error("Content retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def get_content_owner(api_url: str, token: str, content_id: int) -> dict[str, Any] | None:
    """
    Get content owner.
    :param api_url: API base URL
    :param token: Token
    :param content_id: Content ID
    :return: User payload or None
    """

    if api_url == "" or token == "" or content_id < 1:
        logger.error("API URL, token or content ID is invalid")
        return None

    resp = requests.get(
        f"{api_url}/v1/content/{content_id}/who",
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        logger.info("Content owner retrieved successfully")
        return resp.json()

    logger.error("Content owner retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None

_EXTENSIONS = {
    "image/webp": ".webp",
    "image/png": ".png",
    "video/webm": ".webm",
    "video/x-matroska": ".mkv",
    "video/mp4": ".mp4",
    "audio/wav": ".wav",
}

def _extension_from_response(resp) -> Optional[str]:
    """File extension matching the media type sent by the API (WebM/WebP, or legacy MP4/PNG)."""
    content_type = resp.headers.get("Content-Type", "").split(";")[0].strip()
    return _EXTENSIONS.get(content_type)

def download_content(
        target_url: str,
        token: str,
        file_path: str,
        progress: Optional[Callable[[int, int | None], bool | None]] = None,
) -> str | None:
    """
    Download content from a target URL.
    :param target_url: Target URL
    :param token: Token
    :param file_path: Path of the file to save, not including extension
    :param progress: Optional callback(bytes received, total bytes or None), return False to cancel
    :return: Path of the saved file (extension included) or None
    """

    if target_url == "" or token == "" or file_path == "":
        logger.error("Target URL, token or file name is invalid")
        return None

    resp = requests.get(
        target_url,
        headers={"Authorization": f"Bearer {token}"},
        stream=True,
    )

    if resp.status_code != 200:
        logger.error("Content download failed (Error " + str(resp.status_code) + ")")
        logger.warning(resp.text)
        return None

    extension = _extension_from_response(resp)
    if extension is None:
        if "image" in target_url:
            extension = ".webp"
        elif "video" in target_url:
            extension = ".webm"
        elif "audio" in target_url:
            extension = ".wav"
    if extension is not None and not file_path.endswith(extension):
        file_path += extension

    total = int(resp.headers["Content-Length"]) if resp.headers.get("Content-Length", "").isdigit() else None
    received = 0
    with open(file_path, "wb") as f:
        for chunk in resp.iter_content(chunk_size=65536):
            f.write(chunk)
            received += len(chunk)
            if progress is not None and progress(received, total) is False:
                resp.close()
                break
        else:
            logger.info("Content downloaded successfully to " + file_path)
            return file_path

    os.remove(file_path)
    logger.warning("Content download cancelled")
    return None

def download_thumb(api_url: str, token: str, content_id: int, file_path: str) -> None:
    """
    Download content thumb by ID.
    :param api_url: API base URL
    :param token: Token
    :param content_id: Content ID
    :param file_path: Path of the file to save, not including extension
    """

    if api_url == "" or token == "" or content_id < 1 or file_path == "":
        logger.error("API URL, token, content ID or file name is invalid")
        return

    resp = requests.get(
        f"{api_url}/v1/content/{content_id}/thumb",
        headers={"Authorization": f"Bearer {token}"},
        stream=True,
    )

    extension = _extension_from_response(resp) or ".webp"
    if not file_path.endswith(extension):
        file_path += extension

    if resp.status_code == 200:
        with open(file_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
        logger.info("Content thumb downloaded successfully to " + file_path)
    else:
        logger.error("Content thumb download failed (Error " + str(resp.status_code) + ")")
        logger.warning(resp.text)

def update_content(api_url: str, token: str, content_id: int, content_update: dict[str, Any]) -> bool:
    """
    Update content by ID.
    :param api_url: API base URL
    :param token: Token
    :param content_id: Content ID
    :param content_update: ContentUpdateModel payload as dict
    :return: True if update succeeded; False otherwise
    """

    if api_url == "" or token == "" or content_id < 1 or len(content_update) == 0:
        logger.error("API URL, token, content ID or update payload is invalid")
        return False

    resp = requests.put(
        f"{api_url}/v1/content/{content_id}",
        json=content_update,
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        logger.info("Content updated successfully")
        return True

    logger.error("Content update failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def delete_content(api_url: str, token: str, content_id: int) -> bool:
    """
    Delete content by ID.
    :param api_url: API base URL
    :param token: Token
    :param content_id: Content ID
    :return: True if deletion succeeded; False otherwise
    """

    if api_url == "" or token == "" or content_id < 1:
        logger.error("API URL, token or content ID is invalid")
        return False

    resp = requests.delete(
        f"{api_url}/v1/content/{content_id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        logger.info("Content deleted successfully")
        return True

    logger.error("Content deletion failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def create_content(
        api_url: str,
        token: str,
        title: str,
        description: str,
        source_id: int,
        tags: list[int],
        characters: list[int],
        authors: list[int],
        is_private: bool,
        files: dict[str, Any],
) -> bool:
    """
    Create content using multipart/form-data.
    :param api_url: API base URL
    :param token: Token
    :param title: Content title
    :param description: Content description
    :param source_id: Source ID
    :param tags: Tag IDs
    :param characters: Character IDs
    :param authors: Author IDs
    :param is_private: Whether content is private
    :param files: Multipart files map
    :return: True if creation succeeded; False otherwise
    """

    if api_url == "" or token == "" or len(files) == 0:
        logger.error("API URL, token or files payload is invalid")
        return False

    content_data = {
        "title": title,
        "description": description,
        "source_id": source_id,
        "tags": tags,
        "characters": characters,
        "authors": authors,
        "is_private": is_private,
    }
    
    form_data = {
        "content": json.dumps(content_data),
    }

    resp = requests.post(
        f"{api_url}/v1/content",
        data=form_data,
        files=files,
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        logger.info("Content created successfully")
        return True

    logger.error("Content creation failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False



def get_content_thumb(api_url: str, token: str, content_id: int) -> bytes | None:
    """
    Get content thumb.
    :param api_url: API base URL
    :param token: Token
    :param content_id: Content ID
    :return: Raw thumb bytes or None
    """

    if api_url == "" or token == "" or content_id < 1:
        logger.error("API URL, token or content ID is invalid")
        return None

    resp = requests.get(
        f"{api_url}/v1/content/{content_id}/thumb",
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        logger.info("Content thumb retrieved successfully")
        return resp.content

    logger.error("Content thumb retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def get_media_content_id(api_url: str, token: str, media_type: str, media_id: int) -> int | None:
    """
    Get the content ID owning a media (video, image or audio ID, as found in content URLs).
    :param api_url: API base URL
    :param token: Token
    :param media_type: "video", "image" or "audio"
    :param media_id: Media ID
    :return: Content ID or None
    """

    if api_url == "" or token == "" or media_type not in ("video", "image", "audio") or media_id < 1:
        logger.error("API URL, token, media type or media ID is invalid")
        return None

    resp = requests.get(
        f"{api_url}/v1/content/{media_type}/{media_id}/content-id",
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        logger.info("Media content ID retrieved successfully")
        return int(resp.text)

    logger.error("Media content ID retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def get_video_manifest(api_url: str, token: str, video_id: int) -> str | None:
    """
    Get the DASH manifest (MPD) used to stream a video in chunks.
    :param api_url: API base URL
    :param token: Token
    :param video_id: Video ID (as found in the content URL)
    :return: Manifest XML or None
    """

    if api_url == "" or token == "" or video_id < 1:
        logger.error("API URL, token or video ID is invalid")
        return None

    resp = requests.get(
        f"{api_url}/v1/content/video/{video_id}/manifest",
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        logger.info("Video manifest retrieved successfully")
        return resp.text

    logger.error("Video manifest retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def get_video_segment(api_url: str, token: str, video_id: int, chunk_id: int) -> bytes | None:
    """
    Get one streaming chunk of a video (chunk numbers are listed in the manifest as "segments/{n}").
    :param api_url: API base URL
    :param token: Token
    :param video_id: Video ID (as found in the content URL)
    :param chunk_id: Chunk number
    :return: Raw chunk bytes or None
    """

    if api_url == "" or token == "" or video_id < 1 or chunk_id < 0:
        logger.error("API URL, token, video ID or chunk ID is invalid")
        return None

    resp = requests.get(
        f"{api_url}/v1/content/video/{video_id}/segments/{chunk_id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    if resp.status_code == 200:
        logger.info("Video chunk retrieved successfully")
        return resp.content

    logger.error("Video chunk retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None
