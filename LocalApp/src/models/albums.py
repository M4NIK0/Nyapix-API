from pydantic import BaseModel

from src.models.contents import Content


class Album(BaseModel):
    id: int
    name: str
    description: str


class AlbumContentModel(BaseModel):
    info: Album
    contents: list[Content]


class AlbumListModel(BaseModel):
    albums: list[Album]
    total_pages: int
    total_albums: int
