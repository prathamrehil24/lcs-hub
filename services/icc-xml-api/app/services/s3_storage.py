"""
S3 Storage Service — persistent file storage for job artifacts.

Provides upload, download, presigned URL generation, and deletion of
files in an AWS S3 bucket (or S3-compatible service like MinIO).

When S3 is not configured (missing credentials), all methods gracefully
degrade: uploads become no-ops, downloads raise clear errors, etc.
"""

import mimetypes
from pathlib import Path
from typing import Optional

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class S3StorageService:
    """
    Thin wrapper around boto3 S3 operations.

    The client is lazily initialised on first use so importing this module
    never fails, even when boto3 or AWS credentials are absent.
    """

    def __init__(self) -> None:
        self._client = None
        self._initialised = False

    # ------------------------------------------------------------------
    # Lazy client init
    # ------------------------------------------------------------------

    def _ensure_client(self) -> bool:
        """Create the boto3 S3 client if not yet done. Returns True if S3 is usable."""
        if self._initialised:
            return self._client is not None

        self._initialised = True

        if not settings.s3_configured:
            logger.info("S3 storage is not configured — using local disk only")
            return False

        try:
            import boto3
            from botocore.config import Config as BotoConfig

            client_kwargs = {
                "aws_access_key_id": settings.aws_access_key_id,
                "aws_secret_access_key": settings.aws_secret_access_key,
                "region_name": settings.aws_s3_region,
                "config": BotoConfig(
                    signature_version="s3v4",
                    retries={"max_attempts": 3, "mode": "adaptive"},
                ),
            }
            if settings.aws_s3_endpoint_url:
                client_kwargs["endpoint_url"] = settings.aws_s3_endpoint_url

            self._client = boto3.client("s3", **client_kwargs)
            logger.info(
                f"S3 client initialised — bucket={settings.aws_s3_bucket_name} "
                f"region={settings.aws_s3_region}"
            )
            return True

        except Exception as exc:
            logger.error(f"Failed to initialise S3 client: {exc}", exc_info=True)
            self._client = None
            return False

    @property
    def is_available(self) -> bool:
        """True when S3 is configured and the client initialised successfully."""
        return self._ensure_client()

    # ------------------------------------------------------------------
    # Key generation
    # ------------------------------------------------------------------

    @staticmethod
    def get_s3_key(
        user_id: int,
        job_id: str,
        filename: str,
        file_type: str,
    ) -> str:
        """
        Build an S3 object key with a clean per-user/per-job hierarchy.

        Structure: users/{user_id}/jobs/{job_id}/{file_type}/{filename}
        """
        safe_filename = Path(filename).name  # strip any path components
        return f"users/{user_id}/jobs/{job_id}/{file_type}/{safe_filename}"

    # ------------------------------------------------------------------
    # Upload
    # ------------------------------------------------------------------

    def upload_file(
        self,
        local_path: Path,
        s3_key: str,
        content_type: Optional[str] = None,
        bucket: Optional[str] = None,
    ) -> Optional[str]:
        """
        Upload a local file to S3.

        Returns the S3 key on success, None if S3 is unavailable or upload fails.
        """
        if not self._ensure_client():
            return None

        bucket = bucket or settings.aws_s3_bucket_name
        if content_type is None:
            content_type = mimetypes.guess_type(str(local_path))[0] or "application/octet-stream"

        try:
            self._client.upload_file(
                str(local_path),
                bucket,
                s3_key,
                ExtraArgs={
                    "ContentType": content_type,
                    "ServerSideEncryption": "AES256",
                },
            )
            file_size = local_path.stat().st_size
            logger.info(
                f"Uploaded to S3: s3://{bucket}/{s3_key} "
                f"({file_size / 1_048_576:.2f} MB)"
            )
            return s3_key

        except Exception as exc:
            logger.error(f"S3 upload failed for {s3_key}: {exc}", exc_info=True)
            return None

    # ------------------------------------------------------------------
    # Download
    # ------------------------------------------------------------------

    def download_file(
        self,
        s3_key: str,
        local_path: Path,
        bucket: Optional[str] = None,
    ) -> bool:
        """
        Download an S3 object to a local path.

        Returns True on success, False otherwise.
        """
        if not self._ensure_client():
            return False

        bucket = bucket or settings.aws_s3_bucket_name

        try:
            local_path.parent.mkdir(parents=True, exist_ok=True)
            self._client.download_file(bucket, s3_key, str(local_path))
            logger.info(f"Downloaded from S3: s3://{bucket}/{s3_key} → {local_path}")
            return True

        except Exception as exc:
            logger.error(f"S3 download failed for {s3_key}: {exc}", exc_info=True)
            return False

    # ------------------------------------------------------------------
    # Streaming download (avoids client-side CORS issues)
    # ------------------------------------------------------------------

    def get_object_streaming_body(
        self,
        s3_key: str,
        bucket: Optional[str] = None,
    ):
        """
        Return (streaming_body, content_type, content_length) for an S3 object.

        Use this instead of a presigned-URL redirect so the download goes
        through the backend and avoids CORS restrictions on the S3 bucket.
        Returns None if S3 is unavailable or the object cannot be fetched.
        """
        if not self._ensure_client():
            return None

        bucket = bucket or settings.aws_s3_bucket_name

        try:
            response = self._client.get_object(Bucket=bucket, Key=s3_key)
            body = response["Body"]
            content_type = response.get("ContentType", "application/octet-stream")
            content_length = response.get("ContentLength")
            return body, content_type, content_length
        except Exception as exc:
            logger.error(f"S3 get_object failed for {s3_key}: {exc}", exc_info=True)
            return None

    # ------------------------------------------------------------------
    # Presigned URL
    # ------------------------------------------------------------------

    def generate_presigned_url(
        self,
        s3_key: str,
        expiry_seconds: Optional[int] = None,
        bucket: Optional[str] = None,
    ) -> Optional[str]:
        """
        Generate a time-limited presigned download URL.

        Returns the URL string, or None if S3 is unavailable.
        """
        if not self._ensure_client():
            return None

        bucket = bucket or settings.aws_s3_bucket_name
        expiry = expiry_seconds or settings.s3_presigned_url_expiry

        try:
            url = self._client.generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket, "Key": s3_key},
                ExpiresIn=expiry,
            )
            return url

        except Exception as exc:
            logger.error(f"Presigned URL generation failed for {s3_key}: {exc}", exc_info=True)
            return None

    # ------------------------------------------------------------------
    # Delete
    # ------------------------------------------------------------------

    def delete_file(
        self,
        s3_key: str,
        bucket: Optional[str] = None,
    ) -> bool:
        """Delete an object from S3. Returns True on success."""
        if not self._ensure_client():
            return False

        bucket = bucket or settings.aws_s3_bucket_name

        try:
            self._client.delete_object(Bucket=bucket, Key=s3_key)
            logger.info(f"Deleted from S3: s3://{bucket}/{s3_key}")
            return True

        except Exception as exc:
            logger.error(f"S3 delete failed for {s3_key}: {exc}", exc_info=True)
            return False

    def delete_prefix(
        self,
        prefix: str,
        bucket: Optional[str] = None,
    ) -> int:
        """
        Delete all objects under a prefix (e.g. a whole job directory).

        Returns the number of objects deleted.
        """
        if not self._ensure_client():
            return 0

        bucket = bucket or settings.aws_s3_bucket_name
        deleted = 0

        try:
            paginator = self._client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
                objects = page.get("Contents", [])
                if not objects:
                    continue
                delete_request = {
                    "Objects": [{"Key": obj["Key"]} for obj in objects],
                    "Quiet": True,
                }
                self._client.delete_objects(Bucket=bucket, Delete=delete_request)
                deleted += len(objects)

            if deleted:
                logger.info(f"Deleted {deleted} objects from S3 prefix: s3://{bucket}/{prefix}")
            return deleted

        except Exception as exc:
            logger.error(f"S3 prefix delete failed for {prefix}: {exc}", exc_info=True)
            return deleted

    # ------------------------------------------------------------------
    # Existence check
    # ------------------------------------------------------------------

    def file_exists(
        self,
        s3_key: str,
        bucket: Optional[str] = None,
    ) -> bool:
        """Check whether an object exists in S3."""
        if not self._ensure_client():
            return False

        bucket = bucket or settings.aws_s3_bucket_name

        try:
            self._client.head_object(Bucket=bucket, Key=s3_key)
            return True
        except Exception:
            return False


# ---------------------------------------------------------------------------
# Module-level singleton
# ---------------------------------------------------------------------------

_s3_storage: Optional[S3StorageService] = None


def get_s3_storage() -> S3StorageService:
    """Return the module-level S3StorageService singleton."""
    global _s3_storage
    if _s3_storage is None:
        _s3_storage = S3StorageService()
    return _s3_storage
