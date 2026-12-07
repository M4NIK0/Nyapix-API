import logging

import requests

from src.models.users import FullUser, User, UserListModel

logger = logging.getLogger()


def _user_update_payload(username: str | None, nickname: str | None, password: str | None) -> dict:
    payload = {}
    if username is not None:
        payload["username"] = username
    if nickname is not None:
        payload["nickname"] = nickname
    if password is not None:
        payload["password"] = password
    return payload


def get_me(api_url: str, token: str) -> FullUser | None:
    """
    Get authenticated user information.
    :param api_url: API base URL
    :param token: Token
    :return: FullUser or None
    """

    if api_url == "" or token == "":
        logger.error("API URL or token is invalid")
        return None

    resp = requests.get(api_url + "/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 200:
        logger.info("User information retrieved successfully")
        return FullUser.model_validate(resp.json())

    logger.error("User information retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def update_me(api_url: str, token: str, username: str | None = None, nickname: str | None = None, password: str | None = None) -> bool:
    """
    Update authenticated user account.
    :param api_url: API base URL
    :param token: Token
    :param username: New username (None to keep)
    :param nickname: New nickname (None to keep)
    :param password: New password (None to keep)
    :return: True if update succeeded; False otherwise
    """

    payload = _user_update_payload(username, nickname, password)
    if api_url == "" or token == "" or len(payload) == 0:
        logger.error("API URL, token or update payload is invalid")
        return False

    resp = requests.put(api_url + "/v1/users/me", json=payload, headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 200:
        logger.info("Account updated successfully")
        return True

    logger.error("Account update failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def delete_me(api_url: str, token: str) -> bool:
    """
    Delete authenticated user account.
    :param api_url: API base URL
    :param token: Token
    :return: True if deletion succeeded; False otherwise
    """

    if api_url == "" or token == "":
        logger.error("API URL or token is invalid")
        return False

    resp = requests.delete(api_url + "/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 200:
        logger.info("Account deleted successfully")
        return True

    logger.error("Account deletion failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def search_users(api_url: str, token: str, query: str, page: int, max_results: int = 20) -> UserListModel | None:
    """
    Search users by username (admin only).
    :param api_url: API base URL
    :param token: Token
    :param query: Part of the username
    :param page: Page number (starting from 1)
    :param max_results: Maximum results per page
    :return: UserListModel or None
    """

    if api_url == "" or token == "" or page < 1 or max_results < 1:
        logger.error("API URL, token, page or max results is invalid")
        return None

    # The API counts user pages from 0
    resp = requests.get(
        api_url + "/v1/users/search",
        params={"user_query": query, "max_results": max_results, "page": page - 1},
        headers={"Authorization": f"Bearer {token}"},
    )
    if resp.status_code == 200:
        logger.info("Users retrieved successfully (Page " + str(page) + ")")
        return UserListModel.model_validate(resp.json())

    logger.error("Users search failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def get_user(api_url: str, token: str, user_id: int) -> FullUser | None:
    """
    Get user information by ID (admin only).
    :param api_url: API base URL
    :param token: Token
    :param user_id: User ID
    :return: FullUser or None
    """

    if api_url == "" or token == "" or user_id < 1:
        logger.error("API URL, token or user ID is invalid")
        return None

    resp = requests.get(api_url + "/v1/users/" + str(user_id), headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 200:
        logger.info("User retrieved successfully")
        return FullUser.model_validate(resp.json())

    logger.error("User retrieval failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return None


def update_user(api_url: str, token: str, user_id: int, username: str | None = None, nickname: str | None = None, password: str | None = None) -> bool:
    """
    Update a user account by ID (admin only).
    :param api_url: API base URL
    :param token: Token
    :param user_id: User ID
    :param username: New username (None to keep)
    :param nickname: New nickname (None to keep)
    :param password: New password (None to keep)
    :return: True if update succeeded; False otherwise
    """

    payload = _user_update_payload(username, nickname, password)
    if api_url == "" or token == "" or user_id < 1 or len(payload) == 0:
        logger.error("API URL, token, user ID or update payload is invalid")
        return False

    resp = requests.put(api_url + "/v1/users/" + str(user_id), json=payload, headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 200:
        logger.info("User updated successfully")
        return True

    logger.error("User update failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def set_user_type(api_url: str, token: str, user_id: int, account_type: int) -> bool:
    """
    Change a user account type (admin only).
    :param api_url: API base URL
    :param token: Token
    :param user_id: User ID
    :param account_type: 1: admin, 2: user, 3: guest
    :return: True if update succeeded; False otherwise
    """

    if api_url == "" or token == "" or user_id < 1 or account_type not in (1, 2, 3):
        logger.error("API URL, token, user ID or account type is invalid")
        return False

    resp = requests.put(
        api_url + "/v1/users/" + str(user_id) + "/account-type",
        params={"account_type": account_type},
        headers={"Authorization": f"Bearer {token}"},
    )
    if resp.status_code == 200:
        logger.info("User account type updated successfully")
        return True

    logger.error("User account type update failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False


def delete_user(api_url: str, token: str, user_id: int) -> bool:
    """
    Delete a user by ID (admin only).
    :param api_url: API base URL
    :param token: Token
    :param user_id: User ID
    :return: True if deletion succeeded; False otherwise
    """

    if api_url == "" or token == "" or user_id < 1:
        logger.error("API URL, token or user ID is invalid")
        return False

    resp = requests.delete(api_url + "/v1/users/" + str(user_id), headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 200:
        logger.info("User deleted successfully")
        return True

    logger.error("User deletion failed (Error " + str(resp.status_code) + ")")
    logger.warning(resp.text)
    return False
