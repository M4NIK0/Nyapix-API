import datetime

from pydantic import BaseModel

USER_TYPES = {1: "admin", 2: "user", 3: "guest"}


class User(BaseModel):
    id: int
    username: str
    nickname: str
    type: int


class FullUser(User):
    tags: int
    creators: int
    characters: int
    favorites: int
    content: int
    albums: int
    creation_date: datetime.datetime


class UserListModel(BaseModel):
    users: list[User]
    total: int
    pages: int
