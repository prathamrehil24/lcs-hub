"""Logging configuration for the PDF to EPUB converter."""

import logging
import os
import sys


class SessionLoggerAdapter(logging.LoggerAdapter):
    """Attach session context while keeping log lines concise."""

    def process(self, msg, kwargs):
        session_id = self.extra.get("session_id")
        if session_id:
            msg = f"[session:{session_id}] {msg}"
        return msg, kwargs


def setup_logging(log_level: str = "INFO", enable_session_logs: bool = False) -> dict:
    """
    Set up a concise, readable console logger for the application.

    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR)
        enable_session_logs: Kept for compatibility.

    Returns:
        Dictionary of configured loggers
    """
    del enable_session_logs

    effective_level = os.getenv("PDF2EPUB_LOG_LEVEL", log_level).upper()
    numeric_level = getattr(logging, effective_level, logging.INFO)

    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(numeric_level)
    console_handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(message)s", "%H:%M:%S")
    )

    root_logger.setLevel(numeric_level)
    root_logger.addHandler(console_handler)

    base_logger = logging.getLogger("pdf2epub")
    base_logger.setLevel(numeric_level)

    loggers = {
        "app": base_logger.getChild("app"),
        "processing": base_logger.getChild("processing"),
        "performance": base_logger.getChild("performance"),
        "processor": base_logger.getChild("processor"),
        "session": base_logger.getChild("session"),
    }

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    logging.getLogger("urllib3").setLevel(logging.ERROR)
    logging.getLogger("PIL").setLevel(logging.ERROR)

    return loggers


def get_session_logger(session_id: str, base_logger: logging.Logger) -> logging.Logger:
    """Return a logger that prefixes messages with the session id when available."""
    if not session_id:
        return base_logger
    return SessionLoggerAdapter(base_logger, {"session_id": session_id})


def log_performance_metric(logger: logging.Logger, metric_name: str, value: float, unit: str = "", **kwargs):
    """Emit concise structured performance information."""
    details = [f"metric={metric_name}", f"value={value:.2f}{unit}"]
    for key, extra_value in sorted(kwargs.items()):
        details.append(f"{key}={extra_value}")
    logger.info(" ".join(details))


def cleanup_old_session_logs(days_to_keep: int = 7):
    """Retained for compatibility. No persistent session logs are written."""
    del days_to_keep
