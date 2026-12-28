from __future__ import annotations

from typing import Optional


class APIError(Exception):
    """Domain exception mapped to HTTP ErrorResponse JSON."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        correlation_id: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.correlation_id = correlation_id
