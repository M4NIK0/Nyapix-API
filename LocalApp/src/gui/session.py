"""
Shared state of the GUI: configuration (the CLI's config.json), logged user, owned contents and name lookups.
Every API call goes through the CLI utilities (src.utility.*).
"""
import logging
import threading
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QObject, Signal

import src.utility.authors as authors_utils
import src.utility.characters as characters_utils
import src.utility.contents as contents_utils
import src.utility.sources as sources_utils
import src.utility.tags as tags_utils
import src.utility.users as users_utils
from src.models.users import FullUser
from src.utility.config import config
from src.utility.pre_run import save_config

logger = logging.getLogger(__name__)

OWNED_PAGE_SIZE = 100


@dataclass(frozen=True)
class Entity:
    id: int
    name: str


@dataclass(frozen=True)
class EntityKind:
    key: str  # "tag", "author", "character", "source"
    label: str  # singular display name
    plural: str  # plural display name
    paginated: bool  # the API lists it by pages (sources are listed at once)


KINDS = {
    "tag": EntityKind("tag", "Tag", "Tags", True),
    "character": EntityKind("character", "Character", "Characters", True),
    "author": EntityKind("author", "Author", "Authors", True),
    "source": EntityKind("source", "Source", "Sources", False),
}


def credentials() -> tuple[str, str]:
    """(api_url, token) from the shared configuration, empty strings when missing."""
    return (config.get("api_url") or "").rstrip("/"), config.get("token") or ""


