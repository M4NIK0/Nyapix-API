import logging
from typing import List

import src.utility.config as config_utils
import src.utility.users as users_utils
from src.models.users import USER_TYPES, FullUser
from src.utility.misc import yes_no, parse_int, ask_password
from src.utility.pre_run import save_config

logger = logging.getLogger(__name__)

USER_FIELDS = ("username", "nickname", "password")


def _api() -> tuple[str, str]:
    config = config_utils.config
    return config.get("api_url", "") or "", config.get("token", "") or ""


def _print_full_user(user: FullUser):
    print(f"ID: {user.id}")
    print(f"Username: {user.username}")
    print(f"Nickname: {user.nickname}")
    print(f"Account type: {USER_TYPES.get(user.type, user.type)}")
    print(f"Created: {user.creation_date:%Y-%m-%d %H:%M}")
    print(f"Contents: {user.content}, Albums: {user.albums}, Favorites: {user.favorites}")
    print(f"Tags: {user.tags}, Authors: {user.creators}, Characters: {user.characters}")


def _parse_user_update(args: List[str]) -> dict[str, str] | None:
    """
    Parse "<field> [value ...]" into update_me/update_user keyword arguments, password is prompted.
    """
    if len(args) < 1 or args[0] not in USER_FIELDS:
        logger.error("Field must be one of: " + ", ".join(USER_FIELDS))
        return None
    field = args[0]
    if field == "password":
        password = ask_password(confirm=True)
        return {"password": password} if password is not None else None
    value = " ".join(args[1:]).strip()
    if value == "":
        logger.error(f"New {field} is missing")
        return None
    return {field: value}


def command_me_info(args: List[str]):
    """
    Show my account information
    :param args: Empty list
    :return: None
    """
    api_url, token = _api()
    user = users_utils.get_me(api_url, token)
    if user is not None:
        _print_full_user(user)


def command_me_update(args: List[str]):
    """
    Update my account
    :param args: Field (username, nickname or password), new value (password is prompted)
    :return: None
    """
    api_url, token = _api()
    update = _parse_user_update(args)
    if update is None:
        return
    if users_utils.update_me(api_url, token, **update):
        print(f"Your {args[0]} has been updated")


def command_me_delete(args: List[str]):
    """
    Delete my account and logout
    :param args: Empty list
    :return: None
    """
    api_url, token = _api()
    if not yes_no("Delete your account and ALL your content? This cannot be undone"):
        return
    if users_utils.delete_me(api_url, token):
        config_utils.config["token"] = None
        save_config(config_utils.config)
        print("Account deleted")


def command_user_search(args: List[str]):
    """
    Search users by username (admin only)
    :param args: Query (str), page (int)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 2:
        logger.error("Query or page is missing")
        return
    page = parse_int(args[1], "Page")
    if page is None:
        return

    res = users_utils.search_users(api_url, token, args[0], page)
    if res is not None:
        print(f"Users (Page {page}/{res.pages}, {res.total} total):")
        for user in res.users:
            print(f"- {user.username} '{user.nickname}' [{USER_TYPES.get(user.type, user.type)}] (ID: {user.id})")


def command_user_info(args: List[str]):
    """
    Show a user's information (admin only)
    :param args: User id (int)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 1:
        logger.error("User id is missing")
        return
    user_id = parse_int(args[0], "User id")
    if user_id is None:
        return

    user = users_utils.get_user(api_url, token, user_id)
    if user is not None:
        _print_full_user(user)


def command_user_update(args: List[str]):
    """
    Update a user's account (admin only)
    :param args: User id (int), field (username, nickname or password), new value (password is prompted)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 2:
        logger.error("User id or field is missing")
        return
    user_id = parse_int(args[0], "User id")
    if user_id is None:
        return
    update = _parse_user_update(args[1:])
    if update is None:
        return
    if users_utils.update_user(api_url, token, user_id, **update):
        print(f"User {user_id} {args[1]} updated")


def command_user_set_type(args: List[str]):
    """
    Change a user's account type (admin only)
    :param args: User id (int), type (admin, user, guest or 1, 2, 3)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 2:
        logger.error("User id or account type is missing")
        return
    user_id = parse_int(args[0], "User id")
    if user_id is None:
        return

    names = {name: value for value, name in USER_TYPES.items()}
    account_type = names.get(args[1].lower())
    if account_type is None and args[1].isdigit() and int(args[1]) in USER_TYPES:
        account_type = int(args[1])
    if account_type is None:
        logger.error("Account type must be one of: admin, user, guest (or 1, 2, 3)")
        return

    if users_utils.set_user_type(api_url, token, user_id, account_type):
        print(f"User {user_id} is now {USER_TYPES[account_type]}")


def command_user_delete(args: List[str]):
    """
    Delete a user (admin only)
    :param args: User id (int)
    :return: None
    """
    api_url, token = _api()
    if len(args) < 1:
        logger.error("User id is missing")
        return
    user_id = parse_int(args[0], "User id")
    if user_id is None:
        return
    if not yes_no(f"Delete user {user_id} and ALL their content? This cannot be undone"):
        return
    if users_utils.delete_user(api_url, token, user_id):
        print(f"User deleted with ID: {user_id}")
