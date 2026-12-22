from contextvars import ContextVar
import logging
import re
from typing import Optional

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")


class RequestIdFilter(logging.Filter):
    """Injects the current correlation request ID into log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        return True


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if root.handlers:
        root.setLevel(level.upper())
        return
    handler = logging.StreamHandler()
    handler.addFilter(RequestIdFilter())
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | req=%(request_id)s | %(name)s | %(message)s"
    )
    handler.setFormatter(formatter)
    root.addHandler(handler)
    root.setLevel(level.upper())


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def mask_name(value: Optional[str]) -> str:
    """Mask consumer name for shared/internal views (PS privacy rule & TEST-23)."""
    if not value:
        return "Consumer ***"
    parts = value.strip().split()
    masked = []
    for part in parts:
        if len(part) <= 2:
            masked.append(part[0] + "*")
        else:
            masked.append(part[0] + "*" * (len(part) - 2) + part[-1])
    return " ".join(masked)


def mask_phone(value: Optional[str]) -> str:
    """Mask phone/contact fields in shared views; never expose raw placeholder contacts."""
    if not value:
        return "***"
    digits = re.sub(r"\D", "", value)
    if len(digits) < 4:
        return "***"
    return f"******{digits[-4:]}"


def mask_email(value: Optional[str]) -> str:
    if not value or "@" not in value:
        return "***"
    local, domain = value.split("@", 1)
    prefix = local[0] if local else "*"
    return f"{prefix}***@{domain}"
