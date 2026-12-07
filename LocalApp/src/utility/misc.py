import getpass
import logging

def yes_no(question: str) -> bool:
    while True:
        answer = input(question + " (y/n): ")
        if answer.lower() == "y":
            return True
        elif answer.lower() == "n":
            return False

_logger = logging.getLogger(__name__)

# Search filters: "tag:1,2" keeps content with tags 1 and 2, "!tag:3" (or "-tag:3") excludes tag 3
_FILTER_KINDS = {
    "tag": "tags", "tags": "tags",
    "character": "characters", "characters": "characters",
    "author": "authors", "authors": "authors",
}
SEARCH_FILTERS_HELP = "filters: tag:1,2 character:3 author:4, prefix with ! to exclude (!tag:5)"


def parse_int(value: str, name: str) -> int | None:
    """
    Parse an integer argument, logging an error if invalid.
    :param value: Raw argument
    :param name: Argument name for the error message
    :return: Integer or None
    """
    try:
        return int(value)
    except ValueError:
        _logger.error(f"{name} is not an integer")
        return None


def parse_id_list(value: str) -> list[int] | None:
    """
    Parse comma separated IDs ("1,2,3"), "none" gives an empty list.
    :param value: Raw argument
    :return: List of IDs or None if invalid
    """
    if value.strip().lower() == "none":
        return []
    try:
        return [int(i.strip()) for i in value.split(",") if i.strip() != ""]
    except ValueError:
        _logger.error("IDs must be integers separated by commas")
        return None


def parse_search_filters(args: list[str]) -> dict[str, list[int]] | None:
    """
    Parse search filters into search_contents/search_albums keyword arguments.
    :param args: Filters ("tag:1,2", "!author:3"...)
    :return: Keyword arguments or None if a filter is invalid
    """
    filters: dict[str, list[int]] = {}
    for arg in args:
        exclude = arg[0] in ("!", "-")
        raw = arg[1:] if exclude else arg
        if ":" not in raw:
            _logger.error(f"Invalid filter '{arg}' ({SEARCH_FILTERS_HELP})")
            return None
        kind, ids = raw.split(":", 1)
        kind = _FILTER_KINDS.get(kind.lower())
        ids = parse_id_list(ids)
        if kind is None or ids is None:
            _logger.error(f"Invalid filter '{arg}' ({SEARCH_FILTERS_HELP})")
            return None
        key = f"{kind}_to_exclude" if exclude else f"needed_{kind}"
        filters[key] = filters.get(key, []) + ids
    return filters


def ask_password(confirm: bool = False) -> str | None:
    """
    Ask a password without echoing it.
    :param confirm: Ask twice and check both match
    :return: Password or None if empty or not matching
    """
    password = getpass.getpass("Password: ")
    if password == "":
        _logger.error("Password is empty")
        return None
    if confirm and getpass.getpass("Confirm password: ") != password:
        _logger.error("Passwords do not match")
        return None
    return password
