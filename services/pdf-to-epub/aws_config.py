import json
import logging
import os

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

_SECRET_NAME = os.getenv("AWS_SECRET_NAME", "pdf-to-epub")
_REGION_NAME = os.getenv("AWS_REGION", "us-east-1")

_cached_secrets: dict | None = None


def get_secrets(secret_name: str = _SECRET_NAME, region_name: str = _REGION_NAME) -> dict:
    """Fetch secrets from AWS Secrets Manager and cache them.

    Expects the secret to be stored as a JSON key-value string,
    e.g. {"OPENAI_API_KEY": "sk-...", "OTHER_KEY": "value"}.
    """
    global _cached_secrets
    if _cached_secrets is not None:
        return _cached_secrets

    try:
        client = boto3.client("secretsmanager", region_name=region_name)
        response = client.get_secret_value(SecretId=secret_name)
        secret_string = response["SecretString"]
        _cached_secrets = json.loads(secret_string)
        logger.info("Successfully loaded secrets from AWS Secrets Manager (%s)", secret_name)
        return _cached_secrets
    except ClientError as e:
        logger.error("Failed to retrieve secret '%s': %s", secret_name, e)
        raise
    except json.JSONDecodeError as e:
        logger.error("Secret '%s' is not valid JSON: %s", secret_name, e)
        raise


def get_secret_value(key: str, default: str | None = None) -> str | None:
    """Get a single value from the cached secrets dict."""
    try:
        secrets = get_secrets()
        return secrets.get(key, default)
    except Exception:
        logger.warning("Could not fetch secrets; falling back to default for key '%s'", key)
        return default


def load_secrets_into_env() -> None:
    """Load all secret key-value pairs into environment variables.

    Existing env vars take precedence (won't be overwritten).
    """
    try:
        secrets = get_secrets()
        for key, value in secrets.items():
            if key not in os.environ:
                os.environ[key] = str(value).strip()
                logger.debug("Set env var '%s' from Secrets Manager", key)
            else:
                logger.debug("Env var '%s' already set; skipping", key)
    except Exception:
        logger.warning("Could not load secrets into environment; continuing with existing env vars")