class Session(QObject):
    """Singleton (see `session` below). Signals are emitted in the UI thread."""
    message = Signal(str, bool)  # text, is_error
    user_changed = Signal(object)  # FullUser | None
    owned_changed = Signal()
    entities_changed = Signal(str)  # kind key, after a create/rename/delete

    def __init__(self):
        super().__init__()
        self.user: FullUser | None = None
        self.owned: set[int] = set()
        self._names: dict[str, dict[int, str]] = {k: {} for k in KINDS}
        self._lock = threading.Lock()

    # --- notifications ---------------------------------------------------------------------------------------------

    def notify(self, text: str, error: bool = False) -> None:
        if error:
            logger.warning("UI error: %s", text)
        self.message.emit(text, error)

    # --- configuration ---------------------------------------------------------------------------------------------

    @staticmethod
    def save_config() -> None:
        save_config(config)

    @staticmethod
    def config():
        return config

    def clear_caches(self) -> None:
        """Forget names and ownership (i.e. after changing API URL or account)."""
        with self._lock:
            for names in self._names.values():
                names.clear()
        self.owned = set()
        self.owned_changed.emit()

    # --- account ---------------------------------------------------------------------------------------------------

    def set_user(self, user: FullUser | None) -> None:
        self.user = user
        self.user_changed.emit(user)

    def is_owned(self, content_id: int) -> bool:
        return content_id in self.owned

    def set_owned(self, owned: set[int]) -> None:
        self.owned = owned
        self.owned_changed.emit()

    @staticmethod
    def fetch_user() -> FullUser | None:
        """Blocking: current account, None when the token is missing or invalid."""
        api_url, token = credentials()
        if token == "":
            return None
        return users_utils.get_me(api_url, token)

    @staticmethod
    def fetch_owned_ids() -> set[int]:
        """Blocking: IDs of every content uploaded by the logged user (to know which can be edited)."""
        api_url, token = credentials()
        owned: set[int] = set()
        page = 1
        while True:
            result = contents_utils.get_my_contents(api_url, token, page, OWNED_PAGE_SIZE)
            if result is None:
                break
            owned.update(c.id for c in result.contents)
            if page >= result.total_pages or not result.contents:
                break
            page += 1
        return owned

    # --- names (tags, characters, authors, sources) ----------------------------------------------------------------

    def remember(self, kind: str, entities: list[Entity]) -> None:
        with self._lock:
            for entity in entities:
                self._names[kind][entity.id] = entity.name

    def cached_name(self, kind: str, entity_id: int) -> str | None:
        with self._lock:
            return self._names[kind].get(entity_id)

    def resolve_names(self, kind: str, ids: list[int]) -> list[Entity]:
        """Blocking: get names of IDs (cached), unknown ones are shown as '#id'."""
        api_url, token = credentials()
        missing = [i for i in ids if self.cached_name(kind, i) is None]
        if not missing:
            pass
        elif kind == "source":
            self.list_entities(kind, 1)  # sources come all at once
        else:
            getter: Callable[[str, str, int], str | None] = {
                "tag": tags_utils.get_tag_name,
                "character": characters_utils.get_character_name,
                "author": authors_utils.get_author_name,
            }[kind]
            for entity_id in missing:
                name = getter(api_url, token, entity_id)
                if name is not None:
                    self.remember(kind, [Entity(entity_id, name)])
        return [Entity(i, self.cached_name(kind, i) or f"#{i}") for i in ids]

    def list_entities(self, kind: str, page: int) -> tuple[list[Entity], int] | None:
        """Blocking: one page of entities (sources: all of them), with total page count."""
        api_url, token = credentials()
        if kind == "source":
            result = sources_utils.get_sources(api_url, token)
            if result is None:
                return None
            entities = sorted((Entity(s.id, s.name) for s in result), key=lambda e: e.name.lower())
            self.remember(kind, entities)
            return entities, 1
        lister = {"tag": tags_utils.get_tags, "character": characters_utils.get_characters, "author": authors_utils.get_authors}[kind]
        result = lister(api_url, token, page)
        if result is None:
            return None
        entities = [Entity(e.id, e.name) for e in getattr(result, kind + "s")]
        self.remember(kind, entities)
        return entities, max(result.total_pages, 1)

    def search_entities(self, kind: str, query: str) -> list[Entity] | None:
        """Blocking: entities whose name contains query (first page of the list when query is empty)."""
        query = query.strip()
        if query == "" or kind == "source":
            listed = self.list_entities(kind, 1)
            if listed is None:
                return None
            entities = listed[0]
            if query:
                entities = [e for e in entities if query.lower() in e.name.lower()]
            return entities
        api_url, token = credentials()
        searcher = {"tag": tags_utils.search_tags, "character": characters_utils.search_characters, "author": authors_utils.search_authors}[kind]
        result = searcher(api_url, token, query, 1)
        if result is None:
            return None
        entities = [Entity(e.id, e.name) for e in getattr(result, kind + "s")]
        self.remember(kind, entities)
        return entities

    def create_entity(self, kind: str, name: str) -> Entity | None:
        """Blocking: create an entity and return it with its new ID."""
        api_url, token = credentials()
        creator, id_getter = {
            "tag": (tags_utils.create_tag, tags_utils.get_tag_id),
            "character": (characters_utils.create_character, characters_utils.get_character_id),
            "author": (authors_utils.create_author, authors_utils.get_author_id),
            "source": (sources_utils.create_source, sources_utils.get_source_id),
        }[kind]
        if not creator(api_url, token, name):
            return None
        entity_id = id_getter(api_url, token, name)
        if entity_id is None:
            # The API stores some names normalized (lowercase, spaces as underscores) but looks them up as given
            normalized = name.strip().lower().replace(" ", "_")
            entity_id = id_getter(api_url, token, normalized) if normalized != name else None
        if entity_id is None:
            return None
        # The API may normalize names (tags: lowercase, underscores), keep what it stored
        entity = self.resolve_names(kind, [entity_id])[0] if kind != "source" else Entity(entity_id, name)
        self.remember(kind, [entity])
        return entity

    def rename_entity(self, kind: str, entity_id: int, name: str) -> bool:
        api_url, token = credentials()
        editor = {"tag": tags_utils.edit_tag, "character": characters_utils.edit_character,
                  "author": authors_utils.edit_author, "source": sources_utils.edit_source}[kind]
        if not editor(api_url, token, entity_id, name):
            return False
        with self._lock:
            self._names[kind].pop(entity_id, None)
        return True

    def delete_entity(self, kind: str, entity_id: int) -> bool:
        api_url, token = credentials()
        deleter = {"tag": tags_utils.delete_tag, "character": characters_utils.delete_character,
                   "author": authors_utils.delete_author, "source": sources_utils.delete_source}[kind]
        if not deleter(api_url, token, entity_id):
            return False
        with self._lock:
            self._names[kind].pop(entity_id, None)
        return True


session = Session()
