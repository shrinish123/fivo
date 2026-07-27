"""S3 / MinIO storage helpers. Synchronous boto3 wrapped in a thread for async use."""

from __future__ import annotations

import asyncio
import contextlib
import json
from functools import lru_cache
from typing import TYPE_CHECKING

import boto3
from botocore.client import Config

from app.config import settings

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client


@lru_cache(maxsize=1)
def _client() -> S3Client:
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        config=Config(signature_version="s3v4"),
        region_name=settings.s3_region_name,
    )


def _ensure_bucket_sync() -> None:
    c = _client()
    try:
        c.head_bucket(Bucket=settings.s3_bucket_name)
    except Exception:
        c.create_bucket(Bucket=settings.s3_bucket_name)
    # Allow anonymous reads so audio URLs are playable in the browser without
    # presigning each access. The audio path is namespaced by user_id +
    # uuid-record-id, so URLs are unguessable in practice.
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": ["*"]},
                "Action": ["s3:GetObject"],
                "Resource": [f"arn:aws:s3:::{settings.s3_bucket_name}/*"],
            }
        ],
    }
    # Best-effort: a bucket policy is a nicety for local MinIO, and real S3
    # often denies PutBucketPolicy outright. Never let it break startup.
    with contextlib.suppress(Exception):
        c.put_bucket_policy(Bucket=settings.s3_bucket_name, Policy=json.dumps(policy))


def _put_object_sync(key: str, data: bytes, content_type: str) -> str:
    c = _client()
    c.put_object(
        Bucket=settings.s3_bucket_name,
        Key=key,
        Body=data,
        ContentType=content_type,
    )
    base = settings.s3_public_url or settings.s3_endpoint_url
    return f"{base.rstrip('/')}/{settings.s3_bucket_name}/{key}"


async def ensure_bucket() -> None:
    await asyncio.to_thread(_ensure_bucket_sync)


async def upload_bytes(key: str, data: bytes, content_type: str) -> str:
    return await asyncio.to_thread(_put_object_sync, key, data, content_type)
