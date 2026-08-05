"""Supabase Storage via service-role REST API."""

from __future__ import annotations

from typing import BinaryIO
from urllib.parse import quote

import httpx

from config import get_settings


def _headers(*, content_type: str | None = None) -> dict[str, str]:
    settings = get_settings()
    if not settings.supabase_service_role_key:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY is required")
    headers = {
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "apikey": settings.supabase_service_role_key,
    }
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def _object_url(bucket: str, key: str) -> str:
    settings = get_settings()
    # Encode path segments but keep slashes
    encoded = "/".join(quote(part, safe="") for part in key.split("/"))
    return f"{settings.storage_api_base}/object/{bucket}/{encoded}"


async def upload_file(
    *,
    key: str,
    fileobj: BinaryIO,
    content_type: str = "application/pdf",
    bucket: str | None = None,
) -> str:
    settings = get_settings()
    bucket_name = bucket or settings.supabase_storage_bucket
    fileobj.seek(0)
    data = fileobj.read()
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(
            _object_url(bucket_name, key),
            headers={
                **_headers(content_type=content_type),
                "x-upsert": "true",
            },
            content=data,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Storage upload failed ({resp.status_code}): {resp.text}")
    return key


async def download_file_to_path(
    *,
    key: str,
    dest_path: str,
    bucket: str | None = None,
) -> None:
    settings = get_settings()
    bucket_name = bucket or settings.supabase_storage_bucket
    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.get(
            _object_url(bucket_name, key),
            headers=_headers(),
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Storage download failed ({resp.status_code}): {resp.text}")
        with open(dest_path, "wb") as f:
            f.write(resp.content)


async def delete_object(*, key: str, bucket: str | None = None) -> None:
    settings = get_settings()
    bucket_name = bucket or settings.supabase_storage_bucket
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.delete(
            _object_url(bucket_name, key),
            headers=_headers(),
        )
        # 404 is fine during best-effort cleanup
        if resp.status_code >= 400 and resp.status_code != 404:
            raise RuntimeError(f"Storage delete failed ({resp.status_code}): {resp.text}")


async def generate_presigned_url(
    *,
    key: str,
    expires_in: int = 300,
    bucket: str | None = None,
) -> str:
    settings = get_settings()
    bucket_name = bucket or settings.supabase_storage_bucket
    encoded = "/".join(quote(part, safe="") for part in key.split("/"))
    sign_url = f"{settings.storage_api_base}/object/sign/{bucket_name}/{encoded}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            sign_url,
            headers=_headers(content_type="application/json"),
            json={"expiresIn": expires_in},
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Storage sign failed ({resp.status_code}): {resp.text}")
        payload = resp.json()
    signed_path = payload.get("signedURL") or payload.get("signedUrl")
    if not signed_path:
        raise RuntimeError(f"Unexpected sign response: {payload}")
    if signed_path.startswith("http"):
        return signed_path
    return settings.supabase_url.rstrip("/") + "/storage/v1" + signed_path
