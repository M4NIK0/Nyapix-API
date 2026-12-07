import logging
from typing import Any

import requests

from src.models.albums import AlbumContentModel, AlbumListModel
from src.models.users import User

logger = logging.getLogger()


def create_album(api_url: str, token: str, name: str, description: str) -> bool:
    """
    Create an album.
    :param api_url: API base URL
    :param token: Token
    :param name: Album name
    :param description: Album description
    :return: True if creation succeeded; False otherwise
    """

    if api_url == "" or token == "" or name == "":
        logger.error("API URL, token or album name is invalid")
        return False

    resp = requests.post(
        api_url + "/v1/albums",
        json={"name": name, "description": description, "contents": []},
        headers={"Authorization": f"Bearer {token}"},
    )
    if resp.status_code == 200:
        logger.info("Album created successfully")
        return True

    logger.error("Album creation failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def get_album(api_url: str, token: str, album_id: int) -> AlbumContentModel | None:
    """
    Get an album and its contents.
    :param api_url: API base URL
    :param token: Token
    :param album_id: Album ID
    :return: AlbumContentModel or None
    """

    if api_url == "" or token == "" or album_id < 1:
        logger.error("API URL, token or album ID is invalid")
        return None

    resp = requests.get(api_url + "/v1/albums/" + str(album_id), headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 200:
        logger.info("Album retrieved successfully")
        return AlbumContentModel.model_validate(resp.json())

    logger.error("Album retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def search_albums(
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
) -> AlbumListModel | None:
    """
    Search albums containing content matching the filters.
    :param api_url: API base URL
    :param token: Token
    :param needed_tags: Needed tag IDs
    :param needed_characters: Needed character IDs
    :param needed_authors: Needed author IDs
    :param tags_to_exclude: Excluded tag IDs
    :param characters_to_exclude: Excluded character IDs
    :param authors_to_exclude: Excluded author IDs
    :param page: Page number (starting from 1)
    :param max_results: Maximum results per page
    :return: AlbumListModel or None
    """

    if api_url == "" or token == "" or page < 1 or max_results < 1:
        logger.error("API URL, token, page or max results is invalid")
        return None

    params: dict[str, Any] = {"page": page, "max_results": max_results}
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

    resp = requests.get(api_url + "/v1/albums/search", params=params, headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 200:
        logger.info("Albums search succeeded (Page " + str(page) + ")")
        return AlbumListModel.model_validate(resp.json())

    logger.error("Albums search failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def update_album(api_url: str, token: str, album_id: int, name: str, description: str) -> bool:
    """
    Update an album. The API expects both fields, pass the current value to keep one unchanged.
    :param api_url: API base URL
    :param token: Token
    :param album_id: Album ID
    :param name: Album name
    :param description: Album description
    :return: True if update succeeded; False otherwise
    """

    if api_url == "" or token == "" or album_id < 1 or name == "":
        logger.error("API URL, token, album ID or album name is invalid")
        return False

    resp = requests.put(
        api_url + "/v1/albums/" + str(album_id),
        params={"name": name, "description": description},
        headers={"Authorization": f"Bearer {token}"},
    )
    if resp.status_code == 200:
        logger.info("Album updated successfully")
        return True

    logger.error("Album update failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def delete_album(api_url: str, token: str, album_id: int) -> bool:
    """
    Delete an album.
    :param api_url: API base URL
    :param token: Token
    :param album_id: Album ID
    :return: True if deletion succeeded; False otherwise
    """

    if api_url == "" or token == "" or album_id < 1:
        logger.error("API URL, token or album ID is invalid")
        return False

    resp = requests.delete(api_url + "/v1/albums/" + str(album_id), headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 200:
        logger.info("Album deleted successfully")
        return True

    logger.error("Album deletion failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def _album_content_request(method: str, api_url: str, token: str, album_id: int, content_id: int, action: str) -> requests.Response:
    """
    Call /v1/albums/{album_id}/{action}. The API currently declares this route with a typo
    ("/{album_id/add-content", served as a literal path with album_id as query parameter):
    the expected route is tried first, then the literal one, so the client works with both.
    """
    params = {"album_id": album_id, "content_id": content_id}
    headers = {"Authorization": f"Bearer {token}"}

    resp = requests.request(method, f"{api_url}/v1/albums/{album_id}/{action}", params=params, headers=headers)
    if resp.status_code in (404, 405):
        resp = requests.request(method, f"{api_url}/v1/albums/%7Balbum_id/{action}", params=params, headers=headers)
    return resp


def add_content_to_album(api_url: str, token: str, album_id: int, content_id: int) -> bool:
    """
    Add a content to an album.
    :param api_url: API base URL
    :param token: Token
    :param album_id: Album ID
    :param content_id: Content ID
    :return: True if addition succeeded; False otherwise
    """

    if api_url == "" or token == "" or album_id < 1 or content_id < 1:
        logger.error("API URL, token, album ID or content ID is invalid")
        return False

    resp = _album_content_request("POST", api_url, token, album_id, content_id, "add-content")
    if resp.status_code == 200:
        logger.info("Content added to album successfully")
        return True

    logger.error("Adding content to album failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def remove_content_from_album(api_url: str, token: str, album_id: int, content_id: int) -> bool:
    """
    Remove a content from an album.
    :param api_url: API base URL
    :param token: Token
    :param album_id: Album ID
    :param content_id: Content ID
    :return: True if removal succeeded; False otherwise
    """

    if api_url == "" or token == "" or album_id < 1 or content_id < 1:
        logger.error("API URL, token, album ID or content ID is invalid")
        return False

    resp = _album_content_request("DELETE", api_url, token, album_id, content_id, "remove-content")
    if resp.status_code == 200:
        logger.info("Content removed from album successfully")
        return True

    logger.error("Removing content from album failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def get_album_owner(api_url: str, token: str, album_id: int) -> User | None:
    """
    Get album owner (admin only).
    :param api_url: API base URL
    :param token: Token
    :param album_id: Album ID
    :return: User or None
    """

    if api_url == "" or token == "" or album_id < 1:
        logger.error("API URL, token or album ID is invalid")
        return None

    # album_id is also sent as query parameter: the API route currently reads it from there
    resp = requests.get(
        api_url + "/v1/albums/" + str(album_id) + "/who",
        params={"album_id": album_id},
        headers={"Authorization": f"Bearer {token}"},
    )
    if resp.status_code == 200:
        logger.info("Album owner retrieved successfully")
        return User.model_validate(resp.json())

    logger.error("Album owner retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None
