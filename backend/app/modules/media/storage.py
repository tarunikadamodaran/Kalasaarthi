"""S3-compatible object storage adapter (MinIO in dev, Cloudflare R2 / S3 in prod)."""

import contextlib
from typing import Any

import anyio
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import Settings


class S3Storage:
    """Thin async wrapper over boto3 S3 client."""

    def __init__(self, settings: Settings) -> None:
        self.bucket = settings.s3_bucket_name
        self._allow_dev_cors = settings.app_env in {"development", "test"}
        cfg = Config(signature_version="s3v4", s3={"addressing_style": "path"})
        self._internal = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=settings.s3_access_key_id,
            aws_secret_access_key=settings.s3_secret_access_key,
            region_name=settings.s3_region,
            config=cfg,
        )
        self._public = boto3.client(
            "s3",
            endpoint_url=settings.s3_public_endpoint_url,
            aws_access_key_id=settings.s3_access_key_id,
            aws_secret_access_key=settings.s3_secret_access_key,
            region_name=settings.s3_region,
            config=cfg,
        )

    async def ensure_bucket(self) -> None:
        """Create bucket if it does not already exist."""

        def _ensure() -> None:
            try:
                self._internal.head_bucket(Bucket=self.bucket)
            except ClientError:
                self._internal.create_bucket(Bucket=self.bucket)
            if self._allow_dev_cors:
                with contextlib.suppress(ClientError):
                    self._internal.put_bucket_cors(
                        Bucket=self.bucket,
                        CORSConfiguration={
                            "CORSRules": [
                                {
                                    "AllowedHeaders": ["*"],
                                    "AllowedMethods": ["GET", "PUT", "POST", "HEAD"],
                                    "AllowedOrigins": ["*"],
                                    "ExposeHeaders": ["ETag"],
                                    "MaxAgeSeconds": 3600,
                                }
                            ]
                        },
                    )

        await anyio.to_thread.run_sync(_ensure)

    async def generate_presigned_put(
        self,
        *,
        object_key: str,
        content_type: str,
        expires_in: int = 900,
    ) -> str:
        """Generate a short-lived presigned PUT URL for browser direct upload."""

        def _sign() -> str:
            url: str = self._public.generate_presigned_url(
                ClientMethod="put_object",
                Params={
                    "Bucket": self.bucket,
                    "Key": object_key,
                    "ContentType": content_type,
                },
                ExpiresIn=expires_in,
            )
            return url

        return await anyio.to_thread.run_sync(_sign)

    async def generate_presigned_get(self, *, object_key: str, expires_in: int = 3600) -> str:
        """Generate a presigned GET URL for reading an object."""

        def _sign() -> str:
            url: str = self._public.generate_presigned_url(
                ClientMethod="get_object",
                Params={"Bucket": self.bucket, "Key": object_key},
                ExpiresIn=expires_in,
            )
            return url

        return await anyio.to_thread.run_sync(_sign)

    async def get_object_bytes(self, object_key: str) -> bytes:
        """Fetch raw bytes from object storage."""

        def _get() -> bytes:
            resp: dict[str, Any] = self._internal.get_object(Bucket=self.bucket, Key=object_key)
            data: bytes = resp["Body"].read()
            return data

        return await anyio.to_thread.run_sync(_get)

    async def put_object_bytes(self, object_key: str, data: bytes, content_type: str) -> None:
        """Upload raw bytes to object storage."""

        def _put() -> None:
            self._internal.put_object(
                Bucket=self.bucket,
                Key=object_key,
                Body=data,
                ContentType=content_type,
            )

        await anyio.to_thread.run_sync(_put)

    async def delete_object(self, object_key: str) -> None:
        """Delete an object from storage."""

        def _delete() -> None:
            self._internal.delete_object(Bucket=self.bucket, Key=object_key)

        await anyio.to_thread.run_sync(_delete)
