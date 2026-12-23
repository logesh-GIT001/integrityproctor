"""Private storage for webcam snapshots and exam audio.

Files are identified by a key such as "snapshots/event_ab12.jpg". They live in
Supabase when it is configured, otherwise on local disk, and are only served
through signed links (see security.media_url).
"""
import os
import re
from typing import Optional
from urllib.parse import urlparse

import httpx

UPLOAD_DIR = os.getenv("UPLOAD_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "uploads")
BUCKET = "proctor-uploads"
MAX_SNAPSHOT_BYTES = 2 * 1024 * 1024
MAX_AUDIO_BYTES = 50 * 1024 * 1024

_KEY = re.compile(r"(snapshots|audio)/[A-Za-z0-9_-]+\.(jpg|png|webp|webm)")
CONTENT_TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp", "webm": "audio/webm"}


def valid_key(key: str) -> bool:
    return _KEY.fullmatch(key) is not None


def content_type(key: str) -> str:
    return CONTENT_TYPES[key.rsplit(".", 1)[1]]


def image_extension(data: bytes) -> Optional[str]:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def key_from_stored(value: Optional[str]) -> Optional[str]:
    """Accepts a key, or the public path or URL that older versions stored."""
    if not value:
        return None
    path = urlparse(value).path
    if f"/{BUCKET}/" in path:
        key = path.split(f"/{BUCKET}/", 1)[1]
    elif path.startswith("/static/uploads/"):
        key = path.removeprefix("/static/uploads/")
        if "/" not in key:
            key = f"audio/{key}"
    else:
        key = path
    return key if valid_key(key) else None


def local_path(key: str) -> str:
    # Audio has always been stored at the top of the uploads folder.
    folder, name = key.split("/", 1)
    return os.path.join(UPLOAD_DIR, name) if folder == "audio" else os.path.join(UPLOAD_DIR, folder, name)


def _supabase() -> Optional[tuple[str, dict]]:
    url, key = os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY")
    if not url or not key:
        return None
    return f"{url.rstrip('/')}/storage/v1/object", {"Authorization": f"Bearer {key}", "apikey": key}


async def save(key: str, data: bytes) -> None:
    remote = _supabase()
    if remote:
        base, headers = remote
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(
                    f"{base}/{BUCKET}/{key}",
                    content=data,
                    headers={**headers, "Content-Type": content_type(key), "x-upsert": "true"},
                )
            if response.status_code == 200:
                return
            print(f"Supabase upload failed ({response.status_code})")
        except httpx.HTTPError as error:
            print(f"Supabase upload failed: {type(error).__name__}")
    path = local_path(key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as file:
        file.write(data)


async def fetch_remote(key: str) -> Optional[bytes]:
    remote = _supabase()
    if not remote:
        return None
    base, headers = remote
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(f"{base}/authenticated/{BUCKET}/{key}", headers=headers)
        return response.content if response.status_code == 200 else None
    except httpx.HTTPError:
        return None


def delete(keys: list[str]) -> None:
    for key in keys:
        try:
            os.remove(local_path(key))
        except FileNotFoundError:
            pass
    remote = _supabase()
    if remote and keys:
        base, headers = remote
        try:
            httpx.request("DELETE", f"{base}/{BUCKET}", json={"prefixes": keys}, headers=headers, timeout=20.0)
        except httpx.HTTPError as error:
            print(f"Supabase delete failed: {type(error).__name__}")
