"""
AWS S3 service – upload images and Excel reports.
"""
import os
from pathlib import Path
from typing import Optional

import boto3
from botocore.exceptions import ClientError, NoCredentialsError

from app.config import S3_BUCKET, AWS_REGION


class S3Service:
    """Upload images and reports to AWS S3."""

    def __init__(self, bucket_name: Optional[str] = None):
        self.bucket_name = bucket_name or S3_BUCKET
        self._client: Optional[object] = None
        self._init_client()

    def _init_client(self):
        try:
            self._client = boto3.client("s3", region_name=AWS_REGION)
            print(f"[S3] Client ready – bucket: {self.bucket_name}")
        except NoCredentialsError:
            print("[S3] WARNING: AWS credentials not found. S3 upload disabled.")
        except Exception as exc:
            print(f"[S3] WARNING: Could not init S3 client: {exc}")

    @property
    def available(self) -> bool:
        return self._client is not None

    # ------------------------------------------------------------------
    # Image upload
    # ------------------------------------------------------------------

    def upload_image(
        self,
        image_path: Path,
        epub_name: str,
        s3_prefix: Optional[str] = None,
    ) -> Optional[str]:
        """
        Upload a single image to S3.

        S3 key: ``{epub_name}/images/{image_filename}``
        Returns the s3:// URI or None on failure.
        """
        if not self.available:
            return None
        if not image_path.exists():
            print(f"[S3] ERROR: image not found: {image_path}")
            return None

        key = s3_prefix or f"{epub_name}/images/{image_path.name}"

        import mimetypes
        mime, _ = mimetypes.guess_type(str(image_path))
        content_type = mime or "application/octet-stream"

        try:
            self._client.upload_file(
                str(image_path),
                self.bucket_name,
                key,
                ExtraArgs={
                    "ContentType": content_type,
                    "ServerSideEncryption": "AES256",
                },
            )
            uri = f"s3://{self.bucket_name}/{key}"
            print(f"[S3] Uploaded image: {uri}")
            return uri
        except ClientError as exc:
            print(f"[S3] ERROR uploading image {image_path.name}: {exc}")
            return None
        except Exception as exc:
            print(f"[S3] ERROR: {exc}")
            return None

    # ------------------------------------------------------------------
    # Excel report upload
    # ------------------------------------------------------------------

    def upload_excel(
        self,
        excel_path: Path,
        epub_name: str,
    ) -> Optional[str]:
        """
        Upload an Excel report to S3.

        S3 key: ``{epub_name}/reports/{excel_filename}``
        Returns the s3:// URI or None on failure.
        """
        if not self.available:
            return None
        if not excel_path.exists():
            print(f"[S3] ERROR: Excel not found: {excel_path}")
            return None

        key = f"{epub_name}/reports/{excel_path.name}"
        try:
            self._client.upload_file(
                str(excel_path),
                self.bucket_name,
                key,
                ExtraArgs={
                    "ContentType": (
                        "application/vnd.openxmlformats-officedocument"
                        ".spreadsheetml.sheet"
                    ),
                    "ServerSideEncryption": "AES256",
                },
            )
            uri = f"s3://{self.bucket_name}/{key}"
            print(f"[S3] Uploaded Excel: {uri}")
            return uri
        except ClientError as exc:
            print(f"[S3] ERROR uploading Excel: {exc}")
            return None
        except Exception as exc:
            print(f"[S3] ERROR: {exc}")
            return None

    # ------------------------------------------------------------------
    # Presigned download URL
    # ------------------------------------------------------------------

    def presigned_url(self, s3_uri: str, expires_in: int = 3600) -> Optional[str]:
        """Return a presigned GET URL for an s3:// URI."""
        if not self.available or not s3_uri:
            return None
        # Parse s3://bucket/key
        without_scheme = s3_uri.replace("s3://", "", 1)
        bucket, _, key = without_scheme.partition("/")
        try:
            return self._client.generate_presigned_url(
                "get_object",
                Params={"Bucket": bucket, "Key": key},
                ExpiresIn=expires_in,
            )
        except Exception as exc:
            print(f"[S3] WARNING: Could not generate presigned URL: {exc}")
            return None
