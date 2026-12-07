import math
import os
from typing import Union, List, Tuple

from models.content import ContentModel
from utility.logging import logger
import bcrypt
import models.users as users_models
from utility.media import get_video_length

def add_video(db, content_id: int, file_path: str, manifest: str, chunk_paths: List[str]) -> bool:
    """
    Store a video both as a single WebM file (download) and as DASH chunks (streaming), in one transaction.
    Chunk numbers match the "segments/{n}" URLs of the manifest.
    """
    cursor = db.cursor()
    try:
        with open(file_path, "rb") as file:
            cursor.execute("INSERT INTO nyapixvideo (content_id, data) VALUES (%s, %s)", (content_id, file.read()))

        total_length = math.ceil(get_video_length(file_path))
        cursor.execute("INSERT INTO nyapixvideo_metadata (content_id, total_chunks, total_length, manifest) VALUES (%s, %s, %s, %s) RETURNING id",
                       (content_id, len(chunk_paths), total_length, manifest))
        metadata_id = cursor.fetchone()[0]

        for chunk_number, chunk_path in enumerate(chunk_paths):
            with open(chunk_path, "rb") as file:
                cursor.execute("INSERT INTO nyapixvideo_chunks (video_id, chunk_number, data) VALUES (%s, %s, %s)",
                               (metadata_id, chunk_number, file.read()))
        db.commit()
        return True
    except Exception as e:
        db.rollback()
        logger.error("Error adding video")
        logger.error(e)
        return False
    finally:
        cursor.close()

def get_video(db, content_id: int) -> Union[bytes, None]:
    cursor = db.cursor()
    try:
        cursor.execute("SELECT data FROM nyapixvideo WHERE id = %s", (content_id,))
        result = cursor.fetchone()
        return result[0]
    except Exception as e:
        logger.error("Error getting video")
        logger.error(e)
        return None
    finally:
        cursor.close()

def get_image(db, content_id: int) -> Union[bytes, None]:
    cursor = db.cursor()
    try:
        cursor.execute("SELECT data FROM nyapiximage WHERE id = %s", (content_id,))
        result = cursor.fetchone()
        return result[0]
    except Exception as e:
        logger.error("Error getting image")
        logger.error(e)
        return None
    finally:
        cursor.close()

def get_audio(db, content_id: int) -> Union[bytes, None]:
    cursor = db.cursor()
    try:
        cursor.execute("SELECT data FROM nyapixaudio WHERE id = %s", (content_id,))
        result = cursor.fetchone()
        return result[0]
    except Exception as e:
        logger.error("Error getting audio")
        logger.error(e)
        return None
    finally:
        cursor.close()

def get_video_manifest(db, video_id: int) -> Union[str, None]:
    cursor = db.cursor()
    try:
        cursor.execute("SELECT m.manifest FROM nyapixvideo_metadata m JOIN nyapixvideo v ON v.content_id = m.content_id WHERE v.id = %s",
                       (video_id,))
        result = cursor.fetchone()
        return result[0] if result is not None else None
    except Exception as e:
        logger.error("Error getting video manifest")
        logger.error(e)
        return None
    finally:
        cursor.close()

def get_video_chunk(db, video_id: int, chunk_number: int) -> Union[bytes, None]:
    cursor = db.cursor()
    try:
        cursor.execute("SELECT c.data FROM nyapixvideo_chunks c "
                       "JOIN nyapixvideo_metadata m ON c.video_id = m.id "
                       "JOIN nyapixvideo v ON v.content_id = m.content_id "
                       "WHERE v.id = %s AND c.chunk_number = %s", (video_id, chunk_number))
        result = cursor.fetchone()
        return bytes(result[0]) if result is not None else None
    except Exception as e:
        logger.error("Error getting video chunk")
        logger.error(e)
        return None
    finally:
        cursor.close()

def add_image(db, content_id: int, file_path: str) -> bool:
    cursor = db.cursor()
    try:
        with open(file_path, "rb") as file:
            data = file.read()
            cursor.execute("INSERT INTO nyapiximage (content_id, data) VALUES (%s, %s)", (content_id, data))
        db.commit()
        return True
    except Exception as e:
        logger.error("Error adding image")
        logger.error(e)
        return False
    finally:
        cursor.close()

def add_audio(db, content_id: int, file_path: str) -> bool:
    cursor = db.cursor()
    try:
        with open(file_path, "rb") as file:
            data = file.read()
            cursor.execute("INSERT INTO nyapixaudio (content_id, data) VALUES (%s, %s)", (content_id, data))
        db.commit()
        return True
    except Exception as e:
        logger.error("Error adding audio")
        logger.error(e)
        return False
    finally:
        cursor.close()
