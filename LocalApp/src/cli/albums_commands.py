import logging
from typing import List

import src.utility.config as config_utils
import src.utility.albums as albums_utils
from src.models.users import USER_TYPES
from src.utility.misc import yes_no, parse_int, parse_search_filters

logger = logging.getLogger(__name__)

ALBUM_FIELDS = ("name", "description")


def _api() -> tuple[str, str]:
    config = config_utils.config
    return config.get("api_url", "") or "", config.get("token", "") or ""


def _parse_ids(args: List[str], name: str) -> List[int] | None:
    ids = []
    for arg in args:
        for value in arg.split(","):
            if value.strip() == "":
                continue
            parsed = parse_int(value.strip(), name)
            if parsed is None:
                return None
            ids.append(parsed)
    if len(ids) == 0:
        logger.error(f"{name} is missing")
        return None
    return ids


def command_create_album(args: List[str]):
    """
    Create an album (description is prompted)
    :param args: Album name (str)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 1:
        logger.error("Album name is missing")
        return

    name = " ".join(args).strip()
    description = input("Description: ")
    if albums_utils.create_album(api_url, token, name, description):
        print(f"Album created: {name}")


def command_album_info(args: List[str]):
    """
    Show an album and its contents
    :param args: Album id (int)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 1:
        logger.error("Album id is missing")
        return
    album_id = parse_int(args[0], "Album id")
    if album_id is None:
        return

    album = albums_utils.get_album(api_url, token, album_id)
    if album is None:
        return
    print(f"Name: {album.info.name}")
    print(f"Description: {album.info.description}")
    print(f"Contents ({len(album.contents)}):")
    for content in album.contents:
        print(f"- {content.title} (ID: {content.id})")


def command_search_albums(args: List[str]):
    """
    Search albums containing content matching filters
    :param args: Page (int), filters ("tag:1,2", "!author:3"...)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 1:
        logger.error("Page is missing")
        return
    page = parse_int(args[0], "Page")
    filters = parse_search_filters(args[1:])
    if page is None or filters is None:
        return

    res = albums_utils.search_albums(api_url, token, page=page, **filters)
    if res is not None:
        print(f"Albums (Page {page}/{res.total_pages}, {res.total_albums} total):")
        for album in res.albums:
            print(f"- {album.name} (ID: {album.id})")


def command_update_album(args: List[str]):
    """
    Change an album's name or description
    :param args: Album id (int), field (name or description), new value (str)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 3:
        logger.error("Album id, field or new value is missing")
        return
    album_id = parse_int(args[0], "Album id")
    if album_id is None:
        return
    field = args[1]
    if field not in ALBUM_FIELDS:
        logger.error("Field must be one of: " + ", ".join(ALBUM_FIELDS))
        return
    value = " ".join(args[2:]).strip()

    # The API needs both fields: keep the current value of the one not changed
    album = albums_utils.get_album(api_url, token, album_id)
    if album is None:
        return
    name = value if field == "name" else album.info.name
    description = value if field == "description" else album.info.description

    if albums_utils.update_album(api_url, token, album_id, name, description):
        print(f"Album {album_id} {field} updated")


def command_delete_album(args: List[str]):
    """
    Delete an album (its contents are kept)
    :param args: Album id (int)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 1:
        logger.error("Album id is missing")
        return
    album_id = parse_int(args[0], "Album id")
    if album_id is None:
        return
    if not yes_no(f"Delete album {album_id}?"):
        return
    if albums_utils.delete_album(api_url, token, album_id):
        print(f"Album deleted with ID: {album_id}")


def command_album_add_content(args: List[str]):
    """
    Add contents to an album
    :param args: Album id (int), content ids (int, space or comma separated)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 2:
        logger.error("Album id or content ids are missing")
        return
    album_id = parse_int(args[0], "Album id")
    content_ids = _parse_ids(args[1:], "Content id")
    if album_id is None or content_ids is None:
        return

    for content_id in content_ids:
        if albums_utils.add_content_to_album(api_url, token, album_id, content_id):
            print(f"Content {content_id} added to album {album_id}")


def command_album_remove_content(args: List[str]):
    """
    Remove contents from an album
    :param args: Album id (int), content ids (int, space or comma separated)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 2:
        logger.error("Album id or content ids are missing")
        return
    album_id = parse_int(args[0], "Album id")
    content_ids = _parse_ids(args[1:], "Content id")
    if album_id is None or content_ids is None:
        return

    for content_id in content_ids:
        if albums_utils.remove_content_from_album(api_url, token, album_id, content_id):
            print(f"Content {content_id} removed from album {album_id}")


def command_album_owner(args: List[str]):
    """
    Show who owns an album (admin only)
    :param args: Album id (int)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 1:
        logger.error("Album id is missing")
        return
    album_id = parse_int(args[0], "Album id")
    if album_id is None:
        return

    user = albums_utils.get_album_owner(api_url, token, album_id)
    if user is not None:
        print(f"Owner: {user.username} '{user.nickname}' [{USER_TYPES.get(user.type, user.type)}] (ID: {user.id})")
