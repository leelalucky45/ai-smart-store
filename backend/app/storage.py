"""A small client for Supabase Storage, used for return photos.

The bucket is private: nothing in it has a public URL. Only this backend, with the
service role key, can read or write it. Customers and admins see a photo through a
signed URL that stops working after a few minutes.
"""

import logging

import httpx

from app.config import settings

logger = logging.getLogger("uvicorn.error")

BUCKET = "return-evidence"
SIGNED_URL_SECONDS = 10 * 60
TIMEOUT = httpx.Timeout(20.0)


class StorageError(Exception):
    """Storage refused or couldn't be reached. The message is safe to show."""


def _base() -> str:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise StorageError("Photo uploads are not configured on this server")
    return settings.supabase_url.rstrip("/") + "/storage/v1"


def _headers(**extra) -> dict:
    key = settings.supabase_service_role_key
    return {"apikey": key, "Authorization": f"Bearer {key}", **extra}


def _send(method: str, path: str, **kwargs) -> httpx.Response:
    url = _base() + path
    try:
        return httpx.request(method, url, timeout=TIMEOUT, **kwargs)
    except httpx.HTTPError as error:
        logger.error("Supabase Storage is unreachable: %r", error)
        raise StorageError("Photo storage is unavailable. Please try again shortly.") from error


def _fail(response: httpx.Response, action: str):
    logger.error("Storage %s failed: %s %s", action, response.status_code, response.text[:300])
    raise StorageError("Photo storage is unavailable. Please try again shortly.")


def upload(path: str, data: bytes, content_type: str) -> None:
    """Save a new file. Never overwrites: every path is a fresh random name."""
    response = _send(
        "POST", f"/object/{BUCKET}/{path}", content=data,
        headers=_headers(**{"Content-Type": content_type, "x-upsert": "false"}),
    )
    if response.status_code not in (200, 201):
        _fail(response, "upload")


def signed_urls(paths: list[str]) -> dict[str, str]:
    """Short-lived links to view files, keyed by path. Missing files are left out."""
    if not paths:
        return {}
    response = _send(
        "POST", f"/object/sign/{BUCKET}", headers=_headers(),
        json={"expiresIn": SIGNED_URL_SECONDS, "paths": paths},
    )
    if response.status_code != 200:
        _fail(response, "signing")
    base = _base()
    return {
        entry["path"]: base + entry["signedURL"]
        for entry in response.json()
        if entry.get("signedURL") and not entry.get("error")
    }


def remove(paths: list[str]) -> None:
    if not paths:
        return
    response = _send("DELETE", f"/object/{BUCKET}", headers=_headers(), json={"prefixes": paths})
    if response.status_code != 200:
        _fail(response, "delete")
